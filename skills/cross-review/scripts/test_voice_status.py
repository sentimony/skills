"""Tests of the spoken statuses: a fixture adapter records what Chytanka would be given."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import voice_status as vs  # noqa: E402

# Stands in for the adapter of the app: one line per call, with its mode and its Stop event.
ADAPTER = ("import json, sys\n"
           "with open(__file__ + '.log', 'a', encoding='utf-8') as log:\n"
           "    log.write(json.dumps([sys.argv[1], json.load(sys.stdin)]) + '\\n')\n")


def connect(home, other_first=True, body=ADAPTER):
    """A Codex home with a connected Chytanka hook, a hook that checks prompts, and a guard.
    Returns the trust key of the Chytanka hook."""
    adapter = Path(home) / "it's" / "agent-stop.py"
    adapter.parent.mkdir()
    adapter.write_text(body, encoding="utf-8")
    quoted = "'" + str(adapter).replace("'", "'\\''") + "'"
    own = {"hooks": [{"type": "command", "command":
                      "[ ! -f %s ] || /usr/bin/python3 -I %s codex-prompt" % (quoted, quoted)}]}
    check = {"hooks": [{"type": "command", "command": "/usr/bin/true check-prompt"}]}
    guard = {"hooks": [{"type": "command", "command": "/usr/bin/true guard"}]}
    source = Path(home) / "hooks.json"
    prompts = [check, own] if other_first else [own, check]
    source.write_text(json.dumps({"hooks": {"UserPromptSubmit": prompts, "PreToolUse": [guard]}}))
    records = ["%s:%s" % (source, place) for place in
               ("user_prompt_submit:0:0", "user_prompt_submit:1:0", "pre_tool_use:0:0")]
    (Path(home) / "config.toml").write_text("[hooks.state]\n" + "".join(
        "[hooks.state.%s]\ntrusted_hash = \"sha256:x\"\n" % json.dumps(key) for key in records))
    return records[1 if other_first else 0]


def heard(home):
    """[(mode, event)] the fixture adapter received, in order."""
    log = Path(home) / "it's" / "agent-stop.py.log"
    return [tuple(json.loads(line)) for line in log.read_text("utf-8").splitlines()] \
        if log.exists() else []


class VoiceStatusTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.env = {"CODEX_HOME": str(self.home), "HOME": str(self.home)}

    def test_only_the_chytanka_hook_is_switched_off(self):
        for other_first in (True, False):
            with self.subTest(other_first=other_first), tempfile.TemporaryDirectory() as home:
                key = connect(home, other_first)
                self.assertEqual(vs.codex_flags({"CODEX_HOME": home}), [
                    "-c", "hooks.state={%s={enabled=false}}" % json.dumps(key)])

    def test_no_flag_without_a_trusted_chytanka_hook(self):
        self.assertEqual(vs.codex_flags(self.env), [])
        key = connect(self.home)
        config, source = self.home / "config.toml", self.home / "hooks.json"
        trusted, hooks = config.read_text(), source.read_text()
        for text in ("", trusted.replace(key, "/other/hooks.json:user_prompt_submit:1:0"),
                     trusted.replace("user_prompt_submit:1:0", "user_prompt_submit:7:0")):
            config.write_text(text)
            self.assertEqual(vs.codex_flags(self.env), [], text)
        config.write_text(trusted)
        for text in ("not json", "[]", '{"hooks": {"UserPromptSubmit": [3, {"hooks": 1}]}}',
                     hooks.replace(" codex-prompt", " codex-prompt; true"),
                     hooks.replace("[ ! -f '", "[ ! -f '/x"),
                     hooks.replace("agent-stop.py", "other.py")):
            source.write_text(text)
            self.assertEqual(vs.codex_flags(self.env), [], text)

    def test_a_record_header_may_hold_whitespace_and_a_literal_key(self):
        key = connect(self.home)
        (self.home / "config.toml").write_text("[ hooks.state . %s ] # x\n" % json.dumps(key))
        self.assertEqual(len(vs.codex_flags(self.env)), 2)

    def test_speak_hands_one_stop_event_to_the_adapter(self):
        connect(self.home)
        for agent, mode in (("codex", "codex"), ("claude-code", "claude-summary"), ("pi", "pi"),
                            ("agy", "codex")):
            self.assertTrue(vs.speak("Текст.", agent, "voice", "turn", self.env))
            self.assertEqual(heard(self.home)[-1], (mode, {
                "hook_event_name": "Stop", "session_id": "voice", "turn_id": "turn",
                "prompt_id": "turn", "last_assistant_message": "\N{NEPTUNE} Текст."}))
        self.assertEqual(len(heard(self.home)), 4)

    def test_speak_is_silent_without_the_hook_and_never_raises(self):
        self.assertFalse(vs.speak("Текст.", "codex", "voice", "turn", self.env))
        connect(self.home, body="import sys; sys.exit(3)")
        self.assertFalse(vs.speak("Текст.", "codex", "voice", "turn", self.env))

    def test_texts(self):
        self.assertEqual(vs.opening("codex", "runner", 1), "Codex, runner, раунд 1.")
        self.assertEqual(vs.started("m", "low", fast=True),
                         "Починаю рев'ю. Модель m, effort low, швидкий режим.")
        self.assertEqual(vs.found([("Critical", 0), ("Important", 2), ("Minor", 12)]),
                         "Знайдено два Important, 12 Minor.")
        self.assertEqual(vs.found([("Critical", 0)]), "")
        self.assertEqual(vs.decided(2, 1, 0), "Зауваження: прийнято два, відхилено одне.")
        self.assertEqual(vs.decided(0, 0, 0), "Зауважень для розгляду немає.")

    def test_split_tail_takes_only_the_paragraph_of_a_voice_hook(self):
        answer = '{"schema_version": 1, "output": "\N{NEPTUNE} inside"}'
        for tail in ("\n\n---\n\n\N{NEPTUNE} Готово.", "\n\N{NEPTUNE} Готово.\n",
                     "\n\n---\n\nПідсумок для Читанки: Готово.\n\nПідсумок для Лесі: Готово."):
            self.assertEqual(vs.split_tail(answer + tail)[0], answer)
            self.assertTrue(vs.split_tail(answer + tail)[1].endswith("Готово."))
        for text in (answer, answer + "\n", answer + "\n\nAnother paragraph.", "no JSON",
                     answer + "\n\N{NEPTUNE} " + answer, "Intro " + answer + "\n\N{NEPTUNE} x"):
            self.assertEqual(vs.split_tail(text), (text, ""))


if __name__ == "__main__":
    unittest.main()
