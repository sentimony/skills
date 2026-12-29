"""Tests of the spoken statuses: a fixture adapter records what Chytanka would be given."""

import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import voice_status as vs  # noqa: E402

# Stands in for the adapter of the app: one line per call, with its mode and its Stop event.
ADAPTER = ("import json, sys\n"
           "with open(__file__ + '.log', 'a', encoding='utf-8') as log:\n"
           "    log.write(json.dumps([sys.argv[1], json.load(sys.stdin)]) + '\\n')\n")
# config.toml needs tomllib, so before Python 3.11 nothing is spoken.
speaks = unittest.skipIf(vs.tomllib is None, "needs tomllib")
ADAPTER_PATH = "Applications/Chytanka.app/Contents/Resources/agent-stop.py"


def connect(home, other_first=True, body=ADAPTER):
    """A home that is a Codex home too, with a connected Chytanka hook, a hook that checks
    prompts, and a guard. Returns the trust key of the Chytanka hook."""
    adapter = Path(home) / ADAPTER_PATH
    adapter.parent.mkdir(parents=True)
    adapter.write_text(body, encoding="utf-8")
    quoted = "'%s'" % adapter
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
    log = Path(home) / (ADAPTER_PATH + ".log")
    return [tuple(json.loads(line)) for line in log.read_text("utf-8").splitlines()] \
        if log.exists() else []


class VoiceStatusTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.env = {"CODEX_HOME": str(self.home), "HOME": str(self.home)}

    def flags(self, home, key):
        real = os.path.realpath(home) + key[len(str(home)):]
        return ["-c", "hooks.state={%s}" % ", ".join(
            "%s={enabled=false}" % json.dumps(name) for name in dict.fromkeys((key, real)))]

    def test_only_the_chytanka_hook_is_switched_off(self):
        for other_first in (True, False):
            with self.subTest(other_first=other_first), tempfile.TemporaryDirectory() as home:
                key = connect(home, other_first)
                self.assertEqual(vs.codex_flags({"CODEX_HOME": home, "HOME": home}), self.flags(home, key))

    def test_a_codex_home_with_a_non_ascii_path_is_written_as_is(self):
        home = str(self.home / "дім")
        os.mkdir(home)
        key = connect(home)
        flag = vs.codex_flags({"CODEX_HOME": home, "HOME": home})[1]
        self.assertIn('"%s"={enabled=false}' % key, flag)

    def test_the_hook_is_off_whatever_form_its_trust_record_has(self):
        key = connect(self.home)
        for text in ("", "hooks.state = {%s = {trusted_hash = 'sha256:x'}}\n" % json.dumps(key)):
            (self.home / "config.toml").write_text(text)
            self.assertEqual(vs.codex_flags(self.env), self.flags(self.home, key))

    def test_a_command_of_another_form_is_not_the_chytanka_hook(self):
        self.assertEqual(vs.codex_flags(self.env), [])
        connect(self.home)
        source = self.home / "hooks.json"
        hooks = source.read_text()
        for text in ("not json", "[]", '{"hooks": {"UserPromptSubmit": [3, {"hooks": 1}]}}',
                     hooks.replace(" codex-prompt", " codex-prompt; true"),
                     hooks.replace("[ ! -f '", "[ ! -f '/x"),
                     hooks.replace("agent-stop.py", "other.py")):
            source.write_text(text)
            self.assertEqual(vs.codex_flags(self.env), [], text)
            self.assertFalse(vs.speak("Текст.", "codex", "voice", "turn", self.env))

    def test_a_script_outside_the_installed_app_is_another_hook(self):
        connect(self.home)
        source = self.home / "hooks.json"
        for other in (self.home / "agent-stop.py", self.home / "it's" / "agent-stop.py"):
            other.parent.mkdir(exist_ok=True)
            other.write_text(ADAPTER, encoding="utf-8")
            hooks = json.loads(source.read_text())
            quoted = "'" + str(other).replace("'", "'\\''") + "'"
            hooks["hooks"]["UserPromptSubmit"][1]["hooks"][0]["command"] = (
                "/usr/bin/python3 -I %s codex-prompt" % quoted)
            source.write_text(json.dumps(hooks))
            self.assertEqual(vs.codex_flags(self.env), [])
            self.assertFalse(vs.speak("Текст.", "codex", "voice", "turn", self.env))
            self.assertFalse(Path(str(other) + ".log").exists())

    @speaks
    def test_only_a_trusted_hook_that_is_on_speaks(self):
        key = connect(self.home)
        config = self.home / "config.toml"
        header = "[ hooks.state . %s ] # x\n" % json.dumps(key)
        trusted = "trusted_hash = 'sha256:x'\n"
        for text, heard_one in ((header + trusted, True), (header + trusted + "enabled = true\n", True),
                             ("", False), (header, False), (header + "trusted_hash = ''\n", False),
                             (header + trusted + " enabled=false # off\n", False),
                             (header + trusted + '"enabled" = false\n', False),
                             (header + trusted + "# enabled = false\n\n", True),
                             (header + "enabled = true # trusted_hash\n", False),
                             ("a = '''\n" + header + trusted + "[b]\n'''\n", False),
                             ('a = """\n\\"""\n' + header + trusted + '"""\n', False),
                             ("a = '''\nx\n'''\nb = \"\"\"\ny\"\"\"\n" + header + trusted, True),
                             ('# """\na = """\n' + header + trusted + '[b]\n"""\n', False),
                             (header + trusted + '# """\nenabled = false\n# """\n', False),
                             ("hooks.state = {%s = {trusted_hash = 'x'}}\n" % json.dumps(key), True),
                             (header + trusted + "[features]\nhooks = true\n", True),
                             (header + trusted + "[features]\nhooks = false\n", False),
                             (header.replace(":1:0", ":1:" + "0" * 5000) + trusted, False),
                             ("not TOML", False), ("hooks = 1\n", False), ("hooks.state = 1\n", False),
                             (header + "[other]\n" + trusted, False),
                             (header.replace(":1:0", ":0:0") + trusted, False),
                             (header.replace("hooks.json:", "other.json:") + trusted, False)):
            config.write_text(text)
            self.assertEqual(vs.speak("Текст.", "codex", "voice", "turn", self.env), heard_one, text)

    def test_without_a_toml_reader_the_hook_is_off_and_nothing_is_spoken(self):
        key = connect(self.home)
        with unittest.mock.patch.object(vs, "tomllib", None):
            self.assertEqual(vs.codex_flags(self.env), self.flags(self.home, key))
            self.assertFalse(vs.speak("Текст.", "codex", "voice", "turn", self.env))

    @speaks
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

    def test_split_tail_takes_only_the_paragraphs_of_a_voice_hook(self):
        answer = '{"schema_version": 1, "output": "\N{NEPTUNE} inside"}'
        heads = (answer, "```json\n" + answer + "\n```", "Result:\n```\n" + answer + "\n```",
                 "# Report\n\n---\n\nText.")
        tails = ("\n\n---\n\n\N{NEPTUNE} Готово.", "\n\N{NEPTUNE} Готово.\n",
                 "\n\n---\n\n\N{NEPTUNE}\n\nСкілз. Готово.", "\n\nПідсумок для Лесі:\nГотово.",
                 "\n\n---\n\nПідсумок для Читанки: Готово.\n\nПідсумок для Лесі: Готово.")
        for head in heads:
            for tail in tails:
                with self.subTest(head=head, tail=tail):
                    answered, spoken = vs.split_tail(head + tail)
                    self.assertEqual(answered.strip(), head)
                    self.assertTrue(spoken.endswith("Готово."))
                    crlf = (head + tail).replace("\n", "\r\n")
                    self.assertEqual(vs.split_tail(crlf)[0].strip(), head.replace("\n", "\r\n"))
            for end in ("", "\n", "\n\n---\n", "\n\n\N{NEPTUNE}", "\n\nAnother paragraph.",
                        "\n\N{NEPTUNE} Готово.\n\nAdditional findings.",
                        "\n\n```text\n\N{NEPTUNE} Приклад.\n```",
                        "\n\n~~~\nText.\n\n\N{NEPTUNE} Приклад.",
                        "\n\n````text\n```\n\n\N{NEPTUNE} Приклад."):
                with self.subTest(head=head, end=end):
                    self.assertEqual(vs.split_tail(head + end), (head + end, ""))
        self.assertEqual(vs.split_tail("\N{NEPTUNE} Готово."), ("\N{NEPTUNE} Готово.", ""))

    def test_split_tail_scans_only_the_end_of_a_long_answer(self):
        long = "# Report\n" + "---\n\nText.\n\n" * 200000
        with unittest.mock.patch.object(vs, "_is_spoken", wraps=vs._is_spoken) as checked:
            self.assertEqual(vs.split_tail(long), (long, ""))
            self.assertLess(checked.call_count, 1000)
        self.assertEqual(vs.split_tail(long + "---\n\n\N{NEPTUNE} Готово.")[1], "---\n\n\N{NEPTUNE} Готово.")
        endless = "Text.\n\n\N{NEPTUNE} " + "а" * vs._TAIL_LIMIT
        self.assertEqual(vs.split_tail(endless), (endless, ""))


if __name__ == "__main__":
    unittest.main()
