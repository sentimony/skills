"""Tests for session_events.py; run standalone with `python test_session_events.py`. Synthetic transcripts only."""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_events as se  # noqa: E402

FAKE_TOKEN = "ghp_" + "A" * 20


def user(text, ts, **extra):
    return {"type": "user", "timestamp": ts, "message": {"content": text}, **extra}


def call(cid, cmd, ts, name="Bash"):
    return {"type": "assistant", "timestamp": ts, "message": {"content": [
        {"type": "tool_use", "id": cid, "name": name, "input": {"command": cmd}}]}}


def result(cid, text, ts, **extra):
    return {"type": "user", "timestamp": ts, "message": {"content": [
        {"type": "tool_result", "tool_use_id": cid, "content": text, **extra}]}}


def report(ts):
    return {"type": "assistant", "timestamp": ts, "message": {"content": [
        {"type": "text", "text": "Done.\nLearnings: 2 -> /tmp/x/AGENTS.md"}]}}


BASE = [
    user("use pnpm here", "t01"),
    call("c1", "npm install", "t02"),
    result("c1", "Exit code 1\nnpm ERR! use pnpm", "t03"),
    call("c2", "npm install --legacy", "t04"),
    result("c2", "ok", "t05"),
    user("<system-reminder>reminder only</system-reminder>", "t06"),
    {"type": "system", "subtype": "compact_boundary", "timestamp": "t07"},
    user("summary of the session", "t08", isCompactSummary=True),
    report("t09"),
    user("TOKEN=abc123 was wrong, use the other", "t10"),
    call("c3", "cat SKILL.md", "t11", name="Read"),
    result("c3", "doc says <error> and exit code 9 in prose", "t12"),
    call("c4", "ls /nope", "t13"),
    result("c4", "<tool_use_error>bad</tool_use_error>", "t14", is_error=True),
]


