"""Offline handoff checks. Only case IDs may reach test failure messages."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract_v1 as contract
import review_guard
from test_cross_review import FakeCliCase, cr, git


class HandoffTests(FakeCliCase):
    def setUp(self):
        super().setUp()
        self.repo = self.repo.resolve()
        self.home = Path(self._tmp.name).resolve() / "home"
        self.home.mkdir(mode=0o700)
        home = patch.dict(os.environ, {"HOME": str(self.home)})
        home.start()
        self.addCleanup(home.stop)
        self.host = review_guard.stored_context(self.repo)
        self.host.parent.mkdir(parents=True, mode=0o700)

    def test_contract_before_artifacts_and_separate_clean_review(self):
        contract.self_test()
        cases = [(key, text, value) for key, text, _, value in contract.cases()]
        cases.append(contract.cut_case(256))
        defect = b"@@ -12 +12 @@\n-return total / count\n+return total / 0\n"
        with patch.object(cr, "_require_cli") as launch:
            for key, text, value in cases:
                for prefix in (b"+", b"-", b"", b"\0"):
                    body = prefix + text.encode().replace(b"\n", b"\n" + prefix)
                    data = body + b"\n" + defect
                    captured = io.StringIO()
                    with patch.object(Path, "read_bytes", return_value=data), \
                            redirect_stdout(captured), redirect_stderr(captured):
                        with self.assertRaises(cr.CrossReviewError, msg=key) as err:
                            cr.run_review("codex", self.repo, self.brief, None, None, self.env)
                    output = captured.getvalue() + err.exception.message
                    self.assertTrue("review gap" in output and not contract.leaks(output, value), key)
                    self.assertFalse(launch.called or list(self.tmpdir.iterdir()), key)
        # The host selects an independent safe hunk in a fresh directory.
        safe = defect.decode() + "\nKnown review gaps: first hunk and binary omitted\n"
        self.write_brief(safe)
        run, _ = self.run_codex()
        payload = self.last_stdin()["stdin"]
        self.assertEqual(payload, (run / "brief.md").read_text())
        self.assertIn("+return total / 0", payload)
        for key, _, value in cases:
            self.assertFalse(contract.leaks(payload, value), key)

    def test_controls_unchanged(self):
        # K11 deliberately shares the first eight characters of C22.
        self.write_brief("\n".join(text for _, text in contract.CONTROLS))
        self.run_codex()
        payload = self.last_stdin()["stdin"]
        for key, text in contract.CONTROLS:
            self.assertIn(text, payload, key)

    def test_nested_inputs_and_rereads_stop_before_launch(self):
        nested = self.home / "proposal.md"
        nested.write_text("safe")
        run, _ = self.run_codex(materials=[nested])
        data = next(contract.cases())[1].encode()
        original = Path.read_bytes
        def read(path):
            return data if path == nested else original(path)
        with patch.object(Path, "read_bytes", read), patch.object(cr, "_require_cli") as launch:
            for kwargs in ({"materials": [nested]}, {"documents": {"spec": nested}},
                           {"documents": {"plan": nested}}, {"followup": run}):
                with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                    self.run_codex(**kwargs)
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                cr.resume_review(run, "why?", self.env)
            self.assertFalse(launch.called)
        with patch.object(cr, "_require_cli") as launch:
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                cr.resume_review(run, data.decode(), self.env)
            original_read = cr._read_private_file
            def prior(path, limit):
                return data if path.name == "review.md" else original_read(path, limit)
            with patch.object(cr, "_read_private_file", prior):
                with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                    self.run_codex(followup=run)
                with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                    cr.resume_review(run, "why?", self.env)
            self.assertFalse(launch.called)

    def test_clean_code_and_revision_scope(self):
        git("-C", str(self.repo), "init", "-q")
        example = self.repo / "example"
        example.write_text("""token = done.stdout.strip()
