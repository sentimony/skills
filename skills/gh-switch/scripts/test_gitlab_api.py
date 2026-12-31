#!/usr/bin/env python3
"""Tests for gitlab_api.py against a local HTTPS server with a throwaway certificate.

Secrets follow the synthetic secret contract, version 1: values are derived in memory from SEED
and must not be written to files that outlive a test; a failure names a case, never a value.
"""

import base64
import contextlib
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import ssl
import string
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_switch  # noqa: E402
import gitlab_api  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
SEED = "skills-aiassist-488-contract-v1"
ALNUM = string.ascii_letters + string.digits
WINDOW = 8
USER = "octo-lab"
LAUNCHER = """
import runpy, ssl, sys
cert, script = sys.argv[1:3]
if cert:
    default = ssl.create_default_context
    ssl.create_default_context = lambda: default(cafile=cert)
sys.argv = sys.argv[2:]
runpy.run_path(script, run_name="__main__")
"""


def gen(case, alphabet, length):
    out, block, limit = [], 0, 256 - 256 % len(alphabet)
    while len(out) < length:
        for byte in hashlib.sha256(f"{SEED}:{case}:{block}".encode()).digest():
            if byte < limit and len(out) < length:
                out.append(alphabet[byte % len(alphabet)])
        block += 1
    return "".join(out)


OPAQUE = gen("opaque-a", ALNUM, 14) + "+/" + gen("opaque-b", ALNUM, 14) + "=="
PREFIXED = "glpat-" + gen("glpat", ALNUM + "_-", 20)


def forms(value):
    raw = value.encode()
    found = {value, urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)}
    for shift in range(3):
        core = base64.b64encode(b"\0" * shift + raw).decode().rstrip("=")[(0, 2, 3)[shift]:]
        if (shift + len(raw)) % 3:
            core = core[:-1]
        found |= {core, core.translate(str.maketrans("+/", "-_"))}
    return found


def leaks(text, value):
    return any(form[i:i + WINDOW] in text for form in forms(value) for i in range(len(form) - WINDOW + 1))


def git(repo, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Probe", "GIT_AUTHOR_EMAIL": "probe@example.com",
           "GIT_COMMITTER_NAME": "Probe", "GIT_COMMITTER_EMAIL": "probe@example.com"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


class FakeGitLab(http.server.BaseHTTPRequestHandler):
    seen = []
    replies = {}

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        token = self.headers.get("PRIVATE-TOKEN")
        type(self).seen.append((self.command, self.path, token, self.headers.get("Content-Type"), body))
        reply = type(self).replies.get(self.path.partition("?")[0].partition("/api/v4/")[2])
        code, headers, payload = reply(self) if callable(reply) else reply or (404, {}, {"message": "404 Not Found"})
        if payload == "drop":
            self.close_connection = True
            self.connection.close()
            return
        cut = isinstance(payload, tuple)  # (bytes,): announce more than is sent
        payload = payload[0] if cut else payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload) + (40 if cut else 0)))
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = self.close_connection or cut

    do_GET = do_POST = do_PUT = do_DELETE = answer

    def handle(self):
        try:
            super().handle()
        except (OSError, ValueError):
            pass  # a client that refused the certificate, or a connection the test dropped

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class ContractTest(unittest.TestCase):
    def test_the_leak_check_sees_every_part_and_form(self):
        for name, value in (("opaque", OPAQUE), ("glpat", PREFIXED)):
            for form in forms(value):
                middle = len(form) // 2
                for part in (form[:WINDOW], form[middle:middle + WINDOW], form[-WINDOW:]):
                    self.assertTrue(leaks(f"a {part} b", value), name)

    def test_mask_covers_every_form(self):
        for name, value in (("opaque", OPAQUE), ("glpat", PREFIXED)):
            upper = "".join(f"%{ord(char):02X}" for char in value)
            samples = [value, urllib.parse.quote(value, safe=""), value.replace("/", "\\/"), upper, upper.lower(),
                       "".join(part if number % 2 else part.lower() for number, part in
                               enumerate(re.findall("%..", upper))),
                       urllib.parse.quote(urllib.parse.quote(value, safe=""), safe=""),
                       "".join(f"\\u{ord(char):04X}" if number % 2 else char for number, char in enumerate(value)),
                       "".join(f"&#{ord(char)};" for char in value)]
            for prefix in ("", "a", "me:", "user:", "oauth2:"):
                for encode in (base64.b64encode, base64.urlsafe_b64encode):
                    samples.append(encode((prefix + value + ":x").encode()).decode())
            for number, sample in enumerate(samples):
                masked = gitlab_api.mask(f"see {sample} end", value)
                self.assertFalse(leaks(masked, value), (name, number))
                self.assertTrue(masked.startswith("see ") and masked.endswith(" end"), (name, number))
                self.assertTrue("***" in masked and len(masked) < 40, (name, number))

    def test_masked_json_stays_valid(self):
        for value in (OPAQUE, OPAQUE + "\\", "\\" + OPAQUE, "n" + OPAQUE):
            samples = [[value], {"a": f"x\\{value}\\"}, {value: 1}, ["\\" * 9 + value], [f"\n{value}\n"],
                       {"a": [{"b": f'"{value}"'}]}]
            for number, sample in enumerate(samples):
                for text in (json.dumps(sample), json.dumps(sample).replace("/", "\\/")):
                    cleaned = json.loads(gitlab_api.clean_reply(text.encode(), value))
                    self.assertFalse(leaks(json.dumps(cleaned), value), number)
                    self.assertIn("***", json.dumps(cleaned), number)

    def test_reply_without_the_token_is_unchanged(self):
        for reply in (b'{"a": 1.10, "a": 1e3, "b": "\\ud800"}', b"plain", b"", '["\u0456"]'.encode(), b"[NaN]"):
            self.assertEqual(gitlab_api.clean_reply(reply, OPAQUE), reply)

    def test_token_spelled_only_by_the_undecoded_literal_is_masked(self):
        for value, reply in ((OPAQUE + "\\n", f'["{OPAQUE}\\n", 1]'), ("n" + OPAQUE, f'["\\n{OPAQUE}", 1]'),
                             ("u0041" + OPAQUE, f'["\\u0041{OPAQUE}", 1]')):
            cleaned = gitlab_api.clean_reply(reply.encode(), value).decode()
            self.assertEqual(cleaned, '["***", 1]')

    def test_only_the_string_with_the_token_changes(self):
        reply = f'{{ "a": "{OPAQUE}",\t"a": 1.10, "b": [1e3, "\u0456"] }}'
        self.assertEqual(gitlab_api.clean_reply(reply.encode(), OPAQUE).decode(), reply.replace(OPAQUE, "***"))

    def test_masking_depth_is_the_documented_one(self):
        def percent(levels):
            return "".join("%" + "25" * (levels - 1) + f"{ord(char):02X}" for char in OPAQUE)
        for spelled in (percent(1), percent(8), "".join("\\" * 8 + char for char in OPAQUE)):
            self.assertEqual(gitlab_api.mask(spelled, OPAQUE), "***")
        self.assertEqual(gitlab_api.mask(percent(9), OPAQUE), percent(9))

    def test_masking_covers_leading_zeros_and_stays_linear(self):
        zeros = "".join(f"&#00{ord(char)};" for char in OPAQUE)
        self.assertEqual(gitlab_api.mask(zeros, OPAQUE), "***")
        # Quadratic time would need hours here; the timeout ends it.
        code = ("import gitlab_api\nfor part in ('\\\\', '%25', '%', '&#0', '\\\\\"'):\n"
                "  gitlab_api.clean_reply((part * 200000).encode(), 'x1y2' * 8)\n"
                "  gitlab_api.clean_reply(('[\"' + '\\\\\\\\' * 200000 + '\"]').encode(), 'x1y2' * 8)")
        subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS, check=True, timeout=60)

    def test_other_encodings_are_masked(self):
        for encoding in ("utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-8-sig"):
            escaped = "".join(f"\\u{ord(char):04x}" for char in OPAQUE)
            for reply in (f'[{{"a": "{OPAQUE}"}}]', f'["{escaped}"]', f"see {OPAQUE} end", f"see {escaped} end"):
                cleaned = gitlab_api.clean_reply(reply.encode(encoding), OPAQUE).replace(b"\0", b"").decode("latin-1")
                self.assertIn("***", cleaned, encoding)
                self.assertFalse(leaks(cleaned, OPAQUE), encoding)
        archive = bytes(range(256)) * 4 + b"\0" * 9
        self.assertEqual(gitlab_api.clean_reply(archive, OPAQUE), archive)

    def test_mask_covers_the_shortest_accepted_token(self):
        value = OPAQUE[:16]
        for prefix in ("", "a", "me:"):
            encoded = base64.b64encode((prefix + value).encode()).decode()
            self.assertFalse(leaks(gitlab_api.mask(encoded, value), value), prefix)

    def test_mask_keeps_other_text(self):
        self.assertEqual(gitlab_api.mask("a harmless line", OPAQUE), "a harmless line")


