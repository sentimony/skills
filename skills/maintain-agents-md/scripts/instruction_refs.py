#!/usr/bin/env python3
"""Check the paths and commands that repository instruction files mention.

Read-only: reads instruction files (AGENTS.md, AGENTS.override.md, CLAUDE.md,
.claude/CLAUDE.md, .claude/rules/**/*.md), package.json and Makefile files, and asks git
for the file list and the ignore rules. It never runs a project command.

For every backtick span (and every command line in a fenced block) it checks:

* a path: relative to the instruction file's folder, then to the repo root, then by
  suffix among the repo files; one suffix match is ok, several are `ambiguous`;
* a path that is not found is looked up in the clone `repositories/<owner>/<repo>` named in
  the same list item or paragraph: found is ok, missing is `broken ... in <clone>`; with no
  clone named, a path found in exactly one clone under `repositories/*/*` is
  `skipped (external repo: <clone>)`;
* `pnpm|npm|yarn run <x>` against `scripts` of every package.json from the instruction
  file's folder up to the root, `make <x>` against the targets of the nearest Makefile;
  when not found there, against the clones named in the same item or sitting next to the
  file as a symlink to a git checkout (`ok ... - found in <clone>`);
* a path that is missing at the first look is also tried under a directory named earlier
  in the same item (`repositories/` then `io-upstars/`);
* a missing path in a sentence that denies it (`without`, `no`, `absent`, `missing`, `без`,
  `немає`, `нема`, `відсутн...` before or right after the span; `never` is a prohibition and does
  not count) is `skipped (negated)`;
* Markdown files that a span points to (also a `docs/<name>/x.md` template, expanded
  against the repo files) are scanned too and reported with `[linked]`, one level deep;
  `--no-linked` turns that off;
* `--exclude` also removes the excluded tree from suffix matches;
* a file whose own path holds `repositories/<owner>/<repo>` (a doc under
  `docs/repositories/<owner>/<repo>/`) has that clone searched for its paths;
* instruction files that git ignores (a notes folder and its archive) are skipped and
  counted on a `skipped: ignored <n> file(s)` line; `--include-ignored` scans them;
* a name that the text presents as a skill (`skill`, `скіл` or `навичка` right before or
  after the span, or a `/name` span on a line with such a word or "slash") is looked up in
  `.claude/skills` and `.agents/skills` of the root and of the file's folder, and as
  `<name>/SKILL.md` in the repo; a missing one is `missing skill` (heuristic, never fails the
  run; negated sentences and lines with `~/` are skipped, and a repo with no such
  directory and no SKILL.md is not checked).

Things that look like paths but are not repo files are reported as `skipped (<class>)`
instead of `broken`: route, external repo, repo slug, action, gitignored, generated, pattern,
url, home, absolute, workspace filter. A bare `owner/repo` that is no path in the repo is a
`repo slug`; with a dot in the last part (`vercel/next.js`) and no such local directory it
is `ambiguous (repo slug or missing file)`; `owner/name@ref` is an `action`. Exit codes: 0 no broken reference, 1 at least one broken,
2 invalid input.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

SKIPPED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "vendor",
                "dist", "build", ".next", ".nuxt", ".output", "coverage"}
GENERATED = SKIPPED_DIRS | {".turbo", ".cache", "out", "tmp"}
SKILL_WORD = r"(?:skills?|скіл\w*|навичк\w*)"
SKILL_NAME = re.compile(r"^/?[a-z0-9][a-z0-9_-]*$")
SKILL_BEFORE = re.compile(
    SKILL_WORD + r"\b[:\s]*(?:`[^`\n]+`\s*(?:,|and|or|і|та|/)?\s*)*$", re.I)
SKILL_AFTER = re.compile(r"^\s*" + SKILL_WORD + r"\b", re.I)
# Built-in slash commands of the agent hosts are no skills, so they are never looked up.
HOST_COMMANDS = frozenset((
    "compact", "clear", "init", "review", "help", "model", "config", "code-review", "resume",
    "memory", "agents", "mcp", "permissions", "status", "cost", "login", "logout", "doctor",
    "plan", "new", "diff", "undo", "approvals", "exit", "quit", "usage", "context", "export",
    "security-review", "simplify", "loop", "schedule", "fast", "effort", "rewind", "hooks"))
SKILL_LINE = re.compile(r"\b" + SKILL_WORD + r"\b|slash", re.I)
INSTRUCTION_NAMES = ("AGENTS.md", "AGENTS.override.md", "CLAUDE.md")
FILE_EXTENSIONS = {
    "md", "json", "ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "sh", "yml", "yaml",
    "toml", "txt", "css", "scss", "html", "vue", "lock", "env", "cfg", "ini", "xml",
    "svg", "sql", "go", "rs", "rb", "php", "java", "mdc", "csv", "png", "jpg", "pdf"}
SPAN = re.compile(r"`([^`\n]+)`")
PACKAGE_RUN = re.compile(
    r"^\s*\$?\s*(pnpm|npm|yarn)\s+((?:-\S+\s+(?:(?!run\b)[^-\s]\S*\s+)?)*)"
    r"run(?:-script)?\s+([^\s&|;]+)")
MAKE_RUN = re.compile(r"^\s*\$?\s*make\s+(.*)")
PATTERN_CHARS = re.compile(r"[*?{}\[\]<>$%=|;&()\"']")
CLONE = re.compile(r"repositories/[\w.-]+/[\w.-]+")
ITEM_START = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
OWNER_REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
ACTION_REF = re.compile(r"^[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[\w./-]+$")
TARGET = re.compile(r"^([A-Za-z0-9_.%/-]+(?:\s+[A-Za-z0-9_.%/-]+)*)\s*:(?![:=])", re.MULTILINE)


def git(root, *args, stdin=None):
    """Run a read-only git command; return stdout, or None when git cannot answer."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], input=stdin,
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode in (0, 1) else None


