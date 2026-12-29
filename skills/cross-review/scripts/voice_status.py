"""Spoken statuses of a delegated run for Chytanka, a macOS app that reads short agent
summaries aloud in Ukrainian.

A status never travels through the answer of the other agent. When the user has connected the
app to Codex, the runner gives the app's own adapter a Stop event of its own, so the app's
switches, voices, and queue decide what is heard. Otherwise everything here is silent.
"""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python before 3.11
    tomllib = None

_BUNDLED = "/Chytanka.app/Contents/Resources/agent-stop.py"
_KEY_RE = re.compile(r"(.+):user_prompt_submit:(\d{1,4}):(\d{1,4})", re.S)
# The command Chytanka installs, alone or behind its "[ ! -f <adapter> ] || " guard.
_COMMAND_RE = re.compile(
    r"(?:\[ ! -f (?P<guard>'(?:[^']|'\\'')+') \] \|\| )?"
    r"/usr/bin/python3 -I (?P<adapter>'(?:[^']|'\\'')+/agent-stop\.py') codex-prompt")

MARK = "\N{NEPTUNE}"  # starts the paragraph the adapter reads aloud
_LABELS = (MARK, "Підсумок для Читанки:", "Підсумок для Лесі:")
_FENCE_RE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})(.*)$")
_TAIL_START_RE = re.compile(r"^(?:-{3,}[ \t\r]*$|%s)" % "|".join(_LABELS), re.M)
_TAIL_LIMIT = 10000  # characters; a longer tail is no spoken summary, and the cap bounds the scan

NAMES = {"codex": "Codex", "claude-code": "Claude Code", "agy": "Antigravity",
         "antigravity": "Antigravity", "pi": "Pi", "opencode": "OpenCode"}
# The adapter mode picks the app's switch; an agent the app does not know uses the Codex one.
_MODES = {"claude-code": "claude-summary", "pi": "pi"}
_MASCULINE = ("нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім",
              "дев'ять", "десять")
_NEUTER = ("нуль", "одне") + _MASCULINE[2:]


def _home(env):
    return env.get("HOME") or os.path.expanduser("~")


def _codex_home(env):
    return Path(env.get("CODEX_HOME") or os.path.join(_home(env), ".codex"))


