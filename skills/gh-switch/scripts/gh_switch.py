#!/usr/bin/env python3
"""
Switch the GitHub CLI to the account a project names in accounts.md before a gh operation,
and check that the project's GitLab token belongs to the account it names.

Usage:
    python3 scripts/gh_switch.py [--cwd PATH] [--target OWNER/REPO] [--no-switch [--write]]
    python3 scripts/gh_switch.py --no-switch --exec [--cwd PATH] [--target OWNER/REPO | --account LOGIN]
                                 -- gh ARGS...
    python3 scripts/gh_switch.py --gitlab [--cwd PATH]
    python3 scripts/gh_switch.py --migrate [--yes] [--cwd PATH]

The mapping lives in ~/.sentimony/skills/gh-switch/accounts.md, one row per project and
variable: "<main checkout>/ | GH_ACC=<login>" or "... | GL_ACC=<user>". Without a GH_ACC row
the helper appends one atomically under a lock only when evidence for every remote owner
agrees on one valid login. If .env/.env exists, a sibling row must confirm each owner.
GITLAB_TOKEN stays in the project's .env/.env. --migrate lists (and with
--yes writes) the old GH_ACC and GL_ACC lines of .env/.env as rows. Exit codes: 0 proceed,
2 configuration error, 3 login needed, 4 token override, 5 gh, auth or Git state problem,
6 switch not confirmed, 7 GitLab token rejected or of another account, 8 GitLab HTTP error,
9 GitLab not reached. --gitlab and all GitLab requests live in gitlab_api.py. Prints one
"gh-switch: <from> -> <to>" line after a confirmed switch. With --no-switch it checks GH_ACC
the same way but never switches, and prints the per-command token prefix alone on stdout (the
explanation goes to stderr). With --no-switch --exec the helper runs gh itself with the arguments after
"--" passed through unparsed (no shell, no re-splitting) and the token in the environment of that one
process only; it exits with gh's own exit code and never prints the token.
"""

import argparse
import fcntl
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

HOST = "github.com"
MIN_GH = (2, 81, 0)
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
GITLAB_USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,254}")
OVERRIDES = ("GH_TOKEN", "GITHUB_TOKEN")
CONFIG, LOGIN_NEEDED, OVERRIDE, STATE, UNCONFIRMED, MISMATCH = 2, 3, 4, 5, 6, 7
TIMEOUT = 60
PREFIX = re.compile(r'GH_TOKEN="\$\(gh auth token [^)"]*\)"')
NO_ACC = ("gh-switch: no GH_ACC for this project in accounts.md; account unchanged, do not switch by hand. "
          "A command that only reads may run; run none that writes before the row exists")
NO_REMOTE = "gh-switch: no github.com remote in {cwd}; nothing to check (GitLab: use gitlab_api.py)"
# Only these gh commands count as reads: they change nothing on GitHub. "*" stands for every subcommand.
# Anything else, a new or an extension command included, is treated as a write, so a gap here stops a
# read and never lets a write pass.
# is_built_in() keeps an alias or an extension from standing behind a name.
READS = {
    "pr": "list status checkout checks diff view",
    "issue": "list status view",
    "release": "list download verify verify-asset view",
    "repo": "list view clone read-dir read-file gitignore license",
    "run": "list view watch download",
    "workflow": "list view",
    "project": "list view field-list item-list",
    "gist": "list view clone",
    "ruleset": "list view check",
    "attestation": "verify download trusted-root",
    "variable": "list get",
    **dict.fromkeys(("cache", "label", "secret", "org", "ssh-key", "gpg-key"), "list"),
    "auth": "status",
    **dict.fromkeys(("search", "status", "browse", "help", "version", "completion"), "*"),
}
# The writes whose repository can be told from the arguments: -R, GH_REPO, an address of a pull request
# or an issue, or else a remote of the project. Every other write needs --account, "pr update-branch"
# too: it changes the head branch, which can be in a fork.
WRITES = {
    "pr": "create new close comment edit lock merge ready reopen revert review unlock",
    "issue": "create new close comment delete edit lock pin reopen unlock unpin",
    "release": "create new delete delete-asset edit upload",
    "label": "create delete edit",
    "workflow": "disable enable run",
    "run": "cancel delete rerun",
    "cache": "delete",
    "secret": "set delete remove",
    "variable": "set delete remove",
}
# The same for "gh api repos/OWNER/REPO/<name><rest>": these paths change that repository only, unlike
# forks, transfer or generate. The empty name is the repository itself. The rest is a pattern where some
# of its paths reach another repository: sub_issues and dependencies of an issue, update-branch.
NUMBERED_PATH = "(?:/(?:[0-9]+|comments/[0-9]+)(?:/(?:%s)(?:/[^/]+)*)?)?/?"
API_WRITES = {
    "": "",
    **dict.fromkeys(("actions", "branches", "check-runs", "check-suites", "comments", "contents", "git",
                     "labels", "milestones", "releases", "rulesets", "statuses", "topics"), ".*"),
    "issues": NUMBERED_PATH % "comments|labels|assignees|lock|reactions",
    "pulls": NUMBERED_PATH % "comments|reviews|merge|requested_reviewers|reactions|replies",
}
# Flags of gh api that take a value; the letter is the short form.
API_VALUES = {"-X": "--method", "-H": "--header", "-f": "--raw-field", "-F": "--field", "-q": "--jq",
              "-t": "--template", "-p": "--preview"}
