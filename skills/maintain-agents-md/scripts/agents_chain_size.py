#!/usr/bin/env python3
"""Measure every Codex AGENTS.md chain of a repository against a byte budget.

Read-only: walks the tree without following symlinks, reads file sizes, and prints
one line per chain from the root to each directory that holds an instruction file.
Codex includes at most one file per directory (AGENTS.override.md, then AGENTS.md,
then each fallback name) and bounds the project chain by project_doc_max_bytes.

Without --budget the limit is resolved as Codex resolves it, lowest layer first: the
default, /etc/codex/config.toml, the user config.toml in CODEX_HOME (or ~/.codex), the
--profile file <name>.config.toml there, the root's .codex/config.toml when the user
config trusts the root, and /etc/codex/managed_config.toml. Only the keys
project_doc_max_bytes and project_doc_fallback_filenames are read; no other config
value is printed. -c launch flags and MDM preferences are invisible to the script.

A nested folder whose instruction file the root AGENTS.md or CLAUDE.md pulls in with a
bare Claude Code @-import (docs/session-learnings by default, the session-learnings
notes folder, even without one) is no Codex chain: no session starts there, Codex does
not expand @, and Claude Code loads it with the root. Such a folder is printed on its
own line outside the budget instead.

A directory below the root that holds `.git` (a nested checkout or linked worktree) has
its own Codex project root and chain, so it is not entered; it is printed as
`skipped: nested checkout <path>`.

A directory git ignores (and everything below it) is skipped with one `git check-ignore`
call and printed as `skipped: ignored <n> dir(s)`; it does nothing outside a git work tree,
and `--include-ignored` measures those directories again. A tracked directory is never
ignored, so tracked fixtures stay in the list (drop them with `--exclude`).

Exit codes: 0 every chain fits, 1 a chain exceeds the budget, 2 invalid input.
"""

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

DEFAULT_BUDGET = 32768
LIMIT_KEY = "project_doc_max_bytes"
FALLBACK_KEY = "project_doc_fallback_filenames"
SYSTEM_CONFIG = Path("/etc/codex/config.toml")
MANAGED_CONFIG = Path("/etc/codex/managed_config.toml")
PRIMARY_NAMES = ("AGENTS.override.md", "AGENTS.md")
SKIPPED_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "vendor",
                "dist", "build", ".next", ".nuxt", ".output", "coverage"}
NOTES_DIRS = ("docs/session-learnings",)
ROOT_IMPORTERS = ("AGENTS.md", "CLAUDE.md")
FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"`[^`\n]*`")
# Claude Code expands only a bare @path: a trailing punctuation mark or a code span
# leaves the line as plain text.
BARE_IMPORT = re.compile(r"(?:^|(?<=\s))@([^\s`]+)(?=\s|$)", re.MULTILINE)


def instruction_file(directory: Path, fallbacks):
    """Return the file Codex would read in directory, or None."""
    for name in PRIMARY_NAMES + tuple(fallbacks):
        path = directory / name
        # Codex skips empty instruction files.
        if path.is_file() and path.stat().st_size > 0:
            return path
    return None


def imported_dirs(root: Path, fallbacks=()):
    """Return {relative dir: (kind, file)} of nested folders outside the Codex chains."""
    names = PRIMARY_NAMES + tuple(fallbacks)
    found = {}
    for importer in ROOT_IMPORTERS:
        path = root / importer
        if not path.is_file():
            continue
        text = CODE_SPAN.sub("", FENCE.sub("", path.read_text(encoding="utf-8", errors="replace")))
        for target in BARE_IMPORT.findall(text):
            if target[-1] in ".,;:!?)]":
                continue
            rel = Path(target)
            if rel.is_absolute() or rel.name not in names or rel.parent == Path("."):
                continue
            file = root / rel
            if file.is_file() and file.resolve().is_relative_to(root):
                found[rel.parent.as_posix()] = ("import (Claude Code)", file, "loaded with the root")
    for rel in NOTES_DIRS:
        if rel not in found:
            file = instruction_file(root / rel, fallbacks)
            if file is not None:
                found[rel] = ("notes (session-learnings)", file, "not imported, loaded on demand")
    return found


