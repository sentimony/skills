#!/usr/bin/env python3
"""
Send GitLab API requests with the project's token, only to the address its owner confirmed.

Usage:
    python3 scripts/gitlab_api.py [--cwd PATH] [--method GET|POST|PUT|DELETE] [--query KEY=VALUE]...
                                  [--input FILE|-] [--all-pages] API_PATH

API_PATH is relative to the confirmed address, for example "projects/acme%2Fnotes/merge_requests".
The address comes only from ~/.sentimony/skills/gh-switch/gitlab-hosts.md, which the user writes by
hand (mode 0600) and this module only reads: "<main checkout>/ | API=https://<host>[:port]/api/v4",
plus "<main checkout>/ | SSH_HOST=<name>" for an SSH host or alias that differs from the API host.
Every remote of the project must match it before the token is read and again before each request.
The response body, also of an HTTP error, goes to stdout, the status and errors to stderr, both with the token masked.
Exit codes: 0 success, 2 refused before the requested call (with --all-pages, before its next page), 5 unreadable
Git state, 7 token rejected or of another account, 8 HTTP error, also when its body was cut, 9 no usable reply
(for a write the result is unknown).
"""

import argparse
import base64
import functools
import http.client
import json
import os
import re
import socket
import ssl
import stat
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_switch as gh  # noqa: E402
from gh_switch import CONFIG, MISMATCH, STATE, Stop  # noqa: E402

HTTP, NETWORK = 8, 9
TRUST_FILE = "gitlab-hosts.md"
METHODS = ("GET", "POST", "PUT", "DELETE")
BODY_LIMIT = 64 * 1024 * 1024
MAX_PAGES = 1000
HOST_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
API_URL = re.compile(r"https://([^/:@?#\s]+)(?::([0-9]{1,5}))?((?:/[A-Za-z0-9._~-]+)*/api/v4)/?")
REMOTE_LINE = re.compile(r"[^\t]+\t(.*) \((?:fetch|push)\)(?: \[[^\]]*\])?")
# The characters of a bearer token (RFC 6750) with any prefix: none of them is JSON or shell syntax,
# and with one letter besides "e" and "E" the token is no number. A shorter value (GitLab makes at least 20
# characters) could not be masked without hiding other text.
TOKEN_VALUE = re.compile(r"(?=.*[A-DF-Za-df-z])[A-Za-z0-9._~+/=-]{16,}")
API_PATH = re.compile(r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/-]|%[0-9A-Fa-f]{2})+")
JSON_STRING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')
TOKEN_PARAMS = ("private_token", "access_token", "job_token")


def any_spelling(value):
    """A pattern for value with each character raw, percent-encoded, or escaped, in any mix."""
    # Every repeat is bounded, so a long run in a reply costs linear time. More than eight
    # backslashes or levels of percent-encoding stay unmasked; no GitLab reply nests that deep.
    return "".join(
        rf"(?:{re.escape(char)}|\\{{1,8}}(?:{re.escape(char)}|u00(?i:{ord(char):02x}))"
        rf"|%(?:25){{0,7}}(?i:{ord(char):02x})"
        rf"|&#(?:0{{0,8}}{ord(char)}|[xX]0{{0,8}}(?i:{ord(char):02x}));)" for char in value)


@functools.lru_cache(maxsize=4)
def token_pattern(token):
    values = [token]
    for shift in range(3):
        # In a longer Base64 string only these characters depend on the token alone.
        core = base64.b64encode(b"\0" * shift + token.encode("ascii")).decode("ascii").rstrip("=")[(0, 2, 3)[shift]:]
        if (shift + len(token)) % 3:
            core = core[:-1]
        values += [core, core.translate(str.maketrans("+/", "-_"))]
    return re.compile("|".join(any_spelling(value) for value in values))


def mask(text, token):
    """Replace the token in every form it travels in, also inside a longer Base64 string."""
    return token_pattern(token).sub("***", text)