def repo_files(root):
    listing = git(root, "ls-files", "--cached", "--others", "--exclude-standard")
    if listing:
        return sorted(set(line for line in listing.splitlines() if line))
    found = []
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS]
        found += [(Path(current) / f).relative_to(root).as_posix() for f in files]
    return sorted(found)


def excluded(rel, excludes):
    return any(rel == e or rel.startswith(e + "/") for e in excludes)


def instruction_files(root, excludes):
    found = []
    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        kept = []
        for d in sorted(dirs):
            rel = (here / d).relative_to(root).as_posix()
            if d in SKIPPED_DIRS or excluded(rel, excludes) or os.path.lexists(here / d / ".git"):
                continue
            kept.append(d)
        dirs[:] = kept
        rel_dir = here.relative_to(root).as_posix()
        in_claude = here.name == ".claude" and here.parent == root
        in_rules = rel_dir == ".claude/rules" or rel_dir.startswith(".claude/rules/")
        for name in sorted(files):
            if name in INSTRUCTION_NAMES or (in_claude and name == "CLAUDE.md") \
                    or (in_rules and name.endswith(".md")):
                found.append(here / name)
    return found


NEGATION_BEFORE = re.compile(
    r"\b(?:without|no|absent|missing|без|немає|нема|відсутн\w*)\b(?:\s+[^\s.;:,]+){0,4}\s*$", re.I)
NEGATION_AFTER = re.compile(
    r"^[\s,)]*(?:(?:is|are)\s+(?:absent|missing)|does(?:\s+not|n't)\s+exist|"
    r"немає|нема|відсутн\w*|має\s+лишатися\s+відсутн\w*)", re.I)


def negated(line, text):
    """True when the sentence around the span `text` says the thing is absent."""
    pos = line.find("`%s`" % text)
    if pos < 0:
        return False
    before = re.split(r"[.;:!?]\s", line[:pos])[-1]
    return bool(NEGATION_BEFORE.search(before)
                or NEGATION_AFTER.match(line[pos + len(text) + 2:]))