def excluded(rel: str, patterns) -> bool:
    return any(rel == p.rstrip("/") or rel.startswith(p.rstrip("/") + "/")
               or fnmatch.fnmatch(rel, p) for p in patterns)


def ignored_dirs(root: Path, dirs):
    """Return the set of relative dirs git ignores; empty outside a git work tree."""
    if not dirs:
        return set()
    try:
        probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                               capture_output=True, timeout=30)
        if probe.returncode != 0:
            return set()
        # A trailing slash lets directory patterns such as `workspace*/` match.
        done = subprocess.run(["git", "-C", str(root), "check-ignore", "--stdin", "-z"],
                              input="".join("./" + d + "/\0" for d in dirs).encode(),
                              capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if done.returncode not in (0, 1):
        return set()
    # "./" keeps a name such as ":(literal)x" from reading as pathspec magic.
    return {p.decode().removeprefix("./").rstrip("/") for p in done.stdout.split(b"\0") if p}


def chains(root: Path, fallbacks=(), excludes=(), skipped=None, ignored=None,
           include_ignored=False):
    """Yield (relative dir, total bytes, files) for each directory with a file.

    Unless include_ignored is set, a directory git ignores (and everything below it) is
    left out, and its relative path is appended to `ignored` when a list is given; this
    is one `git check-ignore` call and does nothing outside a git work tree.

    A directory below the root that holds `.git` (file or directory) is a separate
    checkout or worktree with its own chain: it is not entered, and its relative path
    is appended to `skipped` when a list is given.
    """
    picked = {}
    seen = []
    for current, dirs, _files in os.walk(root, followlinks=False):
        current_path = Path(current)
        rel = current_path.relative_to(root).as_posix()
        kept = []
        for d in sorted(dirs):
            child = current_path / d
            child_rel = child.relative_to(root).as_posix()
            if d in SKIPPED_DIRS or excluded(child_rel, excludes):
                continue
            if os.path.lexists(child / ".git"):
                if skipped is not None:
                    skipped.append(child_rel)
                continue
            kept.append(d)
            if not child.is_symlink():  # check-ignore fails on a path through a symlink
                seen.append(child_rel)
        dirs[:] = kept
        found = instruction_file(current_path, fallbacks)
        if found is not None:
            picked[rel] = found
    if not include_ignored:
        gone = ignored_dirs(root, seen)
        top = sorted(g for g in gone if not any(g.startswith(o + "/") for o in gone))
        if ignored is not None:
            ignored.extend(top)
        picked = {rel: f for rel, f in picked.items()
                  if not any(rel == t or rel.startswith(t + "/") for t in top)}
    for rel in sorted(picked):
        parts = [] if rel == "." else rel.split("/")
        files = []
        for depth in range(len(parts) + 1):
            key = "/".join(parts[:depth]) or "."
            if key in picked:
                files.append(picked[key])
        yield rel, sum(f.stat().st_size for f in files), files


class ConfigError(Exception):
    pass


def load_toml(path: Path):
    """Return the parsed file, or None when it is absent."""
    if not path.is_file():
        return None
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except (tomllib.TOMLDecodeError, OSError):
        # Codex refuses to start on such a file; name it, never its content.
        raise ConfigError("cannot parse %s; Codex will not start with it" % path)


def codex_home() -> Path:
    home = os.environ.get("CODEX_HOME")
    return Path(home) if home else Path.home() / ".codex"


def trusted(user_config, root: Path) -> bool:
    projects = (user_config or {}).get("projects", {})
    for key in (str(root.resolve()), str(root)):
        if key in projects:
            return projects[key].get("trust_level") == "trusted"
    return False


def tracked_by_git(root: Path, path: Path):
    """Return True/False when git answers whether path is tracked, None when it cannot."""
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch",
                               "--", str(path.relative_to(root))],
                              capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode == 0:
        return True
    probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-dir"],
                           capture_output=True)
    return False if probe.returncode == 0 else None


