#!/usr/bin/env python3
"""List the events of a session transcript that are candidates for session-learnings.

Read-only: reads one Claude Code or Codex jsonl transcript, prints three lists (messages the user
typed, failed tool results, context compactions) to stdout and writes nothing. Secret values are
masked and every excerpt is bounded. No network call is made.
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

EXIT_AMBIGUOUS = 3
EXIT_NOT_FOUND = 4
# Usage errors exit 2 (argparse), so I/O errors get their own code.
EXIT_IO = 5

SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
CODEX_ENV = "CODEX_THREAD_ID"
MAX_AGE = 86400
USER_WIDTH = 300
FAIL_WIDTH = 200
COMMAND_WIDTH = 200
AROUND_WIDTH = 2000
NEIGHBOR_WIDTH = 300
# Text the harness wraps around or sends instead of a typed message.
HARNESS_BLOCK_RE = re.compile(
    r"<(task-notification|system-reminder|local-command-caveat|local-command-stdout|"
    r"local-command-stderr)>.*?</\1>", re.S)
CODEX_TYPES = ("session_meta", "response_item", "event_msg", "turn_context", "compacted")
CODEX_HARNESS_PREFIXES = ("<", "# AGENTS.md instructions")
# The last line of this skill's report: "Learnings: <n> -> <file>".
REPORT_RE = re.compile(r"^Learnings: \d+ -> \S", re.M)
EXIT_CODE_RE = re.compile(
    r"^(?:Exit code|Process exited with code)\s*:?\s*(\d+)|\"exit_code\"\s*:\s*(\d+)")
# Based on the masking of skills_used.py of the fdb skill, extended to whole quoted values and to
# the credential prefixes the secret-hygiene and transfer-context scanners know.
SECRET_VALUE_RE = re.compile(
    # Start once per identifier; the keyword lookahead and assignment consume it
    # separately, without retrying a suffix for each keyword inside a long name.
    # A quoted value is masked to its closing quote (or to the end when none follows).
    r'''(?<![A-Za-z0-9_])(?=[A-Za-z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASS|KEY))'''
    r'''([A-Za-z0-9_]+["']?\s*[:=]\s*)("""(?:[^"\\]|\\[\s\S]?|"(?!""))*(?:"""|$)'''
    r'''|\'\'\'(?:[^'\\]|\\[\s\S]?|'(?!''))*(?:\'\'\'|$)'''
    r'''|"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|[^\s"']+)''',
    re.I)
TOKEN_VALUE_RE = re.compile(
    r'''(?:gh[pousr]_|github_pat_|glpat-|xox[abprs]-|\bsk-|\bAKIA)[^\s"']+''')


# Credentials that follow no `name=value` shape: the value of an Authorization header, a Bearer
# credential, and the value of a secret-named command line option (also quoted, or the next
# argument). An option starts only after a non-option character, so a run of hyphens is scanned once.
AUTH_HEADER_RE = re.compile(
    r"""(\bAuthorization["']?\s*[:=]\s*["']?)(?:(?:Bearer|Basic|Token|Digest)\s+)?[^\s"']+""", re.I)
# A token has at least one character that is not a letter, so "Bearer authentication" stays readable.
BEARER_RE = re.compile(r"\bBearer\s+(?=[A-Za-z0-9._~+/=-]*[0-9._~+/=-])[A-Za-z0-9._~+/=-]{8,}")
OPTION_VALUE_RE = re.compile(
    r"""(?<![A-Za-z0-9-])(--[A-Za-z0-9-]*(?:token|secret|password|passwd|pass|key)[A-Za-z0-9-]*)([ =]+)"""
    r"""("(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|(?!--)[^\s"']+)""", re.I)


def _redact(text: str) -> str:
    text = SECRET_VALUE_RE.sub(lambda match: match.group(1) + "<redacted>", text)
    text = AUTH_HEADER_RE.sub(lambda match: match.group(1) + "<redacted>", text)
    text = BEARER_RE.sub("Bearer <redacted>", text)
    text = OPTION_VALUE_RE.sub(lambda match: match.group(1) + match.group(2) + "<redacted>", text)
    return TOKEN_VALUE_RE.sub("<redacted>", text)


def _excerpt(text: str, width: int) -> str:
    # Mask the whole value before trimming, so a cut never splits a secret.
    text = " ".join(_redact(text).split())
    return text[:width] + ("..." if len(text) > width else "")


def _load(path: Path) -> List[dict]:
    records = []
    # A line that is not valid UTF-8 is skipped whole: decoding it with replacement characters
    # could keep a record valid while breaking the pattern that masks a secret in it.
    with open(path, "rb") as f:
        for raw in f:
            try:
                record = json.loads(raw.decode("utf-8"))
            except ValueError:  # UnicodeDecodeError and JSON errors
                continue
            if isinstance(record, dict):
                records.append(record)
    return records


def _codex_text(payload: dict) -> str:
    content = payload.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))


def _codex_command(payload: dict) -> str:
    args = payload.get("arguments", payload.get("input"))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return args
    if isinstance(args, dict):
        cmd = args.get("cmd", args.get("command"))
        return " ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd or "")
    return ""


def _codex_records(records: List[dict]) -> Iterator[dict]:
    # Reshape a Codex rollout into the Claude Code form read below. The shell function name
    # and the exit-code wording of its output are not verified against every Codex version.
    for record in records:
        payload = record.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        ts = record.get("timestamp")
        kind = payload.get("type")
        if kind == "message" and payload.get("role") == "user":
            text = _codex_text(payload)
            if text.strip() and not text.lstrip().startswith(CODEX_HARNESS_PREFIXES):
                yield {"type": "user", "timestamp": ts, "message": {"content": text}}
        elif kind == "message" and payload.get("role") == "assistant":
            # Kept for the previous report line, which marks where this skill stopped last time.
            text = _codex_text(payload)
            if text.strip():
                yield {"type": "assistant", "timestamp": ts,
                       "message": {"content": [{"type": "text", "text": text}]}}
        elif kind in ("function_call", "custom_tool_call"):
            yield {"type": "assistant", "timestamp": ts, "message": {"content": [
                {"type": "tool_use", "id": payload.get("call_id"), "name": "Bash",
                 "input": {"command": _codex_command(payload)}}]}}
        elif kind in ("function_call_output", "custom_tool_call_output"):
            output = payload.get("output")
            text = output if isinstance(output, str) else _codex_text({"content": output})
            yield {"type": "user", "timestamp": ts, "message": {"content": [
                {"type": "tool_result", "tool_use_id": payload.get("call_id"), "content": text}]}}
        elif record.get("type") == "compacted":
            yield {"type": "system", "subtype": "compact_boundary", "timestamp": ts}


def records_of(path: Path) -> List[dict]:
    records = _load(path)
    # The header line of a rollout may be among the skipped lines, so any record of a Codex-only
    # type marks the file; Claude Code transcripts have none of these types.
    if any(r.get("type") in CODEX_TYPES for r in records):
        return list(_codex_records(records))
    # A subagent transcript holds only its own records, all marked as a sidechain; in a
    # main transcript a sidechain record belongs to someone else.
    agent = records[0].get("agentId") if records else None
    return [r for r in records
            if (r.get("agentId") == agent if agent else not r.get("isSidechain"))]


def _content(record: dict):
    message = record.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _visible_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(b.get("text", "")) for b in content
                        if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _typed_text(record: dict) -> Optional[str]:
    # Notifications of background agents and system reminders arrive as user records too;
    # they count only when the user's own text remains around them. A message with an image
    # or an attachment holds its text in content blocks.
    content = _content(record)
    if record.get("type") != "user" or record.get("isMeta"):
        return None
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        content = _visible_text(content)
    if not isinstance(content, str):
        return None
    # Claude Code writes the compaction summary as a user record; it is no typed text.
    if record.get("isCompactSummary"):
        return None
    origin = record.get("origin")
    if record.get("promptSource") == "system" or (
            isinstance(origin, dict) and origin.get("kind") == "task-notification"):
        return None
    if "<command-name>" in content:
        return content
    return content if HARNESS_BLOCK_RE.sub("", content).strip() else None


def _failed(name: str, block: dict) -> Optional[str]:
    # Only a tool result block counts: text of a skill or a document that merely mentions an
    # error is not a result. A shell result fails by exit code, any tool by is_error.
    text = _visible_text(block.get("content")).strip()
    if block.get("is_error"):
        return text
    head = text[:300]
    if name == "Bash":
        match = EXIT_CODE_RE.search(head)
        if match and int(match.group(1) or match.group(2)) != 0:
            return text
    if text.startswith(("<error>", "<tool_use_error>")):
        return text
    return None


def boundary_of(records: List[dict]) -> int:
    # Number (1-based) of the last record that holds a previous report line; 0 when none.
    last = 0
    for n, record in enumerate(records, 1):
        content = _content(record)
        if record.get("type") != "assistant" or not isinstance(content, list):
            continue
        if any(isinstance(b, dict) and b.get("type") == "text"
               and REPORT_RE.search(str(b.get("text", ""))) for b in content):
            last = n
    return last


def collect(records: List[dict], start: int) -> Dict[str, list]:
    typed, failures, compactions = [], [], []
    calls: Dict[str, dict] = {}
    order: List[dict] = []
    for n, record in enumerate(records, 1):
        ts = str(record.get("timestamp") or "")
        content = _content(record)
        if record.get("type") == "system" and record.get("subtype") == "compact_boundary":
            if n > start:
                compactions.append((n, ts, "compact boundary"))
        elif record.get("isCompactSummary") and n > start:
            if not (compactions and compactions[-1][0] == n - 1):
                compactions.append((n, ts, "compaction summary"))
        elif _typed_text(record) is not None:
            if n > start:
                text = _typed_text(record)
                if "<command-name>" in text:
                    text = re.sub(r"</?command-[a-z]+>", " ", text)
                typed.append((n, ts, _excerpt(HARNESS_BLOCK_RE.sub("", text), USER_WIDTH)))
        elif record.get("type") == "assistant" and isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
                    call = {"n": n, "ts": ts, "name": str(block.get("name", "")),
                            "cmd": str(inp.get("command") or inp.get("file_path") or ""),
                            "ok": None}
                    calls[str(block.get("id"))] = call
                    order.append(call)
        elif record.get("type") == "user" and isinstance(content, list):
            for block in content:
                if not (isinstance(block, dict) and block.get("type") == "tool_result"):
                    continue
                call = calls.get(str(block.get("tool_use_id")))
                failure = _failed(call["name"] if call else "", block)
                if call:
                    call["ok"] = failure is None
                if failure is not None and n > start:
                    failures.append((n, ts, call, failure))
    # The later form that worked: the next call of the same tool and program that succeeded.
    rows = []
    for n, ts, call, text in failures:
        later = None
        if call and call["name"] == "Bash" and call["cmd"].split():
            program = call["cmd"].split()[0]
            later = next((c for c in order if c["n"] > call["n"] and c["ok"]
                          and c["name"] == "Bash" and c["cmd"].split()[:1] == [program]), None)
        rows.append((n, ts, call, text, later))
    return {"typed": typed, "failures": rows, "compactions": compactions}


def find_transcript(home: Path, cwd: str, now: float) -> Tuple[Optional[Path], List[Path]]:
    # The session's own file by its ID, else the transcripts of this directory touched today.
    for env, pattern in ((CODEX_ENV, ".codex/sessions/*/*/*/rollout-*-%s.jsonl"),
                         (SESSION_ENV, ".claude/projects/*/%s.jsonl")):
        ident = os.environ.get(env, "")
        if re.fullmatch(r"[A-Za-z0-9-]+", ident):
            found = list(home.glob(pattern % ident))
            if len(found) == 1:
                return found[0], []
    project = home / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    found = sorted((p for p in project.glob("*.jsonl") if now - p.stat().st_mtime <= MAX_AGE),
                   key=lambda p: p.stat().st_mtime, reverse=True) if project.is_dir() else []
    return (found[0], []) if len(found) == 1 else (None, found)


def print_around(records: List[dict], target: int, context: int) -> None:
    if not 1 <= target <= len(records):
        print("record %d is outside 1..%d" % (target, len(records)), file=sys.stderr)
        raise SystemExit(2)
    for n in range(max(1, target - context), min(len(records), target + context) + 1):
        record = records[n - 1]
        content = _content(record)
        width = AROUND_WIDTH if n == target else NEIGHBOR_WIDTH
        parts = []
        if isinstance(content, str):
            parts.append("%s: %s" % (record.get("type"), content))
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    parts.append("%s: %s" % (record.get("type"), block.get("text", "")))
                elif block.get("type") == "tool_use":
                    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
                    parts.append("tool_use %s: %s" % (block.get("name"), inp.get("command")
                                                      or inp.get("file_path") or ""))
                elif block.get("type") == "tool_result":
                    parts.append("tool_result: %s" % _visible_text(block.get("content")))
        if record.get("type") == "system":
            parts.append("system: %s" % (record.get("subtype") or ""))
        mark = ">>" if n == target else "  "
        print("%s #%d %s %s" % (mark, n, record.get("timestamp") or "",
                                _excerpt(HARNESS_BLOCK_RE.sub("", " | ".join(parts)), width)))


def print_events(events: Dict[str, list], limit: int) -> None:
    def cut(rows: list, label: str) -> list:
        if len(rows) > limit:
            print("limits: %d %s omitted (oldest); raise --limit" % (len(rows) - limit, label),
                  file=sys.stderr)
        return rows[-limit:]

    typed = cut(events["typed"], "typed messages")
    print("typed by the user: %d" % len(events["typed"]))
    for n, ts, text in typed:
        print("#%d %s %s" % (n, ts, text))
    failures = cut(events["failures"], "failed results")
    print("failed results: %d" % len(events["failures"]))
    for n, ts, call, text, later in failures:
        print("#%d %s %s" % (n, ts, _excerpt(text, FAIL_WIDTH)))
        if call:
            print("    call #%d %s: %s" % (call["n"], call["name"],
                                          _excerpt(call["cmd"], COMMAND_WIDTH)))
        if later:
            print("    later #%d succeeded: %s" % (later["n"], _excerpt(later["cmd"], COMMAND_WIDTH)))
    compactions = cut(events["compactions"], "compactions")
    print("compactions: %d" % len(events["compactions"]))
    for n, ts, label in compactions:
        print("#%d %s %s" % (n, ts, label))


def main(argv: List[str], home: Optional[Path] = None, now: Optional[float] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transcript", help="jsonl transcript; skips the search")
    parser.add_argument("--cwd", default=os.getcwd(), help="session working directory")
    parser.add_argument("--all", action="store_true",
                        help="the whole session, not only what followed the previous report")
    parser.add_argument("--around", type=int, metavar="RECORD",
                        help="print the record (up to %d characters) with its neighbors" % AROUND_WIDTH)
    parser.add_argument("--context", type=int, default=2, help="neighbors on each side of --around")
    parser.add_argument("--limit", type=int, default=40, help="rows kept per list (the newest)")
    args = parser.parse_args(argv)
    home = home or Path.home()
    now = time.time() if now is None else now
    if args.transcript:
        transcript = Path(args.transcript)
    else:
        try:
            transcript, candidates = find_transcript(home, args.cwd, now)
        except OSError as err:
            print("cannot search transcripts: %s" % err.strerror, file=sys.stderr)
            return EXIT_IO
        if transcript is None:
            for p in candidates:
                print("%s\t%s" % (p, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(p.stat().st_mtime))))
            if candidates:
                return EXIT_AMBIGUOUS
            print("no transcript of this session found", file=sys.stderr)
            return EXIT_NOT_FOUND
    try:
        records = records_of(transcript)
    except OSError as err:
        print("cannot read transcript: %s" % err.strerror, file=sys.stderr)
        return EXIT_IO
    if args.around is not None:
        print_around(records, args.around, max(0, args.context))
        return 0
    start = 0 if args.all else boundary_of(records)
    print("transcript: %s" % transcript)
    print("since previous report: %s" % ("record #%d" % start if start else
                                         "none (whole session)" if not args.all else "--all"))
    print_events(collect(records, start), max(1, args.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