def spans(path):
    """Yield (line number, text, in_fence) for backtick spans and fenced lines."""
    fence = None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"^\s*(```|~~~)", line)
        if marker:
            fence = None if fence == marker.group(1) else (fence or marker.group(1))
            continue
        if fence:
            yield number, line.strip(), True
        else:
            for match in SPAN.finditer(line):
                yield number, match.group(1).strip(), False


def candidate(text):
    """Return a path string when the span reads as a single path, else None."""
    if not text or " " in text or text.startswith("-"):
        return None
    cleaned = re.sub(r"#.*$", "", text)
    cleaned = re.sub(r":\d+(?::\d+)?$", "", cleaned).rstrip(",.;")
    if not cleaned.strip("/"):
        return None
    if "/" in cleaned:
        return cleaned
    ext = cleaned.rsplit(".", 1)[-1] if "." in cleaned.strip(".") else ""
    return cleaned if ext in FILE_EXTENSIONS else None


class Index:
    def __init__(self, root, files, excludes=()):
        self.root = root
        self.files = files
        self.excludes = list(excludes)
        self.file_set = set(files)
        self.dirs = set()
        for rel in files:
            parts = rel.split("/")
            for depth in range(1, len(parts)):
                self.dirs.add("/".join(parts[:depth]))

    def exists(self, rel):
        return rel in self.dirs or rel in self.file_set or (self.root / rel).exists()

    def suffix_matches(self, rel):
        tail = "/" + rel
        hits = [f for f in self.files if f == rel or f.endswith(tail)]
        hits += [d for d in self.dirs if d == rel or d.endswith(tail)]
        return sorted(set(h for h in hits if not excluded(h, self.excludes)))


def item_text(lines, number):
    """Return the list item or paragraph (blank-line bounded) that holds line `number`."""
    start = number - 1
    while start > 0 and lines[start].strip() and not ITEM_START.match(lines[start]):
        start -= 1
    end = number
    while end < len(lines) and lines[end].strip() and not ITEM_START.match(lines[end]):
        end += 1
    return "\n".join(lines[start:end])


def named_clones(root, lines, number):
    """Clones (`repositories/<owner>/<repo>`) named in the same item as the line."""
    found = []
    for match in CLONE.finditer(item_text(lines, number)):
        rel = match.group(0)
        if rel not in found and (root / rel).is_dir():
            found.append(rel)
    return found


def path_clones(root, rel_file):
    """The clone `repositories/<owner>/<repo>` that the file's own path names, if it exists."""
    found = []
    for match in CLONE.finditer(rel_file):
        if (root / match.group(0)).is_dir() and match.group(0) not in found:
            found.append(match.group(0))
    return found


def drop_ignored(root, files):
    """Split instruction files into (kept, number ignored by git); one check-ignore call."""
    if not files:
        return files, 0
    rels = [f.relative_to(root).as_posix() for f in files]
    out = git(root, "check-ignore", "-z", "--stdin", stdin="\0".join(rels) + "\0")
    ignored = set(p for p in (out or "").split("\0") if p)
    kept = [f for f, rel in zip(files, rels) if rel not in ignored]
    return kept, len(files) - len(kept)


def check_skill(root, folder, line, text, in_fence, index):
    """Return a status for a name that the line presents as a skill, else None."""
    if in_fence or not SKILL_NAME.match(text) or "~/" in line:
        return None
    pos = line.find("`%s`" % text)
    if pos < 0:
        return None
    slash = text.startswith("/")
    near = SKILL_BEFORE.search(line[:pos]) or SKILL_AFTER.match(line[pos + len(text) + 2:])
    if not near and not (slash and SKILL_LINE.search(line)):
        return None
    name = text.lstrip("/")
    if slash and (index.exists(name) or name in HOST_COMMANDS):
        return None
    dirs = [base / sub for base in dict.fromkeys([root, folder])
            for sub in (".claude/skills", ".agents/skills")]
    sources = getattr(index, "_skill_sources", None)
    if sources is None:
        sources = index._skill_sources = {f.rsplit("/", 2)[-2] for f in index.files
                                          if f.endswith("/SKILL.md") and f.count("/") >= 1}
    if not any(d.is_dir() for d in dirs) and not sources:
        return None
    if name in sources or any((d / name).exists() for d in dirs):
        return "ok", None
    return "missing skill", "not in .claude/skills or .agents/skills"