password: str
authorization: map each item
basic understanding and basic functionality
token = os.environ["GITHUB_TOKEN"]
token = process.env.GITHUB_TOKEN
password = settings.DATABASE_PASSWORD
token: Optional[str] = None
secret_key: SecretStr
""")
        (self.repo / "link").symlink_to("example")
        (self.repo / "excluded").write_bytes(b"\0")
        git("-C", str(self.repo), "add", ".")
        git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-q", "-m", "fixture")
        self.run_codex(target=["tree", "HEAD"], excludes=["excluded"])
        read = Path.read_bytes
        def denied(path):
            if path == example:
                raise PermissionError
            return read(path)
        with patch.object(Path, "read_bytes", denied), patch.object(cr, "_require_cli") as launch:
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap") as err:
                self.run_codex(target=["tree", "HEAD"], excludes=["excluded"])
            self.assertEqual(err.exception.code, cr.EXIT_INVALID_INPUT)
            self.assertFalse(launch.called)
        example.write_bytes(b"\0")
        for target in (["tree", "HEAD"], ["working-tree"]):
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                self.run_codex(target=target, excludes=["excluded"])

    def test_range_deletion_rename_gitlink_and_untracked_exclusions(self):
        def command(*args):
            git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args)
        command("init", "-q")
        (self.repo / "old").write_bytes(b"\0binary")
        command("add", ".")
        command("commit", "-qm", "base")
        command("mv", "old", "new")
        command("commit", "-qm", "rename")
        command("rm", "new")
        command("commit", "-qm", "delete")
        (self.repo / "alias").symlink_to("missing")
        command("add", "alias")
        command("commit", "-qm", "link")
        oid = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo).decode().strip()
        command("update-index", "--add", "--cacheinfo", "160000," + oid + ",module")
        command("commit", "-qm", "gitlink")
        with patch.object(cr, "_require_cli") as launch:
            for boundary, reason in (("HEAD~4..HEAD~3", "binary in target item"),
                                     ("HEAD~3..HEAD~2", "binary in target item"),
                                     ("HEAD~2..HEAD~1", "unverified link"),
                                     ("HEAD~1..HEAD", "unsupported Git object")):
                with self.assertRaisesRegex(cr.CrossReviewError, "review gap: " + reason):
                    self.run_codex(target=["range", boundary])
            self.assertFalse(launch.called)
        (self.repo / ".env").mkdir()
        (self.repo / ".env" / "fixture").write_text("omitted")
        (self.repo / "directory").symlink_to(".")
        info = cr.compute_target(self.repo, "working-tree", None)
        for name in (".env/fixture", "directory"):
            self.assertIn(name, info["excluded"])
            self.assertNotIn(name, info["untracked_sha256"])

    def test_host_path_alias_and_missing_policy(self):
        policy = self.home / "policy"
        policy.write_text("{}")
        alias = self.home / "alias"
        alias.symlink_to(policy)
        first, _ = self.run_codex(host_context=policy)
        cr.resume_review(first, "why?", self.env, host_context=alias)
        other = self.home / "other"
        other.write_text("{}")
        with self.assertRaisesRegex(cr.CrossReviewError, "changed host context"):
            cr.resume_review(first, "why?", self.env, host_context=other)
        policy.unlink()
        with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
            cr.resume_review(first, "why?", self.env)

    def test_provider_prefixes_start_outside_words(self):
        for word in ("daily_highs_and_lows_count", "laughs_per_minute_total",
                     "weighs_in_kilograms_value"):
            self.assertIsNone(review_guard.gap(word.encode()))
        for prefix in ("ghs_", "github_pat_", "glpat-", "npm_"):
            value = prefix + contract.gen(prefix, contract.ALNUM, 36)
            self.assertTrue(review_guard.gap(("see " + value).encode()), prefix)
            self.assertIsNone(review_guard.gap(("within" + value).encode()), prefix)

    def test_layout_and_additional_names(self):
        expected = self.home / ".sentimony/cross-agent/cross-agent/a-b-bfad3989c7b6/host.json"
        self.assertEqual(review_guard.stored_context("/fixture/a b"), expected)
        for prefix in ("sk_live_", "sk_test_"):
            self.assertTrue(review_guard.gap((prefix + contract.gen(prefix, contract.ALNUM, 32)).encode()))
        for name in ("SECRET_KEY", "PRIVATE_KEY", "secretValue", "PASS", "DB_PASS",
                     "ENCRYPTION_KEY", "SIGNING_KEY", "HMAC_KEY", "session_key", "masterKey"):
            self.assertTrue(review_guard.gap((name + "=" + contract.gen(name, contract.ALNUM, 43)).encode()))
            self.assertIsNone(review_guard.gap((name + " = settings.config.value").encode()))
        with self.assertRaisesRegex(cr.CrossReviewError, "reviewer output retained locally"):
            cr._screen(b"\0", "reviewer output retained locally")

    def test_cli_workspace_mismatch_and_disposition_label(self):
        run, _ = self.run_codex()
        policy = self.home / "other"
        policy.write_text(json.dumps({"workspace": str(self.home)}))
        self.assertEqual(review_guard.host_gap(policy, self.repo), "wrong host workspace")
        with patch.object(cr, "_require_cli") as launch:
            for args in (["run", "-a", "codex", "--repo", str(self.repo), "--brief", str(self.brief)],
                         ["resume", "--run-dir", str(run), "--prompt", "why?"]):
                err = io.StringIO()
                with redirect_stderr(err):
                    code = cr._main(args + ["--host-context", str(policy)], self.env)
                self.assertEqual(code, cr.EXIT_INVALID_INPUT)
                self.assertIn("UNAVAILABLE", err.getvalue())
            policy.write_bytes(b"\0")
            with self.assertRaisesRegex(cr.CrossReviewError, "binary in dispositions"):
                self.run_codex(followup=run, dispositions=policy)
            self.assertFalse(launch.called)

    def test_checkout_link_outside_or_to_exclusion(self):
        link = self.repo / "selected"
        info = {"kind": "tree", "commit": "fixture", "files": ["selected"]}
        for path in (self.home / "other", self.repo / ".env.fixture"):
            path.write_text("fixture")
            link.symlink_to(path)
            with patch.object(cr, "_git_bytes", return_value=b""), patch.object(cr, "_require_cli") as launch:
                with self.assertRaisesRegex(cr.CrossReviewError, "indirect or special file"):
                    cr._screen_target(self.repo, info)
                self.assertFalse(launch.called)
            link.unlink()

    def test_invalid_resume_inputs(self):
        first, _ = self.run_codex()
        meta, session = cr._load_previous_run(first)
        for fields in ({"target": []}, {"target": {}}, {"excludes": "*"},
                       {"target": {"kind": "range", "ref": None}}):
            with patch.object(cr, "_load_previous_run", return_value=(dict(meta, **fields), session)):
                with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                    cr.resume_review(first, "why?", self.env)

    def test_subdirectory_target_and_missing_selection_stop_before_launch(self):
        def command(*args):
            git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args)
        command("init", "-q")
        command("commit", "--allow-empty", "-qm", "base")
        sub = self.repo / "sub"
        sub.mkdir()
        selected = sub / "example"
        selected.write_bytes(b"\0fixture")
        command("add", "sub")
        command("commit", "-qm", "binary")
        selected.write_bytes(b"\0modified")
        with patch.object(cr, "_require_cli", side_effect=AssertionError("unexpected launch")):
            for target in (["range", "HEAD~1..HEAD"], ["working-tree"], ["tree", "HEAD"]):
                with self.subTest(kind=target[0]):
                    with self.assertRaisesRegex(cr.CrossReviewError, "review gap:.*root"):
                        cr.run_review("codex", sub, self.brief, None, None, self.env, target=target)
                    with self.assertRaisesRegex(cr.CrossReviewError, "review gap: binary"):
                        self.run_codex(target=target)
            info = cr.compute_target(self.repo, "tree", "HEAD~1")
            info["files"].append("missing")
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap: missing"):
                cr._screen_target(self.repo, info)

    def test_repository_reread(self):
        git("-C", str(self.repo), "init", "-q")
        git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-q", "--allow-empty", "-m", "fixture")
        run, _ = self.run_codex(target=["working-tree"])
        (self.repo / "new.bin").write_bytes(b"\0data")
        with patch.object(cr, "_require_cli") as launch:
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap: binary"):
                self.run_codex(target=["working-tree"])
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap"):
                cr.resume_review(run, "why?", self.env)
            self.assertFalse(launch.called)

    def test_file_as_repo_is_an_input_error_before_policy_lookup(self):
        file = self.repo / "file"
        file.touch()
        with patch.object(cr, "_require_cli", side_effect=AssertionError("unexpected launch")):
            for invalid in (file, file / "sub", self.repo / "missing"):
                with self.subTest(path=invalid.name):
                    with self.assertRaisesRegex(cr.CrossReviewError, "^repo is not a directory"):
                        cr.run_review("codex", invalid, self.brief, None, None, self.env)

    def test_unmarked_legacy_resume_stops_but_current_empty_input_chain_works(self):
        first, _ = self.run_codex()
        second = cr.resume_review(first, "why?", self.env)
        cr.resume_review(second, "again?", self.env)
        meta = self.header(second)
        meta.pop("resume_inputs_saved", None)
        with patch.object(cr, "_load_run_header", return_value=meta), \
                patch.object(cr, "_require_cli", side_effect=AssertionError("unexpected launch")):
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap: legacy resume"):
                cr.resume_review(second, "why?", self.env)
            with self.assertRaisesRegex(cr.CrossReviewError, "review gap: legacy resume"):
                self.run_codex(followup=second)

    def test_targetless_subdirectory_checks_both_saved_policies(self):
        root = self.repo
        git("-C", str(root), "init", "-q")
        self.repo = root / "sub"
        self.repo.mkdir()
        local = review_guard.stored_context(self.repo)
        local.parent.mkdir(parents=True)
        policies = [(self.host, root), (local, self.repo)]
        for path, workspace in policies:
            path.write_text(json.dumps({"workspace": str(workspace)}))
        run, _ = self.run_codex(host_context=self.host)
        cr.resume_review(run, "why?", self.env)
        outside = self.home / "other.json"
        outside.write_text(json.dumps({"workspace": str(root.parent)}))
        with patch.object(cr, "_require_cli", side_effect=AssertionError("unexpected launch")):
            with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                self.run_codex(host_context=outside)
            for path, workspace in policies:
                with self.subTest(workspace=workspace.name):
                    path.write_text(json.dumps({"workspace": str(workspace),
                                                "require_mcp_isolation": True}))
                    with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                        self.run_codex()
                    with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                        self.run_codex(followup=run)
                    with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                        cr.resume_review(run, "why?", self.env)
                    path.write_text(json.dumps({"workspace": str(workspace)}))
            self.host.write_text(json.dumps({"workspace": str(self.repo)}))
            with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                self.run_codex()

    def test_host_policy_before_cli_and_on_continuation(self):
        explicit = self.home / "explicit.json"
        explicit.write_text("{}")
        run, _ = self.run_codex(host_context=explicit)
        with patch.object(cr, "_require_cli") as launch:
            for path in (self.host, explicit):
                path.write_text(json.dumps({"require_mcp_isolation": True}))
                with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE: review gap"):
                    self.run_codex(host_context=explicit)
                with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE: review gap"):
                    self.run_codex(followup=run)
                with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE: review gap"):
                    cr.resume_review(run, "why?", self.env)
                path.write_text("{}")
            for bad in ("{", '{"require_mcp_isolation": 0}',
                        '{"require_mcp_isolation":true,"require_mcp_isolation":false}'):
                explicit.write_text(bad)
                with self.assertRaisesRegex(cr.CrossReviewError, "UNAVAILABLE"):
                    self.run_codex(host_context=explicit)
            self.assertFalse(launch.called)

    @unittest.skipUnless(os.environ.get("LAUNCHER_TEST_ENTRY"), "optional launcher integration")
    def test_launcher_refusal_and_safe_control(self):
        git("-C", str(self.repo), "init", "-q")
        git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-q", "--allow-empty", "-m", "fixture")
        state = self.host.parent
        host = dict(task_context=dict(registry_path=str(state / "registry"),
                                      repo=str(self.repo), conversation_id="fixture"),
                    host_family="claude-code", workspace=str(self.repo),
                    artifact_root=str(state / "artifacts"), role="consultation", profile="read-only")
        marker = self.home / "started"
        (self.bin / "codex").write_text("#!" + sys.executable + "\n" + """