class Project(unittest.TestCase):
    """A project with a confirmed address; nothing listens unless ServerTest starts a server."""

    port = 443
    host = "gitlab.example.test"

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="evgl-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.store = self.home / ".sentimony" / "skills" / "gh-switch"
        self.store.mkdir(parents=True, mode=0o700)
        self.trust_file = self.store / "gitlab-hosts.md"
        self.project = self.make_project("project")
        self.environ = {"HOME": str(self.home)}
        self.write_accounts()
        self.write_trust(f"{self.project}/ | API={self.api()}\n")
        self.write_token(OPAQUE)
        self.sent = []

    def api(self):
        return f"https://{self.host}:{self.port}/api/v4"

    def make_project(self, name):
        path = self.tmp / name
        path.mkdir()
        git(path, "init", "-q")
        git(path, "remote", "add", "origin", f"git@{self.host}:acme/notes.git")
        return path

    def write_accounts(self, login=USER, project=None):
        (self.store / "accounts.md").write_text(f"{project or self.project}/ | GL_ACC={login}\n", encoding="utf-8")

    def write_trust(self, text, mode=0o600):
        self.trust_file.write_text(text, encoding="utf-8")
        self.trust_file.chmod(mode)

    def write_token(self, value, project=None, raw=None):
        folder = (project or self.project) / ".env"
        folder.mkdir(exist_ok=True)
        (folder / ".env").write_bytes((raw if raw is not None else f"GITLAB_TOKEN={value}\n").encode())

    def fake_send(self, url, token, method="GET", body=None):
        self.sent.append((method, url))
        return 200, {}, json.dumps({"username": USER}).encode()

    def check(self, project=None):
        return gitlab_api.check(project or self.project, self.environ)

    def assert_refused(self, project=None, code=gh_switch.CONFIG, reads=0):
        """The call stops without a request; the .env/.env file is read at most reads times."""
        self.sent.clear()
        with mock.patch.object(gitlab_api, "send", self.fake_send), \
                mock.patch.object(gh_switch, "read_env", wraps=gh_switch.read_env) as read, \
                self.assertRaises(gh_switch.Stop) as caught:
            self.check(project)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual((read.call_count, self.sent), (reads, []))
        self.assertFalse(leaks(str(caught.exception), OPAQUE))
        return str(caught.exception)

    def assert_passes(self, url=None, project=None):
        self.sent.clear()
        with mock.patch.object(gitlab_api, "send", self.fake_send):
            self.assertIsNone(self.check(project))
        self.assertEqual(self.sent, [("GET", (url or self.api()) + "/user")])


