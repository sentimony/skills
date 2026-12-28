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
_KEY_RE = re.compile(r"(.+):user_prompt_submit:(\d+):(\d+)", re.S)
# The command Chytanka installs, alone or behind its "[ ! -f <adapter> ] || " guard.
_COMMAND_RE = re.compile(
    r"(?:\[ ! -f (?P<guard>'(?:[^']|'\\'')+') \] \|\| )?"
    r"/usr/bin/python3 -I (?P<adapter>'(?:[^']|'\\'')+/agent-stop\.py') codex-prompt")

MARK = "\N{NEPTUNE}"  # starts the paragraph the adapter reads aloud
_LABEL = r"(?:%s|Підсумок для (?:Читанки|Лесі):)" % MARK
_TAIL_RE = re.compile(r"\s*(?:-{3,}[ \t]*\n\s*)?%s[^{}]{1,2000}" % _LABEL)

NAMES = {"codex": "Codex", "claude-code": "Claude Code", "agy": "Antigravity",
         "antigravity": "Antigravity", "pi": "Pi", "opencode": "OpenCode"}
# The adapter mode picks the app's switch; an agent the app does not know uses the Codex one.
_MODES = {"claude-code": "claude-summary", "pi": "pi"}
_MASCULINE = ("нуль", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім",
              "дев'ять", "десять")
_NEUTER = ("нуль", "одне") + _MASCULINE[2:]


def _codex_home(env):
    return Path(env.get("CODEX_HOME")
                or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".codex"))


def _connected(env):
    """[(trust key, adapter path)] of the trusted Chytanka UserPromptSubmit hook of Codex."""
    home = _codex_home(env)
    source = home / "hooks.json"
    try:
        groups = json.loads(source.read_text("utf-8"))["hooks"]["UserPromptSubmit"]
        config = (home / "config.toml").read_text("utf-8", errors="replace")
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return []
    adapters = {}
    for group_no, group in enumerate(groups if isinstance(groups, list) else []):
        entries = group.get("hooks") if isinstance(group, dict) else None
        for entry_no, entry in enumerate(entries if isinstance(entries, list) else []):
            command = entry.get("command") if isinstance(entry, dict) else None
            match = _COMMAND_RE.fullmatch(command) if isinstance(command, str) else None
            if match and match.group("guard") in (None, match.group("adapter")):
                adapters[group_no, entry_no] = shlex.split(match.group("adapter"))[0]
    found = []
    for line in config.splitlines() if adapters else []:
        header = _HOOK_STATE_RE.match(line)
        if not header:
            continue
        key = header.group(1)
        try:
            key = json.loads(key) if key[0] == '"' else key[1:-1]
            match = _KEY_RE.fullmatch(key)
            place = (int(match.group(2)), int(match.group(3))) if match else None
            if place in adapters and os.path.samefile(match.group(1), source):
                found.append((key, adapters[place]))
        except (OSError, ValueError):
            continue
    return found


def codex_flags(env=None):
    """Codex flags that switch off only Chytanka's own UserPromptSubmit hook for one run.

    That hook asks for a spoken paragraph inside the answer; the runner sends the status
    itself. Codex merges the table into the user's own, so every other hook, another
    UserPromptSubmit hook included, keeps its trust and runs."""
    keys = list(dict.fromkeys(key for key, _ in _connected(os.environ if env is None else env)))
    if not keys:
        return []
    return ["-c", "hooks.state={%s}" % ", ".join(
        "%s={enabled=false}" % json.dumps(key, ensure_ascii=False) for key in keys)]


def speak(text, agent, voice, turn, env=None):
    """Hand one status to Chytanka; True when its adapter ran. Never raises.

    voice names the speaker: the app gives each its own voice. turn makes the status unique,
    so a repeated call within a minute is not read twice."""
    env = os.environ if env is None else env
    connected = _connected(env)
    if not connected:
        return False
    event = {"hook_event_name": "Stop", "session_id": voice, "turn_id": turn, "prompt_id": turn,
             "last_assistant_message": MARK + " " + text}
    try:
        done = subprocess.run(
            ["/usr/bin/python3", "-I", connected[0][1], _MODES.get(agent, "codex")],
            input=json.dumps(event).encode("utf-8"), stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False,
            env={"HOME": env.get("HOME") or os.path.expanduser("~")})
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


def split_tail(text):
    """(JSON text, spoken tail) when text is one JSON object followed only by the paragraph a
    voice hook asked for; (text, "") otherwise."""
    start = len(text) - len(text.lstrip())
    try:
        _, end = json.JSONDecoder().raw_decode(text, start)
    except (ValueError, RecursionError):
        return text, ""
    tail = text[end:]
    return (text[:end], tail.strip()) if _TAIL_RE.fullmatch(tail) else (text, "")
