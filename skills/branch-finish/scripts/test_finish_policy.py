"""Synthetic forge records. No external commands or branch changes."""

import unittest
from pathlib import Path

import finish_policy as policy


class FinishPolicyTests(unittest.TestCase):
    def test_both_cleanup_paths_use_the_same_gate(self):
        root = Path(__file__).resolve().parents[1]
        options = (root / "finish-options.md").read_text(encoding="utf-8")
        for heading in ("## `MERGE_ON_FORGE`", "## Cleanup of an already merged pull request"):
            self.assertIn(heading, options)
            section = options.split(heading, 1)[1].split("\n## ", 1)[0]
            self.assertIn("ownership-and-cleanup.md", section)
            self.assertIn("deletion gate", section.lower())
        self.assertNotIn("git push <remote> --delete", options)
        self.assertIn("policy.squash_args(", options)
        gate = (root / "ownership-and-cleanup.md").read_text(encoding="utf-8")
        self.assertIn("--force-with-lease=refs/heads/<branch>:<headRefOid>", gate)

    def test_subject_is_one_argument(self):
        title = '-- Огляд\u00a0"перший" & другий; $5 👩\u200d💻'
        args = policy.squash_args("example/demo", 17, "a" * 40, title, "body file")
        self.assertEqual(args,
            ["gh", "pr", "merge", "17", "--repo", "example/demo", "--squash",
             "--match-head-commit", "a" * 40, "--subject=" + title, "--body-file", "body file"],
        )

    def test_subject_limit_preserves_the_exact_title(self):
        title = "О" * 72
        args = policy.squash_args("example/demo", 17, "a"*40, title, "body")
        self.assertIn("--subject=" + title, args)
        with self.assertRaises(ValueError):
            policy.squash_args("example/demo", 17, "a"*40, title + "Я", "body")

    def test_title_controls(self):
        for char in "\u0085\ud800\u2028\u2029\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069":
            with self.subTest(code=ord(char)), self.assertRaises(ValueError):
                policy.squash_args("example/demo", 17, "a"*40, "A"+char+"B", "body")

    def test_number_and_long_pin(self):
        for number in (True, 0, -1, "17"):
            with self.assertRaises(ValueError):
                policy.squash_args("example/demo", number, "a"*40, "title", "body")
        args = policy.squash_args("example/demo", 17, "a"*64, "שלום", "body")
        self.assertEqual(args[args.index("--match-head-commit")+1], "a"*64)
        self.assertIn("--subject=שלום", args)

    def test_invalid_title_and_pin(self):
        for title, sha in [("", "a"*40), ("   ", "a"*40), (None, "a"*40),
                           ("two\nlines", "a"*40), ("title", "abc"), ("title", "0"*40)]:
            with self.assertRaises(ValueError):
                policy.squash_args("example/demo", 17, sha, title, "body")

    def test_title_needs_a_visible_character(self):
        blanks = "\u00a0\u3000\u200b\u2060\ufeff\u0301\u115f\u1160\u2800\u3164\uffa0"
        for title in (*blanks, " \u200b\u3164 "):
            with self.subTest(title=ascii(title)):
                with self.assertRaises(ValueError):
                    policy.squash_args("example/demo", 17, "a"*40, title, "body")
                args = policy.squash_args("example/demo", 17, "a"*40, "A" + title, "body")
                self.assertIn("--subject=A" + title, args)

    def test_deletion_fails_closed_even_when_trees_match(self):
        record = dict(target_ref="refs/heads/topic", base_ref="refs/heads/release",
                      default_ref="refs/heads/main", verified_sha="a"*40, tip="a"*40,
                      destination_matches=True, authorized=True, tree_verified=True)
        for change in (dict(tip="b"*40), dict(destination_matches=False),
                       dict(authorized=None), dict(authorized="yes"), dict(tree_verified=False),
                       dict(verified_sha=None, tip=None)):
            self.assertFalse(policy.deletion_allowed(**{**record, **change}))
        self.assertTrue(policy.deletion_allowed(**record))

    def test_protected_or_unknown_refs_are_never_deleted(self):
        record = dict(target_ref="refs/heads/topic", base_ref="refs/heads/release",
                      default_ref="refs/heads/main", verified_sha="a"*40, tip="a"*40,
                      destination_matches=True, authorized=True, tree_verified=True)
        changes = [dict(target_ref="refs/heads/release"), dict(target_ref="refs/heads/main")]
        changes += [{name: value} for name in ("target_ref", "base_ref", "default_ref")
                    for value in (None, "", "topic", "refs/heads/", "refs/tags/topic")]
        for change in changes:
            with self.subTest(change=change):
                self.assertFalse(policy.deletion_allowed(**{**record, **change}))
        for name in ("main", "release"):
            self.assertFalse(policy.force_deletion_allowed(
                **{**record, "target_ref": "refs/heads/" + name}, branch=name,
                authorized_branch=name, head_tree="b"*40, merge_tree="b"*40))

    def test_force_requires_named_permission_and_equal_trees(self):
        record = dict(target_ref="refs/heads/topic", base_ref="refs/heads/main",
                      default_ref="refs/heads/main", verified_sha="a"*40, tip="a"*40,
                      destination_matches=True, authorized=True, tree_verified=True, branch="topic",
                      authorized_branch="topic", head_tree="b"*40, merge_tree="b"*40)
        self.assertTrue(policy.force_deletion_allowed(**record))
        for change in (dict(authorized_branch=None), dict(authorized_branch="other"),
                       dict(tip="c"*40), dict(authorized=False), dict(merge_tree="d"*40),
                       dict(head_tree=None, merge_tree=None), dict(destination_matches=False),
                       dict(target_ref="refs/heads/other")):
            self.assertFalse(policy.force_deletion_allowed(**{**record, **change}))

    def test_enterprise_repository_keeps_the_verified_host(self):
        for repo in ("forge.example.org/team/demo", "forge.example.org:8443/team/demo",
                     "user_enterprise/demo", "forge.example.org/user_enterprise/demo"):
            args = policy.squash_args(repo, 17, "a"*40, "title", Path("body"))
            self.assertEqual(args[args.index("--repo")+1], repo)

    def test_invalid_repository_or_path(self):
        for repo, body in [(None, "body"), ("", "body"), ("owner", "body"),
                           ("host/owner/..", "body"), ("host/a/b/c", "body"),
                           ("owner/repo", None), ("owner/repo", ""), ("owner/repo", "-")]:
            with self.assertRaises(ValueError):
                policy.squash_args(repo, 17, "a"*40, "title", body)

    def test_only_safe_owned_workspace(self):
        for owner in ("USER_OWNED", "UNKNOWN", "SKILL_OWNED"):
            for safe in (True, False, None):
                for authorized in (True, False, None):
                    self.assertEqual(policy.worktree_removal_allowed(
                        ownership=owner, files_safe=safe, authorized=authorized),
                        owner == "SKILL_OWNED" and safe is True and authorized is True)


if __name__ == "__main__":
    unittest.main()
