#!/usr/bin/env python3
"""Tests for the commit-msg hook: real commits in a temporary repository."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "commit-msg"
DASHES = [chr(code) for code in (*range(0x2010, 0x2016), 0x2212)]
DASH = chr(0x2014)
# Curly quotes, an ellipsis, an arrow and an approximation sign share bytes with the dashes.
NEIGHBOURS = "".join(chr(code) for code in (0x2016, 0x201C, 0x201D, 0x2026, 0x2192, 0x2211, 0x2213, 0x2248))
SCISSORS = " ------------------------ >8 ------------------------"


class CommitMsgTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dashfix-commit-msg-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.tmp), XDG_CONFIG_HOME=str(self.tmp / "config"), GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@invalid", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@invalid")
        self.git("init", "-q", str(self.repo), cwd=self.tmp)
        hook = self.repo / ".git/hooks/commit-msg"
        hook.parent.mkdir(exist_ok=True)
        shutil.copy(HOOK, hook)
        hook.chmod(0o755)

    def git(self, *args, cwd=None, **env):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env={**self.env, **env}, capture_output=True,
                              text=True, encoding="utf-8")

    def commit(self, *args, message=None, config=(), **env):
        if message is not None:
            file = self.tmp / "message"
            file.write_text(message, encoding="utf-8")
            args = ("-F", str(file), *args)
        options = [part for item in config for part in ("-c", item)]
        return self.git(*options, "commit", "--allow-empty", *args, **env)

    def edited(self, message, *args, config=()):
        """Commit through an editor that writes the message above the template git shows."""
        text = self.tmp / "text"
        text.write_text(message, encoding="utf-8")
        editor = self.tmp / "editor"
        editor.write_text('#!/bin/sh\ncat "%s" "$1" > "%s.all" && cat "%s.all" > "$1"\n' % (text, text, text))
        editor.chmod(0o755)
        return self.commit(*args, config=config, GIT_EDITOR=str(editor))

    def assertBlocked(self, result, line):
        self.assertNotEqual(result.returncode, 0, "the commit went through")
        self.assertIn("dashfix: typographic dash", result.stderr)
        self.assertIn("  line %d: " % line, result.stderr)

    def assertPassed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_banned_dash_is_blocked_and_its_neighbours_pass(self):
        for char in DASHES:
            self.assertBlocked(self.commit(message="Subject\n\na%sb\n" % char), 3)
        self.assertPassed(self.commit(message="Subject - %s\n" % NEIGHBOURS))

    def test_a_comment_line_git_keeps_is_checked(self):
        self.assertBlocked(self.commit("-m", "Subject", "-m", "# a %s b" % DASH), 3)
        self.assertBlocked(self.commit(message="Subject\n\n# a %s b\n" % DASH), 3)

    def test_a_comment_line_git_drops_is_ignored(self):
        self.assertPassed(self.edited("Subject\n# a %s b\n" % DASH))
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.strip(), "Subject")
        self.assertPassed(self.commit(message="Subject\n# a %s b\n" % DASH, config=("commit.cleanup=strip",)))
        self.assertBlocked(self.edited("Subject %s\n" % DASH), 1)

    def test_a_cleanup_setting_that_keeps_comments_in_an_edited_message(self):
        for mode in ("whitespace", "verbatim", "scissors"):
            self.assertBlocked(self.edited("Subject\n# a %s b\n" % DASH, config=("commit.cleanup=" + mode,)), 2)

    def test_the_comment_character_of_the_repository(self):
        config = ("core.commentChar=;",)
        self.assertPassed(self.edited("Subject\n; a %s b\n" % DASH, config=config))
        self.assertBlocked(self.edited("Subject\n# a %s b\n" % DASH, config=config), 2)

    def test_the_comment_string_counts_only_where_git_reads_it(self):
        config = ("core.commentChar=#", "core.commentString=//", "commit.cleanup=strip")
        version = tuple(int(part) for part in self.git("version").stdout.split()[2].split(".")[:2])
        result = self.commit(message="Subject\n\n// a %s b\n" % DASH, config=config)
        if version >= (2, 45):
            self.assertPassed(result)
            self.assertNotIn("//", self.git("log", "-1", "--format=%B").stdout)
        else:
            self.assertBlocked(result, 3)

    def test_an_automatic_comment_character(self):
        config = ("core.commentChar=auto",)
        self.assertPassed(self.edited("Subject\n# a %s b\n" % DASH, config=config))
        self.assertBlocked(self.edited("Subject\n\na %s b\n" % DASH, config=config), 3)
        # Git reads the value in any case; no line starts with the word itself.
        config = ("core.commentChar=AUTO", "commit.cleanup=strip")
        self.assertPassed(self.commit(message="Subject\n# a %s b\n" % DASH, config=config))
        self.assertBlocked(self.commit(message="Subject\n\nAUTO %s b\n# c\n" % DASH, config=config), 3)
        # A scissors line with a character git never picks is text.
        config = ("core.commentChar=auto", "commit.cleanup=scissors")
        self.assertBlocked(self.edited("Subject\n\nX%s\na %s b\n" % (SCISSORS, DASH), config=config), 4)

    def test_the_diff_below_the_scissors_line_is_not_the_message(self):
        for config in ((), ("core.commentChar=auto",), ("core.commentChar=d",),
                       ("core.commentString=diff --git",)):
            (self.repo / "a").write_text("%s %s\n" % (DASH, config), encoding="utf-8")
            self.git("add", "a")
            self.assertPassed(self.edited("Subject\n", "-v", config=config))
            (self.repo / "a").write_text("%s staged %s\n" % (DASH, config), encoding="utf-8")
            self.git("add", "a")
            (self.repo / "a").write_text("%s not staged\n" % DASH, encoding="utf-8")
            self.assertPassed(self.edited("Subject\n", "-v", "-v", config=(*config, "commit.cleanup=verbatim")))
        self.assertBlocked(self.commit(message="Subject\n\n#%s\na %s b\n" % (SCISSORS, DASH)), 4)

    def test_a_scissors_line_inside_the_diff_does_not_name_the_comment_character(self):
        (self.repo / "a").write_text("%s\na %s b\n" % (SCISSORS, DASH), encoding="utf-8")
        (self.repo / "b").write_text("b\n", encoding="utf-8")
        self.git("add", "a", "b")
        self.assertPassed(self.edited("Subject\n", "-v", config=("core.commentChar=auto",)))

    def test_the_log_of_a_submodule_below_the_scissors_line_is_not_the_message(self):
        sub = self.repo / "sub"
        self.git("init", "-q", str(sub))
        for subject in ("one", "two %s three" % DASH):
            self.git("commit", "-q", "--allow-empty", "-m", subject, cwd=sub)
            self.git("add", "sub")
            result = self.edited("Subject\n", "-v", config=("diff.submodule=log",))
            self.assertPassed(result)
        self.assertIn("> two %s three" % DASH, (self.tmp / "text.all").read_text(encoding="utf-8"))

    def test_git_commit_v_cuts_at_the_first_scissors_line(self):
        (self.repo / "a").write_text("a", encoding="utf-8")
        self.git("add", "a")
        self.assertPassed(self.edited("Subject\n\n#%s\na %s b\n" % (SCISSORS, DASH), "-v"))
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.strip(), "Subject")

    def test_a_scissors_line_without_a_diff_below_cuts_only_with_that_cleanup(self):
        text = "Subject\n\n#%s\na %s b\n" % (SCISSORS, DASH)
        self.assertBlocked(self.edited(text), 4)
        self.assertBlocked(self.edited(text, config=("commit.cleanup=verbatim",)), 4)
        example = text.replace("\na ", "\n# Example\na ")
        self.assertBlocked(self.edited(example, config=("commit.cleanup=verbatim",)), 5)
        self.assertBlocked(self.edited(example.replace("\na ", "\ndiff --stat "), config=("commit.cleanup=verbatim",)), 5)
        for below in ("\n", "", "# Example\n\n"):
            self.assertBlocked(self.edited("Subject\n\n#%s\n%sdiff --git %s b\n" % (SCISSORS, below, DASH),
                                           config=("commit.cleanup=verbatim",)), 4 + below.count("\n"))
        self.assertPassed(self.edited(text, config=("commit.cleanup=scissors",)))
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.strip(), "Subject")

    def test_the_editor_set_to_true_keeps_the_message(self):
        (self.repo / "a").write_text(DASH, encoding="utf-8")
        self.git("add", "a")
        self.assertPassed(self.commit("-m", "Subject"))
        self.assertPassed(self.commit("--amend", "-v", GIT_EDITOR="true"))
        result = self.commit("--amend", "-v", GIT_EDITOR=":")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dashfix: typographic dash", result.stderr)

    def test_known_limit_the_cleanup_option_is_not_visible(self):
        text = "Subject\n# a %s b\n" % DASH
        self.assertPassed(self.edited(text, "--cleanup=whitespace"))
        self.assertIn(DASH, self.git("log", "-1", "--format=%B").stdout)
        self.assertBlocked(self.commit("--cleanup=strip", message=text), 2)

    def test_known_limit_the_verbose_option_is_not_visible_without_an_editor(self):
        self.assertBlocked(self.commit("-v", message="Subject\n\n#%s\na %s b\n" % (SCISSORS, DASH)), 4)

    def test_known_limit_the_automatic_character_is_a_guess(self):
        config = ("core.commentChar=auto", "commit.cleanup=strip")
        self.assertPassed(self.commit(message="Subject\n\n; a %s b\n" % DASH, config=config))
        self.assertIn(DASH, self.git("log", "-1", "--format=%B").stdout)

    def test_known_limit_a_diff_typed_below_a_scissors_line_is_cut(self):
        for header in ("diff --git", "Submodule"):
            text = "Subject\n\n#%s\n# Example\n%s %s b\n" % (SCISSORS, header, DASH)
            self.assertPassed(self.edited(text, config=("commit.cleanup=verbatim",)))
            self.assertIn(DASH, self.git("log", "-1", "--format=%B").stdout)

    def run_hook(self, text, *names):
        """Run the hook with only the named tools in PATH."""
        tools = Path(tempfile.mkdtemp(dir=self.tmp))
        for name in names:
            (tools / name).symlink_to(shutil.which(name))
        file = self.tmp / "message"
        file.write_text(text, encoding="utf-8")
        return subprocess.run([str(tools / "sh"), str(HOOK), str(file)], cwd=self.repo,
                              env={**self.env, "PATH": str(tools)}, capture_output=True, text=True, encoding="utf-8")

    def test_no_perl_is_needed(self):
        tools = ("sh", "git", "awk", "tail", "cut")
        self.assertBlocked(self.run_hook("a %s b\n" % DASH, *tools), 1)
        self.assertPassed(self.run_hook("a - b\n", *tools))

    def test_a_missing_awk_stops_the_commit(self):
        result = self.run_hook("a - b\n", "sh", "git", "tail", "cut")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("awk", result.stderr)


if __name__ == "__main__":
    unittest.main()