def _hooks(env):
    """(hooks.json, {(group, index): adapter path}) of the prompt hooks of Codex that run the
    adapter of an installed Chytanka. A script of that name elsewhere is another hook."""
    source = _codex_home(env) / "hooks.json"
    installed = [root + _BUNDLED for root in ("/Applications", os.path.join(_home(env), "Applications"))]
    try:
        groups = json.loads(source.read_text("utf-8"))["hooks"]["UserPromptSubmit"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return source, {}
    adapters = {}
    for group_no, group in enumerate(groups if isinstance(groups, list) else []):
        entries = group.get("hooks") if isinstance(group, dict) else None
        for entry_no, entry in enumerate(entries if isinstance(entries, list) else []):
            command = entry.get("command") if isinstance(entry, dict) else None
            match = _COMMAND_RE.fullmatch(command) if isinstance(command, str) else None
            adapter = shlex.split(match.group("adapter"))[0] if match else None
            if adapter in installed and match.group("guard") in (None, match.group("adapter")):
                adapters[group_no, entry_no] = adapter
    return source, adapters


def _adapter(env):
    """The adapter of the installed app, or None unless hooks are on in Codex and its own hook
    there has a trust record and is on. Python before 3.11 cannot read config.toml, so nothing is spoken there."""
    source, adapters = _hooks(env)
    if not adapters or tomllib is None:
        return None
    try:
        with open(_codex_home(env) / "config.toml", "rb") as stream:
            config = tomllib.load(stream)
        if config.get("features", {}).get("hooks", True) is not True:
            return None
        records = config["hooks"]["state"].items()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    for key, record in records:
        match = _KEY_RE.fullmatch(key)
        adapter = adapters.get((int(match.group(2)), int(match.group(3)))) if match else None
        if (adapter is None or not isinstance(record, dict) or not record.get("trusted_hash")
                or record.get("enabled", True) is not True):
            continue
        try:
            if os.path.samefile(match.group(1), source):
                return adapter
        except (OSError, ValueError):
            continue
    return None


def codex_flags(env=None):
    """Codex flags that switch off only Chytanka's own UserPromptSubmit hook for one run.

    That hook asks for a spoken paragraph inside the answer; the runner sends the status
    itself. The key is the place of the hook in hooks.json, so no trust record is needed to
    find it. Codex merges the table into the user's own, so every other hook, another
    UserPromptSubmit hook included, keeps its trust and runs."""
    source, adapters = _hooks(os.environ if env is None else env)
    # Codex may name the file as configured or with symlinks resolved.
    paths = dict.fromkeys((os.path.abspath(source), os.path.realpath(source)))
    keys = ["%s:user_prompt_submit:%d:%d" % ((path,) + place) for path in paths for place in adapters]
    if not keys:
        return []
    return ["-c", "hooks.state={%s}" % ", ".join(
        "%s={enabled=false}" % json.dumps(key, ensure_ascii=False) for key in keys)]


def speak(text, agent, voice, turn, env=None):
    """Hand one status to Chytanka; True when its adapter ran. Never raises.

    voice names the speaker: the app gives each its own voice. turn makes the status unique,
    so a repeated call within a minute is not read twice."""
    env = os.environ if env is None else env
    adapter = _adapter(env)
    if adapter is None:
        return False
    event = {"hook_event_name": "Stop", "session_id": voice, "turn_id": turn, "prompt_id": turn,
             "last_assistant_message": MARK + " " + text}
    try:
        done = subprocess.run(
            ["/usr/bin/python3", "-I", adapter, _MODES.get(agent, "codex")],
            input=json.dumps(event).encode("utf-8"), stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False,
            env={"HOME": _home(env)})
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _number(value, words=_MASCULINE):
    return words[value] if value < len(words) else str(value)


def opening(agent, runner, round_no):
    return "%s, %s, раунд %d." % (NAMES.get(agent, agent), runner, round_no)


def started(model, effort, task="рев'ю", fast=False):
    return "Починаю %s. Модель %s, effort %s%s." % (
        task, model, effort, ", швидкий режим" if fast else "")


def found(counts):
    """counts holds (severity, number) pairs; "" when there is nothing to name."""
    named = ["%s %s" % (_number(number), severity) for severity, number in counts if number]
    return "Знайдено %s." % ", ".join(named) if named else ""


def decided(accepted, rejected, fixed):
    """The author's status after review intake."""
    named = ["%s %s" % (verb, _number(number, _NEUTER)) for verb, number in
             (("прийнято", accepted), ("відхилено", rejected), ("виправлено", fixed)) if number]
    if not named:
        return "Зауважень для розгляду немає."
    return "Зауваження: %s." % ", ".join(named)


def _inside_fence(text):
    """True when a Markdown code block is still open at the end of the text; the adapter of the
    app decides the same way."""
    opened = ""
    for line in text.split("\n"):
        match = _FENCE_RE.match(line)
        if not match:
            continue
        fence, rest = match.groups()
        if not opened:
            opened = fence
        elif fence[0] == opened[0] and len(fence) >= len(opened) and not rest.strip(" \t\r"):
            opened = ""
    return opened != ""


def _is_spoken(text):
    """True when text is only the paragraphs a voice hook asks for, after their divider. Like
    the adapter, it takes no paragraph that holds a code fence."""
    if "```" in text or "~~~" in text:
        return False
    text = re.sub(r"\A\s*-{3,}[ \t\r]*(?:\n|\Z)", "", text)
    label = None
    for part in (part.strip() for part in re.split(r"\n\s*\n", text.strip())):
        # A label may stand alone, with its words in the next paragraph.
        if label not in _LABELS and not part.startswith(_LABELS):
            return False
        label = part
    return label not in _LABELS


def split_tail(text):
    """(answer, spoken tail) when the answer ends with the paragraphs a voice hook asked for;
    (text, "") otherwise. A line of valid JSON never starts with a label or a divider."""
    for start in _TAIL_START_RE.finditer(text, max(0, len(text) - _TAIL_LIMIT)):
        tail = text[start.start():]
        head = text[:start.start()] if _is_spoken(tail) else ""
        if head.strip():
            # A spoken tail holds no fence, so a block open here stays open for every later start.
            return (text, "") if _inside_fence(head) else (head, tail.strip())
    return text, ""
