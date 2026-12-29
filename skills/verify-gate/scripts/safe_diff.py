#!/usr/bin/env python3
"""Inspect a Git change locally without sending raw file contents to the model.

This is a heuristic, not a proof that arbitrary data contains no secrets.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

from excerpt_mask import FIELD, SHAPE, redact


def git(*args):
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1", GIT_PAGER="cat")
    p = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if p.returncode:
        raise RuntimeError("git command failed")
    return p.stdout


def git_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


ATOM = r"[A-Za-z0-9_]+"
STRING = r'''(?:"[A-Za-z0-9_./+%=-]*"|'[A-Za-z0-9_./+%=-]*')'''
ASSIGNMENT = r"[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:" + ATOM + "|" + STRING + ")"
SIMPLE_ASSIGNMENT = re.compile(r"\s*" + ASSIGNMENT + r"\s*")


def clean_lines(data, force_strict=False):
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
        r"|^\s*#\s*(?:password|passwd|passphrase|token|secret|credential|cookie|key|pwd)\b"
        r"|-----[A-Z ]*PRIVATE KEY|[?&](?:amp;)?(?:t|code|sig|signature|x-amz-signature)="
        r"|\b[a-z][\w+.-]*://[^\s/@]*:(?!(?:[0-9]+|<port>)(?:[/?#\s]|$))[^\s/]*"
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
    if len(lines) > 1 and (force_strict or any(hints) or any(changed)):
        definition = r"(?:async\s+)?def\s+[A-Za-z_][A-Za-z0-9_]*\([A-Za-z0-9_, ]*\)\s*:"
        control = r"(?:if|elif|while)\s+[A-Za-z_][A-Za-z0-9_]*\s*:|else\s*:"
        statement = r"(?:return(?:\s+(?:True|False|None|[0-9]{1,3}))?|pass|break|continue)"
        pattern = re.compile(r"\s*(?:" + ASSIGNMENT + "|" + definition + "|" + control + "|" + statement + r")?\s*")
        if any(not pattern.fullmatch(line) for line in lines):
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


def object_data(ref, path):
    if ref == ":":
        entry = git("ls-files", "--stage", "-z", "--", path)
    else:
        entry = git("ls-tree", "-z", ref, "--", path)
    if not entry.startswith((b"100644 ", b"100755 ")) or entry.count(b"\0") != 1:
        return None
    parts = entry.split(b"\t", 1)[0].split()
    oid = parts[1] if ref == ":" else parts[2]
    if not re.fullmatch(rb"[0-9a-f]{40,64}", oid) or (ref == ":" and parts[2] != b"0"):
        raise RuntimeError("invalid Git object entry")
    return git("cat-file", "blob", oid.decode("ascii"))


def worktree_data(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        return None
    with open(path, "rb") as f:
        return f.read()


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
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="base commit to compare with HEAD")
    parser.add_argument("--untracked", action="append", default=[], help="selected untracked file")
    parser.add_argument("--file", action="append", default=[], help="selected tracked worktree file")
    args = parser.parse_args()
    if git("rev-parse", "--show-prefix") != b"\n":
        raise RuntimeError("run from repository root")
    base = git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}").decode().strip()
    head = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    index = hashlib.sha256(git("ls-files", "--stage", "-z")).hexdigest()
    records, fingerprints, gaps, live_files, labels, attributes = [], [], [], {}, {}, {}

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
        fingerprints.append([channel, label, hashlib.sha256(before).hexdigest(), hashlib.sha256(after).hexdigest()])
        if attribute_changes:
            gaps.append({"channel": channel, "path": label, "reason": "historical attributes changed"})
            return
        if binary_attribute(path):
            gaps.append({"channel": channel, "path": label, "reason": "binary or custom diff attribute"})
            return
        if b"\r\n" in before or b"\r\n" in after:
            gaps.append({"channel": channel, "path": label, "reason": "line-ending normalization"})
            return
        old_result, new_result = clean_lines(before), clean_lines(after)
        if old_result is None or new_result is None:
            gaps.append({"channel": channel, "path": label, "reason": "binary or unsupported encoding"})
            return
        old, old_uncertain = old_result
        new, new_uncertain = new_result
        original_old, original_new = git_lines(before.decode()), git_lines(after.decode())
        if (old_uncertain or new_uncertain or old != original_old or new != original_new):
            old, old_uncertain = clean_lines(before, force_strict=True)
            new, new_uncertain = clean_lines(after, force_strict=True)
            if old_uncertain or new_uncertain:
                old_uncertain = [(1, len(old))] if old else []
                new_uncertain = [(1, len(new))] if new else []
                old = ["<redacted>"] * len(old)
                new = ["<redacted>"] * len(new)
        for side, uncertain in (("-", old_uncertain), ("+", new_uncertain)):
            for start, end in uncertain:
                gaps.append({"channel": channel, "path": label, "side": side, "start": start, "end": end,
                             "reason": "ambiguous multiline credential"})
        matcher = difflib.SequenceMatcher(None, original_old, original_new, autojunk=False)
        changed = False
        for tag, a, b, c, d in matcher.get_opcodes():
            if tag == "equal":
                continue
            changed = True
            for sign, start, end, cleaned, raw in (("-", a, b, old, original_old), ("+", c, d, new, original_new)):
                for i in range(start, end):
                    masked = cleaned[i] != raw[i]
                    uncertain = old_uncertain if sign == "-" else new_uncertain
                    withheld = any(first <= i + 1 <= last for first, last in uncertain)
                    records.append({"channel": channel, "path": label, "side": sign, "line": i + 1,
                                    "type": "withheld" if withheld else "sensitive" if masked else "text", "text": cleaned[i]})
        if not changed:
            gaps.append({"channel": channel, "path": label, "reason": "metadata or line-ending change"})

    channels = (
        ("base..HEAD", (base, head), base, head),
        ("staged", ("--cached",), "HEAD", ":"),
        ("unstaged", (), ":", None),
    )
    snapshots = {channel: names(*diffargs) for channel, diffargs, _, _ in channels}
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
            compare(channel, path, before, after)
    allowed = set(os.fsdecode(p) for p in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p)
    for path in args.untracked:
        if path not in allowed:
            raise RuntimeError("selected path is not an untracked file")
        data = worktree_data(path)
        remember(path, data)
        if data is None:
            gaps.append({"channel": "untracked", "path": label_for(path), "reason": "unsupported file type"})
        else:
            compare("untracked", path, b"", data)
    for path in args.file:
        entry = git("ls-files", "--stage", "-z", "--", path)
        if entry.count(b"\0") != 1 or not entry.startswith((b"100644 ", b"100755 ")):
            raise RuntimeError("selected path is not a regular tracked file")
        data = worktree_data(path)
        remember(path, data)
        label = label_for(path)
        if label != path:
            gaps.append({"channel": "file", "path": label, "reason": "path suppressed"})
        if data is None:
            gaps.append({"channel": "file", "path": label, "reason": "unsupported file type"})
            continue
        fingerprints.append(["file", label, hashlib.sha256(data).hexdigest()])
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
        for start, end in uncertain:
            gaps.append({"channel": "file", "path": label, "start": start, "end": end,
                         "reason": "ambiguous multiline credential"})
        for i, line in enumerate(lines):
            withheld = any(start <= i + 1 <= end for start, end in uncertain)
            records.append({"channel": "file", "path": label, "side": "=", "line": i + 1,
                            "type": "withheld" if withheld else "sensitive" if line != raw_lines[i] else "text", "text": line})
    if head != git("rev-parse", "--verify", "HEAD^{commit}").decode().strip() or index != hashlib.sha256(git("ls-files", "--stage", "-z")).hexdigest():
        raise RuntimeError("tree changed during inspection")
    for path, data in live_files.items():
        if worktree_data(path) != data:
            raise RuntimeError("worktree changed during inspection")
    if any(names(*diffargs) != snapshots[channel] for channel, diffargs, _, _ in channels):
        raise RuntimeError("change list changed during inspection")
    if allowed != set(os.fsdecode(p) for p in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p):
        raise RuntimeError("untracked list changed during inspection")
    if flagged != git("ls-files", "-v", "-z"):
        raise RuntimeError("index flags changed during inspection")
    for path, value in attributes.items():
        if unsupported_diff_attribute(path) != value:
            raise RuntimeError("attributes changed during inspection")
    untracked_labels = [label_for(p) for p in sorted(allowed)]
    for path in sorted(allowed):
        if path in labels and not any(g["channel"] == "untracked" and g["path"] == label_for(path) and g["reason"] == "path suppressed" for g in gaps):
            gaps.append({"channel": "untracked", "path": label_for(path), "reason": "path suppressed"})
    print(json.dumps({"base": base, "head": head, "index_sha256": index, "fingerprints": fingerprints,
                      "findings": [{k: v for k, v in r.items() if k != "text"} for r in records if r["type"] == "sensitive"],
                      "gaps": gaps, "untracked": untracked_labels, "diff": records}, ensure_ascii=True))
    return 1 if gaps else 0


if __name__ == "__main__":
    try:
        status = main()
    except BaseException:
        print("safe diff failed; coverage incomplete", file=sys.stderr)
        sys.exit(2)
    sys.exit(status)