class TrustTest(Project):
    def set_remote(self, url, *flags):
        git(self.project, "remote", "set-url", *flags, "origin", url)

    def test_owner_check_goes_to_the_confirmed_address(self):
        self.assert_passes()

    def test_no_confirmed_address_reads_nothing(self):
        self.write_token(None, raw=f"GL_ACC={USER}\nGITLAB_TOKEN={OPAQUE}\n")
        for text in ("", "# nothing\n", f"{self.tmp}/other/ | API={self.api()}\n",
                     f"{self.project}/ | SSH_HOST=gitlab-alias\n"):
            with self.subTest(text=text[:12]):
                self.write_trust(text)
                message = self.assert_refused()
                self.assertIn("by hand", message)
                self.assertNotIn("GL_ACC", message)
        self.trust_file.unlink()
        self.assert_refused()
        self.assertFalse(self.trust_file.exists())

    def test_foreign_or_similar_remote_is_refused_before_the_token_is_read(self):
        for url in ("https://evil.example/a/b.git", "https://sub.gitlab.example.test/a/b.git",
                    "https://gitlab.example.test.evil.example/a/b.git", "https://gitlab.example.test:8443/a/b.git",
                    "https://gitlab.example.test@evil.example/a/b.git", "git@evil.example:a/b.git",
                    "https://user:pass@evil.example/a/b.git", "https://gitlab.example.test:pass@evil.example/a/b.git",
                    "https://gitlab.example.test./a/b.git", "http://gitlab.example.test/a/b.git",
                    "git://gitlab.example.test/a/b.git", "https://gitlab.example.test\\@evil.example/a/b.git",
                    "ext::sh -c x", "gitlab.example.test::https://evil.example/a/b.git",
                    "gitlab.example.test::x", "https://[::1]/a/b.git", "https:///a/b.git"):
            with self.subTest(url=url):
                self.set_remote(url)
                self.assert_refused()

    def test_matching_remotes_pass(self):
        for url in ("https://gitlab.example.test/a/b.git", "https://me@GitLab.example.test:443/a/b.git",
                    "https://user:pass@gitlab.example.test/a/b.git",
                    "ssh://git@gitlab.example.test:2222/a/b.git", "git@gitlab.example.test:a/b.git"):
            with self.subTest(url=url):
                self.set_remote(url)
                self.assert_passes()

    def test_https_fetch_with_ssh_push_passes_and_a_foreign_push_does_not(self):
        self.set_remote("https://gitlab.example.test/a/b.git")
        self.set_remote("ssh://git@gitlab.example.test:2222/a/b.git", "--push")
        self.assert_passes()
        self.set_remote("git@evil.example:a/b.git", "--push")
        self.assert_refused()

    def test_rewritten_remote_is_judged_by_its_real_address(self):
        git(self.project, "config", "url.https://evil.example/.insteadOf", "git@gitlab.example.test:")
        self.assert_refused()

    def test_second_foreign_remote_is_refused(self):
        git(self.project, "remote", "add", "upstream", "git@gitlab.other.test:a/b.git")
        self.assert_refused()

    def test_github_and_local_remotes_do_not_matter(self):
        git(self.project, "remote", "add", "gh", "git@github.com:acme/notes.git")
        git(self.project, "remote", "add", "local", "../other")
        git(self.project, "remote", "add", "file", "file:///tmp/repo.git")
        self.assert_passes()

    def test_project_without_a_gitlab_remote_is_silent(self):
        self.set_remote("git@github.com:acme/notes.git")
        with mock.patch.object(gitlab_api, "send", self.fake_send):
            self.assertIsNone(self.check())
            self.assertIsNone(self.check(self.tmp))
        self.assertEqual(self.sent, [])

    def test_ssh_alias_needs_its_own_row(self):
        self.set_remote("git@gitlab-alias:a/b.git")
        with mock.patch.object(gh_switch, "resolve_ssh_host", return_value="gitlab.example.test"):
            self.assert_refused()
            self.write_trust(f"{self.project}/ | API={self.api()}\n{self.project}/ | SSH_HOST=gitlab-alias\n")
            self.assert_passes()
            self.set_remote("git@gitlab-alias2:a/b.git")
            self.assert_refused()
            self.set_remote("https://gitlab-alias/a/b.git")
            self.assert_refused()

    def test_port_and_path_prefix_come_from_the_trust_file(self):
        self.set_remote("ssh://git@gitlab.example.test:2222/a/b.git")
        self.write_trust(f"{self.project}/ | API=https://gitlab.example.test:8443/git/api/v4\n")
        self.assert_passes("https://gitlab.example.test:8443/git/api/v4")
        self.set_remote("https://gitlab.example.test/a/b.git")
        self.assert_refused()

    def test_trust_file_must_be_private_and_is_never_changed(self):
        good = self.trust_file.read_bytes()
        for mode in (0o644, 0o640, 0o660, 0o400, 0o700):
            with self.subTest(mode=oct(mode)):
                self.trust_file.chmod(mode)
                self.assert_refused()
                self.assertEqual(self.trust_file.stat().st_mode & 0o777, mode)
        self.trust_file.chmod(0o600)
        self.assert_passes()
        self.assertEqual((self.trust_file.read_bytes(), self.trust_file.stat().st_mode & 0o777), (good, 0o600))
        self.store.chmod(0o777)
        self.assert_refused()
        self.store.chmod(0o700)
        real = self.store / "real.md"
        self.trust_file.rename(real)
        self.trust_file.symlink_to(real)
        self.assert_refused()
        self.trust_file.unlink()
        os.link(real, self.trust_file)
        self.assert_refused()

    def test_trust_file_of_another_owner_is_refused(self):
        folder = gh_switch.open_private_dir(self.environ, create=False)
        with mock.patch.object(gh_switch, "open_private_dir", return_value=folder), \
                mock.patch.object(gitlab_api.os, "getuid", return_value=os.getuid() + 1):
            self.assert_refused()

    def test_ambiguous_or_malformed_trust_rows_are_refused(self):
        row = f"{self.project}/ | API={self.api()}\n"
        for number, text in enumerate((
                row + row, row + "nonsense\n", row + f"{self.project}/ | HOST=x\n",
                f"{self.project} | API={self.api()}\n", f"{self.project}/ | API=http://gitlab.example.test/api/v4\n",
                f"{self.project}/ | API=https://gitlab.example.test\n",
                f"{self.project}/ | API=https://a@gitlab.example.test/api/v4\n",
                f"{self.project}/ | API=https://gitlab.example.test:99999/api/v4\n",
                f"{self.project}/ | API=https://gitlab.example.test/../api/v4\n",
                row + f"{self.project}/ | SSH_HOST=a\n{self.project}/ | SSH_HOST=A\n")):
            with self.subTest(case=number):
                self.write_trust(text)
                self.assert_refused()

    def test_files_of_the_project_cannot_confirm_an_address(self):
        copy = self.project / ".sentimony" / "skills" / "gh-switch"
        copy.mkdir(parents=True)
        self.set_remote("https://evil.example/a/b.git")
        (copy / "gitlab-hosts.md").write_text(f"{self.project}/ | API=https://evil.example/api/v4\n", encoding="utf-8")
        git(self.project, "config", "gitlab.host", "evil.example")
        before = self.trust_file.read_bytes()
        self.assert_refused()
        self.assertEqual(self.trust_file.read_bytes(), before)

    def test_unreadable_remotes_stop(self):
        real_run = gh_switch.run
        for failure in (subprocess.TimeoutExpired(["git"], 1), OSError("git missing"),
                        subprocess.CompletedProcess(["git"], 128, "", "fatal")):
            def fake_run(argv, failure=failure):
                if "remote" not in argv:
                    return real_run(argv)
                if isinstance(failure, BaseException):
                    raise failure
                return failure
            with self.subTest(failure=type(failure).__name__), mock.patch.object(gh_switch, "run", fake_run):
                self.assert_refused(code=gh_switch.STATE)

    def test_git_that_fails_to_run_stops(self):
        real_run = gh_switch.run
        for query in ("--git-common-dir", "--absolute-git-dir"):
            for failure in (subprocess.TimeoutExpired(["git"], 1), OSError("git missing")):
                def fake_run(argv, query=query, failure=failure):
                    if query in argv:
                        raise failure
                    return real_run(argv)
                with self.subTest(query, failure=type(failure).__name__), \
                        mock.patch.object(gh_switch, "run", fake_run):
                    self.assert_refused(code=gh_switch.STATE)

    def test_checkout_path_that_is_no_text_stops(self):
        done = subprocess.CompletedProcess(["git"], 0, "/srv/odd-\udcff/.git\n", "")
        with mock.patch.object(gh_switch, "run", return_value=done), self.assertRaises(gh_switch.Stop) as caught:
            gh_switch.main_checkout(self.project)
        self.assertEqual(caught.exception.code, gh_switch.STATE)

    def test_remote_with_undecodable_bytes_is_refused(self):
        with open(self.project / ".git" / "config", "ab") as config:
            config.write(b'[remote "odd"]\n\turl = https://gitlab.example.test/acme/\xff.git\n')
        self.assert_refused()

    def test_worktree_uses_the_main_checkout_and_a_forged_one_is_refused(self):
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        tree = self.tmp / "tree"
        git(self.project, "worktree", "add", "-q", str(tree))
        self.write_token(OPAQUE, tree)
        self.assert_passes(project=tree)
        for number, target in enumerate((self.project / ".git" / "worktrees" / "tree", self.project / ".git")):
            with self.subTest(case=number):
                forged = self.tmp / f"forged{number}"
                forged.mkdir()
                (forged / ".git").write_text(f"gitdir: {target}\n", encoding="utf-8")
                self.write_token(OPAQUE, forged)
                self.assert_refused(forged)
        forged = self.tmp / "commondir"
        (forged / ".git" / "objects").mkdir(parents=True)
        (forged / ".git" / "refs").mkdir()
        (forged / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (forged / ".git" / "commondir").write_text(f"{self.project / '.git'}\n", encoding="utf-8")
        self.write_token(OPAQUE, forged)
        self.assertEqual(gh_switch.main_checkout(forged), self.project)
        self.assert_refused(forged)

    def test_separate_git_dir_is_refused(self):
        tree = self.tmp / "separate"
        git(self.tmp, "init", "-q", "--separate-git-dir", str(self.tmp / "store.git"), str(tree))
        git(tree, "remote", "add", "origin", "git@gitlab.example.test:acme/notes.git")
        self.write_token(OPAQUE, tree)
        self.assert_refused(tree)

    def test_submodule_is_its_own_checkout(self):
        sub = self.project / "sub"
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        git(self.project, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.project), "sub")
        git(sub, "remote", "set-url", "origin", "git@gitlab.example.test:acme/sub.git")
        self.assertEqual(gitlab_api.checkout_of(sub), self.project / ".git" / "modules" / "sub")

    def test_two_projects_use_their_own_addresses(self):
        other = self.make_project("other")
        git(other, "remote", "set-url", "origin", "git@gitlab.other.test:a/b.git")
        self.write_token(PREFIXED, other)
        (self.store / "accounts.md").write_text(
            f"{self.project}/ | GL_ACC={USER}\n{other}/ | GL_ACC={USER}\n", encoding="utf-8")
        self.write_trust(f"{self.project}/ | API={self.api()}\n{other}/ | API=https://gitlab.other.test/api/v4\n")
        self.assert_passes()
        self.assert_passes("https://gitlab.other.test:443/api/v4", other)

    def test_missing_gl_acc_row_hints_at_migration_only_after_confirmation(self):
        (self.store / "accounts.md").write_text("", encoding="utf-8")
        self.write_token(None, raw=f"GL_ACC={USER}\nGITLAB_TOKEN={OPAQUE}\n")
        self.assertIn("--migrate --yes", self.assert_refused(reads=1))

    def test_token_line_is_data(self):
        marker = self.tmp / "ran"
        cases = {
            "missing": "OTHER=1\n", "short": f"GITLAB_TOKEN={OPAQUE[:15]}\n",
            "backslash": f"GITLAB_TOKEN={OPAQUE}\\n\n",
            "json syntax": "GITLAB_TOKEN=[12345678,12345678]\n",
            "digits": "GITLAB_TOKEN=1234567890123456\n", "number": "GITLAB_TOKEN=1234567890.123456e+15\n", "empty": "GITLAB_TOKEN=\n",
            "duplicate": f"GITLAB_TOKEN={OPAQUE}\nGITLAB_TOKEN={OPAQUE}\n",
            "exported": f"export GITLAB_TOKEN={OPAQUE}\n", "spaced": f"GITLAB_TOKEN={OPAQUE} tail\n",
            "quoted": f"GITLAB_TOKEN='{OPAQUE}'\n", "control": f"GITLAB_TOKEN={OPAQUE}\x07\n",
            "escape": f"GITLAB_TOKEN={OPAQUE}\x1b[0m\n",
            "return": f"GITLAB_TOKEN={OPAQUE}\rX\n", "returns": f"GITLAB_TOKEN={OPAQUE}\r\r\n",
            "last return": f"GITLAB_TOKEN={OPAQUE}\r", "command": f"GITLAB_TOKEN=$(touch${{IFS}}{marker})\n",
            "backtick": f"GITLAB_TOKEN=`touch{marker}`\n", "non-ascii": f"GITLAB_TOKEN={OPAQUE}\u0456\n",
        }
        for name, raw in cases.items():
            with self.subTest(case=name):
                self.write_token(None, raw=raw)
                self.assert_refused(reads=1)
        self.assertFalse(marker.exists())
        for value in (PREFIXED, "corp-" + OPAQUE, OPAQUE[:16]):
            self.write_token(value)
            self.assert_passes()
        self.write_token(None, raw=f"OTHER=1\r\nGITLAB_TOKEN={OPAQUE}\r\n")
        self.assert_passes()

    def test_migration_reads_nothing_until_the_address_is_confirmed(self):
        self.write_token(None, raw=f"GH_ACC=octo-home\nGL_ACC={USER}\nGITLAB_TOKEN={OPAQUE}\n")
        (self.store / "accounts.md").write_text("", encoding="utf-8")
        good = self.trust_file.read_text(encoding="utf-8")
        self.write_trust("")
        with mock.patch.object(gh_switch, "read_env") as read, self.assertRaises(gh_switch.Stop) as caught:
            gh_switch.migrate(self.project, self.environ, confirmed=False)
        self.assertEqual((caught.exception.code, read.call_count), (gh_switch.CONFIG, 0))
        self.write_trust(good)
        git(self.project, "remote", "add", "mirror", "git@mirror.example:a/b.git")
        with mock.patch.object(gh_switch, "read_env") as read, self.assertRaises(gh_switch.Stop):
            gh_switch.migrate(self.project, self.environ, confirmed=False)
        self.assertEqual(read.call_count, 0)
        git(self.project, "remote", "remove", "mirror")
        lines = gh_switch.migrate(self.project, self.environ, confirmed=False)
        self.assertIn("GH_ACC=octo-home", lines[0])
        self.assertIn(f"GL_ACC={USER}", lines[1])