API_LONG = (*API_VALUES.values(), "--input", "--cache", "--hostname")
PLACEHOLDER = re.compile(r"\{(?:owner|repo)\}|:(?:owner|repo)\b")
# The built-in commands of gh by the version that was checked to have them. gh lets no alias take the name of
# a built-in command, but an alias can sit inside a built-in group ("issue mine") or carry the name of a
# command that a newer gh has. Left out because they run another program with the token: "extension exec",
# "copilot". A command that runs by itself, such as "codespace ports", can hold no alias; "reference" can.
LEAVES = "*"
BUILT_IN = {
    MIN_GH: {
        **dict.fromkeys(("api", "browse", "completion", "help", "status", "version"), LEAVES),
        "agent-task": "create list view",
        "alias": "delete import list set",
        "attestation": "download trusted-root verify",
        "auth": "login logout refresh setup-git status switch token",
        "cache": "delete list",
        "codespace": "code cp create delete edit jupyter list logs ports rebuild ssh stop view",
        "config": "clear-cache get list set",
        "extension": "browse create install list remove search upgrade",
        "gist": "clone create delete edit list new rename view",
        "gpg-key": "add delete list",
        "issue": "close comment create delete develop edit list lock new pin reopen status transfer unlock unpin view",
        "label": "clone create delete edit list",
        "org": "list",
        "pr": "checkout checks close co comment create diff edit list lock merge new ready reopen review status unlock "
              "update-branch view",
        "project": "close copy create delete edit field-create field-delete field-list item-add item-archive item-create "
                   "item-delete item-edit item-list link list mark-template unlink view",
        "release": "create delete delete-asset download edit list new upload verify verify-asset view",
        "repo": "archive autolink clone create delete deploy-key edit fork gitignore license list new rename set-default "
                "sync unarchive view",
        "repo autolink": "create delete list new view",
        "repo deploy-key": "add delete list",
        "repo gitignore": "list view",
        "repo license": "list view",
        "ruleset": "check list view",
        "run": "cancel delete download list rerun view watch",
        "search": "code commits issues prs repos",
        "secret": "delete list remove set",
        "ssh-key": "add delete list",
        "variable": "delete get list remove set",
        "workflow": "disable enable list run view",
    },
    (2, 106, 1): {
        "licenses": LEAVES,
        "discussion": "comment create edit list view",
        "event": "listen subscription",
        "event subscription": "create delete list view",
        "issue": "artifact",
        "issue artifact": "create delete download edit list view",
        "pr": "revert",
        "repo": "read-dir read-file",
        "skill": "install list preview publish search update",
    },
}
# Flags that take a separate value before or after the subcommand: the value is no subcommand word.
REPO_FLAGS = ("-R", "--repo", "--hostname")


def repos_from_args(gh_args):
    """Return (named, sure): every repository an argument could name with -R or --repo, and the sure ones.

    Which flags take a value depends on the command, so nothing is skipped as the value of another flag:
    each argument that looks like -R counts, wherever it stands. gh refuses a value without a slash itself.
    A name is sure when the flag stands on its own ("-bRx/y" can be a text), the argument before it is no
    flag, and no "--" came earlier.
    """
    named, sure = [], []
    for index, arg in enumerate(gh_args):
        following = gh_args[index + 1] if index + 1 < len(gh_args) else ""
        joined = re.match("-[A-Za-z]*?R=?", arg)
        if arg == "--repo":
            value = following
        elif arg.startswith("--repo="):
            value = arg[len("--repo="):]
        elif joined:
            value = arg[joined.end():] or following
        else:
            continue
        if "/" not in value:
            continue
        named.append(value)
        before = gh_args[index - 1] if index else ""
        if arg.startswith(("-R", "--repo")) and (not before.startswith("-") or "=" in before) \
                and "--" not in gh_args[:index]:
            sure.append(value)
    return named, sure


def api_options(args):
    """Return (options, paths) of gh api, read the way gh reads them: (long name, value) pairs and the rest."""
    found, paths, rest = [], [], iter(args)
    for arg in rest:
        if arg == "--":
            paths += rest
        elif arg.startswith("--"):
            name, separator, value = arg.partition("=")
            if name in API_LONG:
                found.append((name, value if separator else next(rest, "")))
        elif arg.startswith("-") and arg != "-":
            # Short flags can be joined ("-iXPATCH"): the first one that takes a value ends the group.
            for index, letter in enumerate(arg[1:], 2):
                if "-" + letter in API_VALUES:
                    value = arg[index:] or next(rest, "")
                    found.append((API_VALUES["-" + letter], value[1:] if value.startswith("=") else value))
                    break
        else:
            paths.append(arg)
    return found, paths


def api_fills_repo(gh_args):
    """True when gh api fills a placeholder, in the path or a --field, from GH_REPO or the remotes."""
    options, paths = api_options(gh_args[1:])
    return any(PLACEHOLDER.search(text) for text in (*paths, *(value for name, value in options if name == "--field")))


def is_built_in(gh_args, version):
    """True when gh of this version runs a built-in command for the arguments, never an alias or an extension."""
    known = {}
    for since, table in BUILT_IN.items():
        for path, names in table.items() if version >= since else ():
            known.setdefault(path, set()).update(names.split())
    if not gh_args or gh_args in (["--help"], ["-h"], ["--version"]):
        return True
    if known.get(gh_args[0]) == {LEAVES}:
        return True
    words = command_words(gh_args) or [""]
    if any(" " in word for word in words):
        return False  # "issue artifact" as one argument is no group
    if len(words) == 2 and " ".join(words) in known:
        words = command_words(gh_args, 3) or [""]
    names = known.get(" ".join(words[:-1])) if len(words) > 1 else known
    return names is not None and (words[-1] in names or (words[-1] == "ls" and "list" in names))


def command_words(gh_args, depth=2):
    """The group and the subcommand of a gh command; None when a flag before them hides which they are."""
    words, rest = [], iter(gh_args)
    for arg in rest:
        if arg in REPO_FLAGS:
            next(rest, None)
        elif not arg.startswith("-"):
            words.append(arg)
            if len(words) == depth:
                break
        elif not arg.startswith(("-R", "--repo=", "--hostname=")):
            return None  # an unknown flag may take the next word as its value
    return words


def prints_token(gh_args):
    """True for the gh auth commands whose output holds a stored token."""
    if gh_args[:1] != ["auth"]:
        return False
    return any(arg in ("token", "git-credential") or re.fullmatch(r"--show-token(?:=.*)?|-[^-h]*t.*", arg)
               for arg in gh_args[1:])


def is_write_command(gh_args):
    """True unless the arguments are a gh command known to change nothing on GitHub.

    `gh api` reads with GET or HEAD; without a method it reads unless a body flag makes gh send POST.
    """
    if not gh_args or gh_args[0] in ("--help", "-h", "--version"):
        return False
    if gh_args[0] == "api":
        options, _ = api_options(gh_args[1:])
        methods = [value for name, value in options if name == "--method"]
        if methods:
            return methods[-1].upper() not in ("GET", "HEAD")
        return any(name in ("--field", "--raw-field", "--input") for name, _ in options)
    words = command_words(gh_args)
    reads = READS.get(words[0]) if words else None
    if reads is None:
        return True
    if len(words) == 2 and words[1] == "ls" and "list" in reads.split():
        return False
    return len(words) == 2 and reads != "*" and words[1] not in reads.split()