def run(argv, home):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = se.main(argv, home=home, now=0)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class SessionEventsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def transcript(self, records, name="s.jsonl"):
        path = self.dir / name
        path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
        return str(path)

    def test_all_lists_three_groups(self):
        code, out, _ = run(["--all", "--transcript", self.transcript(BASE)], self.dir)
        self.assertEqual(code, 0)
        self.assertIn("typed by the user: 2", out)
        self.assertNotIn("reminder only", out)
        self.assertIn("failed results: 2", out)
        # The summary right after a boundary is the same compaction.
        self.assertIn("compactions: 1", out)
        self.assertIn("compact boundary", out)
        self.assertNotIn("compaction summary", out)

    def test_summary_without_boundary_is_listed(self):
        records = [user("hi", "t1"), user("summary", "t2", isCompactSummary=True)]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("compactions: 1", out)
        self.assertIn("compaction summary", out)
        self.assertIn("typed by the user: 1", out)

    def test_failed_command_shows_later_working_form(self):
        _, out, _ = run(["--all", "--transcript", self.transcript(BASE)], self.dir)
        self.assertIn("call #2 Bash: npm install", out)
        self.assertIn("later #4 succeeded: npm install --legacy", out)

    def test_prose_in_a_successful_result_is_no_failure(self):
        _, out, _ = run(["--all", "--transcript", self.transcript(BASE)], self.dir)
        self.assertNotIn("doc says", out)

    def test_default_starts_after_previous_report(self):
        _, out, _ = run(["--transcript", self.transcript(BASE)], self.dir)
        self.assertIn("since previous report: record #9", out)
        self.assertIn("typed by the user: 1", out)
        self.assertNotIn("use pnpm here", out)
        self.assertIn("failed results: 1", out)
        self.assertIn("compactions: 0", out)

    def test_template_report_line_is_no_boundary(self):
        records = [user("hi", "t1"), {"type": "assistant", "timestamp": "t2", "message": {
            "content": [{"type": "text", "text": "Learnings: <n> -> <file>"}]}}]
        _, out, _ = run(["--transcript", self.transcript(records)], self.dir)
        self.assertIn("none (whole session)", out)

    def test_secrets_are_masked_in_lists_and_around(self):
        records = [user("here is TOKEN=abc123 and %s" % FAKE_TOKEN, "t1")]
        path = self.transcript(records)
        for argv in (["--all"], ["--around", "1"]):
            _, out, _ = run(argv + ["--transcript", path], self.dir)
            self.assertNotIn("abc123", out)
            self.assertNotIn(FAKE_TOKEN, out)
            self.assertIn("<redacted>", out)

    def test_quoted_values_and_other_token_prefixes_are_masked(self):
        records = [user('config {"api_key": "two words secret", \'PASSWORD\': \'x y z\'} %s %s %s' % (
            "gho_" + "B" * 20, "xoxb-" + "1" * 12, "AKIA" + "C" * 16), "t1")]
        path = self.transcript(records)
        for argv in (["--all"], ["--around", "1"]):
            _, out, _ = run(argv + ["--transcript", path], self.dir)
            for leaked in ("two words secret", "words", "x y z", "gho_B", "xoxb-1", "AKIACCC"):
                self.assertNotIn(leaked, out)

    def test_authorization_headers_and_secret_options_are_masked(self):
        records = [user('curl -H "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload" -H "Authorization: Basic dTpw" '
                        'tool --password hunter2 --api-key=abc123xyz --token  tok-9876 '
                        "--secret 'first second' --passwd \"third fourth\" --no-secret-here", "t1")]
        path = self.transcript(records)
        for argv in (["--all"], ["--around", "1"]):
            _, out, _ = run(argv + ["--transcript", path], self.dir)
            for leaked in ("eyJhbGci", "dTpw", "hunter2", "abc123xyz", "tok-9876", "first", "second", "third",
                           "fourth"):
                self.assertNotIn(leaked, out)
            self.assertIn("--no-secret-here", out)

    def test_ordinary_words_around_credentials_stay_readable(self):
        text = "Set the token lifetime to one hour, use Basic auth later, the Bearer scheme and Bearer authentication"
        _, out, _ = run(["--all", "--transcript", self.transcript([user(text, "t1")])], self.dir)
        self.assertIn(text, out)

    def test_a_long_run_of_hyphens_is_redacted_in_linear_time(self):
        started = time.time()
        _, out, _ = run(["--all", "--transcript", self.transcript([user("-" * 200000 + " tail", "t1")])], self.dir)
        self.assertLess(time.time() - started, 5)

    def test_triple_quoted_values_are_masked(self):
        records = [user('config API_KEY = """line one secret\nline two secret""" done', "t1")]
        path = self.transcript(records)
        for argv in (["--all"], ["--around", "1"]):
            _, out, _ = run(argv + ["--transcript", path], self.dir)
            self.assertNotIn("secret", out)
            self.assertIn("<redacted>", out)

    def test_triple_quoted_value_with_an_escaped_delimiter_is_masked(self):
        for text, leaked in (
                ('API_KEY = """head \\""" tail-one tail-two""" and PASSWORD = \'\'\'a \\\'\'\' b-tail\'\'\' end',
                 ("head", "tail-one", "tail-two", "b-tail")),
                ('API_KEY = """private text\\', ("private", "text")),
                ("PASSWORD = '''private text\\", ("private", "text"))):
            path = self.transcript([user(text, "t1")])
            for argv in (["--all"], ["--around", "1"]):
                code, out, _ = run(argv + ["--transcript", path], self.dir)
                self.assertEqual(code, 0)
                self.assertIn("<redacted>", out)
                for word in leaked:
                    self.assertNotIn(word, out)

    def test_invalid_utf8_and_odd_tool_input_do_not_crash(self):
        path = self.dir / "bad.jsonl"
        good = json.dumps(user("use pnpm here", "t1")).encode()
        odd = json.dumps({"type": "assistant", "timestamp": "t2", "message": {"content": [
            {"type": "tool_use", "id": "c9", "name": "Bash", "input": "not a dict"}]}}).encode()
        path.write_bytes(good + b"\n" + b"\xff\xfe broken\n" + odd + b"\n")
        for argv in (["--all"], ["--around", "2"]):
            code, out, _ = run(argv + ["--transcript", str(path)], self.dir)
            self.assertEqual(code, 0)
            self.assertTrue(out)

    def test_codex_rollout_with_a_damaged_header_is_still_read(self):
        def msg(text):
            return json.dumps({"type": "response_item", "timestamp": "t1", "payload": {
                "type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}).encode()
        path = self.dir / "rollout.jsonl"
        header = b'{"type": "session_meta", "timestamp": "t0", "payload": {"cwd": "bad\xff"}}'
        unknown = json.dumps({"type": "dynamic_tools_updated", "timestamp": "t0b", "payload": [1, 2]}).encode()
        path.write_bytes(header + b"\n" + unknown + b"\n" + msg("please use rg") + b"\n")
        _, out, _ = run(["--all", "--transcript", str(path)], self.dir)
        self.assertIn("typed by the user: 1", out)
        self.assertIn("please use rg", out)

    def test_a_record_with_invalid_utf8_is_skipped_not_decoded(self):
        path = self.dir / "damaged.jsonl"
        damaged = b'{"type": "user", "timestamp": "t2", "message": {"content": "API_KEY\xef=hunter2-secret"}}'
        path.write_bytes(json.dumps(user("use pnpm here", "t1")).encode() + b"\n" + damaged + b"\n")
        for argv in (["--all"], ["--around", "1"]):
            code, out, _ = run(argv + ["--transcript", str(path)], self.dir)
            self.assertEqual(code, 0)
            self.assertNotIn("hunter2", out)
            self.assertNotIn("API_KEY", out)

    def test_user_text_in_content_blocks_is_typed(self):
        records = [{"type": "user", "timestamp": "t1", "message": {"content": [
            {"type": "image", "source": {}}, {"type": "text", "text": "this layout is wrong"}]}}]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("typed by the user: 1", out)
        self.assertIn("this layout is wrong", out)

    def test_limit_applies_to_compactions_too(self):
        records = [{"type": "system", "subtype": "compact_boundary", "timestamp": "t%d" % i}
                   for i in range(4)]
        _, out, err = run(["--all", "--limit", "1", "--transcript", self.transcript(records)],
                          self.dir)
        self.assertIn("compactions: 4", out)
        self.assertEqual(out.count("compact boundary"), 1)
        self.assertIn("3 compactions omitted", err)

    def test_excerpts_are_bounded(self):
        records = [user("x " * 2000, "t1"), call("c", "echo " + "y" * 3000, "t2"),
                   result("c", "Exit code 2\n" + "z" * 3000, "t3")]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertLess(max(len(line) for line in out.splitlines()), 320)
        _, around, _ = run(["--around", "1", "--transcript", self.transcript(records)], self.dir)
        self.assertLess(max(len(line) for line in around.splitlines()), 2100)

    def test_around_marks_the_record_with_neighbors(self):
        _, out, _ = run(["--around", "3", "--context", "1", "--transcript",
                         self.transcript(BASE)], self.dir)
        lines = out.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith(">> #3"))
        self.assertIn("npm ERR! use pnpm", lines[1])

    def test_around_out_of_range_exits_2(self):
        code, _, err = run(["--around", "99", "--transcript", self.transcript(BASE)], self.dir)
        self.assertEqual(code, 2)
        self.assertIn("outside", err)

    def test_limit_keeps_newest_and_notes_omission(self):
        records = [user("m%d" % i, "t%02d" % i) for i in range(5)]
        _, out, err = run(["--all", "--limit", "2", "--transcript", self.transcript(records)],
                          self.dir)
        self.assertIn("m4", out)
        self.assertNotIn("m0", out)
        self.assertIn("3 typed messages omitted", err)

    def test_subagent_records_stay_out_of_main_transcript(self):
        records = [user("mine", "t1"), user("theirs", "t2", isSidechain=True)]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("mine", out)
        self.assertNotIn("theirs", out)

    def test_codex_rollout(self):
        def msg(text):
            return {"type": "response_item", "timestamp": "t1", "payload": {
                "type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}
        records = [
            {"type": "session_meta", "timestamp": "t0", "payload": {}},
            msg("<environment_context>x</environment_context>"),
            msg("please use rg"),
            {"type": "response_item", "timestamp": "t2", "payload": {
                "type": "function_call", "name": "exec_command", "call_id": "k",
                "arguments": json.dumps({"cmd": "grep -r x ."})}},
            {"type": "response_item", "timestamp": "t3", "payload": {
                "type": "function_call_output", "call_id": "k",
                "output": "Process exited with code 2\nboom"}},
            {"type": "compacted", "timestamp": "t4", "payload": {}},
        ]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("typed by the user: 1", out)
        self.assertIn("please use rg", out)
        self.assertIn("failed results: 1", out)
        self.assertIn("call #2 Bash: grep -r x .", out)
        self.assertIn("compactions: 1", out)

    def test_codex_report_line_is_the_boundary(self):
        def item(role, text, ts):
            kind = "input_text" if role == "user" else "output_text"
            return {"type": "response_item", "timestamp": ts, "payload": {
                "type": "message", "role": role, "content": [{"type": kind, "text": text}]}}
        records = [
            {"type": "session_meta", "timestamp": "t0", "payload": {}},
            item("user", "old correction", "t1"),
            item("assistant", "Done.\nLearnings: 1 -> /tmp/x/AGENTS.md", "t2"),
            item("user", "new correction", "t3"),
        ]
        _, out, _ = run(["--transcript", self.transcript(records)], self.dir)
        self.assertIn("new correction", out)
        self.assertNotIn("old correction", out)

    def test_finds_transcript_by_session_id_in_a_fake_home(self):
        home = self.dir / "home"
        path = home / ".claude/projects/-p/abc-123.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(user("hello there", "t1")) + "\n", encoding="utf-8")
        old = os.environ.get(se.SESSION_ENV)
        os.environ[se.SESSION_ENV] = "abc-123"
        os.environ.pop(se.CODEX_ENV, None)
        try:
            code, out, _ = run(["--all"], home)
        finally:
            if old is None:
                os.environ.pop(se.SESSION_ENV, None)
            else:
                os.environ[se.SESSION_ENV] = old
        self.assertEqual(code, 0)
        self.assertIn("hello there", out)

    def test_not_found_exits_4(self):
        os.environ.pop(se.SESSION_ENV, None)
        os.environ.pop(se.CODEX_ENV, None)
        code, _, err = run(["--cwd", "/nowhere"], self.dir)
        self.assertEqual(code, 4)

    def test_source_writes_nothing_and_has_no_network(self):
        source = Path(se.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "write_text", "open(path, \"w"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
