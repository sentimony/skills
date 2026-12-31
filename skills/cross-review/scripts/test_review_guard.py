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