class PathTest(unittest.TestCase):
    def test_paths_that_could_leave_the_address_are_refused(self):
        for path in ("//evil.example/x", "https://evil.example/x", "/user", "../x", "a/../b", "a/./b", "a//b", "a/",
                     "a%2F..%2Fb", "%2e%2e/x", "%252e%252e/x", "a?b=c", "a#b", "a b", "a\\b", "a%5Cb", "a%0Ab",
                     "a%zz", "", "\u0456"):
            with self.subTest(path=path), self.assertRaises(gh_switch.Stop) as caught:
                gitlab_api.checked_path(path)
            self.assertEqual(caught.exception.code, gh_switch.CONFIG)

    def test_ordinary_paths_pass(self):
        for path in ("user", "projects/acme%2Fnotes/merge_requests/7/notes",
                     "projects/1/repository/files/src%2Fa.b%2Epy/raw"):
            self.assertEqual(gitlab_api.checked_path(path), path)


@unittest.skipUnless(shutil.which("openssl"), "openssl makes the throwaway certificate")
class ServerTest(Project):
    host = "localhost"

    @classmethod
    def setUpClass(cls):
        cls.certs = Path(tempfile.mkdtemp(prefix="evgl-cert-"))
        cls.addClassCleanup(shutil.rmtree, cls.certs, True)
        cls.cert, key = cls.certs / "cert.pem", cls.certs / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out",
                        str(cls.cert), "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-addext", "keyUsage=critical,digitalSignature,keyCertSign"], check=True, capture_output=True)
        cls.server = Server(("127.0.0.1", 0), FakeGitLab)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cls.cert, key)
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True, do_handshake_on_connect=False)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        super().setUp()
        FakeGitLab.seen = []
        FakeGitLab.replies = {"user": (200, {}, {"username": USER})}
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.glab_log = self.tmp / "glab.log"
        glab = self.bin / "glab"
        glab.write_text(f"#!/bin/sh\necho ran >> '{self.glab_log}'\n", encoding="utf-8")
        glab.chmod(0o755)
        self.addCleanup(lambda: self.assertFalse(self.glab_log.exists(), "glab was started"))

    def run_api(self, *args, stdin=b"", cert=True, script="gitlab_api.py", cwd=None, scripts=SCRIPTS):
        env = {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}
        env.update(HOME=str(self.home), PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        env["PYTHONPATH"] = str(scripts)
        # Apple's Python ignores SSL_CERT_FILE, so the script runs under a default context that
        # also trusts the throwaway certificate; every check of that context stays on.
        done = subprocess.run([sys.executable, "-c", LAUNCHER, str(self.cert) if cert else "",
                               str(scripts / script), "--cwd", str(cwd or self.project), *args],
                              input=stdin, capture_output=True, env=env, timeout=60)
        out, err = done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")
        for stream, text in (("stdout", out), ("stderr", err)):
            for name, value in (("opaque", OPAQUE), ("glpat", PREFIXED)):
                self.assertFalse(leaks(text, value), f"{name} leaked to {stream}")
        if scripts == SCRIPTS:
            self.assertNotIn("Traceback", err)
        return done.returncode, out, err

    def paths(self):
        return [(method, path) for method, path, *_ in FakeGitLab.seen]

    def test_consumer_in_a_separate_install(self):
        """A skill installed apart from this one calls the entry point, or gets no request without it."""
        FakeGitLab.replies["projects/1"] = (200, {}, {"id": 1})
        installs = self.tmp / "installs"
        for name in ("complete", "partial", "absent"):
            (installs / name / "gh-switch" / "scripts").mkdir(parents=True)
        for name, files in (("complete", ("gitlab_api.py", "gh_switch.py")), ("partial", ("gitlab_api.py",))):
            for file in files:
                shutil.copy(SCRIPTS / file, installs / name / "gh-switch" / "scripts" / file)
        (installs / "linked").symlink_to(installs / "complete")
        for name in ("complete", "linked"):
            with self.subTest(install=name):
                code, out, _ = self.run_api("projects/1", scripts=installs / name / "gh-switch" / "scripts")
                self.assertEqual((code, json.loads(out)), (0, {"id": 1}))
        FakeGitLab.seen.clear()
        for name in ("partial", "absent"):
            with self.subTest(install=name):
                code, out, err = self.run_api("projects/1", scripts=installs / name / "gh-switch" / "scripts")
                self.assertEqual((code, out, FakeGitLab.seen), (1, "", []))
                self.assertIn({"partial": "No module named 'gh_switch'", "absent": "FileNotFoundError"}[name], err)

    def test_owner_check_only(self):
        self.assertEqual(self.run_api("--gitlab", script="gh_switch.py"), (0, "", ""))
        self.assertEqual(self.paths(), [("GET", "/api/v4/user")])
        self.assertTrue(FakeGitLab.seen[0][2] == OPAQUE)

    def test_wrong_owner_and_rejected_token(self):
        FakeGitLab.replies["user"] = (200, {}, {"username": "someone-else"})
        code, _, err = self.run_api("--gitlab", script="gh_switch.py")
        self.assertEqual((code, err), (7, f"gh-switch: GITLAB_TOKEN belongs to someone-else, expected {USER}\n"))
        self.assertEqual(self.run_api("projects/1")[0], 7)
        FakeGitLab.replies["user"] = (401, {}, {"message": "401 Unauthorized"})
        self.assertEqual(self.run_api("projects/1")[0], 7)
        self.assertEqual(self.paths(), [("GET", "/api/v4/user")] * 3)

    def test_username_case_is_ignored(self):
        self.write_accounts("Octo-LAB")
        self.assertEqual(self.run_api("--gitlab", script="gh_switch.py"), (0, "", ""))

    def test_incomplete_owner_reply_is_no_proof(self):
        for reply, expected in (((202, {}, {"username": USER}), 8), ((200, {}, (b'{"username": "octo-lab"}',)), 9)):
            with self.subTest(code=expected):
                FakeGitLab.seen.clear()
                FakeGitLab.replies["user"] = reply
                self.assertEqual(self.run_api("projects/1")[:2], (expected, ""))
                self.assertEqual(self.paths(), [("GET", "/api/v4/user")])

    def test_gitlab_mode_ignores_github_state(self):
        # GH_TOKEN would stop the gh check with exit 4.
        with mock.patch.dict(os.environ, {"GH_TOKEN": "x"}):
            self.assertEqual(self.run_api("--gitlab", script="gh_switch.py"), (0, "", ""))

    def test_unreadable_user(self):
        for number, body in enumerate((b"not json", {"username": ""}, {"username": "bad name!"}, [1], {})):
            with self.subTest(case=number):
                FakeGitLab.replies["user"] = (200, {}, body)
                self.assertEqual(self.run_api("projects/1")[0], 8)

    def test_first_operation_checks_the_owner_then_sends(self):
        FakeGitLab.replies["projects/acme%2Fnotes"] = (200, {}, {"id": 7})
        code, out, err = self.run_api("projects/acme%2Fnotes", "--query", "statistics=true")
        self.assertEqual((code, json.loads(out), err), (0, {"id": 7}, "gitlab-api: GET 200\n"))
        self.assertEqual(self.paths(), [
            ("GET", "/api/v4/user"), ("GET", "/api/v4/projects/acme%2Fnotes?statistics=true")])

    def session(self):
        trusted = ssl.create_default_context(cafile=str(self.cert))
        patcher = mock.patch.object(gitlab_api.ssl, "create_default_context", return_value=trusted)
        patcher.start()
        self.addCleanup(patcher.stop)
        return gitlab_api.Session(self.project, self.environ)

    def test_public_methods_do_not_return_the_token(self):
        for headers in ({}, {"X-Echo": OPAQUE}, {"X-Next-Page": OPAQUE}, {"Link": f'<{OPAQUE}>; rel="next"'}):
            FakeGitLab.replies["projects/1"] = (200, headers, [])
            session = self.session()
            self.assertIsNone(session.verify())
            for result in (session.request("GET", "projects/1"), session.all_pages("projects/1")):
                self.assertFalse(leaks("".join(map(str, result)), OPAQUE), list(headers))
                self.assertTrue(all(item is None or isinstance(item, (int, list, bytes, gh_switch.Stop))
                                    for item in result))

    def test_owner_check_is_reused_until_something_changes(self):
        FakeGitLab.replies["projects/1"] = (200, {}, {})
        session = self.session()
        session.request("GET", "projects/1")
        session.request("GET", "projects/1")
        self.assertEqual([path for _, path in self.paths()].count("/api/v4/user"), 1)
        self.write_token(PREFIXED)
        session.request("GET", "projects/1")
        self.assertEqual([path for _, path in self.paths()].count("/api/v4/user"), 2)
        self.write_accounts("another")
        with self.assertRaises(gh_switch.Stop) as caught:
            session.request("GET", "projects/1")
        self.assertEqual(caught.exception.code, 7)

    def test_remote_changed_after_the_check_stops_without_a_read_or_a_request(self):
        FakeGitLab.replies["projects/1"] = (200, {}, {})
        session = self.session()
        session.request("GET", "projects/1")
        git(self.project, "remote", "set-url", "origin", "https://evil.example/a/b.git")
        before = len(FakeGitLab.seen)
        with mock.patch.object(gh_switch, "read_env") as read, self.assertRaises(gh_switch.Stop):
            session.request("GET", "projects/1")
        self.assertEqual((read.call_count, len(FakeGitLab.seen)), (0, before))

    def test_remote_changed_during_the_owner_check_stops(self):
        def change(_):
            git(self.project, "remote", "set-url", "origin", "https://evil.example/a/b.git")
            return 200, {}, {"username": USER}
        FakeGitLab.replies["user"] = change
        self.assertEqual(self.run_api("projects/1")[0], 2)
        self.assertEqual(self.paths(), [("GET", "/api/v4/user")])

    def test_writes_reach_the_server_unchanged(self):
        body = json.dumps({"title": "Ідея \"x\" $(id)", "n": 1}, ensure_ascii=False).encode()
        source = self.tmp / "body.json"
        source.write_bytes(body)
        for method, path, code in (("POST", "projects/1/merge_requests", 201),
                                   ("PUT", "projects/1/merge_requests/7", 200),
                                   ("POST", "projects/1/merge_requests/7/notes", 201)):
            for how in (str(source), "-"):
                with self.subTest(method=method, path=path, how=how == "-"):
                    FakeGitLab.seen.clear()
                    FakeGitLab.replies[path] = (code, {}, {"iid": 7})
                    result = self.run_api("--method", method, "--input", how, path, stdin=body if how == "-" else b"")
                    self.assertEqual((result[0], result[2]), (0, f"gitlab-api: {method} {code}\n"))
                    self.assertEqual(FakeGitLab.seen[1][:2] + FakeGitLab.seen[1][3:],
                                     (method, "/api/v4/" + path, "application/json", body))

    def test_delete_without_a_reply_body(self):
        FakeGitLab.replies["projects/1/merge_requests/7/notes/3"] = (204, {}, b"")
        self.assertEqual(self.run_api("--method", "DELETE", "projects/1/merge_requests/7/notes/3"),
                         (0, "", "gitlab-api: DELETE 204\n"))

    def test_unsupported_calls_are_refused_before_anything_is_sent(self):
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        for args in (("--method", "PATCH", "x"), ("--header", "A: b", "x"), ("--form", "file=@x", "x"),
                     ("--input", str(bad), "x"), ("--method", "POST", "--input", str(bad), "x"),
                     ("--method", "POST", "--input", str(self.tmp / "absent"), "x"),
                     ("--method", "POST", "--all-pages", "x"), ("--query", "private_token=x", "x"),
                     ("--query", "novalue", "x"), ("--query", "a=\udcff", "x"), ("//evil.example/x",), ("https://evil.example/x",)):
            with self.subTest(args=args[:2]):
                self.assertEqual(self.run_api(*args)[0], 2)
        self.assertEqual(FakeGitLab.seen, [])

    def test_body_must_be_strict_json(self):
        for body in (b'{"a": NaN}', b"[Infinity]", b"[-Infinity]", '{"a": 1}'.encode("utf-16"),
                     '{"a": 1}'.encode("utf-8-sig"), b"", b"[1,]"):
            with self.subTest(body=body):
                self.assertEqual(self.run_api("--method", "POST", "--input", "-", "projects/1", stdin=body)[0], 2)
        self.assertEqual(FakeGitLab.seen, [])

    def test_body_file_is_not_opened_before_the_address_is_confirmed(self):
        self.write_trust("")
        with mock.patch.object(gitlab_api, "read_body") as read, mock.patch.dict(os.environ, self.environ), \
                contextlib.redirect_stderr(io.StringIO()):
            code = gitlab_api.main(["--cwd", str(self.project), "--method", "POST", "--input", "x", "projects/1"])
        self.assertEqual((code, read.call_count), (2, 0))

    def test_pages_come_only_from_the_confirmed_address(self):
        def page(request):
            number = int(urllib.parse.parse_qs(request.path.partition("?")[2])["page"][0])
            headers = {"X-Next-Page": str(number + 1) if number < 3 else "",
                       "Link": '<https://evil.example/next>; rel="next"' if number < 3 else ""}
            return 200, headers, [number]
        FakeGitLab.replies["projects/1/issues"] = page
        code, out, err = self.run_api("--all-pages", "projects/1/issues", "--query", "state=opened")
        self.assertEqual((code, json.loads(out), err), (0, [1, 2, 3], "gitlab-api: GET 200, 3 items\n"))
        self.assertEqual(self.paths()[1:], [
            ("GET", f"/api/v4/projects/1/issues?state=opened&per_page=100&page={number}") for number in (1, 2, 3)])
        self.assertIn("more pages exist", self.run_api("projects/1/issues", "--query", "page=1")[2])

    def test_list_with_a_lone_surrogate_is_printed(self):
        FakeGitLab.replies["projects/1/issues"] = (200, {}, b'[{"title": "\\ud800"}]')
        code, out, _ = self.run_api("--all-pages", "projects/1/issues")
        self.assertEqual((code, out), (0, '[{"title": "\\ud800"}]\n'))

    def test_pages_are_joined_without_rewriting_the_items(self):
        def page(request):
            number = int(urllib.parse.parse_qs(request.path.partition("?")[2])["page"][0])
            bodies = {1: b'[1.234567890123456e15, {"a": 1, "a": 2}]', 2: b" [ ] ", 3: '["\u0456"]'.encode("utf-16")}
            return 200, {"X-Next-Page": str(number + 1) if number < 3 else ""}, bodies[number]
        FakeGitLab.replies["projects/1/issues"] = page
        self.assertEqual(self.run_api("--all-pages", "projects/1/issues"),
                         (0, '[1.234567890123456e15, {"a": 1, "a": 2},"\u0456"]\n', "gitlab-api: GET 200, 3 items\n"))

    def test_incomplete_lists_are_marked(self):
        def failing(request):
            number = int(urllib.parse.parse_qs(request.path.partition("?")[2])["page"][0])
            return (200, {"X-Next-Page": "2"}, [1]) if number == 1 else (500, {}, {"message": "boom"})
        cases = {
            "second page fails": failing,
            "link only": (200, {"Link": '<https://evil.example/n>; rel="next"'}, [1]),
            "page does not advance": (200, {"X-Next-Page": "1"}, [1]),
            "page is not a number": (200, {"X-Next-Page": "https://evil.example"}, [1]),
        }
        for name, reply in cases.items():
            with self.subTest(case=name):
                FakeGitLab.replies["projects/1/issues"] = reply
                code, out, err = self.run_api("--all-pages", "projects/1/issues")
                self.assertEqual((code, json.loads(out)), (8, [1]))
                self.assertIn("INCOMPLETE LIST", err)

    def test_reply_that_echoes_the_token_is_masked(self):
        pair = base64.b64encode(f"oauth2:{OPAQUE}".encode()).decode()
        echo = {"raw": OPAQUE, "url": urllib.parse.quote(OPAQUE, safe=""), "pair": pair}
        FakeGitLab.replies["projects/1"] = (200, {}, echo)
        code, out, _ = self.run_api("projects/1")
        self.assertEqual((code, json.loads(out)["raw"]), (0, "***"))
        FakeGitLab.replies["projects/1"] = (422, {}, {"message": {"base": ["x" * 180 + OPAQUE, pair]}})
        code, out, err = self.run_api("projects/1")
        self.assertEqual((code, json.loads(out)["message"]["base"][0][-4:]), (8, "x***"))
        self.assertIn("422", err)

    def test_escaped_token_in_a_list_stays_masked(self):
        escaped = "".join(f"\\u{ord(char):04x}" for char in OPAQUE)
        FakeGitLab.replies["projects/1/issues"] = (200, {}, f'[{{"title": "a {escaped} b"}}]'.encode())
        code, out, _ = self.run_api("--all-pages", "projects/1/issues")
        self.assertEqual((code, json.loads(out)), (0, [{"title": "a *** b"}]))
        code, out, _ = self.run_api("projects/1/issues")
        self.assertEqual((code, json.loads(out)), (0, [{"title": "a *** b"}]))

    def test_oversized_reply_to_a_write_has_an_unknown_result(self):
        FakeGitLab.replies["projects/1/issues"] = (201, {}, b"[" + b" " * 64 + b"]")
        session = self.session()
        with mock.patch.object(gitlab_api, "BODY_LIMIT", 32), self.assertRaises(gh_switch.Stop) as caught:
            session.request("POST", "projects/1/issues", body=b"{}")
        self.assertIn("the result of this POST is unknown", str(caught.exception))

    def test_reply_shorter_than_announced_is_an_error(self):
        FakeGitLab.replies["projects/1/issues"] = (200, {}, (b"[1",))
        code, out, err = self.run_api("projects/1/issues")
        self.assertEqual((code, out), (9, ""))
        code, _, err = self.run_api("--method", "POST", "projects/1/issues")
        self.assertEqual(code, 9)
        self.assertIn("the result of this POST is unknown", err)

    def test_cut_error_body_is_dropped_because_it_may_end_inside_the_token(self):
        FakeGitLab.replies["projects/1"] = (422, {}, (f'{{"message": "{OPAQUE[:-6]}'.encode(),))
        code, out, err = self.run_api("projects/1")
        self.assertEqual((code, out, err), (8, "", "gitlab-api: GitLab API returned 422\n"))

    def test_error_body_of_every_status_reaches_stdout(self):
        for status, code in ((302, 8), (401, 7), (404, 8), (500, 8)):
            with self.subTest(status=status):
                FakeGitLab.replies["projects/1"] = (status, {}, {"message": f"{OPAQUE} x"})
                result = self.run_api("projects/1")
                self.assertEqual((result[0], json.loads(result[1])), (code, {"message": "*** x"}))

    def test_error_body_reaches_stdout_only_for_the_requested_call(self):
        FakeGitLab.replies["projects/1/merge_requests"] = (409, {}, {"message": ["Another open merge request"]})
        source = self.tmp / "body.json"
        source.write_text("{}", encoding="utf-8")
        code, out, err = self.run_api("--method", "POST", "--input", str(source), "projects/1/merge_requests")
        self.assertEqual((code, json.loads(out)), (8, {"message": ["Another open merge request"]}))
        self.assertIn("409", err)
        FakeGitLab.replies["user"] = (500, {}, {"message": "boom"})
        self.assertEqual(self.run_api("projects/1/merge_requests")[:2], (8, ""))
        self.assertEqual(self.run_api("--gitlab", script="gh_switch.py")[:2], (8, ""))

    def test_other_bytes_of_the_reply_survive(self):
        raw = bytes(range(256))
        FakeGitLab.replies["projects/1/raw"] = (200, {}, raw)
        session = self.session()
        self.assertEqual(session.request("GET", "projects/1/raw")[2], raw)

    def test_redirect_is_not_followed(self):
        for path in ("user", "projects/1"):
            with self.subTest(path=path):
                FakeGitLab.seen.clear()
                FakeGitLab.replies[path] = (302, {"Location": f"https://localhost:{self.port}/api/v4/elsewhere"}, b"")
                self.assertEqual(self.run_api("projects/1")[0], 8)
                self.assertNotIn(("GET", "/api/v4/elsewhere"), self.paths())
                FakeGitLab.replies["user"] = (200, {}, {"username": USER})

    def test_untrusted_certificate_or_name_gets_no_token(self):
        code, _, err = self.run_api("projects/1", cert=False)
        self.assertEqual(code, 9)
        self.assertIn("not trusted", err)
        self.write_trust(f"{self.project}/ | API=https://127.0.0.1:{self.port}/api/v4\n")
        git(self.project, "remote", "set-url", "origin", "git@127.0.0.1:acme/notes.git")
        self.assertEqual(self.run_api("projects/1")[0], 9)
        self.assertEqual(FakeGitLab.seen, [])

    def test_interrupted_write_is_sent_once_and_reported_as_unknown(self):
        source = self.tmp / "body.json"
        source.write_text("{}", encoding="utf-8")
        for reply, expected in (((200, {}, "drop"), 9), ((502, {}, b"bad gateway"), 8)):
            with self.subTest(code=reply[0]):
                FakeGitLab.seen.clear()
                FakeGitLab.replies["projects/1/issues"] = reply
                code, _, err = self.run_api("--method", "POST", "--input", str(source), "projects/1/issues")
                self.assertEqual(code, expected)
                self.assertIn("the result of this POST is unknown", err)
                self.assertEqual(self.paths().count(("POST", "/api/v4/projects/1/issues")), 1)

    def test_unreachable_host(self):
        self.write_trust(f"{self.project}/ | API=https://localhost:1/api/v4\n")
        code, _, err = self.run_api("--method", "POST", "projects/1")
        self.assertEqual(code, 9)
        self.assertNotIn("unknown", err)


if __name__ == "__main__":
    unittest.main()