def resolve_limit(root: Path, profile=None):
    """Return (budget, fallbacks, source, notes) of the effective Codex config."""
    budget, fallbacks, source, notes = DEFAULT_BUDGET, [], "default, not set", []
    if tomllib is None:
        notes.append("Python < 3.11 cannot read config.toml; pass --budget")
        return budget, fallbacks, source, notes
    user_path = codex_home() / "config.toml"
    user_config = load_toml(user_path)
    if user_config and "profile" in user_config:
        notes.append("%s sets the legacy 'profile' key, which Codex rejects" % user_path)
    project_path = root / ".codex" / "config.toml"
    layers = [SYSTEM_CONFIG, user_path]
    if profile:
        layers.append(codex_home() / ("%s.config.toml" % profile))
    if project_path.is_file():
        if tracked_by_git(root, project_path) is False:
            notes.append("%s is not tracked by git (ignored or untracked): "
                         "colleagues and CI do not receive it until it is committed"
                         % project_path)
        if trusted(user_config, root):
            layers.append(project_path)
        else:
            notes.append("%s ignored: the project is not trusted" % project_path)
    layers.append(MANAGED_CONFIG)
    for path in layers:
        data = user_config if path == user_path else load_toml(path)
        if not data:
            continue
        if LIMIT_KEY in data:
            budget, source = data[LIMIT_KEY], str(path)
        if FALLBACK_KEY in data:
            # A later layer replaces the whole list.
            fallbacks = [n.strip() for n in data[FALLBACK_KEY] if n.strip()]
    if (root / ".codex" / "config.local.toml").is_file():
        notes.append(".codex/config.local.toml is not read by Codex")
    notes.append("-c launch flags and MDM preferences are not visible here")
    return budget, fallbacks, source, notes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", default=".", type=Path,
                        help="project root (default: current directory)")
    parser.add_argument("--budget", type=int,
                        help="limit in bytes (default: the effective Codex config, "
                             "else %d)" % DEFAULT_BUDGET)
    parser.add_argument("--profile",
                        help="the Codex --profile name the sessions run with")
    parser.add_argument("--fallback", action="append",
                        help="a project_doc_fallback_filenames entry; repeatable "
                             "(default: from the Codex config)")
    parser.add_argument("--exclude", action="append", default=[],
                        help="path or glob relative to the root to skip; repeatable")
    parser.add_argument("--include-ignored", action="store_true",
                        help="also measure directories git ignores (skipped by default)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        print("not a directory: %s" % args.root, file=sys.stderr)
        return 2
    if args.budget is not None and args.budget <= 0:
        print("budget must be a positive number of bytes", file=sys.stderr)
        return 2
    try:
        budget, fallbacks, source, notes = resolve_limit(root, args.profile)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    if args.budget is not None:
        budget, source, notes = args.budget, "--budget", []
    if args.fallback is not None:
        fallbacks = args.fallback
    if not isinstance(budget, int) or budget <= 0:
        print("%s in %s must be a positive integer" % (LIMIT_KEY, source), file=sys.stderr)
        return 2
    print("limit %d B (%s)" % (budget, source))
    for note in notes:
        print("note: %s" % note)
    args.budget = budget
    over = 0
    count = 0
    imports = imported_dirs(root, fallbacks)
    excludes = list(args.exclude) + [rel for rel in imports
                                     if not excluded(rel, args.exclude)]
    nested = []
    ignored = []
    for rel, total, files in chains(root, fallbacks, excludes, nested, ignored,
                                    args.include_ignored):
        count += 1
        status = "OVER" if total > args.budget else "ok"
        over += total > args.budget
        names = " + ".join(f.relative_to(root).as_posix() for f in files)
        print("%-4s %7d B  %s  (%s)" % (status, total, rel, names))
    for rel in nested:
        print("skipped: nested checkout %s" % rel)
    if ignored:
        print("skipped: ignored %d dir(s)" % len(ignored))
    for rel in sorted(imports):
        if excluded(rel, args.exclude):
            continue
        kind, file, how = imports[rel]
        print("%s: +%d B  %s  (%s, %s, not a Codex chain)"
              % (kind, file.stat().st_size, rel, file.relative_to(root).as_posix(), how))
    if count == 0:
        print("no instruction files found")
    print("budget %d B; %d chain(s), %d over" % (args.budget, count, over))
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