ADDRESS = re.compile(r"(?:(?:https?|ssh|git)://|git@|(?:www\.)?github\.com/)", re.IGNORECASE)
GITHUB_PREFIX = re.compile(r"^(?:(?:https?|ssh|git)://)?(?:[^@/]*@)?(?:www\.)?github\.com[:/]", re.IGNORECASE)
NUMBERED = re.compile(r"([\w.-]+/[\w.-]+)#[0-9]+")


def addressed_repos(gh_args):
    """Every repository that an argument names by an address or as OWNER/REPO#NUMBER, wherever it stands.

    An address that is not of a github.com repository is returned whole, so it matches no project.
    """
    found = []
    for arg in gh_args:
        # A flag can list several, such as "--add-sub-issue=7,other/app#8".
        value = arg.partition("=")[2] if arg.startswith("--") else ""
        for text in {arg, value, *arg.split(","), *value.split(",")}:
            text = text.strip()
            numbered = NUMBERED.fullmatch(text)
            if numbered:
                found.append(numbered.group(1))
            elif ADDRESS.match(text):
                path = GITHUB_PREFIX.sub("", text)
                parts = re.split(r"[/?#]", path)
                found.append("/".join(parts[:2]) if path != text and len(parts) > 1 else text)
    return found


def routing_args(args):
    """Mask only proven text values for inspection. Stop interpreting flags at the first unknown form."""
    if len(args) < 2 or args[0] not in ("pr", "issue", "release") or args[1] not in ("create", "edit", "comment"):
        return args
    flags = {"--notes", "-n", "--notes-file", "-F"} if args[0] == "release" else {"--body", "-b", "--body-file", "-F"}
    if args[1] != "comment":
        flags.update(("--title", "-t"))
    result = list(args)
    index = 2
    while index < len(args):
        arg = args[index]
        if arg in flags and index + 1 < len(args):
            result[index + 1] = "text"
            index += 2
        elif arg.startswith("--") and "=" in arg and arg.partition("=")[0] in flags:
            result[index] = arg.partition("=")[0] + "=text"
            index += 1
        elif not arg.startswith("--") and arg[:2] in flags and len(arg) > 2:
            result[index] = arg[:2] + "text"
            index += 1
        elif arg in ("-R", "--repo"):
            index += 2
        elif arg.startswith(("--repo=", "-R")) or not arg.startswith("-"):
            index += 1
        else:
            break
    return result


def write_targets(gh_args):
    """Return (named, sure) as repos_from_args does, for a write whose repository can be told, else None."""
    if gh_args[:1] == ["api"]:
        options, paths = api_options(gh_args[1:])
        path = re.sub(r"^(?:https://api\.github\.com)?/?", "", paths[0]).partition("?")[0] if len(paths) == 1 else ""
        match = re.fullmatch(r"repos/(\{owner\}/\{repo\}|:owner/:repo|[\w.-]+/[\w.-]+)(?:/([^/#\\]*)([^#\\]*))?", path)
        # An escape of a plain character, "%" or "\\" only hides what the path is; "%2F" and the like are needed.
        if not match or ".." in path or "//" in path or any(re.match(r"[\w.~%\\-]", chr(int(code, 16)), re.ASCII)
                                                             for code in re.findall("%([0-9A-Fa-f]{2})", path)):
            return None
        methods = [value.upper() for name, value in options if name == "--method"]
        if not match.group(2) and methods[-1:] == ["DELETE"]:
            return None  # deletes the repository itself: the same rule as for "gh repo delete"
        allowed = API_WRITES.get(match.group(2) or "")
        if allowed is None or not re.fullmatch(allowed, match.group(3) or ""):
            return None
        return ([], []) if match.group(1)[0] in "{:" else ([match.group(1)], [match.group(1)])
    words = command_words(gh_args)
    if not words or len(words) != 2 or words[1] not in WRITES.get(words[0], "").split():
        return None
    # Secrets and variables of an organization or a user belong to no repository.
    # -R consumes the rest of its short option group as a repository name.
    flags = [arg.partition("R")[0] if re.match("-[A-Za-z]", arg) else arg for arg in gh_args]
    if words[0] in ("secret", "variable") and any(re.match("--org|--user|-[A-Za-z]*[ou]", arg) for arg in flags):
        return None
    # A project belongs to an owner of its own.
    if words[0] in ("pr", "issue") and any(re.match("--(?:add-|remove-)?project|-[A-Za-z]*p", arg) for arg in flags):
        return None
    named, sure = repos_from_args(gh_args)
    return named + addressed_repos(gh_args), sure


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run(argv):
    # A path or a remote can hold bytes that are no text; the checks then see and refuse them.
    return subprocess.run(argv, capture_output=True, text=True, errors="surrogateescape", timeout=TIMEOUT)


def read_git(argv):
    """Run Git for a state that the check cannot do without."""
    try:
        return run(argv)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(STATE, "could not run Git") from None


def project_root(cwd):
    try:
        done = run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"])
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(done.stdout.strip()) if done.returncode == 0 else None


def resolve_ssh_host(host, cache={}):
    """Return the real hostname an SSH config alias resolves to, or None.

    Runs `ssh -G <host>` as an argument list without a shell: it prints the effective
    configuration and opens no connection. Any failure yields None (host not trusted).
    """
    if host in cache:
        return cache[host]
    name = None
    if not host.startswith("-"):
        try:
            done = run(["ssh", "-G", host])
            if done.returncode == 0:
                for line in done.stdout.splitlines():
                    parts = line.split()
                    if len(parts) == 2 and parts[0].lower() == "hostname":
                        name = parts[1].lower()
                        break
        except (OSError, subprocess.TimeoutExpired):
            name = None
    cache[host] = name
    return name


def is_github_host(scheme, host):
    if host.lower() == HOST:
        return True
    if scheme.startswith(("http://", "https://")):
        return False
    return resolve_ssh_host(host) == HOST