import json, sys, uuid
from pathlib import Path
sys.stdin.read()
Path.home().joinpath("started").touch()
print(json.dumps(dict(type="thread.started", thread_id=str(uuid.uuid4()))))
print(json.dumps(dict(type="session_meta", payload=dict(model="gpt-6.2-sol", reasoning_effort="low"))))
Path(sys.argv[sys.argv.index("-o")+1]).write_text(json.dumps(dict(schema_version=1, status="COMPLETED", output="done")))
""")
        (self.bin / "git").symlink_to("/usr/bin/git")
        for required in (True, False):
            self.host.write_text(json.dumps(dict(host, require_mcp_isolation=required)))
            result = subprocess.run([sys.executable, os.environ["LAUNCHER_TEST_ENTRY"], "run",
                                     "--host-context", str(self.host), "--assignment-file",
                                     str(self.brief), "codex gpt-6.2-sol low"], cwd=self.repo,
                                    env={"HOME": str(self.home), "PATH": str(self.bin), "LANG": "C"},
                                    capture_output=True, text=True)
            entry = json.loads(result.stdout)["results"][0]
            self.assertEqual(entry["status"], "UNAVAILABLE" if required else "COMPLETED", entry.get("reason"))
            if required:
                self.assertIn("MCP isolation", entry["reason"])
            self.assertEqual(marker.exists(), not required)
            self.assertEqual(bool(review_guard.host_gap(self.host)), required)


if __name__ == "__main__":
    unittest.main()
