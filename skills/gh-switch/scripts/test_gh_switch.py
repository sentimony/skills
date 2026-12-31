#!/usr/bin/env python3
"""Tests for gh_switch.py against a generated fake gh."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_switch  # noqa: E402

SCRIPT = Path(__file__).resolve().parent / "gh_switch.py"
# No real-token prefix: this file ships in the public package that skills.sh scans.
SYNTH = "SYNTHETIC-NOT-A-TOKEN-7d2a9c4e"

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "Probe",
    "GIT_AUTHOR_EMAIL": "probe@example.com",
    "GIT_COMMITTER_NAME": "Probe",
    "GIT_COMMITTER_EMAIL": "probe@example.com",
}

# Stands in for `ssh -G <alias>`: prints a hostname line, never touches a network.
FAKE_SSH = r'''
import sys
args = sys.argv[1:]
assert args[0] == "-G" and len(args) == 2, args
host = args[1]
if host == "broken-alias":
    sys.exit(255)
names = {"github-alias": "github.com", "github-443": "ssh.github.com", "gitlab-alias": "gitlab.example.com"}
print("user git")
print("hostname " + names.get(host, host))
'''

FAKE_GH = r'''
import json, os, sys
state_path = os.environ["FAKE_GH_STATE"]
with open(state_path) as handle:
    state = json.load(handle)
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args == ["--version"]:
    print("gh version %s (2026-07-02)" % state.get("version", "2.96.0"))
    sys.exit(0)
if args[:2] == ["auth", "status"]:
    if state.get("status_fatal"):
        print("fatal: cannot read config", file=sys.stderr)
        sys.exit(1)
    if state.get("status_garbage"):
        print("not json")
        sys.exit(0)
    entries = [{"host": "github.com", "login": login, "active": login == state.get("active"),
                "state": value, "tokenSource": "keyring", "gitProtocol": "ssh", "scopes": "repo"}
               for login, value in state["accounts"].items()]
    print(json.dumps({"hosts": {"github.com": entries} if entries else {}}))
    sys.exit(0)
if args[:2] == ["auth", "switch"]:
    if state.get("switch_fails"):
        print("switch failed", file=sys.stderr)
        sys.exit(1)
    user = args[args.index("--user") + 1]
    if not state.get("switch_noop"):
        state["active"] = user
    if state.get("fatal_after_switch"):
        state["status_fatal"] = True
    with open(state_path, "w") as handle:
        json.dump(state, handle)
    print("Switched active account for github.com to " + user, file=sys.stderr)
    sys.exit(0)
if args[:2] == ["auth", "token"]:
    print("FAKE-GH-TOKEN-" + args[args.index("--user") + 1])
    sys.exit(0)
if os.environ.get("FAKE_GH_PROBE"):
    with open(os.environ["FAKE_GH_PROBE"], "w") as probe:
        json.dump({"args": args[1:] if args[:1] == ["probe"] else args, "token": os.environ.get("GH_TOKEN"),
                   "host": os.environ.get("GH_HOST"), "prompt": os.environ.get("GH_PROMPT_DISABLED"), "cwd": os.getcwd()}, probe)
    print("probe-out")
    sys.exit(int(os.environ.get("FAKE_GH_PROBE_RC", "0")))
print("unexpected: " + " ".join(args), file=sys.stderr)
sys.exit(1)
'''


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True, env=GIT_ENV).stdout.strip()


class GhSwitchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="evgs-unit-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        fake = self.bin / "gh"
        fake.write_text(f"#!{sys.executable}\n{FAKE_GH}", encoding="utf-8")
        fake.chmod(0o755)
        fake_ssh = self.bin / "ssh"
        fake_ssh.write_text(f"#!{sys.executable}\n{FAKE_SSH}", encoding="utf-8")
        fake_ssh.chmod(0o755)
        self.state = self.tmp / "state.json"
        self.log = self.tmp / "calls.jsonl"
        self.project = self.tmp / "project"
        self.project.mkdir()
        git(self.project, "init", "-q")
        git(self.project, "remote", "add", "origin", "git@github.com:sentimony/demo-app.git")
        self.home = self.tmp / "home"
        (self.home / ".sentimony" / "skills" / "gh-switch").mkdir(parents=True)
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "success"})

    def tearDown(self):
        for call in self.calls():
            if not getattr(self, "allow_token", False):
                self.assertNotEqual(call[:2], ["auth", "token"])
            self.assertNotEqual(call[:2], ["auth", "login"])
            self.assertNotIn("--show-token", call)

    def set_state(self, **state):
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def write_env(self, text, root=None):
        directory = (root or self.project) / ".env"
        directory.mkdir(exist_ok=True)
        (directory / ".env").write_bytes(text.encode("utf-8"))
        return directory / ".env"

    def table(self):
        return self.home / ".sentimony" / "skills" / "gh-switch" / "accounts.md"

    def set_acc(self, login, var="GH_ACC", root=None):
        main = gh_switch.main_checkout(root or self.project)
        with open(self.table(), "a", encoding="utf-8") as handle:
            handle.write(f"{main}/ | {var}={login}\n")
        self.table().chmod(0o600)

    def run_helper(self, *args, cwd=None, env=None, path=None):
        environ = {key: value for key, value in os.environ.items()
                   if key not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_REPO", "GH_HOST")}
        environ.update(PATH=path or f"{self.bin}{os.pathsep}{environ['PATH']}",
                       FAKE_GH_STATE=str(self.state), FAKE_GH_LOG=str(self.log), HOME=str(self.home),
                       GH_CONFIG_DIR=str(self.tmp / "gh-config"))
        environ.update(env or {})
        return subprocess.run([sys.executable, str(SCRIPT), "--cwd", str(cwd or self.project), *args],
                              capture_output=True, text=True, env=environ)

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def switch_calls(self):
        return [call for call in self.calls() if call[:2] == ["auth", "switch"]]

    def active(self):
        return json.loads(self.state.read_text(encoding="utf-8"))["active"]

    def assert_switched(self, result, line="gh-switch: octo-work -> octo-home"):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, line + "\n")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.switch_calls(), [["auth", "switch", "--hostname", "github.com", "--user", "octo-home"]])
        self.assertEqual(self.active(), "octo-home")

    def assert_silent_noop(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.switch_calls(), [])

    # Switching

    def test_switches_wrong_account_and_confirms(self):
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper())
        kinds = [call[:2] for call in self.calls()]
        self.assertEqual(kinds, [["--version"], ["auth", "status"], ["auth", "switch"], ["auth", "status"]])
        status = ["auth", "status", "--hostname", "github.com", "--json", "hosts"]
        self.assertEqual([call for call in self.calls() if call[:2] == ["auth", "status"]], [status, status])

    def test_login_case_follows_gh_spelling(self):
        self.set_acc("Octo-Home")
        self.assert_switched(self.run_helper())

    def test_silent_when_account_already_active(self):
        self.set_state(active="octo-home", accounts={"octo-work": "success", "octo-home": "success"})
        self.set_acc("octo-home")
        self.assert_silent_noop(self.run_helper())

    def test_two_sessions_recheck_shared_account_before_each_command(self):
        self.set_acc("octo-home")
        other = self.sibling("other", "git@github.com:acme/notes.git", acc="octo-work")
        results = [self.run_helper(), self.run_helper(), self.run_helper(cwd=other),
                   self.run_helper(cwd=other), self.run_helper()]
        self.assertEqual([r.returncode for r in results], [0] * 5)
        self.assertEqual([r.stdout for r in results], ["gh-switch: octo-work -> octo-home\n", "",
                         "gh-switch: octo-home -> octo-work\n", "", "gh-switch: octo-work -> octo-home\n"])
        self.assertTrue(all(not r.stderr for r in results))
        self.assertEqual(len(self.switch_calls()), 3)
        self.assertEqual(sum(call[:2] == ["auth", "status"] for call in self.calls()), 8)

    def test_reports_none_when_no_account_was_active(self):
        self.set_state(active=None, accounts={"octo-home": "success"})
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper(), "gh-switch: none -> octo-home")

    def test_failure_of_another_stored_account_is_ignored(self):
        self.set_state(active="octo-work", accounts={"octo-work": "error", "octo-home": "success"})
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper())

    def test_gl_acc_does_not_change_github_switch(self):
        git(self.project, "remote", "add", "gitlab", "git@gitlab.example.test:acme/notes.git")
        self.set_acc("octo-home")
        self.set_acc("octo-lab", "GL_ACC")
        self.write_env(f"GITLAB_TOKEN='{SYNTH}'\n")
        self.assert_switched(self.run_helper())

    # No configuration

    def assert_no_acc(self, result, stream="stdout"):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, gh_switch.NO_ACC + "\n" if stream == "stdout" else "")
        if stream == "stderr":
            self.assertEqual(result.stderr, gh_switch.NO_ACC + "\n")
        self.assertEqual(self.switch_calls(), [])

    def env_text(self, root=None):
        path = (root or self.project) / ".env" / ".env"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def ignore_env(self, root=None):
        ((root or self.project) / ".gitignore").write_text(".env/\n", encoding="utf-8")

    def sibling(self, name, remote, acc=None, env=None):
        repo = self.tmp / name
        repo.mkdir()
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", remote)
        if acc is not None:
            self.set_acc(acc, root=repo)
        if env is not None:
            self.write_env(env, root=repo)
        return repo

    def row(self, login, var="GH_ACC"):
        return gh_switch.format_row(gh_switch.main_checkout(self.project), var, login)

    # Adding a missing GH_ACC

    def test_reports_missing_env_file(self):
        self.assert_no_acc(self.run_helper())

    def test_reports_missing_key(self):
        self.write_env("OTHER=1\n# GH_ACC=commented-out\n")
        self.assert_no_acc(self.run_helper())
        self.assert_no_acc(self.run_helper("--no-switch"), "stderr")

    def test_no_switch_without_prefix_keeps_stdout_empty(self):
        git(self.project, "remote", "set-url", "origin", "git@github.com:sentimony/demo-app.git")
        result = self.run_helper("--no-switch", "--target", "other/repo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("no project config for this target", result.stderr)

    def test_silent_without_key_and_github_remote(self):
        git(self.project, "remote", "set-url", "origin", "git@gitlab.example.test:acme/notes.git")
        self.assert_silent_noop(self.run_helper())
        self.assertEqual(self.calls(), [])

    def test_silent_outside_git_project(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.write_env("GH_ACC=octo-home\n", root=plain)
        self.assert_silent_noop(self.run_helper(cwd=plain))
        self.assertEqual(self.calls(), [])

    def test_silent_for_other_host(self):
        self.set_acc("octo-home")
        self.assert_silent_noop(self.run_helper(env={"GH_HOST": "ghe.example.test"}))
        self.assertEqual(self.calls(), [])

    def test_github_host_is_case_insensitive(self):
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper(env={"GH_HOST": "GitHub.com"}))

    # Configuration errors

    def test_rejects_malformed_values_without_echoing_them(self):
        main = gh_switch.main_checkout(self.project)
        cases = {
            "empty": f"{main}/ | GH_ACC=\n",
            "invalid": f"{main}/ | GH_ACC=bad_login!\n",
            "duplicate": f"{main}/ | GH_ACC=octo-home\n{main}/ | GH_ACC=octo-work\n",
            "export": f"export GH_ACC=octo-home\n",
            "quoted": f'{main}/ | GH_ACC="octo-home"\n',
            "comment": f"{main}/ | GH_ACC=octo-home # work\n",
            "spaced": f"{main}/ | GH_ACC = octo-home\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.log.unlink(missing_ok=True)
                self.table().write_text(text, encoding="utf-8")
                result = self.run_helper()
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.startswith("gh-switch: "))
                self.assertIn("accounts.md line", result.stderr)
                for fragment in ("bad_login!", '"octo-home"', "# work"):
                    self.assertNotIn(fragment, result.stderr)
                self.assertEqual(self.calls(), [])

    def test_unreadable_file_is_an_error(self):
        self.table().write_bytes(b"/x/ | GH_ACC=\xff\xfe\n")
        result = self.run_helper()
        self.assertEqual(result.returncode, 2)
        self.assertIn("accounts.md", result.stderr)
        self.assertEqual(self.calls(), [])
        if os.geteuid() != 0:
            self.table().unlink()
            self.set_acc("octo-home")
            self.table().chmod(0)
            self.addCleanup(self.table().chmod, 0o600)
            self.assertEqual(self.run_helper().returncode, 2)

    def test_accounts_table_as_a_directory_is_an_error(self):
        self.table().mkdir()
        result = self.run_helper()
        self.assertEqual(result.returncode, 2)
        self.assertIn("accounts.md", result.stderr)
        self.assertEqual(self.switch_calls(), [])

    def test_unusable_home_is_an_error_without_a_fallback(self):
        for value in ("", str(self.tmp / "missing")):
            with self.subTest(value=value):
                result = self.run_helper(env={"HOME": value})
                self.assertEqual(result.returncode, 2)
                self.assertIn("HOME", result.stderr)
                self.assertEqual(self.calls(), [])

    def test_error_path_does_not_echo_secrets(self):
        self.write_env(f"DEPLOY_TOKEN={SYNTH}\n")
        main = gh_switch.main_checkout(self.project)
        self.table().write_text(f"{main}/ | GH_ACC=octo-home\n{main}/ | GH_ACC=octo-work\n", encoding="utf-8")
        result = self.run_helper()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(SYNTH, result.stdout + result.stderr)

    def test_secrets_and_substitutions_are_never_executed_or_printed(self):
        self.write_env(f"DEPLOY_TOKEN={SYNTH}\nRELEASE_NOTE=$(touch gs-pwned.txt)\n")
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assert_switched(result)
        self.assertNotIn(SYNTH, result.stdout + result.stderr)
        self.assertFalse((self.project / "gs-pwned.txt").exists())
        self.assertFalse(Path("gs-pwned.txt").exists())

    def test_crlf_line_endings(self):
        main = gh_switch.main_checkout(self.project)
        self.table().write_bytes(f"# note\r\n{main}/ | GH_ACC=octo-home\r\n".encode("utf-8"))
        self.assert_switched(self.run_helper())

    # Project resolution

    def test_nested_cwd_uses_project_root(self):
        self.set_acc("octo-home")
        nested = self.project / "src" / "deep"
        nested.mkdir(parents=True)
        self.assert_switched(self.run_helper(cwd=nested))

    def test_table_row_wins_and_worktree_maps_to_main(self):
        self.set_acc("octo-home")
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        worktree = self.tmp / "project-wt"
        git(self.project, "worktree", "add", "-q", str(worktree))
        self.assert_switched(self.run_helper(cwd=worktree))

    def lock_env(self):
        """Put a directory in place of .env/.env: any attempt to read it stops the helper."""
        (self.project / ".env" / ".env").mkdir(parents=True)
        with self.assertRaises(gh_switch.Stop):
            gh_switch.read_env(self.project)

    def test_no_github_mode_opens_the_env_file(self):
        self.lock_env()
        self.assert_no_acc(self.run_helper())
        self.assert_no_acc(self.run_helper("--no-switch"), "stderr")
        self.assertEqual(self.run_exec("pr", "view", "7").returncode, 0)
        git(self.project, "remote", "add", "gitlab", "git@gitlab.example.test:acme/notes.git")
        self.assert_no_acc(self.run_helper())
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper())

    def test_clear_account_is_added_without_the_env_file_and_the_write_runs(self):
        self.lock_env()
        git(self.project, "remote", "set-url", "origin", "git@github.com:octo-home/demo-app.git")
        self.sibling("site", "git@github.com:octo-home/site.git", acc="octo-home")
        result = self.run_exec("pr", "edit", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.row("octo-home"), result.stderr)
        self.assertEqual(json.loads(self.probe.read_text(encoding="utf-8"))["token"], "FAKE-GH-TOKEN-octo-home")

    def test_unreadable_remotes_stop_the_github_check(self):
        real_run = gh_switch.run
        failures = (
            subprocess.TimeoutExpired(["git"], 1),
            OSError("git missing"),
            subprocess.CompletedProcess(["git"], 128, "", "fatal"),
        )
        for failure in failures:
            def fake_run(argv, failure=failure):
                if "remote" not in argv:
                    return real_run(argv)
                if isinstance(failure, BaseException):
                    raise failure
                return failure
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch.object(gh_switch, "run", fake_run), \
                    self.assertRaises(gh_switch.Stop) as caught:
                gh_switch.ensure(self.project, None, {"HOME": str(self.home)}, switch=False)
            self.assertEqual((caught.exception.code, str(caught.exception)),
                             (gh_switch.STATE, "could not read the Git remotes"))
        self.assertEqual(self.switch_calls(), [])

    def test_invalid_table_stops_with_the_line_number(self):
        self.table().write_text("garbage\n")
        result = self.run_helper()
        self.assertEqual(result.returncode, 2)
        self.assertIn("accounts.md line 1", result.stderr)
        self.assertEqual(self.switch_calls(), [])

    def test_symlinked_table_is_refused(self):
        real = self.tmp / "elsewhere.md"
        real.write_text(f"{self.project}/ | GH_ACC=octo-home\n")
        self.table().symlink_to(real)
        result = self.run_helper()
        self.assertEqual(result.returncode, 2)
        self.assertIn("accounts.md", result.stderr)

    def test_clone_behind_symlink_ignores_outer_workspace(self):
        outer = self.tmp / "workspace"
        (outer / "repositories").mkdir(parents=True)
        git(outer, "init", "-q")
        self.set_acc("octo-work", root=outer)
        link = outer / "repositories" / "demo"
        link.symlink_to(self.project)
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper(cwd=link))

    # Explicit targets

    def test_matching_target_switches(self):
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper("--target", "Sentimony/Demo-App"))

    def test_matching_gh_repo_with_host_prefix_switches(self):
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper(env={"GH_REPO": "github.com/sentimony/demo-app"}))

    def test_remote_transports(self):
        for url in ("http://github.com/team/app", "ssh://git@github.com:22/team/app.git",
                    "ssh://git@ssh.github.com:443/team/app", "https://github.com:443/team/app",
                    "git@ssh.github.com:team/app.git", "git+ssh://git@github.com/team/app.git",
                    "git+https://github.com/team/app.git", "git@github.com:/team/app.git",
                    "ssh://git@github.com//team/app.git", "https://www.github.com/team/app.git",
                    "git@github.com://team/app", "ssh://git@github.com///team/app.git///",
                    "https://github.com/%74eam/app.git?x=1#ref"):
            with self.subTest(url=url):
                git(self.project, "remote", "set-url", "origin", url)
                self.assertEqual(gh_switch.project_repos(self.project), {"team/app"})

    def test_ambiguous_github_remote_blocks_writes_and_inference(self):
        git(self.project, "remote", "set-url", "origin", "git@github.com:octo-home/app.git")
        git(self.project, "remote", "add", "upstream", "file://github.com/team/app")
        read = ("pr", "list")
        write = ("pr", "merge", "7")
        self.assertEqual(self.exec_probe(read)[0], 0)
        self.assertFalse(self.table().exists())
        code, seen, err = self.exec_probe((*write, "-R", "octo-home/app"))
        self.assertEqual((code, seen and seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"), err)
        self.assertFalse(self.table().exists())
        self.set_acc("octo-home")
        for url in ("file://github.com/team/app", "ftp://github.com/team/app",
                    "github.com/team:app", "github.com://team/app"):
            with self.subTest(url=url):
                git(self.project, "remote", "set-url", "upstream", url)
                self.assertEqual(self.exec_probe(write)[:2], (2, None))
        self.assertEqual(self.exec_probe(write, "--account", "octo-home")[0], 0)
        self.assertEqual(self.exec_probe(read)[0], 0)
        code, seen, err = self.exec_probe((*read, "-R", "octo-home/app"))
        self.assertEqual((code, seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"), err)
        self.assertIn("unrecognized GitHub remote", self.exec_probe((*read, "-R", "other/app"))[2])
        git(self.project, "remote", "set-url", "upstream", "git@git.example.com:mirrors/github.com/acme/app.git")
        self.assertEqual(self.exec_probe(write)[0], 0)

    def test_ssh_endpoint_alias(self):
        git(self.project, "remote", "set-url", "origin", "git@github-443:sentimony/demo-app.git")
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper("--target", "sentimony/demo-app"))

    def test_address_whitespace(self):
        self.set_acc("octo-home")
        for args in (("pr", "merge", "7", "-R", "https://github.com/other/repo?x= y"),
                     ("pr", "merge", "https://github.com/other/repo/pull/7?x= y")):
            with self.subTest(args=args):
                self.assertEqual(self.exec_probe(args)[:2], (2, None))

    def test_option_values(self):
        self.set_acc("octo-home")
        for args in (("pr", "merge", "7", "-Rsentimony/demo-app"),
                     ("secret", "set", "X", "-Rsentimony/demo-app")):
            self.assertEqual(self.exec_probe(args)[0], 0)
        self.assertIsNotNone(gh_switch.write_targets(["pr", "merge", "7", "-Rpallets/flask"]))
        self.assertIsNone(gh_switch.write_targets(["secret", "set", "X", "-oRED"]))
        self.assertIsNone(gh_switch.write_targets(["issue", "create", "-pRoadmap"]))
        self.assertEqual(self.exec_probe(("repo", "create", "app", "--source", "./a/b"),
                                         "--account", "octo-home")[0], 0)

    def test_https_remote_matches(self):
        git(self.project, "remote", "set-url", "origin", "https://github.com/sentimony/demo-app.git")
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper("--target", "sentimony/demo-app"))

    def test_ssh_alias_resolving_to_github_matches(self):
        git(self.project, "remote", "set-url", "origin", "git@github-alias:sentimony/demo-app.git")
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper("--target", "sentimony/demo-app"))

    def test_ssh_alias_resolving_elsewhere_or_failing_does_not_match(self):
        self.set_acc("octo-home")
        for url in ("git@gitlab-alias:sentimony/demo-app.git",
                    "ssh://git@gitlab-alias/sentimony/demo-app.git"):
            with self.subTest(url):
                git(self.project, "remote", "set-url", "origin", url)
                result = self.run_helper("--target", "sentimony/demo-app")
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "gh-switch: no project config for this target; account unchanged\n")
                self.assertEqual(self.calls(), [])

    def test_unresolved_alias_is_diagnosed_without_trusting_it(self):
        self.set_acc("octo-home")
        for alias in ("broken-alias", "undefined-alias"):
            with self.subTest(alias):
                git(self.project, "remote", "set-url", "origin", f"git@{alias}:sentimony/demo-app.git")
                result = self.run_helper("--target", "sentimony/demo-app")
                self.assertEqual(result.returncode, 0)
                self.assertTrue(result.stdout.startswith(
                    "gh-switch: no project config for this target; account unchanged (SSH alias "
                    + alias + " did not resolve"), result.stdout)
                self.assertIn("ssh -G", result.stdout)
                self.assertIn("Include and Match", result.stdout)
                self.assertEqual(self.calls(), [])

    def test_resolved_alias_and_real_hosts_get_no_alias_diagnostic(self):
        self.set_acc("octo-home")
        for url in ("git@gitlab-alias:sentimony/demo-app.git", "git@gitlab.com:sentimony/demo-app.git",
                    "https://broken-alias/sentimony/demo-app.git"):
            with self.subTest(url):
                git(self.project, "remote", "set-url", "origin", url)
                result = self.run_helper("--target", "sentimony/demo-app")
                self.assertEqual(result.stdout, "gh-switch: no project config for this target; account unchanged\n")

    def test_alias_no_switch_prints_prefix_and_never_switches(self):
        git(self.project, "remote", "set-url", "origin", "git@github-alias:sentimony/demo-app.git")
        self.set_acc("octo-work")
        result = self.run_helper("--target", "sentimony/demo-app", "--no-switch")
        self.assertEqual(result.returncode, 0)
        self.assertIn('GH_TOKEN="$(gh auth token --hostname github.com --user octo-work)"', result.stdout)
        self.assertEqual(self.switch_calls(), [])

    def test_alias_in_a_worktree_matches_the_target(self):
        git(self.project, "remote", "set-url", "origin", "git@github-alias:sentimony/demo-app.git")
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        worktree = self.tmp / "alias-wt"
        git(self.project, "worktree", "add", "-q", str(worktree))
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper("--target", "sentimony/demo-app", cwd=worktree))

    def test_ssh_failures_resolve_to_none(self):
        for failure in (OSError("no ssh"), subprocess.TimeoutExpired("ssh", 60)):
            with self.subTest(failure), mock.patch.object(gh_switch, "run", side_effect=failure):
                self.assertIsNone(gh_switch.resolve_ssh_host(f"alias-{type(failure).__name__}"))
        self.assertIsNone(gh_switch.resolve_ssh_host("-oProxyCommand=x"))

    def test_https_alias_form_is_never_resolved(self):
        git(self.project, "remote", "set-url", "origin", "https://github-alias/sentimony/demo-app.git")
        self.set_acc("octo-home")
        result = self.run_helper("--target", "sentimony/demo-app")
        self.assertEqual(result.stdout, "gh-switch: no project config for this target; account unchanged\n")

    def test_lookalike_remote_host_does_not_match(self):
        self.set_acc("octo-home")
        for url in ("https://notgithub.com/sentimony/demo-app.git",
                    "git@github.com.evil.example:sentimony/demo-app.git",
                    "https://evil.example/github.com/sentimony/demo-app.git"):
            with self.subTest(url):
                git(self.project, "remote", "set-url", "origin", url)
                result = self.run_helper("--target", "sentimony/demo-app")
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "gh-switch: no project config for this target; account unchanged\n")
                self.assertEqual(self.calls(), [])

    def test_foreign_target_does_not_switch(self):
        self.set_acc("octo-home")
        for kwargs in ({"args": ("--target", "other/repo")}, {"env": {"GH_REPO": "other/repo"}}):
            with self.subTest(kwargs):
                result = self.run_helper(*kwargs.get("args", ()), env=kwargs.get("env"))
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "gh-switch: no project config for this target; account unchanged\n")
                self.assertEqual(self.calls(), [])

    # No-switch mode

    def test_no_switch_prints_prefix_and_never_switches(self):
        self.set_acc("octo-home")
        for active in ("octo-work", "octo-home"):
            with self.subTest(active):
                self.set_state(active=active, accounts={"octo-work": "success", "octo-home": "success"})
                result = self.run_helper("--no-switch")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, 'GH_TOKEN="$(gh auth token --hostname github.com --user '
                                                'octo-home)"\n')
                self.assertEqual(result.stderr, 'gh-switch: prefix the command with GH_TOKEN="$(gh auth token '
                                                '--hostname github.com --user octo-home)"; account unchanged\n')
                self.assertEqual(self.switch_calls(), [])
                self.assertEqual(self.active(), active)

    # Exec mode: gh runs inside the helper, arguments untouched

    def run_exec(self, *gh_args, rc="0", cwd=None):
        self.allow_token = True
        self.probe = self.tmp / "probe.json"
        return self.run_helper("--no-switch", "--exec", "--", "gh", *gh_args, cwd=cwd,
                               env={"FAKE_GH_PROBE": str(self.probe), "FAKE_GH_PROBE_RC": rc})

    def test_exec_passes_awkward_arguments_through_unparsed(self):
        self.set_acc("octo-home")
        awkward = ["pr", "edit", "7", "--title", "Fix 'quoted' title with spaces", "--jq",
                   '.[] | select(.a == "$HOME") | $(echo pwned); echo pwned', "*", ""]
        result = self.run_exec(*awkward)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "probe-out\n")
        seen = json.loads(self.probe.read_text(encoding="utf-8"))
        self.assertEqual(seen["args"], awkward)
        self.assertEqual(seen["token"], "FAKE-GH-TOKEN-octo-home")
        self.assertEqual(self.switch_calls(), [])
        self.assertNotIn("FAKE-GH-TOKEN", result.stdout + result.stderr)

    def test_exec_takes_the_repository_from_the_gh_arguments(self):
        self.set_acc("octo-home")
        for gh_args in (("pr", "view", "-R", "other/repo"), ("pr", "view", "--repo=other/repo"),
                        ("pr", "-Rother/repo", "view", "7")):
            with self.subTest(gh_args):
                result = self.run_exec(*gh_args)
                self.assertEqual(result.returncode, 0, result.stderr)
                seen = json.loads(self.probe.read_text(encoding="utf-8"))
                self.assertIsNone(seen["token"])
                self.assertIn("no project config for this target", result.stderr)

    def test_exec_ignores_a_body_value_that_starts_with_r(self):
        self.set_acc("octo-home")
        result = self.run_exec("pr", "comment", "5", "--body", "-Rough draft")
        self.assertEqual(result.returncode, 0, result.stderr)
        seen = json.loads(self.probe.read_text(encoding="utf-8"))
        self.assertEqual(seen["token"], "FAKE-GH-TOKEN-octo-home")

    def test_text_values_are_not_write_targets(self):
        self.set_acc("octo-home")
        for args in (("pr", "edit", "7", "--body", "-R see docs/x"),
                     ("pr", "edit", "7", "--title", "-Rx/y"),
                     ("issue", "comment", "7", "-b", "CI failed, https://ci.example.test/run/1 has the log"),
                     ("pr", "comment", "7", "--body=-wip"),
                     ("pr", "comment", "7", "--body", "--hostname=ghe.test"),
                     ("release", "create", "v1", "--notes", "https://example.test/changelog"),
                     ("release", "edit", "v1", "-n", "https://example.test/changelog", "-tRx/y"),
                     ("pr", "comment", "7", "-bRx/y"), ("issue", "create", "-tRx/y", "-b=-Rx/y"),
                     ("issue", "create", "--title", "Fix", "--body", "https://github.com/other/repo/issues/1")):
            with self.subTest(args=args):
                code, seen, err = self.exec_probe(args)
                self.assertEqual((code, seen and seen["args"]), (0, list(args)), err)
                self.assertEqual(self.exec_probe((*args, "-R", "other/repo"))[:2], (2, None))

    def test_list_alias_reads_do_not_require_an_account(self):
        self.lock_env()
        for group in ("pr", "issue", "repo", "run", "release", "label", "secret", "workflow"):
            with self.subTest(group=group):
                self.assertEqual(self.exec_probe((group, "ls"))[0], 0)
        self.assertFalse(self.table().exists())
        self.assertEqual(self.exec_probe(("pr", "unknown"))[:2], (2, None))

    def test_known_write_target_does_not_depend_on_an_unrelated_remote(self):
        self.lock_env()
        git(self.project, "remote", "add", "upstream", "file://github.com/team/app")
        self.set_acc("octo-home")
        args = ("pr", "merge", "7")
        for selector in (("-R", "sentimony/demo-app"), ("--repo=sentimony/demo-app",)):
            code, seen, err = self.exec_probe((*args, *selector))
            self.assertEqual((code, seen and seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"), err)
        self.assertEqual(self.exec_probe(args)[:2], (2, None))
        self.assertEqual(self.exec_probe((*args, "-R", "team/app"))[:2], (2, None))
        self.assertEqual(self.exec_probe(("pr", "edit", "7", "-b", "-Rsentimony/demo-app"))[:2], (2, None))

    def test_exec_rejects_a_target_that_differs_from_the_named_repository(self):
        self.set_acc("octo-home")
        result = self.run_helper("--no-switch", "--target", "a/b", "--exec", "--", "gh", "pr", "view", "-R", "c/d")
        self.assertEqual(result.returncode, 2)
        self.assertIn("differs", result.stderr)

    def test_exec_returns_the_exit_code_of_gh(self):
        self.set_acc("octo-home")
        result = self.run_exec("pr", "edit", "7", rc="4")
        self.assertEqual(result.returncode, 4)
        self.assertIn("gh-switch: running gh as octo-home", result.stderr)
        self.assertNotIn("prefix the command", result.stderr)

    def test_exec_without_a_row_runs_gh_as_is_without_a_token(self):
        result = self.run_exec("pr", "view", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        seen = json.loads(self.probe.read_text(encoding="utf-8"))
        self.assertEqual((seen["args"], seen["token"]), (["pr", "view", "7"], None))
        self.assertIn("no GH_ACC", result.stderr)

    def test_exec_stops_before_gh_when_the_check_fails(self):
        self.set_acc("octo-missing")
        result = self.run_exec("pr", "view", "7")
        self.assertEqual(result.returncode, 3)
        self.assertFalse(self.probe.exists())

    def test_exec_stops_when_the_token_cannot_be_read(self):
        self.set_acc("octo-home")
        gh = self.bin / "gh"
        gh.write_text(gh.read_text(encoding="utf-8").replace(
            'if args[:2] == ["auth", "token"]:', 'if args[:2] == ["auth", "token"]:\n    sys.exit(1)'),
            encoding="utf-8")
        result = self.run_exec("pr", "view", "7")
        self.assertEqual(result.returncode, 5)
        self.assertFalse(self.probe.exists())

    def test_no_switch_names_a_clone_without_a_github_remote(self):
        git(self.project, "remote", "set-url", "origin", "git@gitlab.example.test:acme/notes.git")
        result = self.run_helper("--no-switch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, f"gh-switch: no github.com remote in {self.project}; nothing to check "
                                        "(GitLab: use gitlab_api.py)\n")
        self.assertEqual(self.calls(), [])
        # Without --no-switch the helper stays silent, as before.
        self.assert_silent_noop(self.run_helper())

    def test_write_detection(self):
        for args in (["pr", "edit", "7"], ["pr", "ready", "7", "--undo"], ["pr", "merge", "7", "-R", "o/r"],
                     ["pr", "-R", "o/r", "merge", "7"], ["pr", "--repo", "o/r", "edit", "7"],
                     ["api", "-X", "PATCH", "repos/o/r"], ["api", "--method", "delete", "x"],
                     ["api", "-XPOST", "x"], ["api", "--method=PUT", "x"],
                     ["api", "repos/o/r", "-f", "body=hi"], ["api", "repos/o/r", "-F", "n=1"],
                     ["api", "repos/o/r", "--field", "n=1"], ["api", "repos/o/r", "--raw-field=a=b"],
                     ["api", "repos/o/r", "--input", "body.json"], ["api", "repos/o/r", "-fbody=hi"],
                     ["api", "-X", "GET", "x", "-f", "a=b", "-X", "POST"],
                     ["pr", "create", "--title", "t"], ["pr", "close", "7"], ["pr", "comment", "7", "-b", "x"],
                     ["pr", "review", "7", "--approve"], ["issue", "create", "-R", "o/r"], ["issue", "edit", "1"],
                     ["issue", "comment", "1"], ["pr", "update-branch", "7"], ["pr", "lock", "7"], ["issue", "pin", "1"],
                     ["issue", "develop", "1"], ["issue", "unpin", "1"], ["pr", "unlock", "7"], ["release", "create", "v1"],
                     ["release", "upload", "v1", "f"], ["release", "delete-asset", "v1", "f"], ["pr", "new"],
                     ["pr", "revert", "7"], ["repo", "delete", "o/r"], ["label", "create", "x"], ["secret", "set", "X"],
                     ["workflow", "run", "x"], ["run", "rerun", "1"], ["auth", "token"], ["some-extension", "view"],
                     ["co", "7"], ["event", "listen"],
                     ["pr", "--body", "view", "merge", "7"], ["api", "x", "--input", "--method=GET"],
                     ["api", "x", "-iXPATCH"], ["api", "x", "-H", "-XGET", "-f", "a=b"], ["api", "-X", "x"]):
            with self.subTest(args):
                self.assertTrue(gh_switch.is_write_command(args))
        for args in (["pr", "view", "7"], ["api", "repos/o/r"], ["api", "-X", "GET", "x"], ["issue", "view", "1"], ["release", "list"], ["pr", "list"],
                     ["api", "x", "-X", "GET", "-f", "q=1"], ["api", "x", "--method=get", "--field=q=1"],
                     ["api", "x", "--jq", ".id"], ["api", "-XGET", "x", "--input", "q.json"],
                     ["api", "x", "-q", "-XPOST"], ["api", "-X", "HEAD", "x"], ["search", "issues", "x"], ["status"],
                     ["run", "view", "1"], ["repo", "view", "o/r"], ["--version"], ["pr", "-R", "o/r", "view", "7"],
                     ["pr"], []):
            with self.subTest(args):
                self.assertFalse(gh_switch.is_write_command(args))

    def test_unclear_account_stops_only_a_write_command(self):
        self.lock_env()
        for extra in (("--no-switch", "--write"), ("--no-switch", "--exec", "--", "gh", "pr", "edit", "7"),
                      ("--no-switch", "--exec", "--", "gh", "label", "create", "x"),
                      ("--no-switch", "--exec", "--", "gh", "pr", "merge", "7"),
                      ("--no-switch", "--exec", "--", "gh", "api", "-X", "PATCH", "repos/sentimony/demo-app"),
                      ("--no-switch", "--exec", "--", "gh", "api", "-X", "PATCH", "repos/{owner}/{repo}")):
            with self.subTest(extra):
                result = self.run_helper(*extra)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(self.row("<login>"), result.stderr)
        self.assertEqual([call for call in self.calls() if call[0] in ("pr", "api") or call[:2] == ["auth", "switch"]], [])
        self.assertFalse(self.table().exists())
        result = self.run_exec("pr", "view", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.probe.exists())

    def test_write_that_no_account_was_checked_for_never_runs(self):
        self.set_acc("octo-home")
        plain = self.tmp / "plain"
        plain.mkdir()
        bare = self.sibling("lab", "git@gitlab.example.test:acme/lab.git")
        cases = (("target", self.project, ("pr", "merge", "7", "-R", "other/repo"), {}),
                 ("target after a short flag", self.project, ("pr", "merge", "7", "-m", "-R", "other/repo"), {}),
                 ("joined target", self.project, ("pr", "merge", "7", "-sR", "other/repo"), {}),
                 ("value of a short flag", self.project,
                  ("issue", "comment", "7", "-R", "other/repo", "-b", "-Rsentimony/demo-app"), {}),
                 ("value of an unknown flag", self.project,
                  ("release", "create", "v1", "-R", "other/repo", "-n", "-Rsentimony/demo-app"), {}),
                 ("terminator as a value", self.project,
                  ("issue", "comment", "7", "-b", "--", "-R", "other/repo"), {}),
                 ("long flag as a value", self.project,
                  ("issue", "comment", "7", "-b", "--body", "-R", "other/repo"), {}),
                 ("flag as a value of -R", self.project, ("issue", "comment", "7", "-b", "-R", "-Rother/repo"), {}),
                 ("ssh address", self.project, ("pr", "merge", "7", "-R", "git@github.com:other/repo.git"), {}),
                 ("capital R in the owner", self.project, ("pr", "merge", "7", "-RfooRsentimony/demo-app"), {}),
                 ("first target", self.project, ("pr", "merge", "7", "-R", "other/repo", "-R", "sentimony/demo-app"), {}),
                 ("last target", self.project, ("pr", "merge", "7", "-R", "sentimony/demo-app", "-R", "other/repo"), {}),
                 ("other host in the target", self.project, ("pr", "merge", "7", "-R", "ghe.test/sentimony/demo-app"), {}),
                 ("GH_REPO", self.project, ("pr", "merge", "7"), {"GH_REPO": "other/repo"}),
                 ("GH_HOST", self.project, ("pr", "merge", "7"), {"GH_HOST": "ghe.example.test"}),
                 ("--hostname", self.project, ("api", "-X", "PATCH", "x", "--hostname", "ghe.example.test"), {}),
                 ("no github remote", bare, ("pr", "merge", "7"), {}),
                 ("no project", plain, ("pr", "merge", "7"), {}))
        for name, cwd, gh_args, extra in cases:
            for token in ({}, {"GH_TOKEN": SYNTH}):
                with self.subTest(case=name, override=bool(token)):
                    probe = self.tmp / "never.json"
                    result = self.run_helper("--no-switch", "--exec", "--", "gh", *gh_args, cwd=cwd,
                                             env={"FAKE_GH_PROBE": str(probe), **extra, **token})
                    self.assertIn(result.returncode, (2, 4) if token else (2,), result.stderr)
                    self.assertFalse(probe.exists())
                    self.assertNotIn(SYNTH, result.stderr)
        for cwd, args in ((self.project, ("--target", "other/repo")), (bare, ()), (plain, ())):
            self.assertEqual(self.run_helper("--no-switch", "--write", *args, cwd=cwd).returncode, 2)
            self.assertEqual(self.run_helper("--no-switch", *args, cwd=cwd).returncode, 0)

    # Writes: each names its repository in another way. "own" is a remote of the project, "other" is not.
    REPOSITORY_FORMS = (
        ("pr", "merge", "7", "-R", "{}"), ("pr", "-R", "{}", "merge", "7"), ("pr", "merge", "7", "--repo={}"),
        ("issue", "comment", "https://github.com/{}/issues/7", "-b", "x"), ("pr", "merge", "https://github.com/{}/pull/7"),
        ("pr", "close", "HTTPS://WWW.GitHub.com/{}/pull/7/files?a=b#c"), ("issue", "close", "{}#7"),
        ("issue", "edit", "1", "https://github.com/{}/issues/2", "--title", "x"),
        ("issue", "edit", "1", "--parent=https://github.com/{}/issues/2"), ("issue", "edit", "1", "--add-sub-issue", "2,{}#3"),
        ("issue", "edit", "1", "--add-sub-issue=2,https://github.com/{}/issues/3"), ("pr", "merge", "7", "-R", "git@github.com:{}.git"),
        ("api", "-X", "PATCH", "repos/{}"), ("api", "/repos/{}/issues/7/comments", "-f", "body=x"),
        ("api", "-XDELETE", "https://api.github.com/repos/{}/git/refs/heads%2Fx"), ("api", "repos/{}/labels?a=b", "--input", "f"),
        ("api", "repos/{}/issues", "-f", "title=x"), ("api", "-X", "PATCH", "repos/{}/issues/7"),
        ("api", "-X", "DELETE", "repos/{}/issues/7/labels/a%20b"), ("api", "-X", "PATCH", "repos/{}/issues/comments/9"),
        ("api", "-X", "PUT", "repos/{}/pulls/7/merge"), ("api", "repos/{}/pulls/7/comments/9/replies", "-f", "body=x"),
        ("api", "-X", "PUT", "repos/{}/contents/docs/a.md", "--input", "f"), ("api", "repos/{}/releases", "-f", "tag_name=x"),
        ("label", "create", "x", "-R", "{}"), ("workflow", "run", "ci.yml", "-R", "{}"), ("run", "rerun", "1", "-R", "{}"),
        ("release", "delete-asset", "v1", "f", "-R", "{}"), ("cache", "delete", "1", "-R", "{}"),
        ("secret", "set", "X", "-R", "{}"), ("variable", "delete", "X", "-R", "{}"),
    )
    # Writes whose repository or owner the arguments do not tell the helper.
    UNTOLD = (
        ("repo", "delete", "{}", "--yes"), ("repo", "archive", "{}"), ("repo", "edit"), ("repo", "rename", "x"),
        ("api", "-X", "DELETE", "repos/{}"), ("api", "/repos/{}/", "-XPATCH", "--method=delete"),
        ("api", "-X", "DELETE", "repos/{owner}/{repo}"),
        ("repo", "create", "x"), ("repo", "fork", "{}"), ("repo", "sync", "{}"), ("repo", "set-default", "{}"),
        ("issue", "transfer", "7", "{}"), ("issue", "develop", "7", "--branch-repo", "{}"), ("label", "clone", "{}"),
        ("secret", "set", "X", "--org", "acme"), ("secret", "set", "X", "-uf", "x"), ("variable", "set", "X", "-oacme"),
        ("project", "item-add", "1", "--owner", "acme"), ("gist", "create", "f"), ("gist", "delete", "1"),
        ("api", "graphql", "-f", "query=x"), ("api", "orgs/acme/repos", "-f", "name=x"), ("api", "user/repos", "-f", "name=x"),
        ("api", "-X", "PATCH", "repos/{}/../../other/x"), ("api", "-X", "PATCH", "repos/{}/%2e%2e/x"),
        ("api", "-X", "PATCH", "repos/{}", "repos/other/x"),
        ("api", "repos/{}/forks", "-f", "organization=acme"), ("api", "repos/{}/transfer", "-f", "new_owner=acme"),
        ("api", "repos/{}/generate", "-f", "owner=acme"), ("api", "-X", "PUT", "repos/{}/pulls/7/update-branch"),
        ("pr", "update-branch", "7"), ("api", "-X", "DELETE", "repositories/1"),
        ("api", "-X", "PUT", "repos/{}/pulls/7/update%2Dbranch"), ("api", "-X", "POST", "repos/{}/%66orks"),
        ("api", "repos/{}/issues/7/sub_issues", "-F", "sub_issue_id=1"), ("api", "-XDELETE", "repos/{}/issues/7/sub_issue"),
        ("api", "-X", "PATCH", "repos/{}/issues/7/sub_issues/priority"), ("api", "repos/{}/issues/7/new-relation", "-f", "a=b"),
        ("api", "repos/{}/issues/7/dependencies/blocked_by", "-F", "issue_id=1"), ("api", "repos/{}//issues", "-f", "a=b"),
        ("api", "repos/{}//forks", "-f", "a=b"), ("api", "//repos/{}", "-f", "a=b"),
        ("api", "repos/{}/pulls/7/codespaces", "-f", "a=b"), ("api", "-X", "PATCH", "repos/{}/issues/%252e"), ("issue", "edit", "7", "--add-project", "Roadmap"),
        ("pr", "edit", "7", "--remove-project=Roadmap"), ("issue", "create", "-t", "x", "-pRoadmap"),
        ("pr", "create", "--project", "Roadmap"), ("auth", "logout"),
    )
    # No built-in command: an alias or an extension can stand behind it, also inside a built-in group.
    NOT_BUILT_IN = (
        ("some-alias", "7"), ("some-extension", "pr", "merge"), ("co", "7"), ("copilot",), ("extension", "exec", "x"),
        ("reference", "mine"),
        ("pr", "future-verb", "7"), ("issue", "mine"), ("search", "mine"), ("repo", "autolink", "mine"),
        ("issue", "-R", "sentimony/demo-app", "mine"), ("repo", "autolink", "-R", "sentimony/demo-app", "mine"),
        ("pr", "--unknown", "view", "merge", "7"), ("pr", "--", "mine"), ("issue", "", "mine"), ("--help", "mine"),
        ("--version", "mine"), ("repo autolink", "list"),
    )

    def exec_probe(self, gh_args, *options, env=None):
        """Run --exec; return (exit code, what the fake gh saw or None, stderr)."""
        self.allow_token = True
        probe = self.tmp / "form.json"
        probe.unlink(missing_ok=True)
        result = self.run_helper("--no-switch", *options, "--exec", "--", "gh", *gh_args,
                                 env={"FAKE_GH_PROBE": str(probe), **(env or {})})
        seen = json.loads(probe.read_text(encoding="utf-8")) if probe.exists() else None
        return result.returncode, seen, result.stderr

    @staticmethod
    def form(gh_args, repo):
        return tuple(arg.replace("{}", repo) for arg in gh_args)

    def test_write_runs_only_for_a_repository_of_the_project(self):
        self.set_acc("octo-home")
        for gh_args in self.REPOSITORY_FORMS:
            with self.subTest(gh_args):
                code, seen, err = self.exec_probe(self.form(gh_args, "Sentimony/demo-app"))
                self.assertEqual((code, seen and seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"), err)
                self.assertEqual(seen["prompt"], "1")
                code, seen, err = self.exec_probe(self.form(gh_args, "other/repo"))
                self.assertEqual((code, seen), (2, None))
                self.assertIn("--account <login>", err)

    def test_write_with_an_untold_target_needs_the_named_account(self):
        self.set_acc("octo-home")
        for gh_args in self.UNTOLD:
            with self.subTest(gh_args):
                gh_args = self.form(gh_args, "sentimony/demo-app")
                code, seen, err = self.exec_probe(gh_args)
                self.assertEqual((code, seen), (2, None))
                self.assertIn("--account <login>", err)
                code, seen, err = self.exec_probe(gh_args, "--account", "octo-work")
                self.assertEqual((code, seen and seen["token"]), (0, "FAKE-GH-TOKEN-octo-work"), err)

    def test_only_a_built_in_command_runs(self):
        self.set_acc("octo-home")
        for gh_args in self.NOT_BUILT_IN:
            for options in ((), ("--account", "octo-home")):
                with self.subTest(gh_args, options=options):
                    code, seen, err = self.exec_probe(gh_args, *options)
                    self.assertEqual((code, seen), (2, None))
                    self.assertIn("no built-in command", err)
        for gh_args in (("repo", "autolink", "list"), ("repo", "deploy-key", "ls"), ("codespace", "ports", "-c", "x"),
                        ("gist", "create", "f"), ("extension", "install", "o/gh-x"), ("search", "issues", "mine"),
                        ("alias", "list"), ("api", "-X", "POST", "x"), ("issue",)):
            with self.subTest(gh_args):
                self.assertEqual(self.exec_probe(gh_args, "--account", "octo-home")[0], 0)

    def test_newer_command_needs_the_gh_version_that_has_it(self):
        self.set_acc("octo-home")
        accounts = {"octo-work": "success", "octo-home": "success"}
        for version, expected in (("2.81.0", 2), ("2.106.0", 2), ("2.106.1", 0), ("2.200.0", 0)):
            self.set_state(active="octo-work", accounts=accounts, version=version)
            for gh_args in (("repo", "read-file", "README.md"), ("pr", "revert", "7"), ("skill", "publish")):
                for options in ((), ("--account", "octo-home")):
                    if gh_args[0] == "skill" and not options:
                        continue  # a write whose repository is not told needs --account in any version
                    with self.subTest(gh_args, version=version, options=options):
                        self.assertEqual(self.exec_probe(gh_args, *options)[0], expected)
            self.assertEqual(self.exec_probe(("pr", "view", "7"))[0], 0)

    def test_every_listed_read_and_write_is_a_built_in_command(self):
        for table in (gh_switch.READS, gh_switch.WRITES):
            for group, names in table.items():
                for name in ("",) if names == "*" else names.split():
                    with self.subTest(group, name=name):
                        self.assertTrue(gh_switch.is_built_in([group, name] if name else [group], (2, 106, 1)))

    def test_saved_default_repository_counts_for_a_write(self):
        self.set_acc("octo-home")
        for value, expected in (("base", 0), ("sentimony/demo-app", 0), ("upstream/demo-app", 2)):
            with self.subTest(value):
                git(self.project, "config", "remote.origin.gh-resolved", value)
                self.assertEqual(self.exec_probe(("pr", "create", "--title", "x"))[0], expected)
                self.assertEqual(self.exec_probe(("pr", "create", "-R", "sentimony/demo-app"))[0], 0)
                self.assertEqual(self.exec_probe(("pr", "list"))[0], 0)

    def test_remote_with_undecodable_bytes_does_not_break_the_check(self):
        self.set_acc("octo-home")
        with open(self.project / ".git" / "config", "ab") as config:
            config.write(b'[remote "odd"]\n\turl = https://gitlab.example.test/acme/\xff.git\n')
        for gh_args in (("pr", "view", "7"), ("pr", "merge", "7")):
            code, seen, err = self.exec_probe(gh_args)
            self.assertEqual((code, seen and seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"), err)

    def test_unreadable_saved_default_stops_a_write(self):
        for code, expected in ((0, []), (1, []), (128, None)):
            done = subprocess.CompletedProcess(["git"], code, "", "")
            with self.subTest(code), mock.patch.object(gh_switch, "run", return_value=done):
                if expected is None:
                    with self.assertRaises(gh_switch.Stop) as caught:
                        gh_switch.default_repos(self.project)
                    self.assertEqual(caught.exception.code, gh_switch.STATE)
                else:
                    self.assertEqual(gh_switch.default_repos(self.project), expected)

    def test_command_that_prints_a_token_never_runs(self):
        self.set_acc("octo-home")
        for gh_args in (("auth", "token"), ("auth", "status", "--show-token"), ("auth", "status", "-t"),
                        ("auth", "status", "-at"), ("auth", "status", "-th", "github.com"), ("auth", "status", "-athgithub.com"), ("auth", "status", "--show-token=true"),
                        ("auth", "git-credential", "get")):
            for options in ((), ("--account", "octo-home")):
                with self.subTest(gh_args, options=options):
                    self.assertEqual(self.exec_probe(gh_args, *options)[:2], (2, None))
        for gh_args in (("auth", "status", "--active", "--hostname", "github.com"), ("auth", "status", "-ahgithub.com")):
            self.assertEqual(self.exec_probe(gh_args)[0], 0)

    def test_literal_api_path_does_not_depend_on_gh_repo(self):
        self.set_acc("octo-home")
        for repo in ("other/repo", "ghe.test/acme/app"):
            for path, expected in (("repos/sentimony/demo-app/issues", 0), ("repos/{owner}/{repo}/issues", 2),
                                   ("repos/other/repo/issues", 2)):
                with self.subTest(path, repo=repo):
                    self.assertEqual(self.exec_probe(("api", path, "-f", "title=x"), env={"GH_REPO": repo})[0], expected)
            # A placeholder further on is filled from GH_REPO all the same.
            for gh_args in (("api", "repos/sentimony/demo-app/actions/workflows/{repo}/dispatches", "-f", "ref=main"),
                            ("api", "repos/sentimony/demo-app/issues", "-F", "title={owner}")):
                with self.subTest(gh_args, repo=repo):
                    self.assertEqual(self.exec_probe(gh_args, env={"GH_REPO": repo})[:2], (2, None))

    def test_write_with_its_own_credentials_never_runs(self):
        self.set_acc("octo-home")
        write = ("api", "repos/sentimony/demo-app/issues", "-f", "title=x")
        for header in (("-H", "Authorization: token made-up"), ("-Hauthorization:made-up",),
                       ("--header=AUTHORIZATION: made-up",), ("-H", "Accept: x", "-iH", "Authorization: made-up")):
            for options in ((), ("--account", "octo-home")):
                with self.subTest(header, options=options):
                    code, seen, err = self.exec_probe((*write, *header), *options)
                    self.assertEqual((code, seen), (2, None))
                    self.assertNotIn("made-up", err)
        for header in ("Accept: application/json", "X-Note: Authorization: x"):
            self.assertEqual(self.exec_probe((*write, "-H", header))[0], 0)

    def test_reads_go_on_whatever_they_name(self):
        for gh_args in (("pr", "view", "https://github.com/other/repo/pull/7"), ("repo", "view", "other/repo"),
                        ("issue", "list", "-R", "other/repo"), ("api", "repos/other/repo"), ("api", "orgs/acme"),
                        ("search", "issues", "x"), ("release", "download", "v1", "-R", "other/repo"), ("status",),
                        ("run", "view", "1"), ("label", "list"), ("secret", "list"), ("pr", "checks", "7")):
            for row in (False, True):
                with self.subTest(gh_args, row=row):
                    if row:
                        self.set_acc("octo-home")
                    elif self.table().exists():
                        self.table().unlink()
                    code, seen, err = self.exec_probe(gh_args)
                    self.assertEqual((code, seen and seen["args"]), (0, list(gh_args)), err)

    def test_named_account_is_checked_and_records_nothing(self):
        foreign = ("issue", "create", "-R", "other/repo", "--title", "x")
        code, seen, _ = self.exec_probe(foreign, "--account", "octo-home")
        self.assertEqual((code, seen["token"]), (0, "FAKE-GH-TOKEN-octo-home"))
        self.assertEqual(self.exec_probe(foreign, "--account", "octo-missing")[:2], (3, None))
        self.assertEqual(self.exec_probe(foreign, "--account", "bad name")[:2], (2, None))
        self.assertEqual(self.exec_probe(foreign, "--account", "octo-home", env={"GH_TOKEN": SYNTH})[:2], (4, None))
        for gh_args in (foreign, ("pr", "list")):
            code, seen, err = self.exec_probe(gh_args, "--account", "")
            self.assertEqual((code, seen), (2, None))
            self.assertIn("--account is not a GitHub login", err)
        self.assertEqual(self.run_helper("--no-switch", "--account", "").returncode, 2)
        self.assertEqual(self.exec_probe(foreign, "--account", "octo-home", env={"GH_HOST": "ghe.test"})[:2], (2, None))
        for other_host in (("pr", "merge", "7", "-R", "ghe.test/o/r"), ("pr", "merge", "https://ghe.test/o/r/pull/7"),
                           ("api", "-X", "DELETE", "https://ghe.test/repos/sentimony/demo-app"),
                           ("pr", "merge", "https://github.com@ghe.test/sentimony/demo-app/pull/7"),
                           ("repo", "edit", "ghe.example.test/acme/app", "--description", "x"),
                           ("repo", "delete", "ghe.example.test:8443/acme/app"), ("repo", "delete", "ghe/acme/app"),
                           ("api", "-X", "PATCH", "x", "--hostname", "ghe.test")):
            self.assertEqual(self.exec_probe(other_host, "--account", "octo-home")[:2], (2, None), other_host)
        for fine in (("api", "-X", "PATCH", "https://api.github.com/repos/other/app"), ("repo", "edit", "github.com/other/app"),
                     ("api", "graphql", "-f", "query=https://ghe.test/a/b"), ("repo", "delete", "other/app.js")):
            code, seen, err = self.exec_probe(fine, "--account", "octo-home")
            self.assertEqual((code, seen and seen["host"]), (0, "github.com"), err)
        result = self.run_helper("--no-switch", "--account", "octo-home")
        self.assertEqual(result.stdout, 'GH_TOKEN="$(gh auth token --hostname github.com --user octo-home)"\n')
        self.assertFalse(self.table().exists())
        for args in (("--account", "octo-home"), ("--no-switch", "--gitlab", "--account", "octo-home"),
                     ("--no-switch", "--target", "o/r", "--account", "octo-home")):
            self.assertEqual(self.run_helper(*args).returncode, 2)

    def test_api_placeholders_do_not_drop_the_host_of_gh_repo(self):
        # gh fills them from GH_REPO without its host, so github.com would get a write for a namesake.
        filled = (("api", "-X", "PATCH", "repos/{owner}/{repo}"), ("api", "repos/:owner/:repo/issues", "-f", "title=x"),
                  ("api", "graphql", "-F", "owner={owner}", "-f", "query=x"))
        literal = (("api", "-X", "PATCH", "repos/other/app"), ("api", "graphql", "-f", "query={owner}"))
        for gh_args in (*filled, *literal):
            for repo, expected in (("ghe.test/acme/app", 2 if gh_args in filled else 0), ("github.com/acme/app", 0),
                                   ("acme/app", 0)):
                with self.subTest(gh_args, repo=repo):
                    code, seen, err = self.exec_probe(gh_args, "--account", "octo-home", env={"GH_REPO": repo})
                    self.assertEqual((code, seen is None), (expected, expected == 2), err)

    def test_account_needs_evidence_for_every_owner(self):
        own = {"login": "octo-home", "state": "success"}
        work = {"login": "Octo-Work", "state": "success"}
        broken = {"login": "octo-home", "state": "error"}
        row = lambda login, *owners: (set(owners), login)
        cases = (
            ("own login", {"octo-home"}, [own, work], [], False, "octo-home"),
            ("organization without a row", {"acme"}, [own], [], False, None),
            ("fork and organization without a row", {"octo-home", "acme"}, [own], [], False, None),
            ("fork and organization with a row", {"octo-home", "acme"}, [own], [row("octo-home", "acme")], False, "octo-home"),
            ("two logins", {"octo-home", "octo-work"}, [own, work], [], False, None),
            ("contradicting row", {"octo-home"}, [own, work], [row("octo-work", "octo-home")], False, None),
            ("rows disagree", {"acme"}, [own, work], [row("octo-home", "acme"), row("octo-work", "acme")], False, None),
            ("row of another owner", {"acme"}, [own], [row("octo-home", "else")], False, None),
            ("invalid credentials", {"octo-home"}, [broken, work], [], False, None),
            ("row of an unknown login", {"acme"}, [own], [row("octo-gone", "acme")], False, None),
            ("env file, no row", {"octo-home"}, [own], [], True, None),
            ("env file, one owner confirmed", {"octo-home", "acme"}, [own], [row("octo-home", "acme")], True, None),
            ("env file, confirmed", {"octo-home"}, [own], [row("octo-home", "octo-home")], True, "octo-home"),
            ("no owner", set(), [own], [], False, None),
        )
        for name, owners, entries, siblings, need_row, expected in cases:
            with self.subTest(name):
                self.assertEqual(gh_switch.infer_login(owners, entries, siblings, need_row), expected)

    def test_target_does_not_hide_the_repository_gh_uses(self):
        self.set_acc("octo-home")
        probe = self.tmp / "never.json"
        env = {"FAKE_GH_PROBE": str(probe), "GH_REPO": "other/repo"}
        for gh_args in (("pr", "merge", "7"), ("pr", "merge", "7", "-R", "sentimony/demo-app")):
            result = self.run_helper("--no-switch", "--target", "sentimony/demo-app", "--exec", "--", "gh", *gh_args, env=env)
            self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(self.run_helper("--no-switch", "--write", "--target", "sentimony/demo-app",
                                         env={"GH_REPO": "other/repo"}).returncode, 2)
        self.assertFalse(probe.exists())

    def test_target_alone_does_not_pick_the_account_of_an_exec_write(self):
        self.owned_by_octo_home()
        git(self.project, "remote", "add", "upstream", "git@github.com:octo-work/app.git")
        self.allow_token = True
        probe = self.tmp / "picked.json"
        run = lambda *gh_args, **env: self.run_helper("--no-switch", "--target", "octo-work/app", "--exec", "--", "gh",
                                                      *gh_args, env={"FAKE_GH_PROBE": str(probe), **env})
        self.assertEqual(run("pr", "merge", "7").returncode, 2)
        self.assertFalse(probe.exists())
        for result in (run("pr", "merge", "7", "-R", "octo-work/app"), run("pr", "merge", "7", GH_REPO="octo-work/app")):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(probe.read_text(encoding="utf-8"))["token"], "FAKE-GH-TOKEN-octo-work")

    def test_write_with_the_project_named_in_any_form_runs(self):
        self.set_acc("octo-home")
        for gh_args in (("pr", "merge", "7", "--squash", "-R", "sentimony/demo-app"),
                        ("pr", "merge", "7", "-sR", "sentimony/demo-app"), ("pr", "merge", "7", "-Rsentimony/demo-app"),
                        ("pr", "merge", "7", "--repo=https://github.com/sentimony/demo-app"),
                        ("issue", "comment", "7", "-b", "Really bad"), ("issue", "comment", "7", "--body", "-Rough draft"),
                        ("issue", "comment", "7", "--body", "-Rsentimony/demo-app"), ("pr", "merge", "7", "-R")):
            with self.subTest(gh_args):
                result = self.run_exec(*gh_args)
                self.assertEqual(result.returncode, 0, result.stderr)
                seen = json.loads(self.probe.read_text(encoding="utf-8"))
                self.assertEqual((seen["args"], seen["token"]), (list(gh_args), "FAKE-GH-TOKEN-octo-home"))

    def test_possible_repository_never_picks_the_account_of_a_write(self):
        self.owned_by_octo_home()
        git(self.project, "remote", "add", "upstream", "git@github.com:octo-work/app.git")
        for text in (("-b", "-Rocto-work/app"), ("-bRocto-work/app",), ("-bR", "octo-work/app")):
            with self.subTest(text):
                self.assertEqual(self.run_exec("issue", "comment", "7", *text).returncode, 2)
        self.assertEqual(self.run_exec("issue", "comment", "7", "-Rocto-work/app").returncode, 0)

    def test_exec_runs_gh_in_the_checked_project(self):
        self.set_acc("octo-home")
        self.allow_token = True
        probe = self.tmp / "where.json"
        other = self.sibling("elsewhere", "git@github.com:someone/else.git")
        done = self.run_helper("--no-switch", "--exec", "--cwd", str(self.project), "--", "gh", "pr", "edit", "7",
                               cwd=other, env={"FAKE_GH_PROBE": str(probe)})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(os.path.realpath(json.loads(probe.read_text(encoding="utf-8"))["cwd"]),
                         os.path.realpath(self.project))

    def test_two_possible_accounts_stop_a_write_command(self):
        git(self.project, "remote", "set-url", "origin", "git@github.com:octo-home/demo-app.git")
        git(self.project, "remote", "add", "fork", "git@github.com:octo-work/demo-app.git")
        self.assertEqual(self.run_helper("--no-switch", "--write").returncode, 2)
        self.assertFalse(self.table().exists())

    def test_old_env_line_is_imported_only_by_migrate(self):
        self.write_env("GH_ACC=octo-home\n")
        self.assert_no_acc(self.run_helper())
        self.assertEqual(self.run_helper("--no-switch", "--write").returncode, 2)
        self.assertEqual(self.run_helper("--migrate", "--yes").returncode, 0)
        self.assert_switched(self.run_helper())

    def test_write_flag_needs_no_switch(self):
        for args in (("--write",), ("--no-switch", "--write", "--gitlab"), ("--write", "--migrate")):
            with self.subTest(args):
                self.assertEqual(self.run_helper(*args).returncode, 2)

    def test_exec_rejects_bad_forms(self):
        for args in (("--exec", "--", "gh", "x"), ("--no-switch", "--exec"), ("--no-switch", "--exec", "--", "x"),
                     ("--no-switch", "--", "gh", "x"), ("--no-switch", "--exec", "--gitlab", "--", "gh", "x")):
            with self.subTest(args):
                self.assertEqual(self.run_helper(*args).returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_no_switch_still_checks_login_and_overrides(self):
        self.set_acc("octo-home")
        self.set_state(active="octo-work", accounts={"octo-work": "success"})
        self.assertEqual(self.run_helper("--no-switch").returncode, 3)
        self.assertEqual(self.run_helper("--no-switch", env={"GH_TOKEN": SYNTH}).returncode, 4)
        self.assertEqual(self.switch_calls(), [])

    # Overrides and gh state

    def test_token_override_blocks_without_printing_values(self):
        self.set_acc("octo-home")
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(name):
                result = self.run_helper(env={name: SYNTH})
                self.assertEqual(result.returncode, 4)
                self.assertIn(name, result.stderr)
                self.assertNotIn(SYNTH, result.stdout + result.stderr)
                self.assertEqual(self.calls(), [])

    def test_empty_token_variable_is_not_an_override(self):
        self.set_acc("octo-home")
        self.assert_switched(self.run_helper(env={"GH_TOKEN": ""}))

    def test_missing_account_suggests_login(self):
        self.set_state(active="octo-work", accounts={"octo-work": "success"})
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 3)
        self.assertIn("gh auth login --hostname github.com", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.switch_calls(), [])

    def test_empty_hosts_suggests_login(self):
        self.set_state(active=None, accounts={})
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.switch_calls(), [])

    def test_invalid_credentials_of_wanted_account(self):
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "error"})
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 5)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.switch_calls(), [])

    def test_unusable_status(self):
        self.set_acc("octo-home")
        for flag in ("status_fatal", "status_garbage"):
            with self.subTest(flag):
                self.set_state(active="octo-work", accounts={"octo-home": "success"}, **{flag: True})
                result = self.run_helper()
                self.assertEqual(result.returncode, 5)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.switch_calls(), [])

    def test_old_gh_is_rejected(self):
        self.set_state(active="octo-work", accounts={"octo-home": "success"}, version="2.80.0")
        self.set_acc("octo-home")
        self.assertEqual(self.run_helper().returncode, 5)
        self.assertEqual(self.switch_calls(), [])

    def test_gh_version_boundary(self):
        self.set_acc("octo-home")
        for version, accepted in (("2.80.9", False), ("2.81.0", True), ("2.100.0", True)):
            with self.subTest(version):
                self.log.unlink(missing_ok=True)
                self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "success"},
                               version=version)
                result = self.run_helper()
                if accepted:
                    self.assert_switched(result)
                else:
                    self.assertEqual(result.returncode, 5)
                    self.assertEqual(self.switch_calls(), [])

    def test_missing_gh_is_reported(self):
        self.set_acc("octo-home")
        git_only = self.tmp / "git-only"
        git_only.mkdir()
        (git_only / "git").symlink_to(shutil.which("git"))
        result = self.run_helper(path=str(git_only))
        self.assertEqual(result.returncode, 5)
        self.assertIn("gh", result.stderr)

    def test_failed_switch_prints_no_success(self):
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "success"},
                       switch_fails=True)
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 6)
        self.assertEqual(result.stdout, "")

    def test_unconfirmed_switch_prints_no_success(self):
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "success"},
                       switch_noop=True)
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 6)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("->", result.stderr)

    def test_status_failure_after_switch_prints_no_success(self):
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "success"},
                       fatal_after_switch=True)
        self.set_acc("octo-home")
        result = self.run_helper()
        self.assertEqual(result.returncode, 6)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("->", result.stderr)


    # Adding a missing GH_ACC row

    def owned_by_octo_home(self):
        git(self.project, "remote", "set-url", "origin", "git@github.com:octo-home/app.git")

    def test_adds_owner_login_and_switches(self):
        self.owned_by_octo_home()
        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout,
                         f"gh-switch: added to accounts.md: {self.row('octo-home')}; octo-work -> octo-home\n")
        self.assertEqual(self.table().read_text(encoding="utf-8"), self.row("octo-home") + "\n")
        self.assertEqual(self.table().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.table().parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.active(), "octo-home")
        self.assertEqual(self.run_helper().stdout, "")

    def test_no_switch_reports_addition_with_prefix(self):
        self.owned_by_octo_home()
        result = self.run_helper("--no-switch")
        self.assertEqual(result.stdout, 'GH_TOKEN="$(gh auth token --hostname github.com --user octo-home)"\n')
        self.assertEqual(result.stderr, f'gh-switch: added to accounts.md: {self.row("octo-home")}; prefix the '
                                        'command with GH_TOKEN="$(gh auth token --hostname github.com --user '
                                        'octo-home)"; account unchanged\n')
        self.assertEqual(self.switch_calls(), [])

    def test_exec_reports_an_added_row(self):
        self.owned_by_octo_home()
        self.allow_token = True
        self.probe = self.tmp / "probe.json"
        result = self.run_helper("--no-switch", "--exec", "--", "gh", "pr", "edit", "7",
                                 env={"FAKE_GH_PROBE": str(self.probe), "FAKE_GH_PROBE_RC": "0"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"gh-switch: added to accounts.md: {self.row('octo-home')}\n", result.stderr)
        self.assertIn("gh-switch: running gh as octo-home", result.stderr)

    def test_existing_lines_and_line_endings_are_kept(self):
        self.owned_by_octo_home()
        for before in ("# mine\n/other/p/ | GH_ACC=octo-work\n", "# mine\r\n/other/p/ | GH_ACC=octo-work\r\n",
                       "/other/p/ | GH_ACC=octo-work"):
            with self.subTest(before):
                self.table().write_bytes(before.encode("utf-8"))
                result = self.run_helper("--no-switch")
                self.assertEqual(result.returncode, 0, result.stderr)
                newline = "\r\n" if "\r\n" in before else "\n"
                kept = before if before.endswith("\n") else before + newline
                self.assertEqual(self.table().read_bytes().decode("utf-8"),
                                 kept + self.row("octo-home") + newline)
                self.assertEqual(self.table().stat().st_mode & 0o777, 0o600)
                self.assertEqual(sorted(path.name for path in self.table().parent.iterdir()),
                                 ["accounts.md", "accounts.md.lock"])

    def test_adds_login_all_sibling_clones_of_the_owner_agree_on(self):
        self.sibling("site", "git@github.com:sentimony/site.git", acc="octo-home")
        self.sibling("tools", "https://github.com/sentimony/tools", acc="Octo-Home")
        self.sibling("other", "git@github.com:someone/else.git", acc="octo-work")
        self.sibling("bare", "git@github.com:sentimony/bare.git")
        result = self.run_helper()
        self.assertEqual(result.stdout,
                         f"gh-switch: added to accounts.md: {self.row('octo-home')}; octo-work -> octo-home\n")

    def test_sibling_env_line_is_not_a_source(self):
        self.sibling("site", "git@github.com:sentimony/site.git", env="GH_ACC=octo-home\n")
        self.assert_no_acc(self.run_helper())
        self.assertFalse(self.table().exists())

    def test_already_active_account_is_reported_with_the_addition(self):
        self.set_state(active="octo-home", accounts={"octo-work": "success", "octo-home": "success"})
        self.sibling("site", "git@github.com:sentimony/site.git", acc="octo-home")
        result = self.run_helper()
        self.assertEqual(result.stdout,
                         f"gh-switch: added to accounts.md: {self.row('octo-home')}; account already active\n")

    def test_ambiguous_or_unusable_account_is_not_added(self):
        self.sibling("site", "git@github.com:sentimony/site.git", acc="octo-home")
        self.sibling("tools", "git@github.com:sentimony/tools.git", acc="octo-work")
        self.assert_no_acc(self.run_helper())
        shutil.rmtree(self.tmp / "tools")
        self.set_state(active="octo-work", accounts={"octo-work": "success", "octo-home": "error"})
        self.assert_no_acc(self.run_helper())
        self.set_state(active="octo-work", accounts={"octo-work": "success"})
        self.assert_no_acc(self.run_helper())
        self.assertNotIn(self.row("octo-home"), self.table().read_text(encoding="utf-8"))

    def test_two_owner_logins_are_not_guessed_between(self):
        self.owned_by_octo_home()
        git(self.project, "remote", "add", "upstream", "git@github.com:octo-work/app.git")
        self.assert_no_acc(self.run_helper())
        self.assertFalse(self.table().exists())
        result = self.run_helper("--target", "octo-work/app")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        result = self.run_helper("--no-switch", "--write", "--target", "octo-home/app")
        self.assertIn("--user octo-home", result.stdout)
        # The account of one named remote is not the account of the whole checkout.
        self.assertFalse(self.table().exists())

    def test_sibling_row_that_contradicts_the_owner_login_is_unclear(self):
        self.owned_by_octo_home()
        self.sibling("site", "git@github.com:octo-home/site.git", acc="octo-work")
        self.assert_no_acc(self.run_helper())
        self.assertEqual(self.run_helper("--no-switch", "--write").returncode, 2)
        self.assertNotIn(self.row("octo-home"), self.table().read_text(encoding="utf-8"))

    def test_unusable_login_of_an_owner_still_makes_the_account_unclear(self):
        self.owned_by_octo_home()
        git(self.project, "remote", "add", "upstream", "git@github.com:octo-work/app.git")
        self.set_state(active="octo-home", accounts={"octo-home": "success", "octo-work": "error"})
        self.assert_no_acc(self.run_helper())
        self.assertFalse(self.table().exists())

    def test_env_file_beside_the_checkout_asks_for_a_confirming_row(self):
        self.owned_by_octo_home()
        self.write_env("GH_ACC=octo-work\n")
        self.assert_no_acc(self.run_helper())
        self.assertEqual(self.run_exec("pr", "view", "7").returncode, 0)
        self.assertEqual(self.run_exec("pr", "merge", "7").returncode, 2)
        self.assertFalse(self.table().exists())
        self.sibling("site", "git@github.com:octo-home/site.git", acc="octo-home")
        result = self.run_exec("pr", "merge", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.row("octo-home"), result.stderr)

    def test_token_override_blocks_adding(self):
        self.owned_by_octo_home()
        self.assert_no_acc(self.run_helper(env={"GH_TOKEN": SYNTH}))
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.table().exists())

    def test_gitlab_mode_without_a_row_never_writes_the_table(self):
        git(self.project, "remote", "add", "gitlab", "git@gitlab.example.test:acme/notes.git")
        self.write_env(f"GITLAB_TOKEN={SYNTH}\n")
        result = self.run_helper("--gitlab")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no confirmed GitLab address", result.stderr)
        self.assertFalse(self.table().exists())


    # Migration from .env/.env

    def legacy_env(self, text="GH_ACC=octo-home\nGL_ACC=io\nGITLAB_TOKEN=keep-me\n"):
        return self.write_env(text)

    def test_migrate_without_yes_only_lists(self):
        self.legacy_env()
        result = self.run_helper("--migrate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"gh-switch: would add: {self.row('octo-home')}\n"
                                        f"gh-switch: would add: {self.row('io', 'GL_ACC')}\n")
        self.assertFalse(self.table().exists())

    def test_migrate_yes_adds_rows_and_leaves_env_untouched(self):
        path = self.legacy_env()
        before = path.read_bytes()
        result = self.run_helper("--migrate", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"gh-switch: added to accounts.md: {self.row('octo-home')}\n"
                                        f"gh-switch: added to accounts.md: {self.row('io', 'GL_ACC')}\n")
        self.assertEqual(self.table().read_text(encoding="utf-8"),
                         self.row("octo-home") + "\n" + self.row("io", "GL_ACC") + "\n")
        self.assertEqual(path.read_bytes(), before)
        again = self.run_helper("--migrate", "--yes")
        self.assertEqual(again.stdout, f"gh-switch: already in accounts.md: {self.row('octo-home')}\n"
                                       f"gh-switch: already in accounts.md: {self.row('io', 'GL_ACC')}\n")
        self.assertEqual(self.table().read_text(encoding="utf-8").count("\n"), 2)

    def test_migrate_skips_a_row_with_the_same_value(self):
        self.legacy_env("GH_ACC=octo-home\n")
        self.set_acc("octo-home")
        result = self.run_helper("--migrate", "--yes")
        self.assertEqual(result.stdout, f"gh-switch: already in accounts.md: {self.row('octo-home')}\n")
        self.assertEqual(self.table().read_text(encoding="utf-8"), self.row("octo-home") + "\n")

    def test_migrate_conflict_writes_nothing(self):
        self.legacy_env()
        self.set_acc("octo-work")
        before = self.table().read_bytes()
        result = self.run_helper("--migrate", "--yes")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("accounts.md already has GH_ACC=octo-work for this project, .env/.env has octo-home; "
                      "nothing imported", result.stderr)
        self.assertEqual(self.table().read_bytes(), before)

    def test_migrate_with_nothing_to_import(self):
        self.write_env("OTHER=1\n")
        result = self.run_helper("--migrate", "--yes")
        self.assertEqual((result.returncode, result.stdout), (0, f"gh-switch: nothing to migrate for {gh_switch.main_checkout(self.project)}/\n"))
        self.assertFalse(self.table().exists())

    def test_migrate_rejects_a_malformed_value_without_echoing_it(self):
        self.legacy_env("GH_ACC=bad_login!\n")
        result = self.run_helper("--migrate", "--yes")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("bad_login!", result.stdout + result.stderr)
        self.assertFalse(self.table().exists())

    def test_migrate_from_a_worktree_reads_the_main_checkout(self):
        self.legacy_env("GH_ACC=octo-home\n")
        git(self.project, "commit", "-q", "--allow-empty", "-m", "init")
        worktree = self.tmp / "project-wt"
        git(self.project, "worktree", "add", "-q", str(worktree))
        result = self.run_helper("--migrate", "--yes", cwd=worktree)
        self.assertEqual(result.stdout, f"gh-switch: added to accounts.md: {self.row('octo-home')}\n")

    def test_migrate_flag_combinations_are_rejected(self):
        for args in (("--yes",), ("--migrate", "--gitlab"), ("--migrate", "--no-switch"),
                     ("--migrate", "--target", "a/b")):
            with self.subTest(args=args):
                self.assertEqual(self.run_helper(*args).returncode, 2)

    def test_migrate_outside_git_is_an_error(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        result = self.run_helper("--migrate", cwd=plain)
        self.assertEqual(result.returncode, 2)


class AccountsTableTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="evgs-table-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def repo(self, name="main"):
        path = self.tmp / name
        path.mkdir()
        git(path, "init", "-q")
        return path

    def test_accounts_path_needs_a_usable_home(self):
        home = self.tmp / "home"
        home.mkdir()
        self.assertEqual(gh_switch.accounts_path({"HOME": str(home)}),
                         home / ".sentimony" / "skills" / "gh-switch" / "accounts.md")
        for value in (None, "", "relative", str(self.tmp / "missing")):
            with self.subTest(value=value):
                environ = {} if value is None else {"HOME": value}
                with self.assertRaises(gh_switch.Stop) as caught:
                    gh_switch.accounts_path(environ)
                self.assertEqual(caught.exception.code, gh_switch.CONFIG)
                self.assertIn("HOME", str(caught.exception))

    def test_main_checkout_is_shared_by_worktrees_and_symlinks(self):
        main = self.repo()
        (main / "f").write_text("x")
        git(main, "add", "f")
        git(main, "-c", "user.name=T", "-c", "user.email=t@e.test", "commit", "-qm", "c")
        tree = self.tmp / "linked"
        git(main, "worktree", "add", "-q", str(tree), "-b", "other")
        link = self.tmp / "link"
        link.symlink_to(main, target_is_directory=True)
        self.assertEqual(gh_switch.main_checkout(main), main)
        self.assertEqual(gh_switch.main_checkout(tree), main)
        self.assertEqual(gh_switch.main_checkout(link), main)

    def test_trailing_whitespace_in_a_bare_common_dir_name_is_kept(self):
        bare = self.tmp / "bare "
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        self.assertEqual(gh_switch.main_checkout(bare), bare)

    def test_bare_common_dir_is_its_own_main_checkout(self):
        bare = self.tmp / "bare.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        self.assertEqual(gh_switch.main_checkout(bare), bare)

    def test_parse_reads_rows_and_skips_comments(self):
        rows = gh_switch.parse_table("# note\n\n/a/p/ | GH_ACC=octo\n/a/p/  |  GL_ACC=io\n")
        self.assertEqual(rows, [(3, "/a/p/", "GH_ACC", "octo"), (4, "/a/p/", "GL_ACC", "io")])

    def test_parse_is_fail_closed_without_echoing_values(self):
        bad = ["no bar here", "relative/p/ | GH_ACC=octo", "/a/p | GH_ACC=octo", "~/p/ | GH_ACC=octo",
               "/a/p/ | OTHER=octo", "/a/p/ | GH_ACC=", "/a/p/ | GH_ACC=bad login",
               "/a/p/ | GL_ACC=-bad", "/a/p/ | GH_ACC=octo\n/a/p/ | GH_ACC=other",
               "/a/p/ | GH_ACC=octo\n/a/p/ | GH_ACC=octo"]
        for text in bad:
            with self.subTest(text=text):
                with self.assertRaises(gh_switch.Stop) as caught:
                    gh_switch.parse_table(text)
                self.assertEqual(caught.exception.code, gh_switch.CONFIG)
                self.assertRegex(str(caught.exception), r"accounts\.md line \d+")
                self.assertNotIn("bad login", str(caught.exception))

    def test_lookup_is_an_exact_match(self):
        rows = gh_switch.parse_table("/a/p/ | GH_ACC=octo\n/a/p/ | GL_ACC=io\n")
        self.assertEqual(gh_switch.lookup(rows, Path("/a/p"), "GH_ACC"), "octo")
        self.assertEqual(gh_switch.lookup(rows, Path("/a/p"), "GL_ACC"), "io")
        self.assertIsNone(gh_switch.lookup(rows, Path("/a/p/sub"), "GH_ACC"))
        self.assertIsNone(gh_switch.lookup(rows, Path("/a"), "GH_ACC"))


WORKER = (
    "import sys; sys.path.insert(0, sys.argv[1]); import gh_switch; from pathlib import Path; "
    "gh_switch.append_row({'HOME': sys.argv[2]}, Path(sys.argv[3]), 'GH_ACC', 'octo-home')"
)


class AppendRowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="evgs-append-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.environ = {"HOME": str(self.home)}

    def table(self):
        return self.home / ".sentimony" / "skills" / "gh-switch" / "accounts.md"

    def append(self, main="/work/p", var="GH_ACC", value="octo-home"):
        return gh_switch.append_row(self.environ, Path(main), var, value)

    def test_creates_private_storage_and_appends_once(self):
        self.assertTrue(self.append())
        self.assertFalse(self.append())
        self.assertEqual(self.table().read_text(encoding="utf-8"), "/work/p/ | GH_ACC=octo-home\n")
        self.assertEqual(self.table().stat().st_mode & 0o777, 0o600)
        for directory in (self.table().parent, self.table().parent.parent, self.table().parent.parent.parent):
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("GITLAB_TOKEN", self.table().read_text(encoding="utf-8"))

    def test_a_different_value_for_the_same_pair_is_a_conflict_and_changes_nothing(self):
        self.append()
        before = self.table().read_bytes()
        with self.assertRaises(gh_switch.Stop) as caught:
            self.append(value="octo-work")
        self.assertEqual(caught.exception.code, gh_switch.CONFIG)
        self.assertEqual(self.table().read_bytes(), before)

    def test_an_invalid_existing_table_stops_without_writing(self):
        self.append()
        self.table().write_text("garbage\n", encoding="utf-8")
        with self.assertRaises(gh_switch.Stop):
            self.append(main="/work/q")
        self.assertEqual(self.table().read_text(encoding="utf-8"), "garbage\n")

    def test_eight_processes_lose_no_rows(self):
        workers = [subprocess.Popen([sys.executable, "-c", WORKER, str(SCRIPT.parent), str(self.home), f"/work/p{i}"])
                   for i in range(8)]
        self.assertEqual([worker.wait() for worker in workers], [0] * 8)
        rows = gh_switch.parse_table(self.table().read_text(encoding="utf-8"))
        self.assertEqual(sorted(path for _, path, _, _ in rows), sorted(f"/work/p{i}/" for i in range(8)))

    def test_eight_processes_for_one_path_write_one_row(self):
        workers = [subprocess.Popen([sys.executable, "-c", WORKER, str(SCRIPT.parent), str(self.home), "/work/same"])
                   for _ in range(8)]
        self.assertEqual([worker.wait() for worker in workers], [0] * 8)
        self.assertEqual(self.table().read_text(encoding="utf-8"), "/work/same/ | GH_ACC=octo-home\n")

    def test_a_symlink_on_any_component_is_refused(self):
        outside = self.tmp / "outside"
        for depth in range(3):
            with self.subTest(depth=depth):
                state = self.home / ".sentimony"
                if state.is_symlink():
                    state.unlink()
                shutil.rmtree(state, ignore_errors=True)
                shutil.rmtree(outside, ignore_errors=True)
                outside.mkdir()
                parts = [".sentimony", "skills", "gh-switch"]
                base = self.home
                for name in parts[:depth]:
                    base = base / name
                    base.mkdir(mode=0o700, exist_ok=True)
                (base / parts[depth]).symlink_to(outside, target_is_directory=True)
                with self.assertRaises(gh_switch.Stop) as caught:
                    self.append()
                self.assertEqual(caught.exception.code, gh_switch.CONFIG)
                self.assertEqual(list(outside.iterdir()), [])

    def test_a_symlinked_table_is_refused(self):
        self.append()
        real = self.tmp / "real.md"
        real.write_text("", encoding="utf-8")
        self.table().unlink()
        self.table().symlink_to(real)
        with self.assertRaises(gh_switch.Stop):
            self.append()
        self.assertEqual(real.read_text(encoding="utf-8"), "")

    def test_wide_directory_permissions_are_narrowed(self):
        directory = self.home / ".sentimony" / "skills" / "gh-switch"
        directory.mkdir(parents=True)
        for path in (directory, directory.parent, directory.parent.parent):
            path.chmod(0o777)
        self.append()
        for path in (directory, directory.parent, directory.parent.parent):
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_wide_table_permissions_are_narrowed(self):
        self.append()
        self.table().chmod(0o666)
        self.append(main="/work/q")
        self.assertEqual(self.table().stat().st_mode & 0o777, 0o600)

    def test_a_hard_linked_lock_file_is_refused_and_its_twin_is_not_chmodded(self):
        self.append()
        lock = self.table().parent / "accounts.md.lock"
        twin = self.tmp / "twin"
        twin.write_text("x", encoding="utf-8")
        twin.chmod(0o644)
        lock.unlink()
        os.link(twin, lock)
        with self.assertRaises(gh_switch.Stop):
            self.append(main="/work/q")
        self.assertEqual(twin.stat().st_mode & 0o777, 0o644)

    def test_a_fifo_table_is_refused_without_blocking(self):
        self.append()
        self.table().unlink()
        os.mkfifo(self.table())
        with self.assertRaises(gh_switch.Stop):
            self.append(main="/work/q")

    def test_a_losing_mkdir_race_still_completes(self):
        real = os.mkdir

        def racing(name, mode=0o777, dir_fd=None):
            real(name, mode, dir_fd=dir_fd)
            raise FileExistsError(name)

        with mock.patch.object(gh_switch.os, "mkdir", racing):
            self.assertTrue(self.append())
        self.assertEqual(self.table().read_text(encoding="utf-8"), "/work/p/ | GH_ACC=octo-home\n")

    def test_wide_table_permissions_are_narrowed_even_when_the_row_exists(self):
        self.append()
        self.table().chmod(0o666)
        self.assertFalse(self.append())
        self.assertEqual(self.table().stat().st_mode & 0o777, 0o600)

    def test_a_preexisting_temp_file_is_neither_used_nor_removed(self):
        self.append()
        with mock.patch.object(gh_switch.os, "urandom", return_value=b"\x00\x01\x02\x03"):
            temp = self.table().parent / f".accounts.md.{os.getpid()}.00010203.tmp"
            temp.write_text("theirs", encoding="utf-8")
            with self.assertRaises(gh_switch.Stop):
                self.append(main="/work/q")
        self.assertEqual(temp.read_text(encoding="utf-8"), "theirs")
        self.assertNotIn("/work/q/", self.table().read_text(encoding="utf-8"))

    def test_several_rows_are_all_written_or_none(self):
        self.append(var="GL_ACC", value="io")
        before = self.table().read_bytes()
        with self.assertRaises(gh_switch.Stop):
            gh_switch.append_rows(self.environ, Path("/work/p"), [("GH_ACC", "octo-home"), ("GL_ACC", "other")])
        self.assertEqual(self.table().read_bytes(), before)
        self.assertEqual(gh_switch.append_rows(self.environ, Path("/work/p"),
                                               [("GH_ACC", "octo-home"), ("GL_ACC", "io")]), [True, False])

    def test_a_lock_file_swapped_after_opening_is_not_trusted(self):
        self.append()
        lock = self.table().parent / "accounts.md.lock"
        real = gh_switch.fcntl.flock
        calls = []

        def swapping(descriptor, operation):
            real(descriptor, operation)
            calls.append(operation)
            if len(calls) == 1:
                lock.unlink()
                lock.write_text("", encoding="utf-8")
                lock.chmod(0o600)

        with mock.patch.object(gh_switch.fcntl, "flock", swapping):
            self.assertTrue(self.append(main="/work/q"))
        self.assertEqual(len(calls), 2)

    @unittest.skipUnless(os.geteuid() != 0, "root ignores directory permissions")
    def test_an_unwritable_home_is_a_configuration_error(self):
        self.home.chmod(0o500)
        self.addCleanup(self.home.chmod, 0o700)
        with self.assertRaises(gh_switch.Stop) as caught:
            self.append()
        self.assertEqual(caught.exception.code, gh_switch.CONFIG)

    def test_reading_refuses_a_fifo_and_a_symlinked_ancestor(self):
        self.append()
        self.table().unlink()
        os.mkfifo(self.table())
        with self.assertRaises(gh_switch.Stop):
            gh_switch.read_table(self.environ)
        self.table().unlink()
        skills = self.home / ".sentimony" / "skills"
        moved = self.tmp / "moved"
        skills.rename(moved)
        skills.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(gh_switch.Stop):
            gh_switch.read_table(self.environ)

    def test_reading_without_storage_is_empty_and_creates_nothing(self):
        self.assertEqual(gh_switch.read_table(self.environ), [])
        self.assertFalse((self.home / ".sentimony").exists())

    def test_a_spurious_enoent_while_creating_the_lock_is_retried(self):
        real = os.open
        failures = []

        def flaky(path, flags, mode=0o777, *, dir_fd=None):
            if path == "accounts.md.lock" and not failures:
                failures.append(path)
                raise FileNotFoundError(path)
            return real(path, flags, mode, dir_fd=dir_fd)

        with mock.patch.object(gh_switch.os, "open", flaky):
            self.assertTrue(self.append())
        self.assertEqual(failures, ["accounts.md.lock"])

    def test_a_directory_of_another_owner_is_refused(self):
        self.append()
        with mock.patch.object(gh_switch.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaises(gh_switch.Stop) as caught:
                self.append(main="/work/q")
        self.assertEqual(caught.exception.code, gh_switch.CONFIG)
        self.assertNotIn("/work/q/", self.table().read_text(encoding="utf-8"))


def skill_section(heading):
    """Return the body of one '## ' section of the skill's SKILL.md."""
    text = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
    start = text.index("\n## " + heading + "\n")
    end = text.find("\n## ", start + 1)
    return " ".join(text[start:end if end != -1 else len(text)].split())