def parse_remote(url):
    """Follow gh's git.ParseURL and ghrepo.FromURL for GitHub remotes."""
    if url.startswith(("git+https://", "git+ssh://")):
        url = url[4:]
    if not re.match(r"^[\w+.-]+://", url) and re.match(r"^[^/:]+:", url):
        url = "ssh://" + url.replace(":", "/", 1)
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if parsed.scheme not in ("http", "https", "ssh", "git") or not host:
            return None
        if parsed.port == 0:
            return None
    except ValueError:
        return None
    parts = unquote(parsed.path).strip("/").split("/")
    if len(parts) != 2 or not all(parts):
        return None
    return parsed.scheme + "://", host, parts[0], parts[1].removesuffix(".git")


def github_remote(scheme, host):
    """GitHub CLI also accepts GitHub's alternative SSH endpoint."""
    if host == "www.github.com":
        return True
    if scheme == "ssh://" and host.lower() != HOST:
        return host.lower() == "ssh.github.com" or resolve_ssh_host(host) in (HOST, "ssh.github.com")
    return is_github_host(scheme, host)


def remote_inventory(root, strict=False):
    """Return known repositories and whether an unparsed GitHub host makes inference unsafe."""
    repos = set()
    ambiguous = False
    try:
        done = run(["git", "-C", str(root), "remote", "-v"])
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode != 0:
        # An empty set reads as "no github.com remote" and skips the switch silently; the
        # project's own check must stop instead (a sibling that cannot be read is just skipped).
        if strict:
            raise Stop(STATE, "could not read the Git remotes")
        return repos, False
    lines = done.stdout.splitlines()
    for line in lines:
        parts = line.split()
        match = parse_remote(parts[1]) if len(parts) > 1 else None
        if match and github_remote(match[0], match[1]):
            repos.add(f"{match[2]}/{match[3]}".lower())
        elif not match and len(parts) > 1:
            address = re.sub(r"^(?:https?|git|git\+https|ssh|git\+ssh|ftp|ftps|file)://", "", parts[1], flags=re.I)
            authority = address.split("/", 1)[0].rsplit("@", 1)[-1]
            if authority.partition(":")[0].lower() in (HOST, "www.github.com", "ssh.github.com"):
                ambiguous = True
    return repos, ambiguous


def project_repos(root):
    """A sibling with an incomplete inventory cannot supply account evidence."""
    repos, ambiguous = remote_inventory(root)
    return set() if ambiguous else repos


ALIAS_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


def unresolved_aliases(root):
    """Return SSH remote hosts that look like config aliases but did not resolve to a real host.

    A dotless name whose `ssh -G` failed or printed itself back is probably an alias that
    an `Include` or `Match` entry hides or that is not defined. Only plain names are
    returned, so an untrusted remote URL never reaches the message verbatim.
    """
    found = set()
    try:
        lines = run(["git", "-C", str(root), "remote", "-v"]).stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        return []
    for line in lines:
        parts = line.split()
        match = parse_remote(parts[1]) if len(parts) > 1 else None
        if not match or match[0] in ("http://", "https://"):
            continue
        host = match[1]
        if "." in host or not ALIAS_NAME.fullmatch(host):
            continue
        if resolve_ssh_host(host) in (None, host.lower()):
            found.add(host)
    return sorted(found)


def normalize_target(value):
    target = GITHUB_PREFIX.sub("", value.strip().lower())
    if target.endswith(".git"):
        target = target[:-4]
    return target.strip("/")


def read_env(root):
    path = root / ".env" / ".env"
    try:
        # Without newline translation, so a lone CR stays inside its value and fails the value check.
        with path.open(encoding="utf-8", newline="") as source:
            return source.read()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, UnicodeDecodeError):
        raise Stop(CONFIG, ".env/.env exists but cannot be read")


def read_key(text, key, placeholder):
    line_of_key = re.compile(rf"\s*(?:export\s+)?{key}\s*=")
    values = []
    # Lines are data: only the named key's line is inspected, nothing is expanded or executed.
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line_of_key.match(line):
            continue
        if not line.startswith(f"{key}="):
            raise Stop(CONFIG, f"{key} in .env/.env has an unsupported format; use one line {key}={placeholder}")
        values.append(line[len(key) + 1:])
    if len(values) > 1:
        raise Stop(CONFIG, f"{key} is defined more than once in .env/.env")
    return values[0] if values else None


ACC_VARS = ("GH_ACC", "GL_ACC")
TABLE_DIR = (".sentimony", "skills", "gh-switch")


def accounts_path(environ):
    home = environ.get("HOME", "")
    if not home or not os.path.isabs(home) or not os.path.isdir(home):
        raise Stop(CONFIG, "HOME is not usable, so accounts.md cannot be located; no fallback path is used")
    return Path(home).joinpath(*TABLE_DIR, "accounts.md")


