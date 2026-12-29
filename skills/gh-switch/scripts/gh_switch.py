#!/usr/bin/env python3
"""
Switch the GitHub CLI to the account a project names in accounts.md before a gh operation,
and check that the project's GitLab token belongs to the account it names.

Usage:
    python3 scripts/gh_switch.py [--cwd PATH] [--target OWNER/REPO] [--no-switch [--write]]
    python3 scripts/gh_switch.py --no-switch --exec [--cwd PATH] [--target OWNER/REPO] -- gh ARGS...
    python3 scripts/gh_switch.py --gitlab [--cwd PATH]
    python3 scripts/gh_switch.py --migrate [--yes] [--cwd PATH]

The mapping lives in ~/.sentimony/skills/gh-switch/accounts.md, one row per project and
variable: "<main checkout>/ | GH_ACC=<login>" or "... | GL_ACC=<user>". Without a GH_ACC row
the helper appends one (atomically, under a lock) when the account is unambiguous: the one
remote owner that is a logged-in login, or the GH_ACC every sibling clone of the same owner
has in the table. GITLAB_TOKEN stays in the project's .env/.env. --migrate lists (and with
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

HOST = "github.com"
MIN_GH = (2, 81, 0)
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
GITLAB_USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,254}")
REMOTE = re.compile(r"^((?:(?:https|ssh|git)://)?)(?:[^@/\s]+@)?([^:/\s]+)[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")
OVERRIDES = ("GH_TOKEN", "GITHUB_TOKEN")
CONFIG, LOGIN_NEEDED, OVERRIDE, STATE, UNCONFIRMED, MISMATCH = 2, 3, 4, 5, 6, 7
TIMEOUT = 60
PREFIX = re.compile(r'GH_TOKEN="\$\(gh auth token [^)"]*\)"')
NO_ACC = ("gh-switch: no GH_ACC for this project in accounts.md; account unchanged, do not switch by hand. "
          "A command that only reads may run; run none that writes before the row exists")
NO_REMOTE = "gh-switch: no github.com remote in {cwd}; nothing to check (GitLab: use gitlab_api.py)"
# Only these gh commands count as reads; "*" stands for every subcommand. Anything else, a new or an
# extension command included, is treated as a write, so a gap here stops a read and never lets a write pass.
# Every name is a built-in command of MIN_GH, so no alias and no extension can stand behind it.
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
# Flags of gh api that take a value; the letter is the short form.
API_VALUES = {"-X": "--method", "-H": "--header", "-f": "--raw-field", "-F": "--field", "-q": "--jq",
              "-t": "--template", "-p": "--preview"}
API_LONG = (*API_VALUES.values(), "--input", "--cache", "--hostname")
# Flags that take a separate value before or after the subcommand: the value is no subcommand word.
REPO_FLAGS = ("-R", "--repo", "--hostname")
# Flags whose separate value may look like anything, including "-R x/y": it is no repository.
VALUE_FLAGS = ("-b", "--body", "-t", "--title", "-f", "-F", "--field", "--raw-field", "--input", "-q", "--jq",
               "--template", "-m", "--message", "-a", "--assignee", "-l", "--label", "-B", "--base", "-H",
               "--head", "--milestone", "-p", "--project", "-r", "--reviewer", "--body-file")


REPO_VALUE = re.compile(r"(?:https?://)?(?:[\w.-]+/){1,2}[\w.-]+/?")


def repos_from_args(gh_args):
    """Return (certain, possible) repositories of -R and --repo, each in order.

    Which flags take a value depends on the command, so a -R right after another flag can be that flag's
    value ("-b -Rx/y") or a flag of its own ("-m -R x/y"): it is only possible, and a write has to be
    safe in both readings. After a long flag known to take a value it is that value.
    """
    certain, possible = [], []
    index, previous = 0, ""
    while index < len(gh_args):
        arg, following = gh_args[index], gh_args[index + 1] if index + 1 < len(gh_args) else ""
        index += 1
        if arg == "--":
            break
        if previous.startswith("--") and previous in VALUE_FLAGS:
            previous = ""
            continue
        sure = not previous.startswith("-") or "=" in previous
        previous = arg
        if arg in ("-R", "--repo"):
            (certain if sure else possible).append(following)
            if sure:
                index, previous = index + 1, ""
        elif arg.startswith("--repo="):
            (certain if sure else possible).append(arg[len("--repo="):])
        elif arg.startswith("-R"):
            (certain if sure else possible).append(arg[2:].lstrip("="))
        elif not arg.startswith("--"):
            # "-sRx/y" and "-sR x/y": joined short flags, when the letters before R take no value.
            joined = re.match("-[A-Za-z]*?R=?", arg)
            value = (arg[joined.end():] or following) if joined else ""
            if REPO_VALUE.fullmatch(value):
                possible.append(value)
    return certain, possible


def api_options(args):
    """The value flags of gh api as (long name, value) pairs, read the way gh reads them."""
    found, rest = [], iter(args)
    for arg in rest:
        if arg == "--":
            break
        if arg.startswith("--"):
            name, separator, value = arg.partition("=")
            if name in API_LONG:
                found.append((name, value if separator else next(rest, "")))
        elif arg.startswith("-"):
            # Short flags can be joined ("-iXPATCH"): the first one that takes a value ends the group.
            for index, letter in enumerate(arg[1:], 2):
                if "-" + letter in API_VALUES:
                    value = arg[index:] or next(rest, "")
                    found.append((API_VALUES["-" + letter], value[1:] if value.startswith("=") else value))
                    break
    return found


def is_write_command(gh_args):
    """True unless the arguments are a gh command known to read only.

    `gh api` reads with GET or HEAD; without a method it reads unless a body flag makes gh send POST.
    """
    if not gh_args or gh_args[0] in ("--help", "-h", "--version"):
        return False
    if gh_args[0] == "api":
        options = api_options(gh_args[1:])
        methods = [value for name, value in options if name == "--method"]
        if methods:
            return methods[-1].upper() not in ("GET", "HEAD")
        return any(name in ("--field", "--raw-field", "--input") for name, _ in options)
    words, rest = [], iter(gh_args)
    for arg in rest:
        if arg in REPO_FLAGS:
            next(rest, None)
        elif not arg.startswith("-"):
            words.append(arg)
            if len(words) == 2:
                break
        elif not arg.startswith(("-R", "--repo=", "--hostname=")):
            return True  # an unknown flag before the subcommand may take the next word as its value
    reads = READS.get(words[0]) if words else None
    if reads is None:
        return True
    return len(words) == 2 and reads != "*" and words[1] not in reads.split()


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT)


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


def project_repos(root, strict=False):
    repos = set()
    try:
        done = run(["git", "-C", str(root), "remote", "-v"])
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode != 0:
        # An empty set reads as "no github.com remote" and skips the switch silently; the
        # project's own check must stop instead (a sibling that cannot be read is just skipped).
        if strict:
            raise Stop(STATE, "could not read the Git remotes")
        return repos
    lines = done.stdout.splitlines()
    for line in lines:
        parts = line.split()
        match = REMOTE.match(parts[1]) if len(parts) > 1 else None
        if match and is_github_host(match.group(1), match.group(2)):
            repos.add(f"{match.group(3)}/{match.group(4)}".lower())
    return repos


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
        match = REMOTE.match(parts[1]) if len(parts) > 1 else None
        if not match or match.group(1).startswith(("http://", "https://")):
            continue
        host = match.group(2)
        if "." in host or not ALIAS_NAME.fullmatch(host):
            continue
        if resolve_ssh_host(host) in (None, host.lower()):
            found.add(host)
    return sorted(found)


def normalize_target(value):
    target = value.strip().lower()
    for prefix in ("https://github.com/", "github.com/"):
        if target.startswith(prefix):
            target = target[len(prefix):]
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
    done = run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"])
    if done.returncode != 0:
        raise Stop(STATE, "could not read the Git common directory")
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
    try:
        done = run(["gh", "--version"])
    except OSError:
        raise Stop(STATE, "gh is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise Stop(STATE, "gh --version timed out")
    match = re.search(r"gh version (\d+)\.(\d+)\.(\d+)", done.stdout)
    if done.returncode != 0 or not match:
        raise Stop(STATE, "cannot read the gh version")
    if tuple(int(part) for part in match.groups()) < MIN_GH:
        raise Stop(STATE, "gh 2.81.0 or newer is required")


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


def sibling_logins(root, owners, environ):
    logins = set()
    rows = read_table(environ)
    try:
        siblings = [path for path in root.parent.iterdir() if path != root and (path / ".git").exists()]
    except OSError:
        return logins
    for sibling in siblings:
        if not owners & owners_of(project_repos(sibling)):
            continue
        try:
            login = lookup(rows, main_checkout(sibling), "GH_ACC")
        except Stop:
            continue
        if login:
            logins.add(login.lower())
    return logins


def infer_login(root, owners, entries, environ, need_row=False):
    """The one login that the remote owners and the rows of sibling clones point to, or None.

    A login that is stored but not usable still counts as a candidate, so it makes the answer unclear
    and never leaves the field to another account. With need_row a sibling row has to confirm it.
    """
    known = {str(entry["login"]).lower(): entry for entry in entries if entry.get("login")}
    # Organization repositories have no login of their own: there only the sibling rows tell.
    confirmed = sibling_logins(root, owners, environ)
    found = (owners & known.keys()) | confirmed
    if len(found) != 1 or (need_row and not confirmed):
        return None
    entry = known.get(found.pop())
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
        entries = accounts()
        login = infer_login(root, owners_of(repos), entries, environ, need_row)
        if login is None and target:
            # Remotes of several owners: the account of the named one serves this command only.
            return infer_login(root, owners_of({normalize_target(target)}), entries, environ, need_row), False
    except Stop:
        return None, False
    if login:
        append_row(environ, main, "GH_ACC", login)
    return login, bool(login)


def unchecked(write, message, why):
    """Return the message for a command that reads; stop one that writes, since no account was checked."""
    if write:
        raise Stop(CONFIG, f"a write command was not run: {why}. Commands that only read are not affected")
    return message


def ensure(cwd, target, environ, switch=True, write=False, possible=()):
    """Check the account for target; a write also has to be safe for every possible repository."""
    named = ("run it with --cwd of a clone of that repository, or ask the user for the account and prefix gh with "
             f'GH_TOKEN="$(gh auth token --hostname {HOST} --user <login>)"')
    root = project_root(cwd)
    if root is None:
        return unchecked(write, None, f"{cwd} is not in a Git project; {named}")
    host = environ.get("GH_HOST", "")
    if host and host.lower() != HOST:
        return unchecked(write, None, f"GH_HOST names another host than {HOST}, which this helper does not check")
    repos = project_repos(root, strict=True)
    target = target or environ.get("GH_REPO", "")
    named_repos = {normalize_target(name) for name in (target, *(possible if write else ())) if name}
    if not named_repos <= repos:
        message = "gh-switch: no project config for this target; account unchanged"
        aliases = unresolved_aliases(root)
        if aliases:
            message += (f" (SSH alias {', '.join(aliases)} did not resolve to a host: run `ssh -G <alias>` "
                        "and check the Include and Match entries of the SSH config)")
        return unchecked(write, message, f"the named repository is not a remote of this project; {named}")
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
    login, recorded = adopt_login(root, main, repos, target if len(named_repos) == 1 else "", environ)
    if login is None:
        # Silence here used to read as "account matches", and agents then switched by hand.
        return unchecked(write, NO_ACC, f"the account of this project is not clear; {row}")
    message = select(login, environ, switch)
    if not recorded:
        return message
    tail = message[len("gh-switch: "):] if message else "account already active"
    return f"gh-switch: added to accounts.md: {format_row(main, 'GH_ACC', login)}; {tail}"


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


def exec_gh(message, gh_args, environ, cwd):
    """Run gh in cwd, the checked project, with the arguments untouched and GH_TOKEN for that process only."""
    prefix = PREFIX.search(message) if message else None
    env = dict(environ)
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
            certain, possible = repos_from_args(gh_args)
            for named in certain:
                if args.target and normalize_target(args.target) != normalize_target(named):
                    raise Stop(CONFIG, f"--target {args.target} differs from the repository {named} named in the gh "
                                       "arguments; gh not run")
            write = args.write or is_write_command(gh_args)
            hosts = [value for name, value in api_options(gh_args) if name == "--hostname"]
            if write and any(host.lower() != HOST for host in hosts):
                raise Stop(CONFIG, f"--hostname names another host than {HOST}, which this helper does not check; "
                                   "gh not run")
            # A repository named only possibly is no proof, so it never picks the account of a write.
            target = args.target or (certain[-1] if certain else "")
            if not write and not target and possible:
                target = possible[-1]
            message = ensure(args.cwd, target, os.environ, switch=False, write=write, possible=(*certain, *possible))
            return exec_gh(message, gh_args, os.environ, args.cwd)
        else:
            message = ensure(args.cwd, args.target, os.environ, switch=not args.no_switch, write=args.write)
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