class SwitchReportContractTest(unittest.TestCase):
    """A confirmed switch is reported with its shared effect and is not undone."""


    def test_skill_documents_the_accounts_table(self):
        text = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("~/.sentimony/skills/gh-switch/accounts.md", "--migrate", "no GH_ACC for this project",
                       "added to accounts.md"):
            self.assertIn(needle, text)
        for stale in ("added to .env/.env", "git check-ignore", "GH_ACC in .env/.env"):
            self.assertNotIn(stale, text)

    def test_run_section_reports_shared_effect_without_switching_back(self):
        body = skill_section("Run the helper")
        self.assertIn("say once per switch that it affects every session sharing this `gh` configuration", body)
        self.assertIn("repeat the notice for each later switch", body)
        self.assertIn("including one reported in the `added to accounts.md` line", body)
        self.assertIn("When `<rest>` is a switch, give the shared-effect notice once for that switch", body)
        self.assertIn("When no switch occurred, add no such message", body)
        self.assertIn("Do not repeat what `gh auth switch` printed or ask for confirmation about the switch", body)
        self.assertIn("Do not offer, suggest, or run a switch back to the previous account", body)

    def test_exec_mode_is_preferred_and_eval_is_limited(self):
        body = skill_section("When to run")
        self.assertIn("only for arguments without spaces, quotes", body)
        self.assertIn("Prefer `--exec`", body)
        self.assertIn("`--exec` requires `--no-switch`, so it never switches and needs no shared-effect notice", body)
        self.assertIn("--no-switch --exec", skill_section("Run the helper"))

    def test_no_switch_documents_the_empty_prefix_and_the_no_remote_line(self):
        body = skill_section("When to run")
        self.assertIn("no github.com remote", body)
        self.assertIn("An empty prefix before a write command", body)
        self.assertIn("do not silence the helper's stderr", body)
        self.assertIn("--write", skill_section("Run the helper"))

    def test_gitlab_api_section_names_the_module_as_the_only_way(self):
        body = skill_section("GitLab API calls")
        for needle in ("scripts/gitlab_api.py", "Never read the token", "gitlab-hosts.md", "glab"):
            self.assertIn(needle, body)
        text = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("You never write, create, or fix this file", " ".join(text.split()))
        for stale in ("set -a", "one script file", "later calls need no new check"):
            self.assertNotIn(stale, text)
        self.assertIn("except for `--no-switch --exec`", skill_section("Security Model"))

    def test_security_model_marks_the_shared_switch_as_expected(self):
        body = skill_section("Security Model")
        self.assertIn("Report this shared effect once after each confirmed switch", body)
        self.assertIn("do not offer to switch back", body)


if __name__ == "__main__":
    unittest.main()