def main_checkout(root):
    done = read_git(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"])
    if done.returncode != 0:
        raise Stop(STATE, "could not read the Git common directory")
    if any("\ud800" <= char <= "\udfff" for char in done.stdout):
        raise Stop(STATE, "the path of the checkout is no text, so no row can name it")
    common = Path(os.path.realpath(done.stdout.rstrip("\n")))
    return common.parent if common.name == ".git" else common


def parse_table(text):
    rows, seen = [], {}
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r").strip()
        if not line or line.startswith("#"):
            continue

        def bad(why):
            return Stop(CONFIG, f"accounts.md line {number} is invalid: {why}")

        if "|" not in line:
            raise bad("expected '<path>/ | <VAR>=<value>'")
        path, _, assign = (part.strip() for part in line.partition("|"))
        if not path.startswith("/") or not path.endswith("/"):
            raise bad("the path must be absolute with a trailing slash")
        var, _, value = assign.partition("=")
        if var not in ACC_VARS:
            raise bad("unknown variable")
        pattern = LOGIN if var == "GH_ACC" else GITLAB_USER
        if not value or not pattern.fullmatch(value):
            raise bad("empty or malformed value")
        if (path, var) in seen:
            raise bad(f"duplicate row for the same path and variable (line {seen[(path, var)]})")
        seen[(path, var)] = number
        rows.append((number, path, var, value))
    return rows


def lookup(rows, main, var):
    wanted = str(main).rstrip("/") + "/"
    return next((value for _, path, name, value in rows if path == wanted and name == var), None)


def read_table(environ):
    folder = open_private_dir(environ, create=False)
    if folder is None:
        return []
    try:
        try:
            handle = os.open("accounts.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            return []
        except OSError:
            raise Stop(CONFIG, "accounts.md is a symlink or cannot be opened")
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            os.close(handle)
            raise Stop(CONFIG, "accounts.md is not a regular file of the current user")
        with os.fdopen(handle, "rb") as source:
            try:
                return parse_table(source.read().decode("utf-8"))
            except (OSError, UnicodeDecodeError):
                raise Stop(CONFIG, "accounts.md exists but cannot be read")
    finally:
        os.close(folder)


def read_login(root, environ):
    return lookup(read_table(environ), main_checkout(root), "GH_ACC")


LEGACY_HINT = ("gh-switch: {var} is in .env/.env but not in accounts.md; account unchanged. Ask the user to "
               "confirm the import, then run: gh_switch.py --migrate --yes --cwd {cwd}")


def legacy_hint(var, cwd):
    return LEGACY_HINT.format(var=var, cwd=shlex.quote(str(cwd)))[len("gh-switch: "):]


def legacy_acc(root, var):
    text = read_env(main_checkout(root))
    return None if text is None else read_key(text, var, "<login>")


def has_legacy(root, var):
    # A duplicate or unsupported line still means the key exists; migration reports the defect.
    try:
        return legacy_acc(root, var) is not None
    except Stop:
        return True


def check_gh_version():
    """Return the version of gh as a tuple; one that is too old or unreadable stops."""
    try:
        done = run(["gh", "--version"])
    except OSError:
        raise Stop(STATE, "gh is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise Stop(STATE, "gh --version timed out")
    match = re.search(r"gh version (\d+)\.(\d+)\.(\d+)", done.stdout)
    if done.returncode != 0 or not match:
        raise Stop(STATE, "cannot read the gh version")
    version = tuple(int(part) for part in match.groups())
    if version < MIN_GH:
        raise Stop(STATE, "gh 2.81.0 or newer is required")
    return version


def accounts():
    try:
        done = run(["gh", "auth", "status", "--hostname", HOST, "--json", "hosts"])
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(STATE, "gh auth status could not be run; check the gh installation and configuration")
    if done.returncode != 0:
        raise Stop(STATE, "gh auth status failed; check the gh installation and configuration")
    try:
        entries = (json.loads(done.stdout).get("hosts") or {}).get(HOST) or []
    except (ValueError, AttributeError):
        raise Stop(STATE, "gh auth status returned unreadable output")
    if not isinstance(entries, list):
        raise Stop(STATE, "gh auth status returned unreadable output")
    return [entry for entry in entries if isinstance(entry, dict)]


def find(entries, login):
    return next((entry for entry in entries if str(entry.get("login", "")).lower() == login.lower()), None)


def owners_of(repos):
    return {repo.split("/")[0] for repo in repos}


def sibling_rows(root, environ):
    """(owners, login) of every other clone in the parent directory that has a GH_ACC row."""
    found = []
    rows = read_table(environ)
    try:
        siblings = [path for path in root.parent.iterdir() if path != root and (path / ".git").exists()]
    except OSError:
        return found
    for sibling in siblings:
        try:
            login = lookup(rows, main_checkout(sibling), "GH_ACC")
        except Stop:
            continue
        if login:
            found.append((owners_of(project_repos(sibling)), login.lower()))
    return found


def infer_login(owners, entries, siblings, need_row=False):
    """The one login that the evidence for every owner points to, or None.

    The evidence for an owner is a gh account of that name and the rows of sibling clones of that owner.
    An owner without any, two logins, or a login that is not usable leave the account unclear. With
    need_row a sibling row has to confirm each owner.
    """
    known = {str(entry["login"]).lower(): entry for entry in entries if entry.get("login")}
    found = set()
    for owner in owners:
        confirmed = {login for clone_owners, login in siblings if owner in clone_owners}
        evidence = confirmed | ({owner} & known.keys())
        if not evidence or (need_row and not confirmed):
            return None
        found |= evidence
    entry = known.get(found.pop()) if len(found) == 1 else None
    return entry["login"] if entry and entry.get("state") == "success" else None


def format_row(main, var, value):
    return f"{main}/ | {var}={value}"


def open_private_dir(environ, create=True):
    """Return an fd of ~/.sentimony/skills/gh-switch, verified one component at a time.

    Each step uses the parent's fd and O_NOFOLLOW, so a component swapped for a symlink after
    the check cannot redirect later operations. Without create, a missing component gives None.
    """
    home = Path(accounts_path(environ).parents[len(TABLE_DIR)])
    try:
        descriptor = os.open(home, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        raise Stop(CONFIG, "HOME is not usable, so accounts.md cannot be located; no fallback path is used")
    try:
        for name in TABLE_DIR:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                except OSError:
                    raise Stop(CONFIG, f"{name} in the accounts.md path cannot be created")
            try:
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            except FileNotFoundError:
                if create:
                    raise Stop(CONFIG, f"{name} in the accounts.md path cannot be opened")
                os.close(descriptor)
                return None
            except OSError:
                raise Stop(CONFIG, f"{name} in the accounts.md path is a symlink or not a directory")
            os.close(descriptor)
            descriptor = child
            info = os.fstat(descriptor)
            if info.st_uid != os.getuid():
                raise Stop(CONFIG, f"{name} in the accounts.md path belongs to another user")
            if create and info.st_mode & 0o077:
                os.fchmod(descriptor, 0o700)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def own_regular(descriptor, what):
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise Stop(CONFIG, f"{what} is not a private regular file of the current user")
    if info.st_mode & 0o177:
        os.fchmod(descriptor, 0o600)


def acquire_lock(folder):
    """Open accounts.md.lock and hold LOCK_EX on the inode the name still points to."""
    for _ in range(20):
        try:
            lock = os.open("accounts.md.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600,
                           dir_fd=folder)
        except FileNotFoundError:
            continue  # macOS reports a spurious ENOENT when several processes create the file at once
        except OSError:
            raise Stop(CONFIG, "accounts.md.lock cannot be opened")
        try:
            own_regular(lock, "accounts.md.lock")
            fcntl.flock(lock, fcntl.LOCK_EX)
            named = os.stat("accounts.md.lock", dir_fd=folder, follow_symlinks=False)
            held = os.fstat(lock)
            if (named.st_dev, named.st_ino) == (held.st_dev, held.st_ino):
                return lock
        except FileNotFoundError:
            pass
        except BaseException:
            os.close(lock)
            raise
        os.close(lock)
    raise Stop(CONFIG, "accounts.md.lock keeps changing; try again")


def append_rows(environ, main, items):
    """Add '<main>/ | VAR=value' for every (var, value) not yet there, all or none, in one atomic write.

    Returns one bool per item: True when written, False when the same row already existed.
    """
    rows = [(var, value, format_row(main, var, value)) for var, value in items]
    for _, _, row in rows:
        parse_table(row)
    folder = open_private_dir(environ)
    lock = None
    try:
        lock = acquire_lock(folder)
        text = ""
        try:
            handle = os.open("accounts.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            handle = None
        except OSError:
            raise Stop(CONFIG, "accounts.md is a symlink or cannot be opened")
        if handle is not None:
            try:
                own_regular(handle, "accounts.md")
            except BaseException:
                os.close(handle)
                raise
            with os.fdopen(handle, "rb") as source:
                try:
                    text = source.read().decode("utf-8")
                except UnicodeDecodeError:
                    raise Stop(CONFIG, "accounts.md exists but cannot be read")
        parsed = parse_table(text)
        written, pending = [], []
        for var, value, row in rows:
            current = lookup(parsed, main, var)
            if current is not None and current != value:
                raise Stop(CONFIG, f"accounts.md already has {var}={current} for this project; {var}={value} "
                                   "not written, nothing was written")
            written.append(current is None)
            if current is None:
                pending.append(row)
        if not pending:
            return written
        newline = "\r\n" if "\r\n" in text else "\n"
        if text and not text.endswith("\n"):
            text += newline
        temp = f".accounts.md.{os.getpid()}.{os.urandom(4).hex()}.tmp"
        created = False
        try:
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
            created = True
            with os.fdopen(descriptor, "wb") as out:
                out.write((text + "".join(row + newline for row in pending)).encode("utf-8"))
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, "accounts.md", src_dir_fd=folder, dst_dir_fd=folder)
            created = False
            os.fsync(folder)
        except OSError:
            raise Stop(CONFIG, "accounts.md could not be written")
        finally:
            if created:
                os.unlink(temp, dir_fd=folder)
        return written
    finally:
        if lock is not None:
            os.close(lock)
        os.close(folder)


def append_row(environ, main, var, value):
    return append_rows(environ, main, [(var, value)])[0]


def adopt_login(root, main, repos, target, environ):
    """Return (login, recorded) for a project without a GH_ACC row; login is None when it is not clear."""
    if any(environ.get(name) for name in OVERRIDES):
        return None, False
    # An old .env/.env can name another account. It is not opened, so its mere presence asks for more proof.
    need_row = os.path.lexists(main / ".env" / ".env")
    try:
        check_gh_version()
        entries, siblings = accounts(), sibling_rows(root, environ)
    except Stop:
        return None, False
    login = infer_login(owners_of(repos), entries, siblings, need_row)
    if login:
        append_row(environ, main, "GH_ACC", login)
        return login, True
    if target:
        # The account of the one named repository serves this command only.
        return infer_login(owners_of({normalize_target(target)}), entries, siblings, need_row), False
    return None, False


def unchecked(write, message, why):
    """Return the message for a command that reads; stop one that writes, since no account was checked."""
    if write:
        raise Stop(CONFIG, f"a write command was not run: {why}. Commands that only read are not affected")
    return message


ASK = "ask the user for the account and pass --account <login>"


def ensure(cwd, target, environ, switch=True, write=False, possible=(), pinned=False):
    """Check the account for target; a write also has to be safe for every possible repository."""
    root = project_root(cwd)
    if root is None:
        return unchecked(write, None, f"{cwd} is not in a Git project; run it with --cwd of a clone, or {ASK}")
    host = environ.get("GH_HOST", "")
    if host and host.lower() != HOST:
        return unchecked(write, None, f"GH_HOST names another host than {HOST}, which this helper does not check")
    repos, ambiguous = remote_inventory(root, strict=True)
    target = target or environ.get("GH_REPO", "")
    if ambiguous and not pinned:
        why = f"unrecognized GitHub remote; {ASK}"
        if not write:
            login = read_login(root, environ)
            if login and (not target or normalize_target(target) in repos):
                return select(login, environ, switch)
        return unchecked(write, "gh-switch: unrecognized GitHub remote; account unchanged", why)
    # Without a named repository gh writes to its saved default, which need not be a remote.
    others = (*possible, environ.get("GH_REPO", ""), *(() if target else default_repos(root))) if write else ()
    targets = {normalize_target(name) for name in (target, *others) if name}
    if not targets <= repos:
        message = "gh-switch: no project config for this target; account unchanged"
        aliases = unresolved_aliases(root)
        if aliases:
            message += (f" (SSH alias {', '.join(aliases)} did not resolve to a host: run `ssh -G <alias>` "
                        "and check the Include and Match entries of the SSH config)")
        return unchecked(write, message, "the arguments name a repository that is not a remote of this project; run it "
                                         f"with --cwd of a clone of that repository, or {ASK}. When it is only text, "
                                         "pass the text in a file")
    login = read_login(root, environ)
    if login is not None:
        return select(login, environ, switch)
    main = main_checkout(root)
    row = (f"ask the user for the account and add the row '{format_row(main, 'GH_ACC', '<login>')}' to "
           f"~/{'/'.join(TABLE_DIR)}/accounts.md")
    if not repos:
        # With --no-switch an empty stdout would look like a failed read, so say it once on stderr.
        return unchecked(write, None if switch else NO_REMOTE.format(cwd=shlex.quote(str(cwd))),
                         f"this project has no github.com remote and no GH_ACC row; {row}")
    # .env/.env may hold secrets, so an old GH_ACC line in it is never looked up here: only the
    # user's --migrate reads it.
    # A partial inventory can justify one explicit target but never a persistent project row.
    login, recorded = adopt_login(root, main, set() if ambiguous else repos,
                                  target if len(targets) == 1 else "", environ)
    if login is None:
        # Silence here used to read as "account matches", and agents then switched by hand.
        return unchecked(write, NO_ACC, f"the account of this project is not clear; {row}")
    message = select(login, environ, switch)
    if not recorded:
        return message
    tail = message[len("gh-switch: "):] if message else "account already active"
    return f"gh-switch: added to accounts.md: {format_row(main, 'GH_ACC', login)}; {tail}"


def default_repos(root):
    """The repositories that "gh repo set-default" or an earlier question of gh saved for this clone."""
    done = read_git(["git", "-C", str(root), "config", "--get-regexp", r"^remote\..*\.gh-resolved$"])
    if done.returncode not in (0, 1):  # 1: nothing saved
        raise Stop(STATE, "could not read the saved default repository of gh")
    values = [line.partition(" ")[2] for line in done.stdout.splitlines()]
    return [value for value in values if value and value != "base"]


def ensure_named(account, gh_args, environ):
    """Check the account the user named for one command; the repository is then the user's decision."""
    if not LOGIN.fullmatch(account):
        raise Stop(CONFIG, "--account is not a GitHub login")
    foreign = []
    if gh_args[:1] == ["api"]:
        foreign = [path for path in api_options(gh_args[1:])[1]
                   if "://" in path.partition("?")[0] and not path.startswith("https://api.github.com/")]
        # gh drops the host of GH_REPO: github.com would get the request for a namesake.
        named = [environ.get("GH_REPO", "")] if api_fills_repo(gh_args) else []
    else:
        named = [environ.get("GH_REPO", ""), *repos_from_args(gh_args)[0], *addressed_repos(gh_args),
                 *(arg for arg in gh_args if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?::[0-9]+)?/[\w.-]+/[\w.-]+", arg))]
        if gh_args[:1] in (["repo"], ["label"]):
            named += [arg for arg in gh_args if not arg.startswith(("./", "../"))
                      and re.fullmatch(r"[\w.-]+(?::[0-9]+)?/[\w.-]+/[\w.-]+", arg)]
    foreign += [name for name in named if name and not re.fullmatch(r"[^/:]+/[^/:]+", normalize_target(name))]
    if environ.get("GH_HOST", HOST).lower() not in ("", HOST) or foreign:
        raise Stop(CONFIG, f"the command names another host than {HOST}, which this helper does not check; gh not run")
    return select(account, environ, switch=False)


def select(login, environ, switch):
    for name in OVERRIDES:
        if environ.get(name):
            raise Stop(OVERRIDE, f"{name} is set and overrides the stored gh accounts; unset it or confirm "
                                 "that the current credentials should be used. Account unchanged")
    check_gh_version()
    entries = accounts()
    wanted = find(entries, login)
    if wanted is None:
        raise Stop(LOGIN_NEEDED, f"account {login} is not logged in on {HOST}; the user can run: "
                                 f"gh auth login --hostname {HOST}")
    if wanted.get("state") != "success":
        raise Stop(STATE, f"stored credentials for {login} are not valid; the user can re-authenticate with "
                          f"gh auth login --hostname {HOST}")
    if not switch:
        # Another session can switch the shared account at any time, so the prefix is
        # printed even when the wanted account is active now.
        return (f'gh-switch: prefix the command with GH_TOKEN="$(gh auth token --hostname {HOST} '
                f'--user {wanted["login"]})"; account unchanged')
    if wanted.get("active"):
        return None
    previous = next((entry.get("login") for entry in entries if entry.get("active")), None)
    try:
        switched = run(["gh", "auth", "switch", "--hostname", HOST, "--user", wanted["login"]])
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(UNCONFIRMED, f"switch to {wanted['login']} could not be confirmed")
    if switched.returncode != 0:
        raise Stop(UNCONFIRMED, f"gh auth switch to {wanted['login']} failed; account not changed")
    try:
        after = find(accounts(), login)
    except Stop:
        after = None
    if not after or not after.get("active") or after.get("state") != "success":
        raise Stop(UNCONFIRMED, f"switch to {wanted['login']} could not be confirmed")
    return f"gh-switch: {previous or 'none'} -> {wanted['login']}"


def migrate(cwd, environ, confirmed):
    root = project_root(cwd)
    if root is None:
        raise Stop(CONFIG, "not a Git project; nothing to migrate")
    main = main_checkout(root)
    import gitlab_api
    if gitlab_api.remotes(root):
        # .env/.env also holds the GitLab token: read nothing of it before the address is confirmed.
        gitlab_api.confirmed_api(root, environ)
    found = []
    for var in ACC_VARS:
        value = legacy_acc(root, var)
        if value is None:
            continue
        try:
            parse_table(format_row(main, var, value))
        except Stop:
            raise Stop(CONFIG, f"{var} in .env/.env is empty or malformed; nothing imported") from None
        found.append((var, value))
    if not found:
        return [f"gh-switch: nothing to migrate for {main}/"]
    rows = read_table(environ)
    for var, value in found:
        current = lookup(rows, main, var)
        if current is not None and current != value:
            raise Stop(CONFIG, f"accounts.md already has {var}={current} for this project, .env/.env has "
                               f"{value}; nothing imported")
    if not confirmed:
        return [f"gh-switch: would add: {format_row(main, var, value)}" for var, value in found]
    written = append_rows(environ, main, found)
    return [f"gh-switch: {'added to' if new else 'already in'} accounts.md: {format_row(main, var, value)}"
            for (var, value), new in zip(found, written)]


def exec_gh(message, gh_args, environ, cwd, write=False):
    """Run gh in cwd, the checked project, with the arguments untouched and GH_TOKEN for that process only."""
    prefix = PREFIX.search(message) if message else None
    env = dict(environ)
    if write:
        # A question of gh can lead to another target: "pr create" offers a fork and a push.
        env["GH_PROMPT_DISABLED"] = "1"
    if prefix:
        login = re.search(r"--user (\S+?)\)", prefix.group(0)).group(1)
        try:
            done = run(["gh", "auth", "token", "--hostname", HOST, "--user", login])
            token = done.stdout.strip() if done.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            token = ""
        if not token:
            raise Stop(STATE, f"could not read the stored credentials for {login}; gh not run")
        env["GH_TOKEN"] = token
        # The token is of this host; gh must not turn to another one that a remote or its settings name.
        env["GH_HOST"] = HOST
    if message and message.startswith("gh-switch: added to accounts.md:"):
        # The caller must still see the row the helper added, as with the other modes.
        print(message.split("; ", 1)[0], file=sys.stderr)
    if prefix:
        # The prefix sentence is for a caller that builds the command; gh runs here already.
        print(f"gh-switch: running gh as {login}; token for this command only", file=sys.stderr)
    else:
        if message:
            print(message, file=sys.stderr)
        print("gh-switch: running gh under the active account", file=sys.stderr)
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        return subprocess.run(["gh", *gh_args], env=env, cwd=cwd).returncode
    except OSError:
        raise Stop(STATE, "gh could not be started")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Select the gh account named by GH_ACC, or with --gitlab check the "
                                                 "GitLab token owner against GL_ACC, in the project's .env/.env.")
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    parser.add_argument("--target", help="OWNER/REPO the gh command addresses explicitly (--repo)")
    parser.add_argument("--no-switch", action="store_true",
                        help="check GH_ACC without gh auth switch and print the per-command token prefix")
    parser.add_argument("--gitlab", action="store_true",
                        help="check that every remote matches the confirmed GitLab address and that GITLAB_TOKEN "
                             "belongs to GL_ACC, instead of selecting the gh account")
    parser.add_argument("--migrate", action="store_true",
                        help="import GH_ACC and GL_ACC from .env/.env into accounts.md (lists unless --yes)")
    parser.add_argument("--yes", action="store_true", help="with --migrate: write the rows after the user confirmed")
    parser.add_argument("--write", action="store_true",
                        help="with --no-switch: the next gh command writes, so stop when no account was checked "
                             "for it; --exec detects this itself")
    parser.add_argument("--account", metavar="LOGIN",
                        help="with --no-switch: use this account for the one command, as the user or the instructions "
                             "in effect named it; the repository is not checked")
    parser.add_argument("--exec", action="store_true", dest="exec_gh",
                        help="with --no-switch: run 'gh ARGS...' (given after --) with the token in its environment")
    argv = sys.argv[1:] if argv is None else list(argv)
    gh_args = []
    if "--" in argv:
        split = argv.index("--")
        argv, gh_args = argv[:split], argv[split + 1:]
    args = parser.parse_args(argv)
    if args.exec_gh and (not args.no_switch or args.gitlab or args.migrate):
        parser.error("--exec needs --no-switch and cannot be combined with --gitlab or --migrate")
    if args.exec_gh and (not gh_args or gh_args[0] != "gh"):
        parser.error("--exec needs '-- gh ARGS...' after the options")
    if gh_args and not args.exec_gh:
        parser.error("arguments after -- need --exec")
    gh_args = gh_args[1:]
    if args.write and (not args.no_switch or args.gitlab or args.migrate):
        parser.error("--write needs --no-switch and cannot be combined with --gitlab or --migrate")
    if args.account is not None and (not args.no_switch or args.gitlab or args.migrate or args.target):
        parser.error("--account needs --no-switch and cannot be combined with --target, --gitlab or --migrate")
    if args.yes and not args.migrate:
        parser.error("--yes needs --migrate")
    if args.migrate and (args.gitlab or args.target or args.no_switch):
        parser.error("--migrate cannot be combined with --gitlab, --target or --no-switch")
    try:
        if args.migrate:
            for line in migrate(args.cwd, os.environ, args.yes):
                print(line)
        elif args.gitlab:
            import gitlab_api
            gitlab_api.check(args.cwd, os.environ)
        elif args.exec_gh:
            if prints_token(gh_args):
                raise Stop(CONFIG, "the command prints a stored token; gh not run")
            if not is_built_in(gh_args, check_gh_version()):
                raise Stop(CONFIG, "this is no built-in command that the helper knows for this version of gh. An alias "
                                   "or an extension could print the token: use the built-in command; gh not run")
            write = args.write or is_write_command(gh_args)
            inspected = routing_args(gh_args)
            hosts = [value for name, value in api_options(inspected)[0] if name == "--hostname"]
            if (write or args.account is not None) and any(host.lower() != HOST for host in hosts):
                raise Stop(CONFIG, f"--hostname names another host than {HOST}, which this helper does not check; "
                                   "gh not run")
            headers = [value for name, value in api_options(gh_args)[0] if name == "--header"]
            if (write or args.account is not None) and gh_args[:1] == ["api"] \
                    and any(header.partition(":")[0].strip().lower() == "authorization" for header in headers):
                # gh keeps such a header, so the command would not run under the checked account.
                raise Stop(CONFIG, "the command brings its own Authorization header; gh not run")
            named, sure = repos_from_args(inspected)
            for repo in sure:
                if args.target and normalize_target(args.target) != normalize_target(repo):
                    raise Stop(CONFIG, f"--target {args.target} differs from the repository {repo} named in the gh "
                                       "arguments; gh not run")
            if args.account is not None:
                message = ensure_named(args.account, inspected, os.environ)
            elif write:
                targets = write_targets(inspected)
                if targets is None:
                    unchecked(True, None, "the helper cannot tell which repository or owner this command changes, or it "
                                          "deletes the repository; " + ASK)
                named, sure = targets
                # Only what gh itself will use picks the account: a name that is not sure does not, and
                # --target does not reach gh. Both still have to be repositories of the project.
                # A literal API path names the repository itself: gh api takes GH_REPO only for placeholders.
                literal = gh_args[:1] == ["api"] and sure and not api_fills_repo(gh_args)
                environ = {name: value for name, value in os.environ.items() if not (literal and name == "GH_REPO")}
                message = ensure(args.cwd, (sure or [""])[-1], environ, switch=False, write=True,
                                 possible=[*named, args.target or ""], pinned=bool(sure))
            else:
                message = ensure(args.cwd, args.target or (sure or named or [""])[-1], os.environ, switch=False)
            return exec_gh(message, gh_args, os.environ, args.cwd, write)
        else:
            message = (ensure_named(args.account, [], os.environ) if args.account is not None else
                       ensure(args.cwd, args.target, os.environ, switch=not args.no_switch, write=args.write))
            prefix = PREFIX.search(message) if message and args.no_switch else None
            if prefix:
                # stdout is the paste-ready prefix alone; the sentence goes to stderr.
                print(prefix.group(0))
                print(message, file=sys.stderr)
            elif message and args.no_switch:
                # No prefix to print: stdout stays empty so `P=$(...)` is safe to eval.
                print(message, file=sys.stderr)
            elif message:
                print(message)
    except Stop as stop:
        print(f"gh-switch: {stop}", file=sys.stderr)
        return stop.code
    return 0


if __name__ == "__main__":
    # gitlab_api imports this file by name; without the alias it would get a second Stop class.
    sys.modules["gh_switch"] = sys.modules[__name__]
    sys.exit(main())
