#!/usr/bin/env python3
"""Inspect a Git change locally without sending raw file contents to the model.

This is a heuristic, not a proof that arbitrary data contains no secrets.
"""
import argparse
import difflib
import errno
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

from excerpt_mask import FIELD, SHAPE, redact

MAX_BYTES = 262144
MAX_LINES = 1000
MAX_RECORDS = 5000
MAX_LINE_BYTES = 8192
MAX_OUTPUT_BYTES = 262144
MAX_PATHS = 1000
TOO_LARGE = object()


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def over_limit(data):
    return data is TOO_LARGE or len(data) > MAX_BYTES or data.count(b"\n") + bool(data and not data.endswith(b"\n")) > MAX_LINES


def git(*args):
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1", GIT_PAGER="cat", GIT_NO_REPLACE_OBJECTS="1")
    p = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if p.returncode:
        raise RuntimeError("git command failed")
    return p.stdout


def filemode_enabled():
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1", GIT_PAGER="cat", GIT_NO_REPLACE_OBJECTS="1")
    result = subprocess.run(["git", "config", "--bool", "--get", "core.filemode"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if result.returncode == 1:
        return True
    if result.returncode or result.stdout.strip() not in (b"true", b"false"):
        raise RuntimeError("invalid filemode configuration")
    return result.stdout.strip() == b"true"


def git_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


ATOM = r"[A-Za-z0-9_]+"
STRING = r'''(?:"[A-Za-z0-9_./+%=-]*"|'[A-Za-z0-9_./+%=-]*')'''
ASSIGNMENT = r"[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:" + ATOM + "|" + STRING + ")"
SIMPLE_ASSIGNMENT = re.compile(r"\s*" + ASSIGNMENT + r"\s*")


def clean_lines(data, force_strict=False, hints_out=None):
    """Inspect a narrow independent-line format; quarantine ambiguous files."""
    if b"\0" in data:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = git_lines(text)
    hint = re.compile(
        r"(?i)\bauthorization(?:\\?[\"'])?\s*[:=]|\[\s*[\"']authorization[\"']\s*\]\s*="
        r"|\bbearer[ \t]+(?!(?:tokens?)(?=[ \t]|[.,;:!?](?=[ \t]|$)|$))\S+|\bbearer\s*$"
        r"|--(?:password|passwd|token|secret|api-key|access-token)\b"
        r"|(?<!\S)(?:-u[ \t]+|--user[= \t]+)[^\s:'\"]*:|(?:^|\s)(?:-u|--user)\s*$"
        r"|^\s*(?:#|//|--|;)\s*(?:password|passwd|passphrase|token|secret|credential|cookie|key|pwd)\b"
        r"|-----[A-Z ]*PRIVATE KEY|[?&](?:amp;)?(?:t|code|sig|signature|x-amz-signature)="
        # Scan each scheme-like run once, retaining word starts after punctuation.
        r"|(?<![\w+.-])(?=[\w+.-]*\b[a-z])[\w+.-]+://"
        r"[^\s/@]*:(?!(?:[0-9]+|<port>)(?:[/?#\s]|$))[^\s/]*"
    )
    def credential_name(name):
        words = "authorization|tokens?|secrets?|passwords?|passwd|passphrase|credentials?|cookies?|key|pwd|pass"
        camel = "Authorization|Tokens?|Secrets?|Passwords?|Passwd|Passphrase|Credentials?|Cookies?|Key|Pwd|Pass"
        return bool(re.search(r"(?i)(?:^|[_-])(?:" + words + r")(?=$|[_-]|[0-9])", name) or
                    re.search(r"(?:" + camel + r")(?=$|[A-Z0-9])", name) or
                    re.match(r"(?:" + words + r")(?=[A-Z])", name))

    def has_hint(line, following):
        if hint.search(line):
            return True
        if following.lstrip().startswith(("=", ":")) and any(
                credential_name(word) for word in re.findall(r"[A-Za-z_][A-Za-z0-9_-]*", line)):
            return True
        for match in FIELD.finditer(line):
            name = match[1]
            if not credential_name(name):
                continue
            prefix = line[:match.start()].rstrip()
            if name.lower() not in {"key", "pass", "pwd"} or not prefix or prefix.endswith(("{", "[", ".", "-", "(", '"', "'")):
                return True
        declaration = re.fullmatch(r"\s*(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*", line)
        standalone = re.fullmatch(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*", line)
        name = declaration[1] if declaration else standalone[1] if standalone and following.lstrip().startswith(("=", ":")) else ""
        quoted = re.search(r'''["']([A-Za-z_][A-Za-z0-9_]*)["']\s*$''', line)
        if quoted and following.lstrip().startswith(("=", ":")) and credential_name(quoted[1]):
            return True
        return bool(name and credential_name(name))

    next_nonempty = [""] * len(lines)
    following = ""
    for index in range(len(lines) - 1, -1, -1):
        next_nonempty[index] = following
        if lines[index].strip():
            following = lines[index]
    hints, cleaned = [], []
    for index, line in enumerate(lines):
        hinted = has_hint(line, next_nonempty[index]) or bool(SHAPE.search(line))
        masked = redact(line)
        neutral = re.sub(r"(?i)\bbearer[ \t]+tokens?(?=[ \t]|[.,;:!?](?=[ \t]|$)|$)", "carrier reference", line)
        if not hinted and neutral != line and redact(neutral) == neutral:
            masked = line
        cleaned.append(masked)
        hints.append(hinted or masked != line)
    changed = [cleaned[index] != line for index, line in enumerate(lines)]
    if hints_out is not None:
        hints_out.append(any(hints))
    if (len(lines) > 1 and (any(hints) or any(changed))) or (force_strict and lines):
        definition = r"(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*\([A-Za-z0-9_, ]*\)\s*:"
        control = r"(?:if|elif|while)\s+[A-Za-z_][A-Za-z0-9_]*\s*:|else\s*:"
        statement = r"(?:return(?:\s+(?:True|False|None|[0-9]{1,3}))?|pass|break|continue)"
        pattern = re.compile(r"\s*(?:" + ASSIGNMENT + "|" + definition + "|" + control + "|" + statement + r")?\s*")
        previous = ""
        bad_indent = False
        for line in lines:
            if not line.strip():
                continue
            indentation = len(line) - len(line.lstrip())
            previous_indent = len(previous) - len(previous.lstrip())
            if indentation > previous_indent and not re.fullmatch(r"\s*(?:" + definition + "|" + control + r")\s*", previous):
                bad_indent = True
            previous = line
        if bad_indent or any(not pattern.fullmatch(line) or re.match(r"^\s+[A-Za-z_][A-Za-z0-9_]*\s*=", line)
                             for line in lines):
            return ["<redacted>"] * len(lines), [(1, len(lines))]
    result, gaps = [], []
    for position, line in enumerate(lines):
        harmless = bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=(?:null)?", line) or
                        re.fullmatch(r"\s*(?:if|elif|while)\s+[A-Za-z_][A-Za-z0-9_]*\s*:\s*", line) or
                        re.fullmatch(r"https?://[^?#\s]+\?(?:t|code)=\d{1,3}", line))
        if changed[position]:
            if SIMPLE_ASSIGNMENT.fullmatch(line):
                result.append(cleaned[position])
            else:
                result.append("<redacted>")
                gaps.append((position + 1, position + 1))
        elif hints[position] and not harmless:
            result.append("<redacted>")
            gaps.append((position + 1, position + 1))
        else:
            result.append(line)
    return result, gaps


def safe_path(path):
    # A path is untrusted too; suppress malformed or recognized sensitive names.
    if (any(ord(c) < 32 or ord(c) == 127 for c in path) or redact(path) != path or
            re.search(r"(?i)authorization|password|passphrase|credential|secret|token|private[-_]?key", path)):
        return "<redacted-path>"
    return path


FILE_MODES = {}


def object_data(ref, path):
    if ref == ":":
        entry = git("ls-files", "--stage", "-z", "--", path)
    else:
        entry = git("ls-tree", "-z", ref, "--", path)
    if not entry.startswith((b"100644 ", b"100755 ")) or entry.count(b"\0") != 1:
        return None
    FILE_MODES[(ref, path)] = entry[:6].decode("ascii")
    parts = entry.split(b"\t", 1)[0].split()
    oid = parts[1] if ref == ":" else parts[2]
    if not re.fullmatch(rb"[0-9a-f]{40,64}", oid) or (ref == ":" and parts[2] != b"0"):
        raise RuntimeError("invalid Git object entry")
    size = int(git("cat-file", "-s", oid.decode("ascii")))
    if size < 0:
        raise RuntimeError("invalid Git object size")
    if size > MAX_BYTES:
        return TOO_LARGE
    data = git("cat-file", "blob", oid.decode("ascii"))
    if len(data) != size:
        raise RuntimeError("Git object size changed")
    return data


def worktree_data(path):
    if not all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY")) or os.open not in os.supports_dir_fd:
        return None
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    directory = None
    descriptor = None
    try:
        directory = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            return None
        FILE_MODES[(None, path)] = "100755" if info.st_mode & stat.S_IXUSR else "100644"
        if info.st_size > MAX_BYTES:
            return TOO_LARGE
        with os.fdopen(descriptor, "rb") as f:
            descriptor = None
            data = f.read(MAX_BYTES + 1)
        return TOO_LARGE if len(data) > MAX_BYTES else data
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            return None
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if directory is not None:
            os.close(directory)


def unsupported_diff_attribute(path):
    for options in ((), ("--cached",)):
        for name, allowed in (("diff", (b"unspecified", b"set")), ("filter", (b"unspecified", b"unset"))):
            fields = git("check-attr", *options, "-z", name, "--", path).split(b"\0")
            if len(fields) != 4 or fields[1] != name.encode() or fields[3] != b"":
                raise RuntimeError("invalid attribute output")
            if fields[2] not in allowed:
                return True
    return False


def names(*args):
    fields = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--ignore-submodules=none", "--name-status", "-z", *args).split(b"\0")
    if fields[-1] != b"":
        raise RuntimeError("invalid path list")
    fields.pop()
    if len(fields) % 2:
        raise RuntimeError("invalid path list")
    return [(fields[i].decode("ascii"), os.fsdecode(fields[i + 1])) for i in range(0, len(fields), 2)]


def main():
    FILE_MODES.clear()
    parser = SafeArgumentParser()
    parser.add_argument("--base", required=True, help="base commit to compare with HEAD")
    parser.add_argument("--untracked", action="append", default=[], help="selected untracked file")
    parser.add_argument("--file", action="append", default=[], help="selected tracked worktree file")
    args = parser.parse_args()
    if git("rev-parse", "--show-prefix") != b"\n":
        raise RuntimeError("run from repository root")
    base = git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}").decode().strip()
    head = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    index = hashlib.sha256(git("ls-files", "--stage", "-z")).hexdigest()
    filemode = filemode_enabled()
    records, fingerprints, gaps, live_files, labels, attributes = [], [], [], {}, {}, {}
    modes = []
    record_bytes = 0

    def bounded_gap(reason):
        payload = {"base": base, "head": head, "index_sha256": None, "fingerprints": [], "modes": [],
                   "findings": [], "gaps": [{"channel": "all", "reason": reason}],
                   "untracked": [], "diff": []}
        print(json.dumps(payload, ensure_ascii=True))
        return 1

    def append_records(batch, channel, label):
        nonlocal record_bytes
        if len(records) + len(batch) > MAX_RECORDS:
            gaps.append({"channel": channel, "path": label, "reason": "output record limit"})
            return
        size = sum(len(json.dumps(row, ensure_ascii=True).encode("ascii")) + 1 for row in batch)
        # Reserve space for duplicate location-only findings and other metadata.
        if record_bytes + size > MAX_OUTPUT_BYTES // 3:
            gaps.append({"channel": channel, "path": label, "reason": "output byte limit"})
            return
        records.extend(batch)
        record_bytes += size

    def remember(path, data):
        if path in live_files and live_files[path] != data:
            raise RuntimeError("worktree changed between reads")
        live_files[path] = data

    def label_for(path):
        if safe_path(path) == path and not path.startswith("<redacted-path-"):
            return path
        if path not in labels:
            labels[path] = "<redacted-path-" + str(len(labels) + 1) + ">"
        return labels[path]

    flagged = git("ls-files", "-v", "-z")
    if sum(1 for entry in flagged.split(b"\0") if entry and
           (chr(entry[0]).islower() or entry[:1] == b"S")) > MAX_PATHS:
        return bounded_gap("path count limit")
    for entry in flagged.split(b"\0"):
        if entry and (chr(entry[0]).islower() or entry[:1] == b"S"):
            gaps.append({"channel": "index", "path": label_for(os.fsdecode(entry[2:])),
                         "reason": "assume-unchanged or skip-worktree"})

    def binary_attribute(path):
        result = unsupported_diff_attribute(path)
        if path in attributes and attributes[path] != result:
            raise RuntimeError("attributes changed during inspection")
        attributes[path] = result
        return result

    def compare(channel, path, before, after):
        label = label_for(path)
        if label != path:
            gaps.append({"channel": channel, "path": label, "reason": "path suppressed"})
        if over_limit(before) or over_limit(after):
            gaps.append({"channel": channel, "path": label, "reason": "input size or line limit"})
            return
        if any(len(line) > MAX_LINE_BYTES for data in (before, after) for line in data.split(b"\n")):
            gaps.append({"channel": channel, "path": label, "reason": "line byte limit"})
            return
        if attribute_changes:
            gaps.append({"channel": channel, "path": label, "reason": "historical attributes changed"})
            return
        if binary_attribute(path):
            gaps.append({"channel": channel, "path": label, "reason": "binary or custom diff attribute"})
            return
        if b"\r\n" in before or b"\r\n" in after:
            gaps.append({"channel": channel, "path": label, "reason": "line-ending normalization"})
            return
        hint_flags = []
        old_result, new_result = clean_lines(before, hints_out=hint_flags), clean_lines(after, hints_out=hint_flags)
        if old_result is None or new_result is None:
            gaps.append({"channel": channel, "path": label, "reason": "binary or unsupported encoding"})
            return
        old, old_uncertain = old_result
        new, new_uncertain = new_result
        original_old, original_new = git_lines(before.decode()), git_lines(after.decode())
        if (any(hint_flags) or old_uncertain or new_uncertain or old != original_old or new != original_new):
            old, old_uncertain = clean_lines(before, force_strict=True)
            new, new_uncertain = clean_lines(after, force_strict=True)
            if old_uncertain or new_uncertain:
                old_uncertain = [(1, len(old))] if old else []
                new_uncertain = [(1, len(new))] if new else []
                old = ["<redacted>"] * len(old)
                new = ["<redacted>"] * len(new)
        old_sensitive = bool(old_uncertain or old != original_old)
        new_sensitive = bool(new_uncertain or new != original_new)
        fingerprints.append([channel, label,
                             None if old_sensitive else hashlib.sha256(before).hexdigest(),
                             None if new_sensitive else hashlib.sha256(after).hexdigest()])
        if old_sensitive or new_sensitive:
            gaps.append({"channel": channel, "path": label, "reason": "sensitive fingerprint withheld"})
        for side, uncertain in (("-", old_uncertain), ("+", new_uncertain)):
            for start, end in uncertain:
                gaps.append({"channel": channel, "path": label, "side": side, "start": start, "end": end,
                             "reason": "sensitive or ambiguous content withheld"})
        matcher = difflib.SequenceMatcher(None, original_old, original_new, autojunk=False)
        changed = False
        file_records = []
        for tag, a, b, c, d in matcher.get_opcodes():
            if tag == "equal":
                continue
            changed = True
            for sign, start, end, cleaned, raw in (("-", a, b, old, original_old), ("+", c, d, new, original_new)):
                for i in range(start, end):
                    masked = cleaned[i] != raw[i]
                    uncertain = old_uncertain if sign == "-" else new_uncertain
                    withheld = any(first <= i + 1 <= last for first, last in uncertain)
                    file_records.append({"channel": channel, "path": label, "side": sign, "line": i + 1,
                                         "type": "withheld" if withheld else "sensitive" if masked else "text", "text": cleaned[i]})
        append_records(file_records, channel, label)
        if not changed:
            gaps.append({"channel": channel, "path": label, "reason": "metadata or line-ending change"})

    channels = (
        ("base..HEAD", (base, head), base, head),
        ("staged", ("--cached",), "HEAD", ":"),
        ("unstaged", (), ":", None),
    )
    snapshots = {channel: names(*diffargs) for channel, diffargs, _, _ in channels}
    allowed = set(os.fsdecode(p) for p in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p)
    if sum(len(items) for items in snapshots.values()) + len(allowed) + len(args.untracked) + len(args.file) > MAX_PATHS:
        return bounded_gap("path count limit")
    attribute_changes = {channel for channel in snapshots
                         if any(path.rsplit("/", 1)[-1] == ".gitattributes" for _, path in snapshots[channel])}
    for channel, diffargs, oldref, newref in channels:
        for status, path in snapshots[channel]:
            if status not in ("A", "D", "M"):
                gaps.append({"channel": channel, "path": label_for(path), "reason": "unsupported file status"})
                continue
            before = b"" if status == "A" else object_data(oldref, path)
            if status == "D":
                after = b""
            elif newref is None:
                after = worktree_data(path)
                remember(path, after)
                if after is None:
                    gaps.append({"channel": channel, "path": label_for(path), "reason": "unsupported file type"})
                    continue
            else:
                after = object_data(newref, path)
            if before is None or after is None:
                gaps.append({"channel": channel, "path": label_for(path), "reason": "unsupported Git file type"})
                continue
            old_mode = None if status == "A" else FILE_MODES.get((oldref, path))
            new_mode = None if status == "D" else FILE_MODES.get((newref, path))
            if newref is None and not filemode and status != "D":
                new_mode = old_mode
            modes.append({"channel": channel, "path": label_for(path), "old": old_mode, "new": new_mode})
            if (status != "A" and old_mode is None) or (status != "D" and new_mode is None):
                gaps.append({"channel": channel, "path": label_for(path), "reason": "file mode unavailable"})
            compare(channel, path, before, after)
    for path in args.untracked:
        if path not in allowed:
            raise RuntimeError("selected path is not an untracked file")
        data = worktree_data(path)
        remember(path, data)
        if data is None:
            gaps.append({"channel": "untracked", "path": label_for(path), "reason": "unsupported file type"})
        else:
            modes.append({"channel": "untracked", "path": label_for(path), "old": None, "new": FILE_MODES.get((None, path)) if filemode else None})
            if not filemode or (None, path) not in FILE_MODES:
                gaps.append({"channel": "untracked", "path": label_for(path), "reason": "file mode unavailable"})
            compare("untracked", path, b"", data)
    for path in args.file:
        entry = git("ls-files", "--stage", "-z", "--", path)
        if entry.count(b"\0") != 1 or not entry.startswith((b"100644 ", b"100755 ")):
            raise RuntimeError("selected path is not a regular tracked file")
        data = worktree_data(path)
        remember(path, data)
        label = label_for(path)
        modes.append({"channel": "file", "path": label, "old": None, "new": FILE_MODES.get((None, path)) if filemode else entry[:6].decode("ascii")})
        if filemode and (None, path) not in FILE_MODES:
            gaps.append({"channel": "file", "path": label, "reason": "file mode unavailable"})
        if label != path:
            gaps.append({"channel": "file", "path": label, "reason": "path suppressed"})
        if data is None:
            gaps.append({"channel": "file", "path": label, "reason": "unsupported file type"})
            continue
        if over_limit(data):
            gaps.append({"channel": "file", "path": label, "reason": "input size or line limit"})
            continue
        if any(len(line) > MAX_LINE_BYTES for line in data.split(b"\n")):
            gaps.append({"channel": "file", "path": label, "reason": "line byte limit"})
            continue
        if attribute_changes:
            gaps.append({"channel": "file", "path": label, "reason": "historical attributes changed"})
            continue
        if binary_attribute(path):
            gaps.append({"channel": "file", "path": label, "reason": "binary or custom diff attribute"})
            continue
        cleaned = clean_lines(data)
        if cleaned is None:
            gaps.append({"channel": "file", "path": label, "reason": "binary or unsupported encoding"})
            continue
        lines, uncertain = cleaned
        raw_lines = git_lines(data.decode())
        sensitive = bool(uncertain or lines != raw_lines)
        fingerprints.append(["file", label, None if sensitive else hashlib.sha256(data).hexdigest()])
        if sensitive:
            gaps.append({"channel": "file", "path": label, "reason": "sensitive fingerprint withheld"})
        for start, end in uncertain:
            gaps.append({"channel": "file", "path": label, "start": start, "end": end,
                         "reason": "sensitive or ambiguous content withheld"})
        file_records = []
        for i, line in enumerate(lines):
            withheld = any(start <= i + 1 <= end for start, end in uncertain)
            file_records.append({"channel": "file", "path": label, "side": "=", "line": i + 1,
                                 "type": "withheld" if withheld else "sensitive" if line != raw_lines[i] else "text", "text": line})
        append_records(file_records, "file", label)
    if head != git("rev-parse", "--verify", "HEAD^{commit}").decode().strip() or index != hashlib.sha256(git("ls-files", "--stage", "-z")).hexdigest():
        raise RuntimeError("tree changed during inspection")
    if filemode_enabled() != filemode:
        raise RuntimeError("filemode configuration changed during inspection")
    mode_snapshot = dict(FILE_MODES)
    for path, data in live_files.items():
        if worktree_data(path) != data:
            raise RuntimeError("worktree changed during inspection")
        if FILE_MODES.get((None, path)) != mode_snapshot.get((None, path)):
            raise RuntimeError("worktree mode changed during inspection")
    if any(names(*diffargs) != snapshots[channel] for channel, diffargs, _, _ in channels):
        raise RuntimeError("change list changed during inspection")
    if allowed != set(os.fsdecode(p) for p in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p):
        raise RuntimeError("untracked list changed during inspection")
    if flagged != git("ls-files", "-v", "-z"):
        raise RuntimeError("index flags changed during inspection")
    for path, value in attributes.items():
        if unsupported_diff_attribute(path) != value:
            raise RuntimeError("attributes changed during inspection")
    # A later channel or full-file read can revisit content isolated earlier.
    # Apply the union of path-level ambiguity after all channels are inspected.
    isolated = {gap["path"] for gap in gaps
                if gap.get("reason") == "sensitive or ambiguous content withheld" and "path" in gap}
    if isolated:
        ranges = {}
        for record in records:
            if record["path"] in isolated:
                key = (record["channel"], record["path"], record["side"])
                ranges.setdefault(key, []).append(record["line"])
                record["type"] = "withheld"
                record["text"] = "<redacted>"
        for (channel, path, side), lines in ranges.items():
            gaps.append({"channel": channel, "path": path, "side": side,
                         "start": min(lines), "end": max(lines),
                         "reason": "cross-channel isolation"})
        for fingerprint in fingerprints:
            if fingerprint[1] in isolated:
                fingerprint[2:] = [None] * (len(fingerprint) - 2)
    untracked_labels = [label_for(p) for p in sorted(allowed)]
    payload = json.dumps({"base": base, "head": head, "index_sha256": None if gaps else index, "fingerprints": fingerprints, "modes": modes,
                          "findings": [{k: v for k, v in r.items() if k != "text"} for r in records if r["type"] in ("sensitive", "withheld")],
                          "gaps": gaps, "untracked": untracked_labels, "diff": records}, ensure_ascii=True)
    if len(payload.encode("ascii")) + 1 > MAX_OUTPUT_BYTES:
        return bounded_gap("output byte limit")
    print(payload)
    return 1 if gaps else 0


if __name__ == "__main__":
    try:
        status = main()
    except SystemExit as exc:
        if exc.code == 0:
            raise
        print("safe diff failed; coverage incomplete", file=sys.stderr)
        sys.exit(2)
    except BaseException:
        print("safe diff failed; coverage incomplete", file=sys.stderr)
        sys.exit(2)
    sys.exit(status)