def all_clones(root):
    base = root / "repositories"
    if not base.is_dir():
        return []
    return sorted(d.relative_to(root).as_posix() for d in base.glob("*/*") if d.is_dir())


def sibling_clones(root, folder):
    """Symlinks next to an instruction file that point at a git checkout, relative to the root."""
    found = []
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return found
    for entry in entries:
        if entry.is_symlink() and entry.is_dir() and os.path.lexists(entry / ".git"):
            found.append(entry.relative_to(root).as_posix())
    return found


def earlier_dirs(item, text, index):
    """Existing directories named in code spans of the item before the span `text`."""
    pos = item.find("`%s`" % text)
    found = []
    for match in SPAN.finditer(item[:pos] if pos > 0 else ""):
        name = os.path.normpath(match.group(1).strip().rstrip("/"))
        if os.path.isabs(name) or name == ".." or name.startswith("../"):
            continue
        if name != "." and (index.root / name).is_dir() and name not in found:
            found.append(name)
    return found


def classify_path(text, folder_rel, index, clones=(), parents=()):
    """Return (status, detail) for one path candidate."""
    root = index.root
    if "://" in text or re.match(r"^[\w.-]+@[\w.-]+:", text):
        return "skipped", "url"
    if text.startswith("@") and len(text) > 1:
        text = text[1:]
    if text.startswith("~"):
        return "skipped", "home"
    if ACTION_REF.match(text):
        return "skipped", "action"
    if PATTERN_CHARS.search(text):
        return "skipped", "pattern"
    path = text.rstrip("/")
    if path.startswith("/"):
        inner = path.lstrip("/")
        if inner and index.exists(inner):
            return "ok", None
        if Path(path).exists():
            return "skipped", "absolute"
        return "skipped", "route"
    path = os.path.normpath(path).replace("\\", "/")
    for base in (folder_rel, "", *parents):
        joined = os.path.normpath(os.path.join(base, path)).replace("\\", "/")
        if not joined.startswith("..") and index.exists(joined):
            return "ok", None
    hits = index.suffix_matches(path)
    if len(hits) == 1:
        return "ok", None
    if len(hits) > 1:
        return "ambiguous", ", ".join(hits[:4]) + (" ..." if len(hits) > 4 else "")
    first = path.split("/")[0]
    if first in GENERATED:
        return "skipped", "generated"
    if git_ignored(root, path):
        return "skipped", "gitignored"
    # A directory counts when it exists on disk too: an empty one has no files in the index.
    local_dir = first in index.dirs or any(
        (root / base / first).is_dir() for base in (folder_rel, ""))
    if OWNER_REPO.match(path) and not local_dir and "." not in path.rsplit("/", 1)[-1]:
        return "skipped", "repo slug"
    inner = path[2:] if path.startswith("./") else path
    if clones:
        if any((root / clone / inner).exists() for clone in clones):
            return "ok", None
        return "broken", "no such path in %s" % ", ".join(clones)
    holders = [c for c in all_clones(root) if (root / c / inner).exists()]
    if len(holders) == 1:
        return "skipped", "external repo: %s" % holders[0]
    # `vercel/next.js` and a missing `notes/todo.md` look the same when no such directory
    # exists: report it visibly without failing the run.
    if OWNER_REPO.match(path) and not local_dir and not holders:
        return "ambiguous", "repo slug or missing file"
    return "broken", "no such path"


