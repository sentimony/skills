import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import round as workflow


HELPER = Path(__file__).with_name("round.py")


class RoundTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.parent = Path(scratch.name).resolve()
        self.repo = self.parent / "host"
        self.repo.mkdir()
        self.state_parent = self.parent / "state"
        self.state_parent.mkdir(mode=0o700)
        self.transport = self.parent / "local_transport.py"
        self.transport.write_text('print("  --patch-base COMMIT  Capture a patch.")\n')
        self.git(self.repo, "init", "--quiet")
        (self.repo / "document.txt").write_text("original\n")
        self.git(self.repo, "add", "document.txt")
        self.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=f@example.invalid",
                 "commit", "--quiet", "-m", "base")
        self.base = self.git(self.repo, "rev-parse", "HEAD").decode().strip()
        self.index = (self.repo / ".git" / "index").read_bytes()
        self.refs = self.git(self.repo, "for-each-ref")

    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    def run_helper(self, *args, success=True):
        call = subprocess.run([sys.executable, str(HELPER), *map(str, args)],
                              capture_output=True, text=True)
        self.assertEqual(call.returncode, 0 if success else 2, call.stdout + call.stderr)
        return json.loads(call.stdout)

    def prepare(self, *args, success=True):
        result = self.run_helper("prepare", "--repo", self.repo, "--base", self.base,
                                 "--state-parent", self.state_parent,
                                 "--transport", self.transport, *args, success=success)
        if success:
            self.state = Path(result["state"])
            self.artifacts = self.state / "artifacts"
            self.artifacts.mkdir(mode=0o700)
            self.addCleanup(self.clean_up)
        return result

    def clean_up(self):
        self.run_helper("cleanup", "--state", self.state, "--delegates-stopped")

    def record(self, path, data):
        path.write_bytes(data)
        path.chmod(0o600)

    def dispatch(self, slot, family, role, profile, **entry):
        return {
            "schema_version": 1,
            "target_identity": {"base": self.base, "round": self.state.name, "slot": slot},
            "results": [{"family": family, "role": role, "profile": profile,
                         "status": "COMPLETED", **entry}],
        }

    def patch_fixture(self, slot, family):
        run = self.artifacts / slot
        run.mkdir(mode=0o700)
        tree = self.state / slot
        (tree / "document.txt").write_text(f"proposal {slot}\n")
        patch = self.git(tree, "diff", "--binary", "HEAD")
        path = run / "changes.patch"
        self.record(path, patch)
        digest = hashlib.sha256(patch).hexdigest()
        result = self.dispatch(slot, family, "execution", "no-network",
                               patch={"base": self.base, "sha256": digest},
                               artifacts={"patch": str(path)},
                               output="Changed the file. Check fixture: passed.")
        return patch, digest, result

    def proposal(self, slot, result, success=True):
        record = self.state / f"{slot}.json"
        self.record(record, json.dumps(result).encode())
        return self.run_helper("proposal", "--state", self.state, "--candidate", slot,
                               "--dispatch", record, "--artifact-root", self.artifacts,
                               success=success)

    def review(self, report, success=True):
        result = self.dispatch("review", "antigravity", "review", "read-only",
                               output=json.dumps(report))
        record = self.state / "review.json"
        self.record(record, json.dumps(result).encode())
        return self.run_helper("review", "--state", self.state, "--dispatch", record,
                               success=success)

    def prepare_review(self):
        self.prepare()
        fingerprints = {}
        for slot, family in (("A", "codex"), ("B", "claude-code")):
            _, fingerprints[slot], result = self.patch_fixture(slot, family)
            self.proposal(slot, result)
        return {"base": self.base, "patches": fingerprints, "coverage": "document.txt",
                "verdicts": {"A": "PASS", "B": "PASS"}, "findings": [],
                "selection": "A", "rationale": "The candidate meets the requirement."}

    def assert_host_unchanged(self):
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").decode().strip(), self.base)
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), self.index)
        self.assertEqual(self.git(self.repo, "for-each-ref"), self.refs)
        self.assertEqual((self.repo / "document.txt").read_text(), "original\n")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), b"")

    def test_independent_patches_and_review_alternatives_leave_host_unchanged(self):
        round_setup = self.prepare()
        self.assertEqual(set(round_setup["worktrees"]), {"A", "B", "review"})
        for tree in round_setup["worktrees"].values():
            self.assertEqual(self.git(Path(tree), "rev-parse", "HEAD").decode().strip(), self.base)
            self.assertEqual(self.git(Path(tree), "branch", "--show-current"), b"")
        fingerprints = {}
        for slot, family in (("A", "codex"), ("B", "claude-code")):
            patch, digest, result = self.patch_fixture(slot, family)
            evidence = self.proposal(slot, result)
            self.assertEqual(Path(evidence["patch"]).read_bytes(), patch)
            self.assertEqual(evidence["sha256"], digest)
            fingerprints[slot] = digest
        self.assertNotEqual(fingerprints["A"], fingerprints["B"])
        self.assertEqual((self.state / "review" / "document.txt").read_text(), "original\n")
        report = {"base": self.base, "patches": fingerprints, "coverage": "document.txt",
                  "verdicts": {"A": "PASS", "B": "PASS"}, "findings": [],
                  "parts": [{"candidate": "A", "path": "document.txt", "hunk": "@@ -1 +1 @@"}],
                  "rationale": "The host retains its intake and selection duties."}
        for selection in ("A", "B", "parts", "reject"):
            result = self.review(dict(report, selection=selection))
            self.assertEqual(result["status"], "READY_FOR_INTAKE")
            self.assertEqual(result["selection"], selection)
            self.assert_host_unchanged()
        mismatched = dict(fingerprints, A="0" * 64)
        failure = self.review(dict(report, selection="A", patches=mismatched), success=False)
        self.assertEqual(failure["status"], "BLOCKED")
        self.clean_up()
        self.assertEqual(self.git(self.repo, "worktree", "list", "--porcelain").count(b"worktree "), 1)
        self.assert_host_unchanged()

    def test_antigravity_writer_and_older_transport_are_unavailable(self):
        self.transport.write_text('print("unsupported help")\n')
        for arguments in (("--reviewer", "codex"), ("--reviewer", "claude-code"),
                          ("--writers", "antigravity", "codex"), ()):
            result = self.prepare(*arguments, success=False)
            self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(list(self.state_parent.iterdir()), [])
        self.assert_host_unchanged()

    def test_held_or_partial_dispatch_cannot_become_a_patch(self):
        self.prepare()
        for status in ("USER_INPUT_REQUIRED", "CONSULTATION_REQUIRED", "BLOCKED",
                       "UNAVAILABLE", "FAILED", "CANCELLED"):
            result = {"schema_version": 1, "results": [{"status": status}]}
            self.assertEqual(self.proposal("A", result, success=False)["status"], status)
            self.assertFalse((self.state / "A.patch").exists())
        self.assertTrue((self.state / "A").exists())
        self.assert_host_unchanged()

    def test_patch_bytes_and_artifact_location_are_checked(self):
        self.prepare()
        _, _, result = self.patch_fixture("A", "codex")
        misplaced = self.parent / "changes.patch"
        item = result["results"][0]
        patch = Path(item["artifacts"]["patch"])
        original = patch.read_bytes()
        item["artifacts"]["patch"] = str(misplaced)
        self.record(misplaced, original)
        self.assertIn("transport run directory", self.proposal("A", result, False)["reason"])
        item["artifacts"]["patch"] = str(patch)
        patch.unlink()
        patch.symlink_to(misplaced)
        self.assertEqual(self.proposal("A", result, False)["status"], "BLOCKED")
        patch.unlink()
        self.record(patch, original + b"altered")
        self.assertIn("digest mismatch", self.proposal("A", result, False)["reason"])
        self.record(patch, original)
        result["target_identity"] = dict(result["target_identity"], round="stale")
        self.assertIn("target differs", self.proposal("A", result, False)["reason"])
        self.assertFalse((self.state / "A.patch").exists())
        self.assert_host_unchanged()

    def test_patch_accepts_root_alias_and_refuses_run_directory_alias(self):
        self.prepare()
        patch, digest, result = self.patch_fixture("A", "codex")
        root_alias = self.parent / "alias"
        root_alias.symlink_to(self.artifacts, target_is_directory=True)
        run_alias = self.artifacts / "run-alias"
        run_alias.symlink_to(self.artifacts / "A", target_is_directory=True)
        result["results"][0]["artifacts"]["patch"] = str(root_alias / "run-alias" / "changes.patch")
        self.assertIn("traverses a symlink", self.proposal("A", result, False)["reason"])
        result["results"][0]["artifacts"]["patch"] = str(root_alias / "A" / "changes.patch")
        evidence = self.proposal("A", result)
        self.assertEqual(evidence["sha256"], digest)
        self.assertEqual(Path(evidence["patch"]).read_bytes(), patch)

    def test_dirty_host_and_base_drift_block(self):
        (self.repo / "document.txt").write_text("local change\n")
        result = self.prepare(success=False)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(list(self.state_parent.iterdir()), [])
        self.assertEqual((self.repo / "document.txt").read_text(), "local change\n")
        (self.repo / "document.txt").write_text("original\n")
        self.prepare()
        self.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=f@example.invalid",
                 "commit", "--quiet", "--allow-empty", "-m", "concurrent change")
        result = self.run_helper("check-base", "--state", self.state, success=False)
        self.assertIn("refs", result["reason"])

    def test_shared_config_drift_stops_proposal_and_base_check(self):
        self.prepare()
        _, _, dispatch = self.patch_fixture("A", "codex")
        path = self.repo / ".git" / "config"
        original = path.read_bytes()
        try:
            self.git(self.repo, "config", "core.fsmonitor", "unexpected-hook")
            result = self.proposal("A", dispatch, success=False)
            self.assertIn("Git metadata changed", result["reason"])
            result = self.run_helper("check-base", "--state", self.state, success=False)
            self.assertIn("Git metadata changed", result["reason"])
            self.assertFalse((self.state / "A.patch").exists())
        finally:
            path.write_bytes(original)
        self.assert_host_unchanged()

    def test_round_ignores_unrelated_worktree_registration_remote_refs_and_stash(self):
        self.prepare()
        unrelated = self.parent / "unrelated"
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", self.base)
        self.git(self.repo, "worktree", "add", "--detach", str(unrelated), self.base)
        try:
            (unrelated / "document.txt").write_text("unrelated changes\n")
            self.git(unrelated, "stash", "push", "-m", "unrelated changes")
            self.git(unrelated, "rev-parse", "--verify", "refs/stash")
            result = self.run_helper("check-base", "--state", self.state)
            self.assertTrue(result["clean"])
        finally:
            self.git(self.repo, "worktree", "remove", str(unrelated))
        self.assertTrue(self.run_helper("check-base", "--state", self.state)["clean"])
        self.git(self.repo, "update-ref", "refs/heads/changed-local", self.base)
        result = self.run_helper("check-base", "--state", self.state, success=False)
        self.assertIn("shared Git refs changed", result["reason"])
        self.git(self.repo, "update-ref", "-d", "refs/heads/changed-local")
        self.git(self.repo, "worktree", "lock", str(self.state / "review"))
        try:
            result = self.run_helper("check-base", "--state", self.state, success=False)
            self.assertIn("round worktree registration changed", result["reason"])
        finally:
            self.git(self.repo, "worktree", "unlock", str(self.state / "review"))

    def test_worktree_config_hooks_and_included_config_drift(self):
        self.git(self.repo, "config", "extensions.worktreeConfig", "true")
        include = self.parent / "included.config"
        self.git(self.repo, "config", "include.path", str(include))
        self.prepare()
        config = Path(self.git(self.state / "A", "rev-parse", "--absolute-git-dir")
                      .decode().strip()) / "config.worktree"
        for path, content, reason in (
            (config, "[core]\n\tignorecase = true\n", "Git metadata changed"),
            (self.repo / ".git" / "hooks" / "pre-commit", "unexpected", "Git hooks changed"),
            (include, "[core]\n\tignorecase = true\n", "effective Git configuration"),
        ):
            with self.subTest(path=path):
                path.write_text(content)
                try:
                    result = self.run_helper("check-base", "--state", self.state, success=False)
                    self.assertIn(reason, result["reason"])
                finally:
                    path.unlink()

    def test_report_validation_and_review_worktree_cleanliness(self):
        report = self.prepare_review()
        suggestion = {"id": "F1", "candidate": "A", "severity": "Suggestion",
                      "location": "document.txt:1", "evidence": "Optional alternative."}
        accepted = self.review(dict(report, findings=[suggestion]))
        self.assertTrue(accepted["assessment_complete"])
        assessment = self.review(dict(report, verdicts={"A": "UNASSESSED", "B": "PASS"}))
        self.assertFalse(assessment["assessment_complete"])
        defect = dict(suggestion, severity="Important")
        for invalid, reason in (
            (dict(report, selection="parts"), "candidate, path and hunk"),
            (dict(report, selection="parts", parts=[{
                "candidate": {"label": "A"}, "path": "document.txt", "hunk": "@@ -1 +1 @@",
            }]), "candidate, path and hunk"),
            (dict(report, coverage=""), "coverage"),
            (dict(report, rationale=""), "rationale"),
            (dict(report, findings=[suggestion, defect]), "unique IDs"),
            (dict(report, findings=[defect]), "disagree"),
            (dict(report, findings=[dict(suggestion, candidate=["A"])]), "unique IDs"),
        ):
            self.assertIn(reason, self.review(invalid, success=False)["reason"])
        (self.state / "review" / "document.txt").write_text("modified by reviewer\n")
        self.assertIn("must be clean", self.review(report, success=False)["reason"])

    def test_review_refuses_patch_changed_after_initial_intake(self):
        report = self.prepare_review()
        substitute = (self.state / "A.patch").read_bytes() + b"replacement"
        self.record(self.state / "A.patch", substitute)
        report["patches"]["A"] = hashlib.sha256(substitute).hexdigest()
        self.assertIn("changed after capture", self.review(report, success=False)["reason"])

    def test_prepare_rejects_git_operation_hidden_paths_and_nested_state(self):
        marker = self.repo / ".git" / "MERGE_HEAD"
        marker.write_text(self.base + "\n")
        self.assertIn("operation is in progress", self.prepare(success=False)["reason"])
        marker.unlink()
        self.git(self.repo, "update-index", "--assume-unchanged", "document.txt")
        self.assertIn("assume-unchanged", self.prepare(success=False)["reason"])
        self.git(self.repo, "update-index", "--no-assume-unchanged", "document.txt")
        self.git(self.repo, "config", "core.sparseCheckout", "true")
        self.assertIn("sparse checkout", self.prepare(success=False)["reason"])
        self.git(self.repo, "config", "--unset", "core.sparseCheckout")
        (self.repo / ".git" / "info" / "exclude").write_text("nested-state/\n")
        self.state_parent = self.repo / "nested-state"
        self.state_parent.mkdir(mode=0o700)
        self.assertIn("outside every checkout", self.prepare(success=False)["reason"])

    def test_cleanup_preserves_foreign_path_and_removes_other_worktrees(self):
        self.prepare()
        foreign = self.state / "A"
        self.git(self.repo, "worktree", "remove", str(foreign))
        foreign.mkdir()
        (foreign / "keep.txt").write_text("untouched")
        result = self.run_helper("cleanup", "--state", self.state, "--delegates-stopped",
                                 success=False)
        self.assertEqual(result["retained"], [str(foreign)])
        self.assertEqual((foreign / "keep.txt").read_text(), "untouched")
        self.assertFalse((self.state / "B").exists())
        self.assertFalse((self.state / "review").exists())
        (foreign / "keep.txt").unlink()
        foreign.rmdir()

    def test_partial_prepare_preserves_original_error_and_attempts_rollback(self):
        real_git = workflow.git
        for fail_remove in (False, True):
            def failing_git(repo, *args):
                if args[:2] == ("worktree", "add") and Path(args[-2]).name == "review":
                    raise ValueError("fixture add failed")
                if fail_remove and args[:2] == ("worktree", "remove") and Path(args[-1]).name == "B":
                    raise ValueError("fixture remove failed")
                return real_git(repo, *args)

            with patch.object(workflow, "git", side_effect=failing_git):
                with self.assertRaises(workflow.PreparationFailed) as caught:
                    workflow.prepare(self.repo, self.base, self.state_parent, self.transport,
                                     "antigravity", ("codex", "claude-code"))
            failure = caught.exception
            self.assertEqual(str(failure), "fixture add failed")
            self.assertFalse((failure.state / "A").exists())
            if fail_remove:
                self.assertEqual(failure.retained, [str(failure.state / "B")])
                self.git(self.repo, "worktree", "remove", str(failure.state / "B"))
            else:
                self.assertFalse(failure.state.exists())


if __name__ == "__main__":
    unittest.main()
