"""Spoken statuses of a delegated run for Chytanka, a macOS app that reads short agent
summaries aloud in Ukrainian.

A status never travels through the answer of the other agent. The user's connected Chytanka
hook names its adapter; the runner gives that adapter a Stop event of its own, so the app's
switches, voices, and queue decide what is heard. Without the hook everything here is silent.
"""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

# A table header of the trust record Codex keeps for each hook in config.toml, in the form
# Codex writes it; TOML also allows whitespace around the brackets and dots.
_HOOK_STATE_RE = re.compile(
    r"""^\s*\[\s*hooks\s*\.\s*state\s*\.\s*("(?:[^"\\]|\\.)*"|'[^']*')\s*\]\s*(?:#.*)?$""")
# The lines of a record that leaves its hook trusted and on.
_ON_RE = re.compile(r"""\s*(?:trusted_hash\s*=\s*(?:"[^"\\]+"|'[^']+')|enabled\s*=\s*true)\s*(?:#.*)?""")
_BUNDLED = "/Chytanka.app/Contents/Resources/agent-stop.py"
_KEY_RE = re.compile(r"(.+):user_prompt_submit:(\d+):(\d+)", re.S)
# The command Chytanka installs, alone or behind its "[ ! -f <adapter> ] || " guard.
_COMMAND_RE = re.compile(
    r"(?:\[ ! -f (?P<guard>'(?:[^']|'\\'')+') \] \|\| )?"
    r"/usr/bin/python3 -I (?P<adapter>'(?:[^']|'\\'')+/agent-stop\.py') codex-prompt")

MARK = "\N{NEPTUNE}"  # starts the paragraph the adapter reads aloud
_LABELS = (MARK, "Підсумок для Читанки:", "Підсумок для Лесі:")
_FENCE_RE = re.compile(r"\s*```[ \t]*(?:json)?[ \t]*\n", re.I)
_FENCE_END_RE = re.compile(r"\s*```")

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
    """(hooks.json, {(group, index): adapter path}) of the Chytanka prompt hooks of Codex."""
    source = _codex_home(env) / "hooks.json"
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
            if match and match.group("guard") in (None, match.group("adapter")):
                adapters[group_no, entry_no] = shlex.split(match.group("adapter"))[0]
    return source, adapters


def _records(env):
    """{key: the lines of its table} for the hook records in config.toml."""
    try:
        text = (_codex_home(env) / "config.toml").read_text("utf-8", errors="replace")
    except OSError:
        return {}
    records, lines = {}, None
    for line in text.splitlines():
        header = _HOOK_STATE_RE.match(line)
        if header:
            key = header.group(1)
            try:
                lines = records.setdefault(json.loads(key) if key[0] == '"' else key[1:-1], [])
            except ValueError:
                lines = None
        elif line.lstrip().startswith("["):
            lines = None
        elif lines is not None:
            lines.append(line)
    return records


def _adapter(env):
    """The adapter of the installed app, or None unless its Codex hook has a trust record and is
    on. hooks.json only tells that the app is connected: a script it names elsewhere never runs.
    A record with any setting unknown here counts as off."""
    source, adapters = _hooks(env)
    installed = [root + _BUNDLED for root in ("/Applications", os.path.join(_home(env), "Applications"))]
    for key, lines in _records(env).items() if adapters else ():
        match = _KEY_RE.fullmatch(key)
        adapter = adapters.get((int(match.group(2)), int(match.group(3)))) if match else None
        settings = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
        if (adapter not in installed or not all(_ON_RE.fullmatch(line) for line in settings)
                or not any("trusted_hash" in line for line in settings)):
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


def is_spoken(text):
    """True when text is only the paragraphs a voice hook asks for, after their divider."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", re.sub(
        r"\A\s*-{3,}[ \t]*(?:\n|\Z)", "", text).strip())]
    label = None
    for part in paragraphs:
        # A label may stand alone, with its words in the next paragraph.
        if label not in _LABELS and not part.startswith(_LABELS):
            return False
        label = part
    return label not in _LABELS


def ends_spoken(text):
    """True when the last paragraph of a report is one a voice hook asked for."""
    return re.split(r"\n\s*\n", text.strip())[-1].startswith(_LABELS)


def split_tail(text):
    """(JSON text, spoken tail) when text is one JSON object, bare or in a code fence, followed
    only by the paragraph a voice hook asked for; (text, "") otherwise."""
    fence = _FENCE_RE.match(text)
    start = fence.end() if fence else 0
    start += len(text[start:]) - len(text[start:].lstrip())
    try:
        _, end = json.JSONDecoder().raw_decode(text, start)
    except (ValueError, RecursionError):
        return text, ""
    if fence:
        closing = _FENCE_END_RE.match(text, end)
        if closing is None:
            return text, ""
        end = closing.end()
    tail = text[end:]
    return (text[:end], tail.strip()) if is_spoken(tail) else (text, "")