def git_ignored(root, path):
    try:
        done = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--", path],
                              capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def nearest(root, folder, name):
    """Return the nearest file called name from folder up to the root, or None."""
    current = folder
    while True:
        file = current / name
        if file.is_file():
            return file
        if current == root or root not in current.parents:
            return None
        current = current.parent


def check_package_script(root, folder, script):
    """Look for the script in every package.json from the folder up to the root."""
    current, first, failure = folder, None, None
    while True:
        package = current / "package.json"
        if package.is_file():
            first = first or package
            try:
                data = json.loads(package.read_text(encoding="utf-8"))
                scripts = data.get("scripts") if isinstance(data, dict) else None
                if not isinstance(scripts, dict):
                    scripts = {}
                    if not isinstance(data, dict):
                        raise ValueError("not an object")
                if script in scripts:
                    return "ok", None
            except (ValueError, OSError):
                failure = failure or "cannot parse %s" % package.relative_to(root).as_posix()
        if current == root or root not in current.parents:
            break
        current = current.parent
    if first is None:
        return "broken", "no package.json up to the root"
    if failure:
        return "broken", failure
    return "broken", "no script %r in %s" % (script, first.relative_to(root).as_posix())


def check_make_target(root, folder, rest):
    parts = rest.split()
    if any(w in ("-C", "-f", "--directory", "--file", "--makefile") or w.startswith(("-C", "-f", "--directory=", "--file="))
           for w in parts):
        # Another directory or makefile than the nearest one: its targets are not checked here.
        return "skipped", "pattern"
    words = [w for w in parts if not w.startswith("-") and "=" not in w and not w.isdigit()]
    if not words:
        return "ok", None
    target = words[0]
    if PATTERN_CHARS.search(target):
        return "skipped", "pattern"
    makefile = None
    for name in ("Makefile", "makefile", "GNUmakefile"):
        makefile = nearest(root, folder, name)
        if makefile:
            break
    if makefile is None:
        return "broken", "no Makefile up to the root"
    try:
        text = makefile.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "broken", "cannot read %s" % makefile.relative_to(root).as_posix()
    names = set()
    for match in TARGET.finditer(text):
        names.update(match.group(1).split())
    if target in names:
        return "ok", None
    if re.search(r"^-?include\s", text, re.MULTILINE):
        return "skipped", "included makefile"
    return "broken", "no target %r in %s" % (target, makefile.relative_to(root).as_posix())


def in_clones(root, clones, result, check):
    """Keep a broken result unless a clone named for the command has the script or target."""
    if result[0] != "broken":
        return result
    for clone in clones:
        if (root / clone).is_dir() and check(root / clone)[0] == "ok":
            return "ok", "found in %s" % clone
    return result


def check_span(text, in_fence, folder, index, clones=(), parents=()):
    """Return (status, detail), or None when the span is neither a path nor a command."""
    root = index.root
    package = PACKAGE_RUN.match(text)
    if package:
        if package.group(2).strip():
            return "skipped", "workspace filter"
        if PATTERN_CHARS.search(package.group(3)):
            return "skipped", "pattern"
        return in_clones(root, clones, check_package_script(root, folder, package.group(3)),
                         lambda base: check_package_script(base, base, package.group(3)))
    make = MAKE_RUN.match(text)
    if make:
        return in_clones(root, clones, check_make_target(root, folder, make.group(1)),
                         lambda base: check_make_target(base, base, make.group(1)))
    if in_fence:
        return None
    path = candidate(text)
    if path is None:
        return None
    return classify_path(path, folder.relative_to(root).as_posix(), index, clones, parents)


