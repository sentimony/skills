"""Tests for session_events.py; run standalone with `python test_session_events.py`. Synthetic transcripts only."""

import contextlib
import io
import json
import os
import sys
import tempfile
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

    def linked(self, *rows):
        # (uuid, parentUuid, record): Claude Code links each record to the one it follows.
        return self.transcript([{**record, "uuid": uuid, "parentUuid": parent}
                                for uuid, parent, record in rows])

    def test_rewound_message_is_marked_with_the_calls_made_after_it(self):
        path = self.linked(
            ("a", None, user("first", "t1")),
            ("b", "a", user("withdrawn unanswered", "t2")),
            ("c", "a", user("withdrawn after work", "t3")),
            ("d", "c", call("c1", "make", "t4")),
            ("e", "d", result("c1", "ok", "t5")),
            ("f", "e", call("c2", "make test", "t6")),
            ("g", "f", user("withdrawn follow-up", "t7")),
            ("h", "g", call("c3", "ls", "t8")),
            ("i", "a", user("final", "t9")),
            ("j", "i", call("c4", "pwd", "t10")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertIn("typed by the user: 5", out)
        self.assertIn("#1 t1 first", out)
        self.assertIn("#2 t2 (rewound) withdrawn unanswered", out)
        self.assertIn("#3 t3 (rewound, 2 tool calls after it) withdrawn after work", out)
        self.assertIn("#7 t7 (rewound, 1 tool call after it) withdrawn follow-up", out)
        self.assertIn("#9 t9 final", out)
        _, out, _ = run(["--around", "4", "--context", "6", "--transcript", path], self.dir)
        self.assertIn(">> #4 t4 (rewound) tool_use Bash: make", out)
        self.assertIn("   #1 t1 user: first", out)
        self.assertIn("   #10 t10 tool_use Bash: pwd", out)

    def test_rewind_to_the_start_marks_the_first_message(self):
        path = self.linked(("a", None, user("old start", "t1")), ("b", None, user("new start", "t2")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertIn("#1 t1 (rewound) old start", out)
        self.assertIn("#2 t2 new start", out)

    def test_compaction_does_not_rewind_the_messages_before_it(self):
        boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": "t4"}
        # The boundary names a record before the typed /compact, or one that is not in the file.
        for logical in ("a", "gone"):
            with self.subTest(logical=logical):
                path = self.linked(
                    ("a", None, user("before", "t1")),
                    ("b", "a", user("withdrawn", "t2")),
                    ("c", "a", user("/compact", "t3")),
                    ("d", None, {**boundary, "logicalParentUuid": logical}),
                    ("e", "d", user("summary", "t5", isCompactSummary=True)),
                    ("f", "e", user("after", "t6")))
                _, out, _ = run(["--all", "--transcript", path], self.dir)
                self.assertIn("#1 t1 before", out)
                self.assertIn("#2 t2 (rewound) withdrawn", out)
                self.assertIn("#3 t3 /compact", out)
                self.assertIn("#6 t6 after", out)

    def test_other_record_without_a_parent_does_not_rewind_the_session(self):
        for extra in ({"type": "system", "subtype": "turn_duration"}, {"type": "attachment"}, report("t3")):
            with self.subTest(extra=extra["type"]):
                path = self.linked(("a", None, user("one", "t1")), ("b", "a", user("two", "t2")),
                                   ("c", None, {**extra, "timestamp": "t3"}))
                _, out, _ = run(["--all", "--transcript", path], self.dir)
                self.assertIn("typed by the user: 2", out)
                self.assertNotIn("rewound", out)

    def test_trailing_service_record_with_an_old_parent_does_not_rewind_the_session(self):
        for kind in ({"type": "system", "subtype": "turn_duration"}, {"type": "attachment"},
                     call("c2", "pwd", "t4")):
            with self.subTest(kind=kind["type"]):
                path = self.linked(("a", None, user("one", "t1")), ("b", "a", user("two", "t2")),
                                   ("c", "b", call("c1", "ls", "t3")), ("d", "a", {**kind, "timestamp": "t4"}))
                _, out, _ = run(["--all", "--transcript", path], self.dir)
                self.assertIn("typed by the user: 2", out)
                self.assertNotIn("rewound", out)

    def test_message_replaced_by_a_notification_is_rewound(self):
        rows = [
            ("a", None, user("one", "t1")), ("b", "a", call("c1", "ls", "t2")),
            ("c", "b", user("withdrawn", "t3")),
            ("d", "b", user("<task-notification>done</task-notification>", "t4")),
            ("e", "d", call("c2", "pwd", "t5"))]
        # The last row is the agent's answer: the mark must not wait for it.
        for kept in (rows, rows[:-1]):
            with self.subTest(records=len(kept)):
                _, out, _ = run(["--all", "--transcript", self.linked(*kept)], self.dir)
                self.assertIn("#3 t3 (rewound) withdrawn", out)
                self.assertIn("#1 t1 one", out)

    def test_service_records_before_the_next_message_do_not_hide_a_rewind(self):
        for kind in ({"type": "system", "subtype": "away_summary"}, {"type": "system", "subtype": "local_command"},
                     {"type": "attachment"}):
            with self.subTest(kind=kind.get("subtype", kind["type"])):
                path = self.linked(
                    ("a", None, user("one", "t1")), ("b", "a", call("c1", "ls", "t2")),
                    ("c", "b", user("withdrawn", "t3")), ("d", "c", call("c2", "make", "t4")),
                    ("e", "b", {**kind, "timestamp": "t5"}), ("f", "e", {**kind, "timestamp": "t6"}),
                    ("g", "f", user("two", "t7")))
                _, out, _ = run(["--all", "--transcript", path], self.dir)
                self.assertIn("#3 t3 (rewound, 1 tool call after it) withdrawn", out)
                self.assertIn("#1 t1 one", out)
                self.assertIn("#7 t7 two", out)

    def test_late_answer_of_a_withdrawn_turn_does_not_bring_it_back(self):
        path = self.linked(
            ("a", None, user("one", "t1")), ("b", "a", call("c1", "ls", "t2")),
            ("c", "b", user("withdrawn", "t3")), ("d", "c", call("c2", "make", "t4")),
            ("e", "b", user("two", "t5")), ("f", "d", call("c3", "make test", "t6")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertIn("#3 t3 (rewound, 2 tool calls after it) withdrawn", out)
        self.assertIn("#1 t1 one", out)
        self.assertIn("#5 t5 two", out)

    def test_service_records_before_an_answer_mark_nothing(self):
        path = self.linked(
            ("a", None, user("one", "t1")), ("b", "a", user("side", "t2")),
            ("c", "a", {"type": "system", "subtype": "away_summary", "timestamp": "t3"}),
            ("d", "c", call("c1", "ls", "t4")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertNotIn("rewound", out)

    def test_rewind_to_the_start_before_a_command_marks_the_first_message(self):
        path = self.linked(
            ("a", None, user("old start", "t1")),
            ("b", None, user("caveat", "t2", isMeta=True)),
            ("c", "b", user("<command-name>/scr</command-name>", "t3")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertIn("#1 t1 (rewound) old start", out)

    def test_linear_session_parallel_results_and_gaps_are_not_rewound(self):
        path = self.linked(
            ("a", None, user("one", "t1")),
            ("b", "a", call("c1", "ls", "t2")),
            ("c", "b", call("c2", "pwd", "t3")),
            ("d", "b", result("c1", "ok", "t4")),
            ("e", "c", result("c2", "ok", "t5")),
            ("f", "d", user("two", "t6")),
            ("g", "missing", user("three", "t7")))
        _, out, _ = run(["--all", "--transcript", path], self.dir)
        self.assertIn("typed by the user: 3", out)
        self.assertNotIn("rewound", out)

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

    def test_words_that_only_contain_a_keyword_survive(self):
        for raw in ("KeyError: 'foo'", "passed: 3", "tokens: 1234"):
            self.assertEqual(se._redact(raw), raw)
        self.assertIn("<redacted>", se._redact("API_KEY=abc123 and my-password: hunter2"))

    def test_more_credential_forms_are_masked(self):
        for raw in ("token gho_abcdef123456", "Authorization: Bearer abc.def-123",
                    "curl -H 'PRIVATE-TOKEN: abc123'", "tool --token abc123 run",
                    "ghs_abcdef123456", "ghu_abcdef123456"):
            masked = se._redact(raw)
            self.assertIn("<redacted>", masked, raw)
            for secret in ("abcdef123456", "abc.def-123", "abc123"):
                self.assertNotIn(secret, masked, raw)

    def test_message_saved_as_blocks_is_typed_and_tool_results_are_not(self):
        blocks = {"type": "user", "timestamp": "t1", "message": {"content": [
            {"type": "image", "source": {}}, {"type": "text", "text": "look at this"}]}}
        tool = {"type": "user", "timestamp": "t2", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}
        _, out, _ = run(["--all", "--transcript", self.transcript([blocks, tool])], self.dir)
        self.assertIn("typed by the user: 1", out)

    def test_tool_call_with_a_string_input_does_not_crash(self):
        odd = {"type": "assistant", "timestamp": "t1", "message": {"content": [
            {"type": "tool_use", "id": "c1", "name": "Bash", "input": "oops"}]}}
        code, _, _ = run(["--all", "--transcript", self.transcript([odd])], self.dir)
        self.assertEqual(code, 0)

    def test_codex_record_with_a_non_object_payload_is_skipped(self):
        records = [{"timestamp": "t1", "payload": ["x"]}, {"timestamp": "t2", "payload": "y"}]
        code, _, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertEqual(code, 0)

    def test_invalid_utf8_in_a_transcript_does_not_crash(self):
        path = self.dir / "bad.jsonl"
        path.write_bytes(json.dumps(user("hi", "t1")).encode() + b"\n\xff\xfe\n")
        code, out, _ = run(["--all", "--transcript", str(path)], self.dir)
        self.assertEqual(code, 0)
        self.assertIn("typed by the user: 1", out)

    def test_codex_report_line_is_a_boundary(self):
        def msg(role, kind, text, ts):
            return {"type": "response_item", "timestamp": ts, "payload": {
                "type": "message", "role": role, "content": [{"type": kind, "text": text}]}}
        records = [{"type": "session_meta", "timestamp": "t0", "payload": {}},
                   msg("user", "input_text", "before", "t1"),
                   msg("assistant", "output_text", "Learnings: 1 -> docs/session-learnings/AGENTS.md", "t2"),
                   msg("user", "input_text", "after", "t3")]
        _, out, _ = run(["--transcript", self.transcript(records)], self.dir)
        self.assertIn("typed by the user: 1", out)
        self.assertIn("after", out)
        self.assertNotIn("before", out)

    def test_limit_applies_to_compactions_too(self):
        records = [{"type": "system", "subtype": "compact_boundary", "timestamp": "t%d" % i}
                   for i in range(4)]
        _, out, err = run(["--all", "--limit", "2", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("compactions: 4", out)
        self.assertIn("2 compactions omitted", err)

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

    def test_two_resolving_session_ids_are_ambiguous(self):
        home = self.dir / "home2"
        mine = home / ".claude/projects/-p/abc-123.jsonl"
        parent = home / ".codex/sessions/2026/12/12/rollout-x-def-456.jsonl"
        for path in (mine, parent):
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(user("hello", "t1")) + "\n", encoding="utf-8")
        saved = {k: os.environ.get(k) for k in (se.SESSION_ENV, se.CODEX_ENV)}
        os.environ[se.SESSION_ENV], os.environ[se.CODEX_ENV] = "abc-123", "def-456"
        try:
            code, out, _ = run(["--all"], home)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(code, 3)
        self.assertIn("abc-123.jsonl", out)
        self.assertIn("def-456.jsonl", out)

    def test_exit_code_after_header_lines_and_in_trailing_json_counts(self):
        records = [call("a", "make", "t1"),
                   result("a", "Chunk ID: 1\nWall time: 0.1s\nProcess exited with code 2\nboom", "t2"),
                   call("b", "make x", "t3"),
                   result("b", json.dumps({"output": "x" * 500, "metadata": {"exit_code": 1}}), "t4")]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("failed results: 2", out)

    def test_an_id_matching_several_files_is_ambiguous(self):
        home = self.dir / "home3"
        for project in ("-a", "-b"):
            path = home / (".claude/projects/%s/dup-1.jsonl" % project)
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(user("hi", "t1")) + "\n", encoding="utf-8")
        saved = {k: os.environ.get(k) for k in (se.SESSION_ENV, se.CODEX_ENV)}
        os.environ[se.SESSION_ENV] = "dup-1"
        os.environ.pop(se.CODEX_ENV, None)
        try:
            code, _, _ = run(["--all"], home)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(code, 3)

    def test_failed_result_next_to_typed_text_is_listed(self):
        mixed = {"type": "user", "timestamp": "t3", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "m", "content": "Exit code 1\nboom"},
            {"type": "text", "text": "[Request interrupted by user]"}]}}
        records = [call("m", "make", "t2"), mixed]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("failed results: 1", out)
        self.assertIn("typed by the user: 1", out)

    def test_a_successful_output_that_shows_an_exit_code_is_no_failure(self):
        shown = json.dumps({"exit_code": 1, "name": "ci"}) + " " + "ok " * 200
        records = [call("s", "cat ci.json", "t1"), result("s", shown, "t2")]
        _, out, _ = run(["--all", "--transcript", self.transcript(records)], self.dir)
        self.assertIn("failed results: 0", out)

    def test_codex_shell_wrapper_gives_the_real_program(self):
        payload = {"arguments": json.dumps({"command": ["bash", "-lc", "git status"]})}
        self.assertEqual(se._codex_command(payload), "git status")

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