def checkout_of(root):
    """The main checkout of root, only when the main side also registers root as its own.

    A ".git" file can point anywhere, so a foreign directory could claim a confirmed checkout.
    """
    main = gh.main_checkout(root)
    done = gh.read_git(["git", "-C", str(root), "rev-parse", "--absolute-git-dir"])
    if done.returncode != 0:
        raise Stop(STATE, "could not read the Git directory")
    here = os.path.realpath(root)
    git_dir = Path(os.path.realpath(done.stdout.rstrip("\n")))
    common = main / ".git" if (main / ".git").is_dir() else main
    if git_dir == common and here == str(main):
        return main
    if git_dir.parent == common / "worktrees":
        try:
            registered = (git_dir / "gitdir").read_text(encoding="utf-8").rstrip("\n")
        except (OSError, UnicodeDecodeError):
            registered = ""
        if registered and os.path.realpath(git_dir / registered) == os.path.join(here, ".git"):
            return main
    elif git_dir == common:
        done = gh.read_git(["git", "config", "--file", str(common / "config"), "core.worktree"])
        if done.returncode == 0 and os.path.realpath(common / done.stdout.rstrip("\n")) == here:
            return main
    raise Stop(CONFIG, "this directory is not registered as a worktree of the checkout it points to; "
                       "GITLAB_TOKEN was not read")


def remote_address(url):
    """Return (kind, host, port) of a remote, or None for a local path and for github.com."""
    unreadable = Stop(CONFIG, "a Git remote has an address that cannot be read; GITLAB_TOKEN was not read")
    if not url.isascii() or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        raise unreadable
    if re.match("[^/:]*::", url):
        raise unreadable  # "<helper>::<address>" runs a remote helper of Git, whatever its name looks like
    scheme = re.match(r"([A-Za-z][A-Za-z0-9+.-]*)://", url)
    if scheme:
        kind = scheme.group(1).lower()
        if kind == "file":
            return None
        authority = re.split(r"[/?#]", url[scheme.end():], maxsplit=1)[0].rpartition("@")[2]
        host, _, port = authority.partition(":")
    else:
        # Git reads "host:path" as SSH only when no slash precedes the colon.
        match = re.match(r"(?:[^/:]*@)?([^/:]*):", url)
        if not match:
            return None
        kind, host, port = "ssh", match.group(1), ""
    host = host.lower()
    if not HOST_NAME.fullmatch(host) or (port and not re.fullmatch("[0-9]{1,5}", port)):
        raise unreadable
    if host == gh.HOST:
        return None
    if kind in ("ssh", "git+ssh", "ssh+git"):
        return None if gh.is_github_host("ssh://", host) else ("ssh", host, None)
    if kind != "https":
        raise Stop(CONFIG, "a Git remote uses neither SSH nor HTTPS; change it to one of them. "
                           "GITLAB_TOKEN was not read")
    return "https", host, int(port or 443)


def remotes(root):
    """The distinct non-GitHub, non-local remote addresses, fetch and push alike."""
    # A failed read must not look like "no GitLab remote": that would skip the check silently.
    try:
        done = gh.run(["git", "-C", str(root), "remote", "-v"])
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode != 0:
        raise Stop(STATE, "could not read the Git remotes")
    found = set()
    for line in done.stdout.splitlines():
        match = REMOTE_LINE.fullmatch(line)
        address = remote_address(match.group(1) if match else "\\")
        if address:
            found.add(address)
    return found


def parse_trust(text):
    """Return {checkout: {"API": (host, port, url), "SSH_HOST": {name, ...}}}; any bad line stops."""
    rows = {}
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        path, _, assign = (part.strip() for part in line.partition("|"))
        var, _, value = assign.partition("=")
        bad = Stop(CONFIG, f"{TRUST_FILE} line {number} is invalid; GITLAB_TOKEN was not read")
        if not path.startswith("/") or not path.endswith("/"):
            raise bad
        entry = rows.setdefault(path, {"API": None, "SSH_HOST": set()})
        if var == "API":
            match = API_URL.fullmatch(value)
            if not match or entry["API"] or not HOST_NAME.fullmatch(match.group(1)):
                raise bad
            host, port, prefix = match.group(1).lower(), int(match.group(2) or 443), match.group(3)
            if not 0 < port < 65536 or any(set(part) == {"."} for part in prefix.split("/")[1:]):
                raise bad
            entry["API"] = (host, port, f"https://{host}:{port}{prefix}")
        elif var == "SSH_HOST" and HOST_NAME.fullmatch(value) and value.lower() not in entry["SSH_HOST"]:
            entry["SSH_HOST"].add(value.lower())
        else:
            raise bad
    return rows