def linked_files(root, files, index, excludes):
    """Markdown files that code spans of the instruction files point at (one level)."""
    known = {f.relative_to(root).as_posix() for f in files}
    found = {}
    for file in files:
        folder = file.parent.relative_to(root).as_posix()
        for _, text, in_fence in spans(file):
            path = None if in_fence else candidate(text)
            if not path or "://" in path or not re.search(r"\.md$", path.rstrip("/")):
                continue
            path = path[1:] if path.startswith("@") else path
            if re.search(r"[<*]", path):
                regex = re.compile(re.sub(r"\\\*", "[^/]*", re.sub(r"<[^>]*>", "[^/]+",
                                          re.escape(path).replace("\\<", "<").replace("\\>", ">")))
                                   + "$")
                hits = [f for f in index.files if regex.fullmatch(f) and (root / f).is_file()]
            else:
                hits = [h for h in (os.path.normpath(os.path.join(b, path)).replace("\\", "/")
                                    for b in (folder, ""))
                        if h in index.file_set and (root / h).is_file()][:1]
            for hit in hits:
                if hit not in known and hit not in found and not excluded(hit, excludes) \
                        and not set(hit.split("/")) & SKIPPED_DIRS:
                    found[hit] = file.relative_to(root).as_posix()
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path, help="repository root")
    parser.add_argument("--exclude", action="append", default=[],
                        help="path relative to the root to skip; repeatable")
    parser.add_argument("--include-ignored", action="store_true",
                        help="also scan instruction files that git ignores")
    parser.add_argument("--no-linked", action="store_true",
                        help="do not scan Markdown files that the instruction files point at")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        print("not a directory: %s" % args.root, file=sys.stderr)
        return 2
    excludes = [e.rstrip("/") for e in args.exclude]
    index = Index(root, repo_files(root), excludes)
    counts = Counter()
    lines = []
    files = instruction_files(root, excludes)
    ignored = 0
    if not args.include_ignored:
        files, ignored = drop_ignored(root, files)
    linked = {} if args.no_linked else linked_files(root, files, index, excludes)
    linked_counts = Counter()
    for file, origin in [(f, None) for f in files] + [(root / l, o) for l, o in linked.items()]:
        rel_file = file.relative_to(root).as_posix()
        try:
            source = file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines.append("broken %s:1  cannot read the file" % rel_file)
            counts["broken"] += 1
            continue
        for number, text, in_fence in spans(file):
            named = named_clones(root, source, number)
            clones = named + [c for c in path_clones(root, rel_file) + sibling_clones(
                root, file.parent) if c not in named]
            item = item_text(source, number)
            result = check_skill(root, file.parent, source[number - 1], text, in_fence, index) \
                or check_span(text, in_fence, file.parent, index, clones,
                              earlier_dirs(item, text, index))
            if result is None:
                continue
            status, detail = result
            if status in ("broken", "ambiguous", "missing skill") and not in_fence and negated(
                    source[number - 1], text):
                status, detail = "skipped", "negated"
            key = "skipped (%s)" % detail if status == "skipped" else status
            counts[key] += 1
            linked_counts[key] += origin is not None
            if status != "ok" or (detail and not detail.startswith("external")
                                  and status == "ok"):
                lines.append("%s %s:%d  `%s`%s%s" % (
                    key, rel_file, number, text,
                    "  - %s" % detail if status != "skipped" and detail else "",
                    "  [linked]" if origin else ""))
    for line in sorted(lines, key=lambda l: (not l.startswith("broken"),
                                             not l.startswith("ambiguous"),
                                             not l.startswith("missing skill"))):
        print(line)
    total = sum(counts.values())
    summary = ", ".join("%s %d" % (k, counts[k]) for k in sorted(counts))
    print("%d instruction file(s); checked %d reference(s)%s"
          % (len(files), total, ": " + summary if summary else ""))
    if ignored:
        print("skipped: ignored %d file(s)" % ignored)
    if linked:
        for name, origin in sorted(linked.items()):
            print("linked: %s (from %s)" % (name, origin))
        print("linked: %d file(s), %d reference(s) of the total above"
              % (len(linked), sum(linked_counts.values())))
    return 1 if counts["broken"] else 0


if __name__ == "__main__":
    sys.exit(main())
