"""Synthetic forge records. No external commands or branch changes."""

import unittest
from pathlib import Path
from unittest.mock import Mock

import finish_policy as policy


class FinishPolicyTests(unittest.TestCase):
    def test_both_cleanup_paths_use_the_same_gate(self):
        root = Path(__file__).resolve().parents[1]
        options = (root / "finish-options.md").read_text(encoding="utf-8")
        self.assertEqual(options.lower().count("shared deletion gate"), 2)
        self.assertNotIn("git push <remote> --delete", options)
        self.assertIn("policy.squash_args(", options)
        gate = (root / "ownership-and-cleanup.md").read_text(encoding="utf-8")
        self.assertIn("--force-with-lease=refs/heads/<branch>:<headRefOid>", gate)

    def test_subject_is_one_argument(self):
        cli = Mock()
        title = 'Огляд "перший" і другий'
        args = policy.squash_args("example/demo", 17, "a" * 40, title, "body file")
        cli(args, shell=False, check=True)
        cli.assert_called_once_with(
            ["gh", "pr", "merge", "17", "--repo", "example/demo", "--squash",
             "--match-head-commit", "a" * 40, "--subject=" + title, "--body-file", "body file"],
            shell=False, check=True)

    def test_invalid_title_and_pin(self):
        for title, sha in [("two\nlines", "a"*40), ("title", "abc"), ("title", "0"*40)]:
            with self.assertRaises(ValueError):
                policy.squash_args("example/demo", 17, sha, title, "body")

    def test_deletion_fails_closed_even_when_trees_match(self):
        record = dict(verified_sha="a"*40, tip="a"*40, destination_matches=True,
                      authorized=True, tree_verified=True)
        delete = Mock()
        for change in (dict(tip="b"*40), dict(destination_matches=False),
                       dict(authorized=None), dict(authorized="yes"), dict(tree_verified=False),
                       dict(verified_sha=None, tip=None)):
            if policy.deletion_allowed(**{**record, **change}):
                delete()
        delete.assert_not_called()
        if policy.deletion_allowed(**record):
            delete()
        delete.assert_called_once()

    def test_only_safe_owned_workspace(self):
        for owner in ("USER_OWNED", "UNKNOWN", "SKILL_OWNED"):
            for safe in (True, False, None):
                for authorized in (True, False, None):
                    self.assertEqual(policy.worktree_removal_allowed(
                        ownership=owner, files_safe=safe, authorized=authorized),
                        owner == "SKILL_OWNED" and safe is True and authorized is True)


if __name__ == "__main__":
    unittest.main()