def read_trust(environ):
    """Read the user's file of confirmed addresses; never create it, repair it, or change its mode."""
    folder = gh.open_private_dir(environ, create=False)
    if folder is None:
        return {}
    try:
        if os.fstat(folder).st_mode & 0o022:
            raise Stop(CONFIG, f"the directory of {TRUST_FILE} is writable by others; GITLAB_TOKEN was not read")
        try:
            handle = os.open(TRUST_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except FileNotFoundError:
            return {}
        except OSError:
            raise Stop(CONFIG, f"{TRUST_FILE} is a symlink or cannot be opened; GITLAB_TOKEN was not read")
        with os.fdopen(handle, "rb") as source:
            info = os.fstat(source.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != 0o600):
                raise Stop(CONFIG, f"{TRUST_FILE} must be a regular file of the current user with mode 0600; "
                                   "GITLAB_TOKEN was not read")
            try:
                return parse_trust(source.read().decode("utf-8"))
            except (OSError, UnicodeDecodeError):
                raise Stop(CONFIG, f"{TRUST_FILE} cannot be read; GITLAB_TOKEN was not read")
    finally:
        os.close(folder)


def confirmed_api(root, environ):
    """Return (main checkout, API base URL) once every remote matches the confirmed address.

    Reads no file of the project, so a foreign remote stops the call before the token is read.
    """
    found = remotes(root)
    if not found:
        raise Stop(CONFIG, "this project has no GitLab remote; GITLAB_TOKEN was not read")
    main = checkout_of(root)
    entry = read_trust(environ).get(str(main).rstrip("/") + "/")
    if not entry or not entry["API"]:
        raise Stop(CONFIG, "no confirmed GitLab address for this project; GITLAB_TOKEN was not read. The user adds "
                           f"the line '{main}/ | API=https://<host>/api/v4' to "
                           f"~/{'/'.join(gh.TABLE_DIR)}/{TRUST_FILE} (mode 0600) by hand")
    host, port, url = entry["API"]
    for kind, name, remote_port in found:
        trusted = name == host or name in entry["SSH_HOST"] if kind == "ssh" else (name, remote_port) == (host, port)
        if not trusted:
            raise Stop(CONFIG, f"a Git remote does not match the address confirmed in {TRUST_FILE}; "
                               "GITLAB_TOKEN was not read. Show the user the output of git remote -v")
    return main, url


def read_token(root):
    text = gh.read_env(root)
    token = None if text is None else gh.read_key(text, "GITLAB_TOKEN", "<token>")
    if not token or not TOKEN_VALUE.fullmatch(token):
        raise Stop(CONFIG, "GITLAB_TOKEN in .env/.env is missing, empty, shorter than 16 characters, or has "
                           "characters other than letters, digits and ._~+/=-, or is a number")
    return token


def checked_path(path):
    """Accept only a path that stays below the confirmed address."""
    decoded = path
    for _ in range(3):
        decoded = urllib.parse.unquote(decoded)
    segments = path.split("/") + decoded.split("/")
    if not API_PATH.fullmatch(path) or any(part in ("", ".", "..") for part in segments) \
            or re.search(r"[\\\x00-\x1f\x7f]", decoded):
        raise Stop(CONFIG, "the API path must be relative to /api/v4, without a leading slash, a host, "
                           "a query, or dot segments; nothing was sent")
    return path


def clean_reply(reply, token):
    """The only way a reply leaves this module: with the token masked as sent and as decoded."""
    def clean_string(match):
        literal = match.group(0)
        value = json.loads(literal)
        masked = mask(value, token)
        cleaned = literal if masked == value else json.dumps(masked)
        # An escape next to other text can spell the token only in the undecoded form.
        return cleaned if mask(cleaned, token) == cleaned else '"***"'

    try:
        # The same decoding as json.loads(reply) does, UTF-16 and UTF-32 included.
        text = reply.decode(json.detect_encoding(reply), "surrogatepass")
        json.loads(text)
        # In valid JSON only a string can hold the token (see TOKEN_VALUE). Each one is replaced on its
        # own, so the reply stays valid and every other character stays as it is.
        cleaned = JSON_STRING.sub(clean_string, text)
        return reply if cleaned == text else cleaned.encode("utf-8", "surrogatepass")
    except (ValueError, RecursionError):
        # Not JSON. The token is ASCII, so masking a Latin-1 view keeps every other byte.
        view, narrow = reply.decode("latin-1"), reply.replace(b"\0", b"").decode("latin-1")
        # Zero bytes between the characters (UTF-16 text) are dropped only when they hide the token.
        return mask(view if mask(narrow, token) == narrow else narrow, token).encode("latin-1")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def short_reason(body, token):
    """The message field of a GitLab error reply, masked before it is cut."""
    try:
        reply = json.loads(body)
        reason = reply.get("message") or reply.get("error") or ""
    except (ValueError, AttributeError, RecursionError):
        return ""
    reason = reason if isinstance(reason, str) else json.dumps(reason, ensure_ascii=False)
    reason = "".join(char if char.isprintable() else " " for char in mask(reason, token))
    return f": {reason[:200]}" if reason else ""


def read_complete(response):
    """The whole body of a reply; a cut one raises, because it could end inside the token."""
    body = response.read(BODY_LIMIT + 1)
    # read() with a size does not report a body shorter than its Content-Length.
    if len(body) > BODY_LIMIT or response.length:
        raise http.client.IncompleteRead(b"", response.length)
    return body


def send(url, token, method="GET", body=None):
    """Send one request, without redirects or retries. Return (status, headers, body)."""
    headers = {"PRIVATE-TOKEN": token, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    # The default context verifies the certificate chain and the host name.
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    unknown = "" if method == "GET" else (f"; the result of this {method} is unknown: check the state in GitLab "
                                          "before repeating it")
    try:
        with opener.open(request, timeout=gh.TIMEOUT) as response:
            return response.status, response.headers, read_complete(response)
    except urllib.error.HTTPError as error:
        with error:
            try:
                reply = read_complete(error.fp)
            except (OSError, http.client.HTTPException):
                reply = b""
        if 300 <= error.code < 400:
            stop = Stop(HTTP, f"GitLab API redirected ({error.code}); the token was not sent further")
        elif error.code == 401:
            stop = Stop(MISMATCH, "GitLab API rejected GITLAB_TOKEN (401); check or renew the token")
        else:
            stop = Stop(HTTP, f"GitLab API returned {error.code}{short_reason(reply, token)}"
                              f"{unknown if error.code >= 500 else ''}")
        stop.reply = clean_reply(reply, token)
        raise stop
    except urllib.error.URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise Stop(NETWORK, "the certificate of the GitLab host is not trusted; the token was not sent")
        if isinstance(error.reason, (ConnectionRefusedError, socket.gaierror)):
            unknown = ""
        raise Stop(NETWORK, f"GitLab API could not be reached{unknown}")
    except (OSError, ValueError, http.client.HTTPException):
        raise Stop(NETWORK, f"GitLab API gave no complete reply{unknown}")


class Session:
    """Requests of one project in one process; the owner check is reused while nothing changes."""

    def __init__(self, cwd, environ):
        self.root = gh.project_root(cwd)
        self.environ = environ
        self._verified = None
        if self.root is None:
            raise Stop(CONFIG, "not a Git project; nothing was sent")

    def _state(self):
        main, api = confirmed_api(self.root, self.environ)
        login = gh.lookup(gh.read_table(self.environ), main, "GL_ACC")
        if login is None:
            message = "no GL_ACC row for this project in accounts.md; the helper does not write GL_ACC itself"
            if gh.has_legacy(self.root, "GL_ACC"):
                message += ". " + gh.legacy_hint("GL_ACC", self.root)
            raise Stop(CONFIG, message)
        return main, api, login, read_token(self.root)

    def verify(self):
        """Check the remotes and, when anything changed since the last check, the token's owner."""
        self._checked_state()

    def _checked_state(self):
        # Internal: the state holds the token, which no public method returns.
        state = self._state()
        if state != self._verified:
            self._verified = None
            _, api, login, token = state
            status, _, body = send(f"{api}/user", token)
            try:
                user = json.loads(body).get("username") if status == 200 else None
            except (ValueError, AttributeError, RecursionError):
                user = None
            if not isinstance(user, str) or not gh.GITLAB_USER.fullmatch(user):
                raise Stop(HTTP, "GitLab API returned an unreadable user")
            if user.lower() != login.lower():
                raise Stop(MISMATCH, mask(f"GITLAB_TOKEN belongs to {user}, expected {login}", token))
            if self._state() != state:
                raise Stop(CONFIG, "the remotes, the account or the token changed during the check; "
                                   "nothing more was sent")
            self._verified = state
        return state

    def request(self, method, path, query=(), body=None):
        """Return (status, next page, masked body as bytes); the next page is as next_page() gives it."""
        checked_path(path)
        try:
            _, api, _, token = self._checked_state()
        except Stop as stop:
            stop.reply = b""  # the caller did not ask for the user request
            raise
        url = f"{api}/{path}" + ("?" + urllib.parse.urlencode(list(query)) if query else "")
        status, headers, reply = send(url, token, method, body)
        return status, next_page(headers), clean_reply(reply, token)

    def all_pages(self, path, query=()):
        """Return (status, count, body, problem): one JSON array of the items as bytes, and None or the
        Stop that cut the list short. The items are joined as text, so nothing in them is rewritten."""
        parts, count, page, status = [], 0, 1, None

        def result(problem):
            return status, count, ("[" + ",".join(parts) + "]").encode("utf-8", "surrogatepass"), problem

        query = [pair for pair in query if pair[0] != "page"]
        if not any(key == "per_page" for key, _ in query):
            query.append(("per_page", "100"))
        for _ in range(MAX_PAGES):
            try:
                latest, following, body = self.request("GET", path, [*query, ("page", str(page))])
                try:
                    text = body.decode(json.detect_encoding(body), "surrogatepass").strip(" \t\r\n")
                    part = json.loads(text)
                except (ValueError, RecursionError):
                    part = None
                if not isinstance(part, list):
                    raise Stop(HTTP, "GitLab API did not return a list")
            except Stop as stop:
                if page == 1:
                    raise
                return result(stop)
            status = latest
            count += len(part)
            if part:
                parts.append(text[1:-1])
            if following is None:
                return result(None)
            if following <= page:
                return result(Stop(HTTP, "GitLab API gave no usable number of the next page; a link to it is not "
                                         "followed"))
            page = following
        return result(Stop(HTTP, f"the list has more than {MAX_PAGES} pages"))


def next_page(headers):
    """The number of the next page, None on the last one, 0 when a next page has no usable number.

    Nothing else of the reply headers leaves the module: they could echo the token.
    """
    number = (headers.get("X-Next-Page") or "").strip()
    if re.fullmatch("[0-9]{1,9}", number):
        return int(number)
    return 0 if number or re.search(r'rel="?next\b', headers.get("Link") or "") else None


def check(cwd, environ):
    """The --gitlab mode of gh_switch.py: silent when the token belongs to the GL_ACC row."""
    root = gh.project_root(cwd)
    if root is not None and remotes(root):
        Session(cwd, environ).verify()


def query_pair(text):
    key, separator, value = text.partition("=")
    if not separator or not key or key.lower() in TOKEN_PARAMS:
        raise argparse.ArgumentTypeError("expected KEY=VALUE without a token parameter")
    if any("\ud800" <= char <= "\udfff" for char in text):
        raise argparse.ArgumentTypeError("expected text in UTF-8")
    return key, value


def no_constant(name):
    raise ValueError(f"{name} is not JSON")


def read_body(source):
    try:
        data = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
        # Python alone would also take NaN, Infinity and UTF-16.
        json.loads(data.decode("utf-8"), parse_constant=no_constant)
    except (OSError, ValueError, RecursionError):
        raise Stop(CONFIG, "--input is not a readable JSON document in UTF-8; nothing was sent")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Call the GitLab API of the project with its "
                                     "GITLAB_TOKEN, only at the address confirmed in " + TRUST_FILE + ".")
    parser.add_argument("path", metavar="API_PATH", help="relative to the confirmed /api/v4 address")
    parser.add_argument("--cwd", type=Path, default=Path.cwd())
    parser.add_argument("--method", choices=METHODS, default="GET")
    parser.add_argument("--query", metavar="KEY=VALUE", type=query_pair, action="append", default=[])
    parser.add_argument("--input", metavar="FILE", help="JSON body from a file, or - for stdin")
    parser.add_argument("--all-pages", action="store_true", help="GET every page of a list as one JSON array")
    args = parser.parse_args(argv)
    if args.method == "GET" and args.input:
        parser.error("--input needs --method POST, PUT or DELETE")
    if args.all_pages and args.method != "GET":
        parser.error("--all-pages works only with GET")
    try:
        checked_path(args.path)
        session = Session(args.cwd, os.environ)
        body = None
        if args.input:
            # No file is opened for a project whose address is not confirmed.
            confirmed_api(session.root, os.environ)
            body = read_body(args.input)
        problem = None
        if args.all_pages:
            status, count, reply, problem = session.all_pages(args.path, args.query)
            reply += b"\n"
            note = f"GET {status}, {count} items"
        else:
            status, following, reply = session.request(args.method, args.path, args.query, body)
            note = f"{args.method} {status}"
            if args.method == "GET" and following is not None:
                note += "; more pages exist, use --all-pages"
        sys.stdout.buffer.write(reply)
        sys.stdout.buffer.flush()
        if problem:
            raise Stop(problem.code, f"INCOMPLETE LIST, {note}: {problem}")
        print(f"gitlab-api: {note}", file=sys.stderr)
    except Stop as stop:
        # The body of an HTTP error, for example the validation messages of a merge request.
        sys.stdout.buffer.write(getattr(stop, "reply", b""))
        sys.stdout.buffer.flush()
        print(f"gitlab-api: {stop}", file=sys.stderr)
        return stop.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
