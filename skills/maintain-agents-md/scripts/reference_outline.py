#!/usr/bin/env python3
"""Print a compact outline of Markdown files, so rules can be classified without reading them whole.

Read-only: opens only the paths given as arguments (regular files), makes no network call and
writes nothing. For each file it prints the size in bytes, then every heading and, under it, the
first line (cut to 160 characters) of each top-level list item or paragraph. Fenced code,
nested list items and continuation lines are skipped.

Usage: python3 reference_outline.py FILE.md [FILE.md ...]
Exit code: 0 when every path was read, 1 when a path is missing or not a regular file, 2 when no
path is given.
"""

import re
import sys
from pathlib import Path

LIMIT = 160
HEADING = re.compile(r"^ {0,3}#{1,6}\s")
BREAK = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
ITEM = re.compile(r"^([-*+]|\d+[.)])\s+(.*)$")


def cut(text):
    text = " ".join(text.split())
    return text if len(text) <= LIMIT else text[: LIMIT - 3].rstrip() + "..."


def outline(text):
    """Return the outline lines (headings and first lines of top-level blocks) of Markdown text."""
    lines = text.splitlines()
    out = []
    index = 0
    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            if lines[end].strip() in ("---", "..."):
                inner = [l for l in lines[1:end] if l.strip()]
                # Front matter holds YAML only: key lines, list items, indented continuations.
                if inner and all(re.match(r"^(?:[\w.-]+\s*:|\s+\S|-\s|#)", l) for l in inner) \
                        and re.match(r"^[\w.-]+\s*:", inner[0]):
                    index = end + 1
                break
    fence = None
    in_block = False
    for line in lines[index:]:
        marker = FENCE.match(line)
        if fence:
            if marker and line.strip() == marker.group(1) and marker.group(1)[0] == fence[0] \
                    and len(marker.group(1)) >= len(fence):
                fence = None
                in_block = False
            continue
        if marker:
            fence = marker.group(1)
            in_block = True
            continue
        if not line.strip():
            in_block = False
            continue
        if BREAK.match(line):
            in_block = False
            continue
        if HEADING.match(line):
            out.append(line.strip())
            in_block = False
            continue
        item = ITEM.match(line)
        if item:
            out.append("  " + line[: item.start(2)].rstrip() + " " + cut(item.group(2)))
            in_block = True
        elif line[0] in " \t":
            continue
        elif not in_block:
            out.append("  " + cut(line))
            in_block = True
    return out


def main(argv):
    if not argv:
        print("usage: reference_outline.py FILE.md [FILE.md ...]", file=sys.stderr)
        return 2
    status = 0
    for name in argv:
        path = Path(name)
        if not path.is_file():
            print(f"reference_outline: not a regular file: {name}", file=sys.stderr)
            status = 1
            continue
        try:
            data = path.read_bytes()
        except OSError as error:
            print(f"reference_outline: cannot read {name}: {error.strerror}", file=sys.stderr)
            status = 1
            continue
        print(f"== {name} ({len(data)} bytes)")
        for line in outline(data.decode("utf-8", errors="replace")):
            print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
