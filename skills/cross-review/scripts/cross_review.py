"""Hand a plan or implementation review to another agent CLI.

This module holds the loop guard and the reviewer command adapters. Every CLI
invocation is an argv list meant for subprocess with shell=False.
"""

import argparse
import fcntl
import fnmatch
import hashlib
import json
import os
import posixpath
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Mapping, Optional

import voice_status
import review_guard

DEPTH_VAR = "CROSS_REVIEW_DEPTH"

# Reviewer agents. Adding one means one entry here plus its command builder,
# read-only policy, usage parser, and prices when it has any. model and effort are
# always passed explicitly so the reviewer's global config never wins. env_prefixes
# name the variables its CLI needs for authentication and configuration. priced is
# False for a reviewer whose cost is never known: its usage is complete with tokens
# alone. env holds variables the runner sets for the child itself. fast says the CLI has
# a fast service tier the runner can ask for. cumulative says that a resume reports the
# usage of the whole session instead of this run.
_OPENCODE_CONFIG = {
    "$schema": "https://opencode.ai/config.json",
    "share": "disabled",
    "update": "disable",
    "agents": {"cross-review": {
        "description": "Read-only reviewer of the cross-review runner",
        "mode": "primary",
        # The last matching rule wins: everything is denied first, then reads are allowed.
        "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "*", "effect": "allow"},
            {"action": "glob", "resource": "*", "effect": "allow"},
            {"action": "grep", "resource": "*", "effect": "allow"},
            {"action": "read", "resource": "*.env", "effect": "deny"},
            {"action": "read", "resource": "*.env.*", "effect": "deny"},
            {"action": "external_directory", "resource": "*", "effect": "deny"},
        ]}},
}
REVIEWERS = {
    "codex": {"cli": "codex", "model": "gpt-6.2-sol", "effort": "medium",
              "env_prefixes": ("CODEX_", "OPENAI_"), "priced": True, "fast": True},
    "claude-code": {"cli": "claude", "model": "claude-opus-5-6", "effort": "medium",
                    "env_prefixes": ("ANTHROPIC_", "CLAUDE_CONFIG_DIR",
                                     "CLAUDE_CODE_USE_", "CLAUDE_CODE_OAUTH_TOKEN"),
                    "priced": True, "cumulative": True},
    "agy": {"cli": "agy", "model": "gemini-4-carbon", "effort": "medium",
            "env_prefixes": ("AGY_", "GEMINI_API_KEY"), "priced": False, "cumulative": True},
    "pi": {"cli": "pi", "model": "openai-codex/gpt-6.2-sol", "effort": "medium",
           "env_prefixes": ("PI_CODING_AGENT_DIR",), "priced": True},
    # The host's own OPENCODE_* settings stay out: they could replace the policy below.
    "opencode": {"cli": "opencode", "model": "openai/gpt-6.2-sol", "effort": "medium",
                 "env_prefixes": ("OPENCODE_API_KEY",), "priced": True,
                 "env": {"OPENCODE_CONFIG_CONTENT": json.dumps(_OPENCODE_CONFIG),
                         "OPENCODE_CONFIG_PROJECT_DISABLE": "1",
                         "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
                         "OPENCODE_DISABLE_AUTOUPDATE": "1"}},
}
DEFAULTS = {name: (spec["model"], spec["effort"]) for name, spec in REVIEWERS.items()}
# Former agent names, still read from the command line and from old run.log headers: the
# Claude reviewer by its CLI (before 0.0.75) and agy by its product name (before 0.0.126).
_LEGACY_AGENTS = {"claude": "claude-code", "antigravity": "agy"}

# Every CLI accepts these levels (codex model_reasoning_effort, claude and agy --effort,
# pi --thinking, the opencode model variant).
EFFORTS = ("low", "medium", "high", "xhigh")
# Accepted before 0.0.126; a resume keeps the effort of the session it continues.
_RESUME_EFFORTS = EFFORTS + ("max",)

# The reviewer gets only these variables, the LC_* locale, its agent's env_prefixes,
# CROSS_REVIEW_DEPTH, and names passed with --pass-env.
ENV_ALLOWLIST = (
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "TERM", "LANG", "TZ",
    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
    "XDG_RUNTIME_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy",
    "https_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
    "__CF_USER_TEXT_ENCODING",
)
_ENV_NAME_RE = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_NESTED = 20
EXIT_MISSING_CLI = 21
EXIT_REVIEWER_FAILED = 22
EXIT_EMPTY_RESULT = 23
EXIT_NO_SESSION = 24
EXIT_INTERRUPTED = 130  # SIGINT or SIGTERM

LOG_SCHEMA_VERSION = 1
ARTIFACTS = ("brief.md", "review.md", "session.txt", "run.log")
USAGE_FILE = "usage.json"
SUMMARY_FILE = "summary.md"
USAGE_SCHEMA_VERSION = 1
# JSON stdout of these CLIs lands here first; review.md gets the parsed answer.
CLAUDE_RAW = "claude-output.json"
AGY_RAW = "agy-output.json"
RAW_OUTPUTS = {"claude-code": CLAUDE_RAW, "agy": AGY_RAW, "pi": "pi-output.jsonl",
               "opencode": "opencode-output.jsonl"}

PRICES_AS_OF = "2026-12-27"
# Codex: USD per 1M tokens (input, cached input, output), standard tier.
# Source: https://developers.openai.com/api/docs/pricing
# These are the short-context prices; gpt-5.5 is the under-272K-context price.
PRICES = {
    "gpt-6.3-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (1.00, 0.05, 5.00),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-6-sol": (2.00, 0.20, 10.00),
    "gpt-6-astra": (10.00, 1.00, 50.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-5.6-sol": (5.00, 0.50, 30.00),
    "gpt-5.6-terra": (2.00, 0.20, 12.00),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
    "gpt-5.5": (5.00, 0.50, 30.00),
    "gpt-5.3-codex": (1.75, 0.175, 14.00),
}
# The fast service tier costs this many times the standard price of the same page; a model
# missing here has no known fast price.
FAST_PRICE_FACTOR = {
    "gpt-6.3-astra": 2, "gpt-6.2-astra": 2, "gpt-6.2-sol": 2, "gpt-6.1-terra": 2,
    "gpt-6.1-sol": 2, "gpt-6-sol": 2, "gpt-6-astra": 2, "gpt-6-luna": 2,
    "gpt-5.6-sol": 2, "gpt-5.6-terra": 2, "gpt-5.6-luna": 2, "gpt-5.5": 2.5,
}
# Claude: USD per 1M tokens (input, 5-minute cache write, cache hit, output). Fallback
# only: the CLI-reported total_cost_usd wins when present. claude-haiku-5-5 is the
# price for prompts up to 100K tokens.
# Source: https://platform.claude.com/docs/en/about-claude/pricing
CLAUDE_PRICES = {
    "claude-fable-5-2": (8.00, 10.00, 0.20, 40.00),
    "claude-fable-5-1": (10.00, 12.50, 0.25, 50.00),
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
}

# input includes cached_input and cache_write; output includes reasoning.
TOKEN_KEYS = ("input", "cached_input", "cache_write", "output", "reasoning")
_CODEX_USAGE_FIELDS = (
    ("input", "input_tokens"),
    ("cached_input", "cached_input_tokens"),
    ("cache_write", "cache_write_input_tokens"),
    ("output", "output_tokens"),
    ("reasoning", "reasoning_output_tokens"),
)
_SKILL_PATH_RE = re.compile(r"([A-Za-z0-9._-]+)/SKILL\.md\b")

# Read-only policy for the Claude reviewer: built-ins limited to Read/Grep/Glob,
# no MCP, no skills or slash commands, and no settings files at all. --restricted
# ignores user, project, and local settings and confines file tools to the repo;
# an empty --setting-sources list states the same intent explicitly. Settings from
# the reviewed repository could otherwise add the server-side advisor tool, hooks,
# or environment variables.
_CLAUDE_POLICY = (
    "--permission-mode", "default",
    "--tools", "Read,Grep,Glob",
    "--allowedTools", "Read,Grep,Glob",
    "--disallowedTools", "Write,Edit,NotebookEdit,Bash,Agent,Skill,mcp__*",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--safe-mode",
    "--restricted",
    "--setting-sources", "",
)

# Antigravity has no read-only flag: headless agy denies file writes, reads outside the
# workspace, and commands missing from the user's permissions.allow, and a denial ends
# the turn. --disable-slash-commands keeps the brief from expanding slash commands and
# skills, and --print-timeout 0 pins the default wait for the whole turn.
_AGY_POLICY = ("--disable-slash-commands", "--print-timeout", "0")

# Pi: an allowlist of its four read tools, no MCP servers, extensions, skills, prompt
# templates, or context files, and project-local files stay untrusted. Its read tool is
# not confined to the repository.
_PI_POLICY = (
    "--tools", "read,grep,find,ls",
    "--no-extensions", "--no-mcp", "--no-skills", "--no-prompt-templates",
    "--no-context-files", "--no-approve",
)

# OpenCode: a private server, so the child environment (the read-only agent of
# _OPENCODE_CONFIG, no project configuration) applies instead of a running service.
_OPENCODE_POLICY = ("--standalone", "--archived", "--format", "json", "--agent", "cross-review")

# Always explicit, so a tier in the user's global config never wins; "default" is the
# standard tier, which every model accepts.
_CODEX_TIER = {True: ("-c", 'service_tier="fast"'), False: ("-c", 'service_tier="default"')}

# Codex sandbox tokens. exec resume has no -s and would inherit the user's global
# sandbox, so read-only is forced through a config override there.
_CODEX_RUN_SANDBOX = ("-s", "read-only")
_CODEX_RESUME_SANDBOX = ("-c", 'sandbox_mode="read-only"')

_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_UUID_RE = re.compile(r"\A%s\Z" % _UUID)
_OPENCODE_SESSION_RE = re.compile(r"\Ases_[A-Za-z0-9]+\Z")


class _Terminated(BaseException):
    """Raised from the SIGTERM handler so termination unwinds like Ctrl-C."""


def _raise_terminated(signum, frame):
    raise _Terminated()


class CrossReviewError(Exception):
    """Error that maps to a specific process exit code."""

    def __init__(self, code: int, message: str, run_dir: Optional[Path] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        # Set once a run directory exists, so callers can still find partial artifacts.
        self.run_dir = run_dir


def ensure_not_nested(env: Mapping[str, str]) -> None:
    """Refuse to run inside a reviewer process; an empty value still counts."""
    if DEPTH_VAR in env:
        raise CrossReviewError(
            EXIT_NESTED,
            "You are already the cross-reviewer; do the review yourself "
            "instead of delegating it again.",
        )


def validate_pass_env(names) -> list:
    """Return the --pass-env names after checking each is a plain variable name."""
    names = list(names or [])
    for name in names:
        if not isinstance(name, str) or not _ENV_NAME_RE.match(name):
            raise CrossReviewError(EXIT_INVALID_INPUT,
                                   "--pass-env needs a variable name, got %r" % (name,))
    return names


def reviewer_environment(env: Mapping[str, str], reviewer: str = "codex",
                         pass_env=()) -> dict:
    """Return the reviewer child's environment: the allowlist only, depth marker set.

    Kept: ENV_ALLOWLIST, LC_* locale variables, variables starting with the agent's
    env_prefixes, the explicit pass_env names, and the values of the agent's own env,
    which win over the host's. Everything else in the host
    environment, including unrelated secrets, stays out of the reviewer process.
    """
    prefixes = REVIEWERS[reviewer]["env_prefixes"]
    extra = set(validate_pass_env(pass_env))
    child = {key: value for key, value in env.items()
             if key in ENV_ALLOWLIST or key in extra or key.startswith("LC_")
             or key.startswith(prefixes)}
    child.update(REVIEWERS[reviewer].get("env", {}))
    child[DEPTH_VAR] = "1"
    return child


def _require_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise CrossReviewError(EXIT_INVALID_INPUT, "%s must be a non-empty string" % name)


def _require_agent(reviewer: str) -> None:
    if reviewer not in REVIEWERS:
        raise CrossReviewError(EXIT_INVALID_INPUT,
                               "agent must be one of: %s" % ", ".join(sorted(REVIEWERS)))


def _validate_common(reviewer: str, model: str, effort: str, efforts=EFFORTS) -> None:
    _require_agent(reviewer)
    _require_text("model", model)
    _require_text("effort", effort)
    # The fixed set also keeps effort safe inside the Codex -c TOML string.
    if effort not in efforts:
        raise CrossReviewError(EXIT_INVALID_INPUT,
                               "effort must be one of: %s" % ", ".join(efforts))
    # An option-like value would be read by the CLI as a flag.
    if model.startswith("-"):
        raise CrossReviewError(EXIT_INVALID_INPUT, "model looks like a command-line option")


def _is_uuid(value) -> bool:
    return isinstance(value, str) and bool(_UUID_RE.match(value))


def _is_session(reviewer: str, value) -> bool:
    """True for a session id in the form the reviewer's CLI uses."""
    if reviewer == "opencode":
        return isinstance(value, str) and bool(_OPENCODE_SESSION_RE.match(value))
    return _is_uuid(value)


def _require_fast(reviewer: str, fast: bool) -> None:
    if fast and not REVIEWERS[reviewer].get("fast"):
        raise CrossReviewError(EXIT_INVALID_INPUT, "--fast is for %s only" % ", ".join(
            name for name in sorted(REVIEWERS) if REVIEWERS[name].get("fast")))


# Variables that would point git at another repository than the one under review.
_GIT_REDIRECT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                      "GIT_CEILING_DIRECTORIES", "GIT_INDEX_FILE")


def _git_line(repo: Path, *args: str) -> Optional[str]:
    """Return the first stdout line of a git command in repo, or None on any failure."""
    env = {k: v for k, v in os.environ.items() if k not in _GIT_REDIRECT_VARS}
    try:
        proc = subprocess.run(["git", "-C", str(repo)] + list(args),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env, check=False)
    except OSError:
        return None
    lines = os.fsdecode(proc.stdout).splitlines()
    if proc.returncode != 0 or not lines or not lines[0].strip():
        return None
    return lines[0]


def _on_disk_path(path: Path) -> Optional[str]:
    """Return the path as the file system spells it (case on macOS), if available."""
    if not hasattr(fcntl, "F_GETPATH"):
        return None
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        raw = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
    except OSError:
        return None
    finally:
        os.close(fd)
    return os.fsdecode(raw.split(b"\0", 1)[0]) or None


def _find_dot_git(repo: Path) -> Optional[Path]:
    for directory in [repo] + list(repo.parents):
        candidate = directory / ".git"
        if os.path.lexists(candidate):
            return candidate
    return None


def _parse_dot_git(dot_git: Path):
    """Return (toplevel, common_dir) from a .git entry without running git, else None."""
    top = dot_git.parent
    if dot_git.is_dir():
        return top, dot_git.resolve()
    try:
        text = dot_git.read_text("utf-8").strip()
    except (OSError, ValueError):
        return None
    if not text.startswith("gitdir:"):
        return None
    git_dir = (top / text[len("gitdir:"):].strip()).resolve()
    common = git_dir
    try:
        pointer = (git_dir / "commondir").read_text("utf-8").strip()
    except FileNotFoundError:
        pointer = ""
    except (OSError, ValueError):
        return None
    if pointer:
        common = (git_dir / pointer).resolve()
    return top, common


def codex_untrusted_paths(repo: Path) -> list:
    """Paths whose Codex project config must not load.

    A trusted path, or a worktree of a trusted repository, would otherwise load
    .codex/config.toml from the reviewed repository. The set holds the resolved
    repo and its on-disk spelling, the worktree root, the Git common directory's
    parent (the main worktree root for a normal repository), and the common
    directory itself when it is not named .git (bare or separate layouts). Paths
    come from git and from parsing .git directly; a .git entry that yields no
    path at all fails closed.
    """
    repo = Path(repo).resolve()
    paths = [str(repo)]
    on_disk = _on_disk_path(repo)
    if on_disk:
        paths.append(on_disk)

    found = []
    top = _git_line(repo, "rev-parse", "--show-toplevel")
    common = _git_line(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common is None:
        # Git before 2.31 has no --path-format; a relative answer is relative to repo.
        common = _git_line(repo, "rev-parse", "--git-common-dir")
        common = str(repo / common) if common else None
    if top:
        found.append((Path(top).resolve(), None))
    if common:
        found.append((None, Path(common).resolve()))

    dot_git = _find_dot_git(repo)
    parsed = _parse_dot_git(dot_git) if dot_git is not None else None
    if parsed:
        found.append(parsed)
    if dot_git is not None and not found:
        raise CrossReviewError(
            EXIT_INVALID_INPUT,
            "cannot determine the Git layout of %s (%s is unreadable); refusing to run "
            "the Codex reviewer without marking it untrusted" % (repo, dot_git))

    for top_path, common_path in found:
        if top_path is not None:
            paths.append(str(top_path))
        if common_path is not None:
            paths.append(str(common_path.parent))
            if common_path.name != ".git":
                paths.append(str(common_path))
    return list(dict.fromkeys(paths))


def _codex_untrusted_override(paths) -> str:
    """Build the -c value that marks every path as an untrusted Codex project."""
    entries = []
    for path in paths:
        if any(ord(ch) < 0x20 or ch == "\x7f" or 0xD800 <= ord(ch) <= 0xDFFF
               for ch in path):
            raise CrossReviewError(EXIT_INVALID_INPUT,
                                   "repository path contains control characters "
                                   "or undecodable bytes")
        # json.dumps yields a valid TOML basic string for a path without control
        # characters; ensure_ascii=False keeps non-BMP characters out of surrogate escapes.
        entries.append('%s={trust_level="untrusted"}' % json.dumps(path, ensure_ascii=False))
    if not entries:
        raise CrossReviewError(EXIT_INVALID_INPUT, "no repository path to mark untrusted")
    return "projects={%s}" % ", ".join(entries)


TARGET_KINDS = ("range", "tree", "working-tree")


def _git_bytes(repo: Path, *args: str) -> bytes:
    """stdout of a git command in repo; a failure is invalid input for --target."""
    env = {k: v for k, v in os.environ.items() if k not in _GIT_REDIRECT_VARS}
    try:
        proc = subprocess.run(["git", "-C", str(repo)] + list(args),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, check=False)
    except OSError as exc:
        raise CrossReviewError(EXIT_INVALID_INPUT, "git unavailable for --target: %s" % exc)
    if proc.returncode != 0:
        detail = os.fsdecode(proc.stderr).strip().splitlines()
        raise CrossReviewError(EXIT_INVALID_INPUT, "git %s failed: %s" % (
            args[0], detail[-1] if detail else "no output"))
    return proc.stdout


def _commit(repo: Path, ref: str) -> str:
    if not ref or ref.startswith("-") or any(ord(ch) < 0x21 for ch in ref):
        raise CrossReviewError(EXIT_INVALID_INPUT, "invalid revision %r" % (ref,))
    return os.fsdecode(_git_bytes(repo, "rev-parse", "--verify", "--quiet",
                                  "--end-of-options", ref + "^{commit}")).strip()


def _paths(raw: bytes) -> list:
    return [os.fsdecode(item) for item in raw.split(b"\0") if item]


def is_standard_exclusion(path: str) -> bool:
    """True for paths the brief must never cover: env files and local overrides."""
    name = path.rsplit("/", 1)[-1]
    return name == ".env" or name.startswith(".env.") or ".local" in name


def parse_target(tokens) -> tuple:
    """Validate --target tokens into (kind, ref): range BASE..HEAD, tree REV, working-tree [BASE]."""
    tokens = list(tokens or [])
    if not tokens or tokens[0] not in TARGET_KINDS:
        raise CrossReviewError(EXIT_INVALID_INPUT,
                               "--target must start with one of: %s" % ", ".join(TARGET_KINDS))
    kind = tokens[0]
    if kind == "working-tree":
        if len(tokens) > 2:
            raise CrossReviewError(EXIT_INVALID_INPUT, "--target working-tree takes at most one base")
        return kind, tokens[1] if len(tokens) == 2 else None
    if len(tokens) != 2:
        raise CrossReviewError(EXIT_INVALID_INPUT, "--target %s needs one revision" % kind)
    ref = tokens[1]
    if kind == "range" and (ref.count("..") != 1 or "..." in ref
                            or not all(ref.split(".."))):
        raise CrossReviewError(EXIT_INVALID_INPUT, "--target range needs BASE..HEAD")
    return kind, ref


def validate_excludes(paths) -> list:
    """Repository-relative --exclude paths (a file, a directory, or a glob), normalized."""
    found = []
    for raw in paths or ():
        # Git names a path without "." and empty components, and the match is literal.
        path = posixpath.normpath(str(raw))
        if (path == "." or path.startswith(("/", "-")) or ".." in str(raw).split("/")
                or any(ord(ch) < 0x20 for ch in path)):
            raise CrossReviewError(EXIT_INVALID_INPUT,
                                   "--exclude needs a path inside the repository, got %r" % (raw,))
        if path not in found:
            found.append(path)
    return found


def is_host_exclusion(path: str, excludes) -> bool:
    return any(path == item or path.startswith(item + "/") or fnmatch.fnmatchcase(path, item)
               for item in excludes)


def _screen(data, label="brief"):
    reason = review_guard.gap(data)
    if reason:
        raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: %s in %s (%d bytes), "
                               "stop handoff" % (reason, label, len(data)))


def _host_context(repo, previous, supplied):
    if previous and "resumed_from" in previous and previous.get("resume_inputs_saved") is not True:
        raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: legacy resume lacks input provenance")
    if not Path(repo).is_dir():
        raise CrossReviewError(EXIT_INVALID_INPUT, "repo is not a directory: %s" % repo)
    workspace = Path(repo).resolve()
    worktree = None
    contexts = []
    try:
        # Match both the requested directory and its nearest worktree. A
        # linked worktree has a .git file, so do not require a directory.
        for directory in (workspace, *workspace.parents):
            try:
                (directory / ".git").lstat()
            except FileNotFoundError:
                root = False
            else:
                root = True
            if directory == workspace or root:
                stored = review_guard.stored_context(directory)
                try:
                    stored.lstat()
                except FileNotFoundError:
                    pass
                else:
                    contexts.append((stored, directory))
            if root:
                worktree = directory
                break
    except OSError:
        raise CrossReviewError(EXIT_INVALID_INPUT, "UNAVAILABLE: review gap: unreadable host context")
    saved = (previous or {}).get("host_context")
    for path, expected in [*contexts, (saved, None), (supplied, None)]:
        if path is not None:
            if not isinstance(path, (Path, str)) or review_guard.host_gap(
                    path, expected or workspace, worktree if expected is None else None):
                raise CrossReviewError(EXIT_INVALID_INPUT,
                                       "UNAVAILABLE: review gap: MCP isolation required "
                                       "or invalid host context")
    if saved and supplied and Path(saved).resolve() != Path(supplied).resolve():
        raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: changed host context")
    return str(Path(supplied).absolute()) if supplied else saved


def _screen_target(repo, info):
    """Inspect selected snapshots, without substituting checkout bytes for a revision."""
    repo = repo.resolve()
    names = set(info["files"])
    kind = info["kind"]
    if kind == "tree":
        revisions = [info["commit"]]
    else:
        revisions = [info.get("base", info["head"])]
        if kind == "range":
            revisions.append(info["head"])
        # Include old paths of renames as well as the displayed destination.
        changed = _paths(_git_bytes(repo, "diff", "--no-renames", "--name-only", "-z",
                                    *revisions, "--"))
        names.update(name for name in changed if not is_standard_exclusion(name)
                     and not is_host_exclusion(name, info.get("host_excludes", ())))
    labels = {name: "target item %d" % index
              for index, name in enumerate(sorted(names), 1)}
    screened = set()
    for revision in revisions:
        entries = {}
        for item in _git_bytes(repo, "ls-tree", "-rz", revision).split(b"\0"):
            if item:
                meta, name = item.split(b"\t", 1)
                entries[os.fsdecode(name)] = meta.split()
        for name in sorted(names.intersection(entries)):
            mode, kind_name, oid = entries[name]
            if kind_name != b"blob":
                raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: unsupported Git object")
            data = _git_bytes(repo, "cat-file", "blob", oid.decode())
            _screen(data, labels[name])
            screened.add(name)
            if mode == b"120000":
                dest = os.path.normpath(os.path.join(os.path.dirname(name), os.fsdecode(data)))
                if dest not in names or dest not in entries or entries[dest][0] == b"120000":
                    raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: unverified link")
    # Reviewers can also reopen selected files directly in their checkout.
    # This is a separate access check, never a substitute for the snapshot.
    for name in labels:
        path = repo / name
        try:
            path.lstat()
        except FileNotFoundError:
            if name not in screened:
                raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: missing " + labels[name])
            continue
        resolved = path.resolve()
        if (not resolved.is_file() or repo not in resolved.parents
                or is_standard_exclusion(resolved.name)
                or is_host_exclusion(str(resolved.relative_to(repo)), info.get("host_excludes", ()))):
            raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: indirect or special file")
        _screen(resolved.read_bytes(), labels[name])


def compute_target(repo: Path, kind: str, ref: Optional[str], excludes=()) -> dict:
    """File list, standard exclusions, and fingerprint of a review target.

    range BASE..HEAD: committed changes between two commits, fingerprinted by both SHAs
    and a SHA-256 of the binary diff. tree REV: every tracked file at REV, fingerprinted
    by the tree SHA alone. working-tree [BASE]: tracked changes against BASE (HEAD when
    omitted), committed, staged, and unstaged alike, plus untracked files that gitignore
    keeps, fingerprinted by the base, HEAD, the diff hash, and a hash per untracked file.
    Untracked symlinks that leave the repository are excluded.
    """
    repo = Path(repo).resolve()
    # diff paths are root-relative while ls-tree and ls-files can be relative
    # to the caller. Never mix these coordinate systems in the review scope.
    if _git_bytes(repo, "rev-parse", "--show-prefix") != b"\n":
        raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: --repo must be the worktree root")
    info = {"kind": kind}
    untracked_hashes = {}
    if kind == "range":
        base_ref, head_ref = ref.split("..")
        base, head = _commit(repo, base_ref), _commit(repo, head_ref)
        files = _paths(_git_bytes(repo, "diff", "--name-only", "-z", base, head, "--"))
        diff = _git_bytes(repo, "diff", "--binary", base, head, "--")
        info.update(base=base, head=head, diff_sha256=hashlib.sha256(diff).hexdigest())
    elif kind == "tree":
        commit = _commit(repo, ref)
        tree = os.fsdecode(_git_bytes(repo, "rev-parse", commit + "^{tree}")).strip()
        files = _paths(_git_bytes(repo, "ls-tree", "-r", "-z", "--name-only", commit))
        info.update(commit=commit, tree=tree)
    else:
        head = _commit(repo, "HEAD")
        base = _commit(repo, ref) if ref else head
        files = _paths(_git_bytes(repo, "diff", "--name-only", "-z", base, "--"))
        diff = _git_bytes(repo, "diff", "--binary", base, "--")
        if ref:
            info["base"] = base
        info.update(head=head, diff_sha256=hashlib.sha256(diff).hexdigest())
        for path in _paths(_git_bytes(repo, "ls-files", "--others", "--exclude-standard",
                                      "-z")):
            full = repo / path
            if (is_standard_exclusion(path) or ".env" in Path(path).parts
                    or not full.is_file() or (full.is_symlink() and repo not in full.resolve().parents)):
                untracked_hashes[path] = None
                continue
            try:
                untracked_hashes[path] = hashlib.sha256(full.read_bytes()).hexdigest()
            except OSError:
                untracked_hashes[path] = None
            files.append(path)
    excluded = sorted(path for path in set(files) if is_standard_exclusion(path)
                      or is_host_exclusion(path, excludes))
    excluded += sorted(path for path, digest in untracked_hashes.items()
                       if digest is None and path not in excluded)
    in_scope = sorted(path for path in set(files) if path not in excluded)
    info["files"] = in_scope
    info["excluded"] = excluded
    if excludes:
        info["host_excludes"] = list(excludes)
    info["untracked_sha256"] = {path: untracked_hashes[path] for path in in_scope
                                if untracked_hashes.get(path)}
    # Part of the fingerprint only: the brief does not list these hashes, and a standard
    # exclusion such as .env never gets one recorded.
    hidden = {path: digest for path, digest in sorted(untracked_hashes.items())
              if digest and path in excluded and not is_standard_exclusion(path)}
    if hidden:
        info["host_excluded_sha256"] = hidden
    return info


def range_base_warning(repo: Path, info: Mapping) -> Optional[str]:
    """Error text for a range whose base is not an ancestor of its head, else None.

    The diff then shows the changes the base has and the head lacks as deletions. The
    text carries both SHAs and the merge base, which is the base to review from.
    """
    if info.get("kind") != "range":
        return None
    base, head = info["base"], info["head"]
    probe = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", base, head],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
    if probe.returncode != 1:
        return None
    merge_base = _git_line(repo, "merge-base", base, head) or "none"
    return ("range base %s is not an ancestor of %s (merge base %s): the diff shows the "
            "base's own changes as deletions; review from the merge base or merge the base "
            "into the branch first" % (base, head, merge_base))


def format_target(repo: Path, info: Mapping) -> str:
    """The brief section a --target run appends; the reviewer must not read excluded paths."""
    lines = ["", "## Review target (computed by the cross-review runner)", "",
             "Target: %s" % info["kind"], "Repository: %s" % Path(repo).resolve()]
    for key in ("base", "head", "commit", "tree", "diff_sha256"):
        if key in info:
            lines.append("%s: %s" % (key.replace("_", " ").capitalize(), info[key]))
    for path, digest in sorted(info.get("untracked_sha256", {}).items()):
        lines.append("Untracked %s sha256: %s" % (path, digest))
    lines += ["", "Files in scope (%d):" % len(info["files"])]
    lines += ["- %s" % path for path in info["files"]] or ["- none"]
    host = info.get("host_excludes") or []
    lines += ["", "Excluded paths found by the runner (%d) - do not read them; each is a "
              "coverage gap:" % len(info["excluded"])]
    lines += ["- %s%s" % (path, " (host)" if is_host_exclusion(path, host) else "")
              for path in info["excluded"]] or ["- none"]
    if host:
        lines += ["", "Excluded by the host with --exclude, whether or not they changed: %s"
                  % ", ".join(host)]
    lines += ["", "Paths the host excludes elsewhere in this brief stay excluded too. A diff hash "
              "above covers the whole boundary, excluded files included."]
    return "\n".join(lines) + "\n"


DOCUMENT_KINDS = ("spec", "plan")


def compute_documents(paths: Mapping[str, Optional[str]]) -> dict:
    """{kind: {"path", "sha256"}} for the spec and plan files a review is checked against."""
    documents = {}
    for kind in DOCUMENT_KINDS:
        if not paths.get(kind):
            continue
        path = Path(paths[kind]).absolute()
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise CrossReviewError(EXIT_INVALID_INPUT, "cannot read --%s %s: %s"
                                   % (kind, path, exc.strerror or exc))
        _screen(data, kind)
        documents[kind] = {"path": str(path), "sha256": hashlib.sha256(data).hexdigest()}
    return documents


def format_documents(documents: Mapping) -> str:
    lines = ["", "## Requirement documents (hashed by the cross-review runner)", ""]
    lines += ["%s: %s, sha256 %s" % (kind.capitalize(), documents[kind]["path"],
                                      documents[kind]["sha256"])
              for kind in DOCUMENT_KINDS if kind in documents]
    return "\n".join(lines) + "\n"


def _previous_excludes(meta: Mapping) -> list:
    """--exclude paths from a previous run header; a malformed list is refused, because
    dropping it would silently widen what the reviewer may read."""
    previous = meta.get("excludes")
    if previous is None:
        return []
    if not isinstance(previous, list) or not all(isinstance(item, str) for item in previous):
        raise CrossReviewError(EXIT_INVALID_INPUT, "the previous run header has invalid excludes")
    return validate_excludes(previous)


def _previous_documents(meta: Mapping) -> dict:
    """Document paths from a previous run header; anything malformed is ignored."""
    previous = meta.get("documents")
    if not isinstance(previous, dict):
        return {}
    paths = {}
    for kind in DOCUMENT_KINDS:
        entry = previous.get(kind)
        path = entry.get("path") if isinstance(entry, dict) else None
        if isinstance(path, str) and os.path.isabs(path):
            paths[kind] = path
    return paths


FOLLOWUP_SECTION = """
## Previous round

This is review round {round} of the same target. Below are the previous round's review
and the disposition of each finding, with its author per row. A row marked `host` is the
host agent's decision, not the owner's: do not attribute it to the owner. A row without an
author has an unknown author: read it as the host's. Raise a
finding the host rejected again when the evidence still supports it. For every previous
finding, state its status on the current target: resolved, partially resolved, or not resolved,
with evidence. Then review the current target for new findings as usual. A previous PASS does
not cover the current target.

### Previous review (round {previous_round})

{review}

### Prior dispositions (author per row)

{dispositions}
"""


DISPOSITION_ROW = re.compile(r"^\s*(?:[-*+]\s+)?([A-Za-z][\w.-]*\d+)\s*:(.*)$")


def _disposition_row(line: str, expected=()):
    """The match (ID, rest) of a dispositions row: an ID of the previous review, the longest
    one that fits, else a word with a final digit, since prose may start with `Note:`."""
    known = "|".join(re.escape(ident) for ident in sorted(expected, key=len, reverse=True))
    match = re.match(r"^\s*(?:[-*+]\s+)?(%s)\s*:(.*)$" % known, line) if known else None
    return match or DISPOSITION_ROW.match(line)


# The whole author block, parentheses balanced; a note or the owner's words may hold
# balanced parentheses of their own.
DISPOSITION_AUTHOR = re.compile(
    r"\((?:host(?:,\s*\S.*)?|owner\s+\d{4}-\d{2}-\d{2}\s*:\s*\S.*)\)", re.DOTALL)
DISPOSITION_AUTHOR_START = re.compile(r"\((?:host|owner)")
AUTHOR_FORMS = ("`(host)`, `(host, <note>)` or "
                "`(owner YYYY-MM-DD: <their words>)`")


def _decision_part(rest: str) -> str:
    """Return the text before the first " - " outside parentheses."""
    depth = 0
    for i, ch in enumerate(rest):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
        elif depth == 0 and rest.startswith(" - ", i):
            return rest[:i]
    return rest


def _author_block(decision: str):
    """Return ("ok" | "malformed", block) for the first top-level block that starts like
    an author, or (None, None) when there is none."""
    depth = 0
    start = None
    for i, ch in enumerate(decision):
        if ch == "(":
            if depth == 0 and start is None and DISPOSITION_AUTHOR_START.match(decision, i):
                start = i
            depth += 1
        elif ch == ")":
            if depth == 0:
                # A stray closing parenthesis after the block breaks its bounds.
                if start is not None:
                    return "malformed", decision[start:i + 1]
                continue
            depth -= 1
            if depth == 0 and start is not None and i > start:
                end = i + 1
                rest = decision[end:]
                block = decision[start:end]
                # The rest must stay balanced in order: a stray `)` breaks the block's
                # bounds and an unclosed `(` can hide the ` - ` separator.
                tail = 0
                for c in rest:
                    tail += {"(": 1, ")": -1}.get(c, 0)
                    if tail < 0:
                        break
                if tail:
                    return "malformed", decision[start:].rstrip()
                return ("ok" if DISPOSITION_AUTHOR.fullmatch(block) else "malformed"), block
    if start is not None:
        return "malformed", decision[start:].rstrip()
    return None, None


def validate_dispositions(text: str, expected=(), clean: bool = False,
                          rowless: bool = False) -> list:
    """Check the author of every `ID: disposition` row: `(host)`, `(host, <note>)`, or
    `(owner <date>: ...)`. Return warnings: rows without an author, which stay valid as
    `author unknown`, and the expected finding IDs that have no row. A malformed author
    or a file without rows is invalid input; after a clean round the error says to leave
    the file out. rowless accepts a file without rows."""
    rows, warnings, unnamed = set(), [], []
    for line in text.splitlines():
        match = _disposition_row(line, expected)
        if not match:
            continue
        rows.add(match.group(1))
        # The author follows the decision; the explanation after the first " - " outside
        # parentheses cannot supply it.
        decision = _decision_part(match.group(2))
        # The first top-level block that starts like an author is the author, so an
        # inner `(host)` cannot stand in for an outer block left open.
        state, block = _author_block(decision)
        if state == "ok":
            continue
        if state == "malformed":
            raise CrossReviewError(
                EXIT_INVALID_INPUT,
                "dispositions row %s: author \"%s\" is not in the accepted form; use %s"
                % (match.group(1), block, AUTHOR_FORMS))
        unnamed.append(match.group(1))
    if not rows and not rowless:
        hint = ""
        if expected:
            hint = "; the previous review has: %s" % ", ".join(expected)
        elif clean:
            hint = "; the previous round had no findings: omit --dispositions"
        raise CrossReviewError(EXIT_INVALID_INPUT, "the dispositions file has no "
                               "`ID: decision (author)` rows%s" % hint)
    if unnamed:
        warnings.append("dispositions author unknown for %s: add %s after the decision"
                        % (", ".join(unnamed), AUTHOR_FORMS))
    absent = [ident for ident in expected if ident not in rows]
    if absent:
        warnings.append("dispositions have no row for %s of the previous review; use the IDs of "
                        "its review.md" % ", ".join(absent))
    return warnings


# Reviewer-brief parts the runner supplies, so the host does not copy them by hand.
MAX_ROUNDS = 10  # the default round limit of SKILL.md, shown in the loop line
SIBLING_SKILL = "request-review"
SIBLING_BRIEF = "reviewer-brief.md"
METHOD_FILE = "review-method.md"
IMPLEMENTATION_SECTIONS = ("Required result", "Finding contract", "What to inspect",
                           "Bias and instruction safety")
PLAN_SECTIONS = ("Required result", "Finding contract", "Bias and instruction safety")
_MODE_RE = re.compile(r"^[ \t]*Review mode:[ \t]*(plan|implementation)[ \t]*$", re.M)
_METHOD_RE = re.compile(r"^[ \t]*Review method:", re.M)
# The name and the version of another review skill on that line, for the Used line only.
_METHOD_NAME = r"([A-Za-z0-9][\w.-]*)(?:[ \t]+v?(\d[\w.-]*))?"
_METHOD_NAME_RE = re.compile(r"^[ \t]*Review method:[ \t]*%s[ \t]*$" % _METHOD_NAME, re.M)
_HEADING_RE = re.compile(r"^## +(.+?) *$")
_PART_LIMIT = 1 << 20


def _skills_dirs() -> list:
    """The directories that hold the installed sibling skills: next to this skill, as
    installed and as resolved. Never a path taken from a brief, a repository or output."""
    here = Path(__file__)
    dirs = []
    for path in (here.absolute(), here.resolve()):
        candidate = path.parent.parent.parent
        if candidate not in dirs:
            dirs.append(candidate)
    return dirs


def _own_dir() -> Path:
    return Path(__file__).absolute().parent.parent


def _read_part(path: Path) -> Optional[str]:
    """Text of a skill's own reference file, or None when it is missing or unreadable."""
    try:
        if not path.is_file():
            return None
        with open(path, "rb") as handle:
            data = handle.read(_PART_LIMIT + 1)
        if len(data) > _PART_LIMIT:
            return None
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _sections(text: str) -> dict:
    """{heading: body} of the level-2 sections of text; fenced code is not scanned."""
    found, name, buf, fence = {}, None, [], False

    def close():
        if name is not None and not found.get(name):
            found[name] = "\n".join(buf).strip()

    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        match = None if fence else _HEADING_RE.match(line)
        if match:
            close()
            name, buf = match.group(1), []
        else:
            buf.append(line)
    close()
    return found


def reviewer_brief_additions(brief_text: str):
    """Return (text to append to the brief, named gaps) for a brief with a Review mode line.

    The method block comes from review-method.md of this skill. In implementation mode
    the sections of request-review/reviewer-brief.md that the brief lacks, or holds
    with no text under the heading, come from the installed sibling skill directory
    only; when it is not installed the run continues and the gap is named. A plan
    brief changes those sections (its own verdict lines), so the runner checks that
    they are present with text and refuses to start otherwise.
    """
    match = _MODE_RE.search(brief_text)
    if match is None:
        return "", []
    mode = match.group(1)
    have = {name for name, body in _sections(brief_text).items() if body}
    parts, gaps = [], []
    if mode == "plan":
        missing = [name for name in PLAN_SECTIONS if name not in have]
        if missing:
            raise CrossReviewError(
                EXIT_INVALID_INPUT,
                "the plan brief lacks section text for: %s; copy them from %s/%s "
                "as plan-brief.md says" % (", ".join(missing), SIBLING_SKILL, SIBLING_BRIEF))
    else:
        missing = [name for name in IMPLEMENTATION_SECTIONS if name not in have]
        if missing:
            source = None
            for base in _skills_dirs():
                source = _read_part(base / SIBLING_SKILL / SIBLING_BRIEF)
                if source is not None:
                    break
            found = _sections(source) if source is not None else {}
            for name in missing:
                if found.get(name):
                    parts.append("## %s\n\n%s" % (name, found[name]))
                else:
                    gaps.append("the %s section of %s/%s is missing from this brief and the "
                                "runner could not read it from the installed %s skill"
                                % (name, SIBLING_SKILL, SIBLING_BRIEF, SIBLING_SKILL))
    if not _METHOD_RE.search(brief_text):
        method = _read_part(_own_dir() / METHOD_FILE)
        if method is not None and method.strip():
            parts.insert(0, method.strip())
        else:
            gaps.append("the review method block (%s of cross-review) could not be read"
                        % METHOD_FILE)
    else:
        print("cross-review: the brief has a 'Review method:' line; the method block is not added",
              file=sys.stderr)
    text = ""
    if parts:
        text += ("\n## Review method and result format (added by the cross-review runner)\n\n"
                 + "\n\n".join(parts) + "\n")
    if gaps:
        text += ("\n## Known review gaps (added by the cross-review runner)\n\n"
                 + "\n".join("- " + gap for gap in gaps)
                 + "\nRecord each as a review gap and still give every verdict you can.\n")
    return text, gaps


def compute_materials(paths) -> list:
    """[{"path", "sha256", "bytes"}] for files that are part of the review but not of the
    tree, such as a diff proposed and not yet applied. A standard exclusion is refused."""
    items, seen = [], set()
    for raw in paths or ():
        path = Path(raw).absolute()
        if str(path) in seen:
            continue
        seen.add(str(path))
        if is_standard_exclusion(path.name) or is_standard_exclusion(path.resolve().name):
            raise CrossReviewError(EXIT_INVALID_INPUT,
                                   "--material %s is a standard exclusion" % path)
        try:
            if not path.is_file():
                raise CrossReviewError(EXIT_INVALID_INPUT,
                                       "--material %s is not a regular file" % path)
            data = path.read_bytes()
        except OSError as exc:
            raise CrossReviewError(EXIT_INVALID_INPUT, "cannot read --material %s: %s"
                                   % (path, exc.strerror or exc))
        _screen(data, "material %d" % (len(items) + 1))
        items.append({"path": str(path), "sha256": hashlib.sha256(data).hexdigest(),
                      "bytes": len(data)})
    return items


def format_materials(materials) -> str:
    lines = ["", "## Review material outside the tree (hashed by the cross-review runner)",
             "", "Read each file by its path; its content is part of what is reviewed. A reviewer that cannot",
             "open a path outside the repository gets the content embedded by the host:", ""]
    lines += ["- %s, sha256 %s, %d bytes" % (item["path"], item["sha256"], item["bytes"])
              for item in materials]
    return "\n".join(lines) + "\n"


def _previous_materials(meta: Mapping) -> list:
    """Material paths from a previous run header; anything malformed is ignored."""
    previous = meta.get("materials")
    if not isinstance(previous, list):
        return []
    return [item["path"] for item in previous
            if isinstance(item, dict) and isinstance(item.get("path"), str)
            and os.path.isabs(item["path"])]


# Reviewers number their lists, bold the labels, and put the ID and the severity on one
# line ("1. **F-06 | Severity: Critical**"), so a line is read without its markup.
_ID = r"([A-Za-z][\w.-]*\d+)"
_NO_ID = "?"  # a finding whose ID the reviewer left out
# The contract asks for one word: it is taken whole, without the punctuation after it.
_FINDING_ID = re.compile(r"^ID\s*:\s*(?!(?:none|n/a|немає)(?![\w-]))([\w#][^\s|]*?)[.,;:]*(?=[\s|]|$)",
                         re.I)
_FINDING_HEADER = re.compile(r"^%s\b.*\bSeverity\s*:" % _ID, re.I)
_FINDING_SEVERITY = re.compile(r"(?:^|[^\w])Severity\s*:\s*(Critical|Important|Minor)\b", re.I)
# "#### F1. title" or "**F1**" right above the severity line.
_FINDING_TITLE = re.compile(r"^(?:#{1,6}\s+|(?:[-*+]\s+|\d+[.)]\s+)?\*\*)[\W_]*%s\b" % _ID)
_FINDING_START = re.compile(r"^(?:[^|:]{1,40}\|\s*)?Severity\s*:", re.I)
_FINDING_LOCATION = re.compile(r"^Location(?: or context)?\s*:\s*(.*)$", re.I)
_FINDING_LINK = re.compile(r"^(?:[^\W\d_][\w ]{0,30}:\s*)?(\[[^\]]+\]\([^)]*\).*)$")
_FINDING_ISSUE = re.compile(r"^Issue\s*:\s*(.+)$", re.I)
_FINDING_CLOSED = re.compile(r"^(?:Status|Статус)\s*:\s*(?:resolved|closed)\b", re.I)
_FINDINGS_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FINDING_PATH = re.compile(r"(?:\./)*\.?[\w@+~-][\w@+~./-]*\.[A-Za-z0-9]+")
_ACCEPTED_WORD = re.compile(r"(?<!\bnot )\b(?:accept(?:ed)?|partial(?:ly)?)\b", re.I)


def _plain(raw: str) -> str:
    """A Markdown line without emphasis, code marks, and its list marker."""
    line = raw.replace("*", "").replace("`", "").strip()
    return re.sub(r"^(?:[-+]|\d+[.)])\s+", "", line)


def _after_label(raw: str) -> str:
    """The text after `Label:` with its own Markdown kept, such as `w * h`."""
    return raw.split(":", 1)[1].lstrip("* ").rstrip()


def _findings_section(review: str) -> str:
    """The text under the Findings heading, severity subheadings included, so the status
    list of earlier findings is not read as new ones; the whole review without one."""
    kept, level = [], None
    seen = fence = False
    for raw in review.splitlines():
        if raw.lstrip().startswith("```"):
            fence = not fence
        match = None if fence else _FINDINGS_HEADING.match(raw.strip())
        if match:
            title = _plain(match.group(2)).rstrip(":").lower()
            if title in ("findings", "new findings"):
                level, seen = len(match.group(1)), True
                continue
            if (level is not None and len(match.group(1)) <= level
                    and not re.match(r"(critical|important|minor)\b", title)):
                level = None
        if level is not None:
            kept.append(raw)
    return "\n".join(kept) if seen else review


def read_findings(review: str) -> list:
    """The findings of a review.md as dicts with id, severity, file, location, and issue;
    best effort: a part that does not follow the finding contract stays None. A finding
    marked resolved is the status of an earlier one and is left out."""
    found, current, above = [], None, ""
    for raw in _findings_section(review).splitlines():
        if not raw.strip():
            continue
        line, title, above = _plain(raw), _FINDING_TITLE.match(above), raw.strip()
        match = _FINDING_ID.match(line) or _FINDING_HEADER.match(line)
        if match and current and current["id"] == _NO_ID and not (
                current["location"] or current["issue"]):
            current["id"] = match.group(1)
        elif match or (_FINDING_START.match(line) and (current is None or current["severity"])):
            named = match or title
            current = {"id": named.group(1) if named else _NO_ID, "severity": None, "file": None,
                       "location": None, "issue": None, "closed": False}
            found.append(current)
        if current is None:
            continue
        severity = _FINDING_SEVERITY.search(line)
        if severity and current["severity"] is None:
            current["severity"] = severity.group(1).capitalize()
        if match or severity:
            continue
        if _FINDING_CLOSED.match(line):
            current["closed"] = True
        issue = _FINDING_ISSUE.match(line)
        if issue and current["issue"] is None:
            current["issue"] = _after_label(raw)
        place = _FINDING_LOCATION.match(line) or _FINDING_LINK.match(line)
        if place and current["location"] is None:
            current["location"] = (_after_label(raw) if _FINDING_LOCATION.match(line)
                                   else place.group(1))
            path = _FINDING_PATH.search(place.group(1))
            if path:
                name = path.group(0)
                while name.startswith("./"):
                    name = name[2:]
                current["file"] = name or None
    return [item for item in found if not item["closed"]]


def parse_findings(review: str) -> list:
    """[(id, severity, file)] of read_findings; a finding without a file is not counted
    by the loop check."""
    return [(item["id"], item["severity"], item["file"]) for item in read_findings(review)]


def accepted_ids(disposition_text: str, expected=()) -> set:
    """IDs of dispositions rows decided accepted or partial; the author is not read."""
    ids = set()
    for line in disposition_text.splitlines():
        match = _disposition_row(line, expected)
        if not match:
            continue
        decision = _decision_part(match.group(2))
        _, block = _author_block(decision)
        if block:
            decision = decision.replace(block, " ")
        if _ACCEPTED_WORD.search(decision):
            ids.add(match.group(1))
    return ids


def loop_streak(previous_meta: Mapping, review: str, disposition_text: str) -> dict:
    """{file: rounds in a row} with accepted Critical or Important findings, counting the
    round whose review and dispositions are given on top of the streak its header holds."""
    loop = previous_meta.get("loop")
    prior = loop.get("streak") if isinstance(loop, dict) else None
    prior = prior if isinstance(prior, dict) else {}
    findings = parse_findings(review)
    accepted = accepted_ids(disposition_text, [ident for ident, _, _ in findings])
    files = {path for ident, severity, path in findings
             if path and severity in ("Critical", "Important") and ident in accepted}
    streak = {}
    for path in sorted(files):
        before = prior.get(path)
        streak[path] = (before if type(before) is int and before > 0 else 0) + 1
    return streak


# (the verdict line of the brief, its column in the summary table) per review mode.
VERDICT_AXES = {
    "implementation": (("Requirements/spec compliance", "Requirements"),
                       ("Scope compliance", "Scope"),
                       ("Code/engineering quality", "Code"),
                       ("Risk/domain concerns", "Risk")),
    "plan": (("Spec compliance", "Spec"), ("Scope compliance", "Scope"),
             ("Plan soundness", "Plan"), ("Verification adequacy", "Verification")),
}
SEVERITIES = ("Critical", "Important", "Minor")
_VERDICT_NOTE = r"[ \t]*\([^()\n]{1,80}\)[ \t]*[:|][ \t]*"


def read_verdicts(review: str, mode: str = "implementation") -> dict:
    """{verdict line name: PASS | FINDINGS | UNASSESSED | None} for the mode's four verdicts,
    from `name: value` lines or a table row `| name | value |`. One short note in parentheses
    may stand after the name on the same line; the value is read only after the separator."""
    text = "\n".join(_plain(raw).lstrip("| ") for raw in review.splitlines())
    verdicts = {}
    for axis, _ in VERDICT_AXES[mode]:
        match = re.search(r"^%s(?:\s*[:|]\s*|%s)(PASS|FINDINGS|UNASSESSED)\b"
                          % (re.escape(axis), _VERDICT_NOTE), text, re.I | re.M)
        verdicts[axis] = match.group(1).upper() if match else None
    return verdicts


def _independence(review: str) -> Optional[str]:
    text = "\n".join(_plain(raw).lstrip("| ") for raw in review.splitlines())
    match = re.search(r"^Independence\s*[:|]\s*(\w+)", text, re.I | re.M)
    return match.group(1).lower() if match else None


def missing_result_fields(review: str, mode: str = "implementation") -> list:
    """Names of the required result fields a review.md lacks (best effort).

    Checks the Independence line, the four verdicts of the mode, and the finding contract
    parts (ID, Severity). A finding is required only when a verdict says FINDINGS or a
    verdict is missing, so a clean review that states no findings is not flagged; a finding
    that is there needs its severity under any verdict.
    """
    missing = []
    if _independence(review) is None:
        missing.append("Independence")
    verdicts = read_verdicts(review, mode)
    missing += ["verdict: " + axis for axis, value in verdicts.items() if value is None]
    findings = read_findings(review)
    unread = not findings and any(value in (None, "FINDINGS") for value in verdicts.values())
    if unread or any(item["id"] == _NO_ID for item in findings):
        missing.append("finding ID:")
    if unread or not all(item["severity"] for item in findings):
        missing.append("finding Severity: (Critical, Important or Minor)")
    return missing


READINESS_MARKS = {"Ready": "✓", "Ready with fixes": "✓", "Not ready": "✗"}
SKILL_PAGE = "https://www.skills.sh/sentimony/skills/%s"


def readiness(verdicts: Mapping, findings, independence: Optional[str]) -> str:
    """Not ready: a verdict is UNASSESSED or missing, a Critical finding, a FINDINGS verdict
    whose findings cannot be read, or a reviewer that is not independent. Ready with
    fixes: any other finding. Ready: every verdict PASS and no finding."""
    values = list(verdicts.values())
    if (any(value in (None, "UNASSESSED") for value in values)
            or any(item["severity"] in (None, "Critical") for item in findings)
            or ("FINDINGS" in values and not findings)
            or independence != "independent"):
        return "Not ready"
    return "Ready with fixes" if findings else "Ready"


def _skill_version(skill: str) -> Optional[str]:
    """metadata.version of this skill or of an installed sibling, else None."""
    dirs = [_own_dir()] if skill == "cross-review" else [base / skill for base in _skills_dirs()]
    for directory in dirs:
        match = re.search(r'^\s+version:\s*"?([\w.-]+)"?\s*$',
                          _read_part(directory / "SKILL.md") or "", re.M)
        if match:
            return match.group(1)
    return None


def _versioned(skill: str) -> str:
    version = _skill_version(skill)
    return "`%s`%s" % (skill, " [%s](%s)" % (version, SKILL_PAGE % skill) if version else "")


def used_line(usage: Optional[Mapping], review_skill: Optional[str]) -> str:
    """Model, review skill, runner, tokens, and cost of the run; unknown figures are left out."""
    parts = []
    if usage is not None:
        parts.append("model `%s`" % " ".join(
            str(usage[key]) for key in ("model", "effort", "speed") if usage.get(key)))
    if review_skill == SIBLING_SKILL:
        parts.append("skill " + _versioned(review_skill))
    elif review_skill:
        name, _, version = review_skill.partition(" ")
        parts.append("skill `%s`%s" % (name, " " + version if version else ""))
    parts.append("runner " + _versioned("cross-review"))
    tokens = usage.get("tokens") if usage is not None else None
    if isinstance(tokens, dict):
        parts.append("`{:,d} tokens`".format(tokens["input"] + tokens["output"]))
    if usage is not None and usage.get("cost_usd") is not None:
        parts.append("`$%.4f`" % usage["cost_usd"])
    return "Used: " + " · ".join(parts)


def render_summary(review: str, mode: str, usage: Optional[Mapping],
                   review_skill: Optional[str], review_path: Path,
                   answer: bool = False) -> str:
    """The Markdown result the host shows to the user as is: readiness, the verdict table
    with finding counts, one line per finding, and the Used line. answer marks a resume: a
    text without any verdict is then an answer to a question and gets the Used line only."""
    used = used_line(usage, review_skill)
    verdicts = read_verdicts(review, mode)
    if answer and not any(verdicts.values()):
        return used + "\n"
    findings = read_findings(review)
    state = readiness(verdicts, findings, _independence(review))
    unread = not findings and any(value in (None, "FINDINGS") for value in verdicts.values())
    # A finding without a severity belongs to one of the columns, so each count is a minimum.
    more = "" if all(item["severity"] for item in findings) else "+"
    counts = ["?" if unread else "%d%s" % (sum(item["severity"] == severity for item in findings), more)
              for severity in SEVERITIES]
    columns = [column for _, column in VERDICT_AXES[mode]] + list(SEVERITIES)
    cells = [value or "?" for value in verdicts.values()] + counts
    lines = ["Readiness: **%s** %s" % (state, READINESS_MARKS[state]), "",
             "| %s |" % " | ".join(columns), "|%s" % (" --- |" * len(columns)),
             "| %s |" % " | ".join(cells), "", "**Details**", ""]
    order = {severity: number for number, severity in enumerate(SEVERITIES)}
    for number, item in enumerate(
            sorted(findings, key=lambda item: order.get(item["severity"], -1)), 1):
        lines.append("%d. %s %s%s%s" % (
            number, item["severity"] or "Severity?", item["id"],
            " - " + item["location"] if item["location"] else "",
            " - " + item["issue"] if item["issue"] else ""))
    if unread:
        lines.append("The review does not follow the required result format; ask for the missing "
                     "fields with resume.")
    elif not findings:
        lines.append("No findings.")
    lines += ["", "Full review: `%s`" % review_path, "", used]
    return "\n".join(lines) + "\n"


def build_run_command(reviewer: str, repo: Path, run_dir: Path,
                      model: str, effort: str, session_id: str,
                      untrusted=None, fast: bool = False, env=None) -> list:
    """Build the argv for a fresh review run.

    Codex reads the brief from stdin ("-") and writes the final message to
    run_dir/review.md. Claude reads the brief from stdin, runs with cwd=repo,
    and uses the runner-generated session_id; so does Pi. Antigravity and OpenCode read
    the brief from stdin, run with cwd=repo, and report their own session id, so
    session_id is unused. untrusted lists the paths forced to an untrusted Codex project;
    None computes them from repo. fast asks Codex for its fast service tier.
    env names the home whose Codex hooks are read; None means the environment of this process.
    """
    _validate_common(reviewer, model, effort)
    _require_fast(reviewer, fast)
    if not Path(repo).is_dir():
        raise CrossReviewError(EXIT_INVALID_INPUT, "repo is not a directory: %s" % repo)

    if reviewer == "agy":
        return _agy_command(model, effort)
    if reviewer == "opencode":
        return _opencode_command(model, effort)
    if reviewer == "codex":
        if untrusted is None:
            untrusted = codex_untrusted_paths(repo)
        return (["codex", "exec", "--json"] + list(_CODEX_RUN_SANDBOX)
                + ["-m", model, "-c", 'model_reasoning_effort="%s"' % effort]
                + list(_CODEX_TIER[bool(fast)]) + voice_status.codex_flags(env)
                + ["-c", _codex_untrusted_override(untrusted),
                   "-C", str(repo), "-o", str(Path(run_dir) / "review.md"), "-"])

    if not _is_uuid(session_id):
        raise CrossReviewError(EXIT_INVALID_INPUT, "session_id must be a UUID")
    if reviewer == "pi":
        return _pi_command(model, effort) + ["--session-id", session_id]
    return (["claude", "-p", "--output-format", "json", "--model", model, "--effort", effort]
            + list(_CLAUDE_POLICY)
            + ["--session-id", session_id])


def build_resume_command(reviewer: str, repo: Path, run_dir: Path,
                         model: str, effort: str, session_id: str,
                         untrusted=None, fast: bool = False, env=None) -> list:
    """Build the argv for a follow-up in an existing reviewer session.

    The caller runs it with cwd=repo. Codex resume has no -s/-C flags and would
    inherit a permissive sandbox, so read-only is forced through -c sandbox_mode.
    Never uses --last: the session is always the explicit id. Pi resumes with --session,
    which fails on an unknown id, while --session-id would start a new session. untrusted,
    fast and env work as in build_run_command.
    """
    _validate_common(reviewer, model, effort, _RESUME_EFFORTS)
    _require_fast(reviewer, fast)
    if not _is_session(reviewer, session_id):
        raise CrossReviewError(EXIT_NO_SESSION, "session id is missing or not in the form %s uses"
                               % reviewer)

    if reviewer == "agy":
        return _agy_command(model, effort) + ["--conversation", session_id]
    if reviewer == "opencode":
        return _opencode_command(model, effort) + ["--session", session_id]
    if reviewer == "pi":
        return _pi_command(model, effort) + ["--session", session_id]
    if reviewer == "codex":
        if untrusted is None:
            untrusted = codex_untrusted_paths(repo)
        return (["codex", "exec", "resume", "--json", "-m", model,
                 "-c", 'model_reasoning_effort="%s"' % effort]
                + list(_CODEX_TIER[bool(fast)]) + voice_status.codex_flags(env)
                + list(_CODEX_RESUME_SANDBOX)
                + ["-c", _codex_untrusted_override(untrusted)]
                + ["-o", str(Path(run_dir) / "review.md"), session_id, "-"])

    return (["claude", "-p", "--output-format", "json", "--model", model, "--effort", effort]
            + list(_CLAUDE_POLICY)
            + ["--resume", session_id])


def _agy_command(model: str, effort: str) -> list:
    # No -p: it takes the next token as the prompt, and the brief comes on stdin.
    return (["agy", "--output-format", "json", "--model", model, "--effort", effort]
            + list(_AGY_POLICY))


def _pi_command(model: str, effort: str) -> list:
    return ["pi", "-p", "--mode", "json", "--model", model, "--thinking", effort] + list(_PI_POLICY)


def _opencode_command(model: str, effort: str) -> list:
    # The effort is the model variant; an unknown one fails with exit 1.
    return ["opencode", "run"] + list(_OPENCODE_POLICY) + ["--model", "%s#%s" % (model, effort)]


def _count(mapping, key) -> int:
    """Read a count already checked by _valid_counts; absent or null means 0."""
    value = mapping.get(key)
    return 0 if value is None else value


def _valid_counts(mapping, required, optional) -> bool:
    """True when every required count is present and every present count is valid.

    A valid count is a non-negative int. An optional count may be absent or null,
    but a present malformed value makes the whole record unknown instead of 0.
    """
    def ok(value):
        return type(value) is int and value >= 0

    return (isinstance(mapping, dict)
            and all(ok(mapping.get(key)) for key in required)
            and all(mapping.get(key) is None or ok(mapping[key]) for key in optional))


def _zero_tokens() -> dict:
    return {key: 0 for key in TOKEN_KEYS}


def parse_codex_events(log: str) -> dict:
    """Read the codex --json event stream mixed into run.log.

    Lines that are not JSON objects (stderr diagnostics, the runner header) are
    skipped. Only the first thread.started sets the session, so an id that shows up
    later cannot replace it; message text is JSON-escaped inside one line and never
    forms an event. Skills are the directory names of SKILL.md files that a shell
    command touched. tokens is None when no turn.completed carried usage, or when
    one of them lacked valid input/output counts or held a malformed optional count;
    usage_error then says why.
    """
    session, seen_thread, tokens, turns, skills = None, False, _zero_tokens(), 0, set()
    usage_error = None
    for line in (log or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "thread.started" and not seen_thread:
            seen_thread = True
            thread = event.get("thread_id")
            session = thread if _is_uuid(thread) else None
        elif kind == "turn.completed":
            usage = event.get("usage")
            # input and output are required; cache and reasoning counts may be absent.
            if not _valid_counts(usage, ("input_tokens", "output_tokens"),
                                 ("cached_input_tokens", "cache_write_input_tokens",
                                  "reasoning_output_tokens")):
                usage_error = "turn.completed with missing or invalid token counts"
                continue
            turns += 1
            for key, field in _CODEX_USAGE_FIELDS:
                tokens[key] += _count(usage, field)
        elif kind == "item.completed" and isinstance(event.get("item"), dict):
            item = event["item"]
            if item.get("type") == "command_execution":
                skills.update(_SKILL_PATH_RE.findall(str(item.get("command", ""))))
    return {"session": session,
            "tokens": tokens if turns and usage_error is None else None,
            "skills": sorted(skills), "usage_error": usage_error}


def parse_codex_session(log: str) -> Optional[str]:
    """Return the session id of the first thread.started event, else None."""
    return parse_codex_events(log)["session"]


def codex_cost(model: str, tokens: Mapping[str, int], fast: bool = False) -> Optional[float]:
    """Approximate USD for a Codex run from PRICES; None for a model not in the table.

    input already includes cached tokens and output already includes reasoning
    tokens, so neither subset is added again.
    """
    price = PRICES.get(model)
    factor = FAST_PRICE_FACTOR.get(model) if fast else 1
    if price is None or factor is None:
        return None
    input_price, cached_price, output_price = (value * factor for value in price)
    uncached = max(tokens["input"] - tokens["cached_input"], 0)
    total = (uncached * input_price + tokens["cached_input"] * cached_price
             + tokens["output"] * output_price) / 1_000_000
    return round(total, 4)


def claude_cost(model: str, tokens: Mapping[str, int]) -> Optional[float]:
    """Approximate USD for a Claude run from CLAUDE_PRICES; None for an unknown model.

    input already includes cache hits and cache writes, so they are billed at their
    own prices and subtracted from the base-price input.
    """
    price = CLAUDE_PRICES.get(model)
    if price is None:
        return None
    input_price, write_price, hit_price, output_price = price
    base = max(tokens["input"] - tokens["cached_input"] - tokens["cache_write"], 0)
    total = (base * input_price + tokens["cache_write"] * write_price
             + tokens["cached_input"] * hit_price + tokens["output"] * output_price) / 1_000_000
    return round(total, 4)


def parse_claude_output(raw: str):
    """Split claude --output-format json into (review text, usage), or (None, None).

    usage is {"tokens": dict or None, "cost_usd": float or None, "session": str or
    None}; session is the reported session_id when it is a UUID. A failure while
    reading the metrics never costs the review text: usage then holds only Nones.
    """
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(payload, dict) or not isinstance(payload.get("result"), str):
        return None, None
    try:
        usage = _claude_usage(payload)
    except Exception:  # metrics must never fail a review
        usage = {"tokens": None, "cost_usd": None, "session": None}
    return payload["result"], usage


def _claude_usage(payload: dict) -> dict:
    """Sum every model in modelUsage; cost is the CLI-reported total_cost_usd at list price."""
    tokens = None
    models = payload.get("modelUsage")
    if isinstance(models, dict) and models:
        tokens = _zero_tokens()
        for entry in models.values():
            # inputTokens and outputTokens are required; cache and thinking may be absent.
            if not _valid_counts(entry, ("inputTokens", "outputTokens"),
                                 ("cacheReadInputTokens", "cacheCreationInputTokens",
                                  "thinkingTokens")):
                tokens = None
                break
            cached = _count(entry, "cacheReadInputTokens")
            written = _count(entry, "cacheCreationInputTokens")
            tokens["input"] += _count(entry, "inputTokens") + cached + written
            tokens["cached_input"] += cached
            tokens["cache_write"] += written
            tokens["output"] += _count(entry, "outputTokens")
            tokens["reasoning"] += _count(entry, "thinkingTokens")
    cost = payload.get("total_cost_usd")
    # The range check also rejects NaN and Infinity, which json.loads accepts.
    if type(cost) not in (int, float) or not 0 <= cost < float("inf"):
        cost = None
    session = payload.get("session_id")
    return {"tokens": tokens, "cost_usd": None if cost is None else round(cost, 4),
            "session": session if _is_uuid(session) else None}


_AGY_USAGE_FIELDS = (
    ("input", "input_tokens"),
    ("cached_input", "cache_read_tokens"),
    ("output", "output_tokens"),
    ("reasoning", "thinking_tokens"),
)


def parse_antigravity_output(raw: str):
    """Split agy --output-format json into (review text, info), or (None, None).

    info is {"tokens", "cost_usd", "session", "status", "error", "denied"}; cost_usd is
    always None because agy reports no cost, session is the conversation_id when it is
    a UUID, and denied lists the display names of the tool calls agy refused. text is
    None unless status is SUCCESS with a non-empty response: a denied tool call ends
    the turn with SUCCESS and an empty response. A failure while reading the metrics
    never costs the review text.
    """
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(payload, dict):
        return None, None
    response = payload.get("response")
    status = payload.get("status")
    text = (response if status == "SUCCESS" and isinstance(response, str)
            and response.strip() else None)
    info = {"tokens": None, "cost_usd": None, "session": None,
            "status": status if isinstance(status, str) else None,
            "error": None, "denied": []}
    try:
        usage = payload.get("usage")
        # input and output are required; cache and thinking may be absent. output
        # already includes thinking tokens: total_tokens is input plus output.
        if _valid_counts(usage, ("input_tokens", "output_tokens"),
                         ("cache_read_tokens", "thinking_tokens")):
            info["tokens"] = _zero_tokens()
            for key, field in _AGY_USAGE_FIELDS:
                info["tokens"][key] = _count(usage, field)
        session = payload.get("conversation_id")
        info["session"] = session if _is_uuid(session) else None
        if payload.get("error") is not None:
            info["error"] = str(payload["error"])
        denied = payload.get("denied_actions")
        if isinstance(denied, list):
            info["denied"] = [
                str(item.get("display_name") or item.get("action"))
                if isinstance(item, dict) else str(item) for item in denied]
    except Exception:  # metrics must never fail a review
        pass
    return text, info


def _json_lines(raw: str):
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(event, dict):
            yield event


def _positive_cost(value) -> Optional[float]:
    """A reported cost above zero; a subscription or an unpriced model reports 0."""
    return value if type(value) in (int, float) and 0 < value < float("inf") else None


def _event_info() -> dict:
    return {"tokens": None, "cost_usd": None, "session": None, "status": None, "error": None,
            "denied": []}


def _add_usage(info: dict, total: dict, usage, counts, cost) -> bool:
    """Add one step's (key, value) counts; False marks the usage of the run unknown."""
    if counts is None:
        return False
    for key, value in counts:
        total[key] += value
    cost = _positive_cost(cost)
    if cost is not None:
        info["cost_usd"] = (info["cost_usd"] or 0.0) + cost
    return True


def parse_pi_output(raw: str):
    """Split pi --mode json into (review text, info), or (None, None) without its events.

    The answer is the text of the last assistant message, which must end with stopReason
    "stop": pi exits 0 also when the provider refused the model. input excludes cache
    reads and writes there, so they are added back.
    """
    info, total, text, known, seen = _event_info(), _zero_tokens(), None, True, False
    for event in _json_lines(raw):
        if event.get("type") == "session" and _is_uuid(event.get("id")):
            info["session"] = info["session"] or event["id"]
        message = event.get("message")
        if (event.get("type") != "message_end" or not isinstance(message, dict)
                or message.get("role") != "assistant"):
            continue
        seen = True
        info["status"] = message.get("stopReason")
        info["error"] = message.get("errorMessage") or None
        content = message.get("content")
        text = "".join(str(part.get("text") or "") for part in content
                       if isinstance(part, dict) and part.get("type") == "text") \
            if isinstance(content, list) else ""
        usage = message.get("usage")
        counts = None
        if _valid_counts(usage, ("input", "output"), ("cacheRead", "cacheWrite", "reasoning")):
            read, written = _count(usage, "cacheRead"), _count(usage, "cacheWrite")
            counts = (("input", usage["input"] + read + written), ("cached_input", read),
                      ("cache_write", written), ("output", usage["output"]),
                      ("reasoning", _count(usage, "reasoning")))
        cost = usage.get("cost") if isinstance(usage, dict) else None
        known = _add_usage(info, total, usage, counts,
                           cost.get("total") if isinstance(cost, dict) else None) and known
    if not seen:
        return None, None
    info["tokens"] = total if known else None
    if info["cost_usd"] is not None:
        info["cost_usd"] = round(info["cost_usd"], 4) if known else None
    return text if info["status"] == "stop" and text.strip() else None, info


def parse_opencode_output(raw: str):
    """Split opencode run --format json into (review text, info), or (None, None).

    The answer is the text of the last message that has any. Its output count excludes
    reasoning and its input count excludes the cache, so both are added back.
    """
    info, total, texts, known, seen = _event_info(), _zero_tokens(), {}, True, False
    for event in _json_lines(raw):
        part = event.get("part") if isinstance(event.get("part"), dict) else {}
        kind = event.get("type")
        if kind in ("step_start", "text", "tool_use", "step_finish", "error"):
            seen = True
        if info["session"] is None and _is_session("opencode", event.get("sessionID")):
            info["session"] = event["sessionID"]
        if kind == "error":
            error = event.get("error")
            info["error"] = str(error.get("message") if isinstance(error, dict) else error)
        elif kind == "text" and isinstance(part.get("text"), str):
            texts.setdefault(part.get("messageID"), []).append(part["text"])
        elif kind == "step_finish":
            info["status"] = part.get("reason")
            tokens = part.get("tokens")
            cache = tokens.get("cache") if isinstance(tokens, dict) else None
            counts = None
            if (_valid_counts(tokens, ("input", "output"), ("reasoning",))
                    and _valid_counts(cache if cache is not None else {}, (), ("read", "write"))):
                cache = cache or {}
                read, written = _count(cache, "read"), _count(cache, "write")
                thought = _count(tokens, "reasoning")
                counts = (("input", tokens["input"] + read + written), ("cached_input", read),
                          ("cache_write", written), ("output", tokens["output"] + thought),
                          ("reasoning", thought))
            known = _add_usage(info, total, tokens, counts, part.get("cost")) and known
    if not seen:
        return None, None
    info["tokens"] = total if known else None
    if info["cost_usd"] is not None:
        info["cost_usd"] = round(info["cost_usd"], 4) if known else None
    text = "\n\n".join(list(texts.values())[-1]) if texts else ""
    return text if info["error"] is None and info["status"] == "stop" and text.strip() else None, info


def _valid_total(total) -> bool:
    if not isinstance(total, dict):
        return False
    tokens, cost = total.get("tokens"), total.get("cost_usd")
    return (isinstance(tokens, dict)
            and all(type(tokens.get(key)) is int and tokens[key] >= 0 for key in TOKEN_KEYS)
            # The range check also rejects NaN and Infinity, which json.loads accepts.
            and (cost is None or (type(cost) in (int, float) and 0 <= cost < float("inf")))
            and type(total.get("runs")) is int and total["runs"] >= 1
            and type(total.get("complete")) is bool)


def _prior_total(previous):
    """The session_total of a parsed previous usage.json when it is valid, else None."""
    prior = previous.get("session_total") if isinstance(previous, dict) else None
    return prior if _valid_total(prior) else None


def _known(tokens, cost_usd, priced: bool) -> bool:
    """True when a run's figures are complete; an unpriced reviewer needs tokens only."""
    return tokens is not None and (cost_usd is not None or not priced)


def resume_usage(tokens, cost_usd, previous, session, expected_session,
                 reviewer: str = "claude-code"):
    """Split cumulative resume figures into (tokens, cost_usd, reason) of this run.

    claude -p --resume and agy --conversation report usage for the whole session, so
    this run is the reported figures minus the previous session_total. The result is
    (None, None, reason) when that difference cannot be trusted; reason is None when
    the reported figures themselves are missing. An unpriced reviewer's cost stays None.
    """
    cli, priced = REVIEWERS[reviewer]["cli"], REVIEWERS[reviewer]["priced"]
    if session is not None and session != expected_session:
        return None, None, "%s resumed into a different session" % cli
    prior = _prior_total(previous)
    # An incomplete total may hold zero placeholders for unknown tokens.
    if prior is None or (priced and prior["cost_usd"] is None) or not prior["complete"]:
        return None, None, "previous session total unavailable"
    if not _known(tokens, cost_usd, priced):
        return None, None, None
    run_tokens = {key: tokens[key] - prior["tokens"][key] for key in TOKEN_KEYS}
    run_cost = cost_usd - prior["cost_usd"] if priced else None
    if (run_cost is not None and run_cost < 0) or any(value < 0 for value in run_tokens.values()):
        return None, None, "%s reported totals below the previous session total" % cli
    return run_tokens, None if run_cost is None else round(run_cost, 4), None


def _resume_total(tokens, cost_usd, previous, priced: bool) -> dict:
    """session_total of a claude or agy resume: the CLI-reported cumulative figures."""
    prior = _prior_total(previous)
    return {"tokens": dict(tokens) if tokens is not None else _zero_tokens(),
            "cost_usd": cost_usd,
            "runs": prior["runs"] + 1 if prior is not None else 1,
            "complete": _known(tokens, cost_usd, priced)}


def _session_total(tokens, cost_usd, previous_run, previous, priced: bool = True) -> dict:
    complete = _known(tokens, cost_usd, priced)
    total_tokens = dict(tokens) if tokens is not None else _zero_tokens()
    total_cost, runs = cost_usd, 1
    if previous_run is not None:
        prior = previous.get("session_total") if isinstance(previous, dict) else None
        if _valid_total(prior):
            for key in TOKEN_KEYS:
                total_tokens[key] += prior["tokens"][key]
            if prior["cost_usd"] is not None:
                total_cost = (total_cost or 0.0) + prior["cost_usd"]
            runs += prior["runs"]
            complete = complete and prior["complete"]
        else:
            complete = False
    return {"tokens": total_tokens,
            "cost_usd": None if total_cost is None else round(total_cost, 4),
            "runs": runs, "complete": complete}


def _target_total(cost_usd, rounds_previous, round_no) -> dict:
    """Cumulative cost of every run of the review target, rounds and resumes alike.

    rounds_previous is the parsed usage.json of the run this one continues (a
    followup round or a resume), or None for the first round of a target.
    """
    prior = rounds_previous.get("target_total") if isinstance(rounds_previous, dict) else None
    valid = (isinstance(prior, dict) and type(prior.get("runs")) is int and prior["runs"] >= 1
             and type(prior.get("complete")) is bool
             and (prior.get("cost_usd") is None
                  or (type(prior["cost_usd"]) in (int, float)
                      and 0 <= prior["cost_usd"] < float("inf"))))
    if rounds_previous is None:
        return {"cost_usd": cost_usd, "runs": 1, "rounds": round_no,
                "complete": cost_usd is not None}
    if not valid:
        return {"cost_usd": cost_usd, "runs": 1, "rounds": round_no, "complete": False}
    total = prior["cost_usd"]
    if cost_usd is not None:
        total = (total or 0.0) + cost_usd
    return {"cost_usd": None if total is None else round(total, 4),
            "runs": prior["runs"] + 1, "rounds": round_no,
            "complete": prior["complete"] and cost_usd is not None}


def build_usage(reviewer: str, model: str, effort: str, tokens, cost_usd, skills,
                previous_run=None, previous=None, session=None,
                expected_session=None, round_no: int = 1,
                rounds_previous=None, fast: bool = False) -> dict:
    """Assemble the usage.json record of one run.

    cost_usd is the CLI-reported cost and is used for claude, pi, and opencode; the codex
    cost comes from PRICES, which is also the fallback for a provider/model of the other
    two, and the agy cost is always unknown. previous is the
    parsed usage.json of previous_run, or None when it is missing or unreadable, which
    marks the session total incomplete. On a claude or agy resume tokens and
    cost_usd are the cumulative session figures the CLI reports; session and
    expected_session are the reported and the resumed session ids (see resume_usage).
    """
    priced = REVIEWERS[reviewer]["priced"]
    # Claude and agy report cumulative usage on resume; the others report this run only.
    if REVIEWERS[reviewer].get("cumulative") and previous_run is not None:
        session_total = _resume_total(tokens, cost_usd, previous, priced)
        tokens, cost_usd, _ = resume_usage(tokens, cost_usd, previous, session,
                                           expected_session, reviewer)
    else:
        session_total = None
    if reviewer == "codex":
        cost_usd = codex_cost(model, tokens, fast) if tokens is not None else None
        basis = "price-table" if cost_usd is not None else "unknown"
        skills, note = sorted(skills), "detected from SKILL.md reads"
    elif reviewer == "agy":
        cost_usd, basis = None, "unknown"
        skills, note = [], "not detected"
    elif reviewer in ("pi", "opencode"):
        basis = "cli-list" if cost_usd is not None else "unknown"
        if cost_usd is None and tokens is not None:
            cost_usd = codex_cost(model.rsplit("/", 1)[-1], tokens)
            basis = "price-table" if cost_usd is not None else "unknown"
        skills, note = [], "disabled by policy"
    else:
        basis = "cli-list" if cost_usd is not None else "unknown"
        if cost_usd is None and tokens is not None:
            cost_usd = claude_cost(model, tokens)
            basis = "price-table" if cost_usd is not None else "unknown"
        skills, note = [], "disabled by policy"
    return {
        "schema_version": USAGE_SCHEMA_VERSION,
        "reviewer": reviewer,
        "model": model,
        "effort": effort,
        "speed": "fast" if fast else None,
        "skills": skills,
        "skills_note": note,
        "tokens": tokens,
        "cost_usd": cost_usd,
        "cost_basis": basis,
        "prices_as_of": PRICES_AS_OF if basis == "price-table" else None,
        "previous_run": None if previous_run is None else str(previous_run),
        "session_total": session_total or _session_total(tokens, cost_usd, previous_run,
                                                         previous, priced),
        "round": round_no,
        "target_total": _target_total(cost_usd, rounds_previous, round_no),
    }


def _timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _ensure_private_dir(path: Path) -> None:
    """Accept only a real directory owned by us with mode 0700."""
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise CrossReviewError(EXIT_INVALID_INPUT, "unsafe run root (not a real directory): %s" % path)
    if st.st_uid != os.getuid():
        raise CrossReviewError(EXIT_INVALID_INPUT, "unsafe run root (foreign owner): %s" % path)
    if stat.S_IMODE(st.st_mode) != 0o700:
        raise CrossReviewError(EXIT_INVALID_INPUT,
                               "unsafe run root (mode %o, expected 700): %s"
                               % (stat.S_IMODE(st.st_mode), path))


def _runs_root() -> Path:
    root = Path(tempfile.gettempdir()).absolute() / "cross-review"
    try:
        os.mkdir(root, 0o700)
    except FileExistsError:
        pass  # An existing root is validated below, never repaired.
    else:
        # mkdir mode is filtered by umask; set it explicitly before verifying.
        os.chmod(root, 0o700)
    _ensure_private_dir(root)
    return root


def _create_run_dir() -> Path:
    root = _runs_root()
    base = _timestamp()
    for counter in range(1000):
        candidate = root / (base if counter == 0 else "%s-%d" % (base, counter))
        try:
            os.mkdir(candidate, 0o700)
        except FileExistsError:
            continue
        # mkdir mode is filtered by umask; set it explicitly and re-verify.
        os.chmod(candidate, 0o700)
        _ensure_private_dir(candidate)
        return candidate
    raise CrossReviewError(EXIT_INVALID_INPUT, "too many runs for timestamp %s" % base)


def _create_private_file(path: Path) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    os.fchmod(fd, 0o600)
    return fd


def _read_brief(brief: Path, label="brief") -> bytes:
    try:
        data = Path(brief).read_bytes()
    except OSError as exc:
        raise CrossReviewError(EXIT_INVALID_INPUT, "cannot read brief %s: %s" % (brief, exc))
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise CrossReviewError(EXIT_INVALID_INPUT, "brief is not valid UTF-8: %s" % brief)
    _screen(data, label)
    return data


def _cli_version(executable: str, env: Mapping[str, str]) -> str:
    try:
        proc = subprocess.run([executable, "--version"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              env=dict(env), check=False)
    except OSError:
        return "unknown"
    lines = proc.stdout.decode("utf-8", "replace").strip().splitlines()
    return lines[0].strip() if proc.returncode == 0 and lines else "unknown"


def _tighten(path: Path) -> None:
    """Re-check an artifact after the reviewer ran; the CLI may have replaced it."""
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
        raise CrossReviewError(EXIT_REVIEWER_FAILED, "unsafe artifact after run: %s" % path)
    if stat.S_IMODE(st.st_mode) != 0o600:
        os.chmod(path, 0o600)


def _log(log_fd: int, line: str) -> None:
    os.write(log_fd, ("cross-review: %s\n" % line).encode("utf-8"))


FOLLOW_UP_PREAMBLE = """\
This is a follow-up in the same cross-review session. The original constraints still apply:
- Stay read-only: inspect and report only; do not edit files, commit, or run commands that change state.
- Do not delegate: no other agents, CLIs, or reviewer skills.
- Keep the previous review target and requirements. If the requirements, base, or file set
  changed, say so instead of reusing the earlier verdict; that needs a fresh run.

Follow-up request:
"""


def _follow_up_brief(prompt: str) -> str:
    return FOLLOW_UP_PREAMBLE + prompt.rstrip("\n") + "\n"


def _read_private_file(path: Path, limit: int) -> bytes:
    """Read a run artifact only if it is a regular file we own (no symlinks)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            raise OSError("not a regular file owned by the current user")
        return os.read(fd, limit)
    finally:
        os.close(fd)


def _load_run_header(run_dir: Path, code: int = EXIT_NO_SESSION, verb: str = "resume"):
    """Return the validated run.log header of a run; the agent name is normalized."""
    def unavailable(reason):
        return CrossReviewError(code, "cannot %s %s: %s" % (verb, run_dir, reason))

    try:
        _ensure_private_dir(run_dir)
    except FileNotFoundError:
        raise unavailable("run directory does not exist")
    except (CrossReviewError, OSError) as exc:
        raise unavailable(getattr(exc, "message", str(exc)))

    try:
        first = _read_private_file(run_dir / "run.log", 1 << 16).split(b"\n", 1)[0]
        meta = json.loads(first.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise unavailable("run.log header unreadable (%s)" % exc)
    if not isinstance(meta, dict):
        raise unavailable("run.log header is not a JSON object")
    version = meta.get("schema_version")
    if type(version) is not int or version != LOG_SCHEMA_VERSION:
        raise unavailable("unsupported schema_version %r" % (version,))
    for key in ("reviewer", "repo", "model", "effort"):
        if not isinstance(meta.get(key), str) or not meta[key].strip():
            raise unavailable("header field %r is missing or invalid" % key)
    meta["reviewer"] = _LEGACY_AGENTS.get(meta["reviewer"], meta["reviewer"])
    if meta["reviewer"] not in REVIEWERS:
        raise unavailable("unknown reviewer %r" % meta["reviewer"])
    if meta.get("round") is not None and (type(meta["round"]) is not int or meta["round"] < 1):
        raise unavailable("header field 'round' is invalid")
    for key in ("model", "effort"):
        # An option-like value would be read by the CLI as a flag.
        if meta[key].startswith("-"):
            raise unavailable("header field %r looks like a command-line option" % key)
    if not os.path.isabs(meta["repo"]) or not Path(meta["repo"]).is_dir():
        raise unavailable("repo %r is not an existing absolute directory" % meta["repo"])
    return meta


def _load_previous_run(run_dir: Path):
    """Return (metadata, session_id) of a finished run, or raise code 24."""
    def unavailable(reason):
        return CrossReviewError(EXIT_NO_SESSION,
                                "cannot resume %s: %s" % (run_dir, reason))

    meta = _load_run_header(run_dir)
    try:
        session = _read_private_file(run_dir / "session.txt", 4096).decode("utf-8").strip()
    except (OSError, ValueError) as exc:
        raise unavailable("session.txt unreadable (%s)" % exc)
    if not _is_session(meta["reviewer"], session):
        raise unavailable("session.txt has no valid session id")
    return meta, session


def _read_usage(run_dir: Path) -> Optional[dict]:
    """Return the parsed usage.json of a run, or None when it is missing or invalid."""
    try:
        data = json.loads(_read_private_file(Path(run_dir) / USAGE_FILE, 1 << 16)
                          .decode("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _record_usage(run_dir: Path, log_fd: int, reviewer: str, model: str, effort: str,
                  tokens, cost_usd, skills, previous_run: Optional[Path],
                  note: Optional[str] = None, session: Optional[str] = None,
                  expected_session: Optional[str] = None, round_no: int = 1,
                  rounds_run: Optional[Path] = None, fast: bool = False) -> None:
    """Write usage.json. Metrics are optional: no failure here, including a failed
    diagnostic write, may change the review outcome."""
    log = {"run.log": log_fd}
    try:
        previous = _read_usage(previous_run) if previous_run is not None else None
        rounds_previous = None
        if rounds_run is not None:
            # An unreadable usage.json still marks the target total incomplete.
            rounds_previous = _read_usage(rounds_run) or {}
        usage = build_usage(reviewer, model, effort, tokens, cost_usd, skills,
                            previous_run=previous_run, previous=previous,
                            session=session, expected_session=expected_session,
                            round_no=round_no, rounds_previous=rounds_previous, fast=fast)
        if REVIEWERS[reviewer].get("cumulative") and previous_run is not None:
            note = resume_usage(tokens, cost_usd, previous, session,
                                expected_session, reviewer)[2] or note
        if not _known(usage["tokens"], usage["cost_usd"], REVIEWERS[reviewer]["priced"]):
            _try_log(log, "usage incomplete: %s"
                     % (note or "token counts or cost unavailable"))
        fd = _create_private_file(Path(run_dir) / USAGE_FILE)
        try:
            os.write(fd, (json.dumps(usage, indent=2) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except Exception as exc:  # metrics must never fail a review
        _try_log(log, "usage not recorded: %s" % exc)


def _settle_raw_output(run_dir: Path, review_fd: int, reviewer: str):
    """Move the JSON answer of a RAW_OUTPUTS CLI into review.md; return (text, usage).

    A parsed answer: review.md gets it and the raw file is removed. Anything else:
    review.md gets the raw stdout for diagnosis, the raw file stays, and text is None.
    """
    raw_path = Path(run_dir) / RAW_OUTPUTS[reviewer]
    raw = _read_private_file(raw_path, 1 << 26).decode("utf-8", "replace")
    parsers = {"claude-code": parse_claude_output, "agy": parse_antigravity_output,
               "pi": parse_pi_output, "opencode": parse_opencode_output}
    text, usage = parsers[reviewer](raw)
    os.write(review_fd, (raw if text is None else text).encode("utf-8"))
    if text is not None:
        os.unlink(raw_path)
    return text, usage


def _require_cli(reviewer: str) -> str:
    cli = REVIEWERS[reviewer]["cli"]
    executable = shutil.which(cli)
    if executable is None:
        raise CrossReviewError(EXIT_MISSING_CLI, "%s CLI not found on PATH" % cli)
    return executable


def _announce(reviewer: str, model: str, effort: str, fast: bool, round_no: int,
              sources, resumed: bool) -> None:
    """Name the effective reviewer on stderr before its CLI starts."""
    # Headers before value_source count every value as given, as a followup round does.
    sources = sources if isinstance(sources, dict) else {}
    marks = {key: " (%s)" % ("default" if sources.get(key) == "default" else "given")
             for key in ("model", "effort")}
    print("cross-review: %s reviewer %s · model %s%s · effort %s%s%s · round %d"
          % ("resuming" if resumed else "starting", reviewer, model, marks["model"], effort,
             marks["effort"], " · fast" if fast else "", round_no), file=sys.stderr, flush=True)


def _say(reviewer: str, repo: Path, round_no: int, run_dir: Path, event: str, text: str,
         env: Mapping[str, str]) -> None:
    """Send the reviewer's status to Chytanka, apart from every artifact of the run."""
    voice_status.speak("%s %s" % (voice_status.opening(reviewer, "cross-review", round_no), text),
                       reviewer, "cross-review:%s:%s" % (reviewer, repo),
                       "%s:%s" % (run_dir, event), env)


def _result_status(run_dir: Path, mode: str) -> str:
    """What the reviewer found, for its spoken status."""
    try:
        review = (run_dir / "review.md").read_text("utf-8", "replace")
        findings = read_findings(review)
        lacking = missing_result_fields(review, mode) if mode in VERDICT_AXES else []
        verdicts = read_verdicts(review, mode) if mode in VERDICT_AXES else {}
    except Exception:  # a status must never change the review outcome
        return "Рев'ю завершено."
    severities = [item["severity"] for item in findings]
    text = voice_status.found([(name, severities.count(name)) for name in SEVERITIES]
                              + [("без рівня", severities.count(None))])
    if lacking:
        return (text + " Звіт неповний.").strip()
    if text:
        return text
    if verdicts and all(value == "PASS" for value in verdicts.values()):
        return "Зауважень немає."
    return "Рев'ю завершено."


def _execute(reviewer: str, repo: Path, model: str, effort: str, brief_data: bytes,
             env: Mapping[str, str], build, session_id: Optional[str],
             extra_header: Optional[dict] = None,
             previous_run: Optional[Path] = None, pass_env=(), round_no: int = 1,
             rounds_run: Optional[Path] = None, mode: str = "unspecified",
             fast: bool = False) -> Path:
    """Create a run directory, spawn the reviewer, and settle its artifacts.

    build(run_dir) returns the argv. session_id is what session.txt records unless
    Codex prints a newer id or agy or OpenCode reports its own. Unexpected OSError: environment (run root) -> 2,
    runtime after the run directory exists -> 22.
    """
    executable = _require_cli(reviewer)
    child_env = reviewer_environment(env, reviewer, pass_env)
    try:
        run_dir = _create_run_dir()
    except OSError as exc:
        raise CrossReviewError(EXIT_INVALID_INPUT, "cannot create run directory: %s" % exc)
    paths = {name: run_dir / name for name in ARTIFACTS}
    fds = {}
    proc = None
    raw_name = RAW_OUTPUTS.get(reviewer)
    raw_settled = False
    announced = finished = False
    try:
        for name in ARTIFACTS:
            fds[name] = _create_private_file(paths[name])
        if raw_name is not None:
            fds[raw_name] = _create_private_file(run_dir / raw_name)
        os.write(fds["brief.md"], brief_data)
        header = {
            "schema_version": LOG_SCHEMA_VERSION,
            "reviewer": reviewer,
            "mode": mode,
            "repo": str(repo),
            "model": model,
            "effort": effort,
            "speed": "fast" if fast else None,
            "round": round_no,
            "pass_env": list(pass_env),
            "cli_version": _cli_version(executable, child_env),
        }
        header.update(extra_header or {})
        os.write(fds["run.log"], (json.dumps(header) + "\n").encode("utf-8"))

        argv = build(run_dir)
        stdout_fd = fds["run.log"] if raw_name is None else fds[raw_name]
        resumed = previous_run is not None
        _announce(reviewer, model, effort, fast, round_no, header.get("value_source"), resumed)
        _say(reviewer, repo, round_no, run_dir, "start", voice_status.started(
            model, effort, "уточнення рев'ю" if resumed else "рев'ю", fast), env)
        announced = True
        with open(paths["brief.md"], "rb") as stdin:
            try:
                proc = subprocess.Popen(argv, stdin=stdin, stdout=stdout_fd,
                                        stderr=fds["run.log"], cwd=str(repo),
                                        env=child_env, shell=False, umask=0o077)
            except (FileNotFoundError, PermissionError) as exc:
                _log(fds["run.log"], "spawn failed: %s" % exc)
                raise CrossReviewError(EXIT_MISSING_CLI,
                                       "%s CLI could not be started: %s" % (reviewer, exc),
                                       run_dir)
            returncode = proc.wait()
        _log(fds["run.log"], "exit status %d" % returncode)

        tokens, cost_usd, skills, usage_note, reported_session = None, None, [], None, None
        if reviewer == "codex":
            log_text = paths["run.log"].read_text("utf-8", "replace")
            try:
                events = parse_codex_events(log_text)
            except Exception as exc:  # metrics must never fail a review
                events = {"session": None, "tokens": None, "skills": [],
                          "usage_error": "event parse failed: %s" % exc}
            session_id = events["session"] or session_id
            tokens, skills, usage_note = events["tokens"], events["skills"], events["usage_error"]
        raw_text, raw_usage, expected_session = None, None, session_id
        if raw_name is not None:
            raw_settled = True
            raw_text, raw_usage = _settle_raw_output(run_dir, fds["review.md"], reviewer)
            if raw_usage is not None:
                tokens, cost_usd = raw_usage["tokens"], raw_usage["cost_usd"]
                reported_session = raw_usage.get("session")
        if reviewer in ("pi", "opencode") and raw_usage is not None:
            session_id = reported_session or session_id
            if raw_usage["error"]:
                _log(fds["run.log"], "%s error: %s" % (reviewer, json.dumps(raw_usage["error"])))
        if reviewer == "agy" and raw_usage is not None:
            # agy names its own conversation; on resume it silently starts a new one
            # when the id is unknown, which the check after _record_usage reports.
            session_id = reported_session or session_id
            if raw_usage["status"] != "SUCCESS":
                _log(fds["run.log"], "agy status %s" % json.dumps(raw_usage["status"]))
            if raw_usage["error"]:
                _log(fds["run.log"], "agy error: %s" % json.dumps(raw_usage["error"]))
            for action in raw_usage["denied"]:
                _log(fds["run.log"], "agy denied: %s" % json.dumps(action))
        if session_id:
            os.write(fds["session.txt"], (session_id + "\n").encode("utf-8"))
        else:
            _log(fds["run.log"], "session id not found; resume unavailable")

        for name in ARTIFACTS + tuple(RAW_OUTPUTS.values()):
            if os.path.lexists(run_dir / name):
                try:
                    _tighten(run_dir / name)
                except CrossReviewError as exc:
                    # Logged so run.log alone explains the exit code after a clean CLI status.
                    _log(fds["run.log"], exc.message)
                    raise

        _record_usage(run_dir, fds["run.log"], reviewer, model, effort, tokens, cost_usd,
                      skills, previous_run, usage_note, session=reported_session,
                      expected_session=expected_session, round_no=round_no,
                      rounds_run=rounds_run, fast=fast)

        if returncode != 0:
            raise CrossReviewError(EXIT_REVIEWER_FAILED,
                                   "%s exited with status %d" % (reviewer, returncode), run_dir)
        if reviewer in ("pi", "opencode"):
            if raw_usage is not None and raw_usage["error"]:
                raise CrossReviewError(EXIT_REVIEWER_FAILED, "%s reported an error: %s"
                                       % (reviewer, raw_usage["error"]), run_dir)
            if raw_text is None:
                _log(fds["run.log"], "%s output has no final answer" % reviewer)
                raise CrossReviewError(EXIT_EMPTY_RESULT,
                                       "%s returned no final answer" % reviewer, run_dir)
        if reviewer == "agy":
            if raw_usage is not None and raw_usage["status"] != "SUCCESS":
                raise CrossReviewError(EXIT_REVIEWER_FAILED,
                                       "agy reported status %s" % raw_usage["status"], run_dir)
            if (previous_run is not None and reported_session is not None
                    and reported_session != expected_session):
                _log(fds["run.log"], "agy started conversation %s instead of resuming %s"
                     % (reported_session, expected_session))
                raise CrossReviewError(EXIT_NO_SESSION,
                                       "agy did not resume conversation %s" % expected_session,
                                       run_dir)
            if raw_text is None:
                _log(fds["run.log"], "agy output is not JSON with a non-empty response")
                raise CrossReviewError(EXIT_EMPTY_RESULT,
                                       "agy returned no response%s"
                                       % (" (a tool call was denied)"
                                          if raw_usage and raw_usage["denied"] else ""),
                                       run_dir)
        if reviewer == "claude-code" and raw_text is None:
            _log(fds["run.log"], "claude output is not JSON with a result")
            raise CrossReviewError(EXIT_EMPTY_RESULT,
                                   "claude returned no JSON result", run_dir)
        try:
            review = paths["review.md"].read_text("utf-8", "replace")
        except FileNotFoundError:
            review = ""
        if not review.strip():
            raise CrossReviewError(EXIT_EMPTY_RESULT, "%s returned an empty review" % reviewer,
                                   run_dir)
        _screen(review.encode("utf-8"), "reviewer output retained locally")
        finished = True
        return run_dir
    except (KeyboardInterrupt, _Terminated):
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if raw_name in fds and not raw_settled:
            try:
                _settle_raw_output(run_dir, fds["review.md"], reviewer)
            except OSError:
                pass
        _try_log(fds, "interrupted; partial artifacts kept")
        raise CrossReviewError(EXIT_INTERRUPTED, "interrupted", run_dir)
    except CrossReviewError as exc:
        exc.run_dir = exc.run_dir or run_dir
        raise
    except OSError as exc:
        _try_log(fds, "runtime error: %s" % exc)
        raise CrossReviewError(EXIT_REVIEWER_FAILED, "runtime error: %s" % exc, run_dir)
    finally:
        for fd in fds.values():
            os.close(fd)
        if announced and not finished:
            _say(reviewer, repo, round_no, run_dir, "end", "Рев'ю не завершено.", env)


def _try_log(fds: dict, line: str) -> None:
    if "run.log" in fds:
        try:
            _log(fds["run.log"], line)
        except OSError:
            pass


def run_review(reviewer: Optional[str], repo: Path, brief: Path, model: Optional[str],
               effort: Optional[str], env: Mapping[str, str], target=None,
               followup: Optional[Path] = None, dispositions: Optional[Path] = None,
               pass_env=(), documents: Optional[Mapping[str, Optional[str]]] = None,
               materials=(), continue_after_loop: bool = False,
               drop_materials: bool = False, fast: Optional[bool] = None,
               excludes=(), host_context=None, allow_diverged_base: bool = False) -> Path:
    """Run one review and return the absolute run directory.

    target holds --target tokens; followup is the run directory of the previous round,
    whose review.md and the host's dispositions file are appended to the brief. A
    followup round reuses that run's agent, and its model and effort when the agent is
    unchanged and the user gave them (`value_source` "given" in its header), unless new
    values are given; a value that was only the default then comes from REVIEWERS again,
    and a changed default is named on stderr. It rehashes its spec and plan paths unless
    documents names new ones. materials are files outside the tree that are part of
    the review (a proposal not yet applied): hashed every round, in the fingerprint,
    and a followup round without new ones rehashes the previous round's unless drop_materials is set. A brief
    with a Review mode line gets the review method and the request-review sections it
    lacks (reviewer_brief_additions). fast asks for the fast service tier and excludes
    names repository paths kept out of the review; a followup round of the same agent
    takes both over unless they are given (fast=False turns the tier off). dispositions
    may be left out when the previous review has no findings. A followup round stops with code 2 when accepted
    Critical or Important findings fell in one file two rounds in a row, unless
    continue_after_loop. A range whose base is not an ancestor of its head stops with code 2
    unless allow_diverged_base. Raises CrossReviewError with an exit code;
    run_dir is attached once it exists.
    """
    ensure_not_nested(env)
    pass_env = validate_pass_env(pass_env)
    previous_meta, round_no = None, 1
    given = {"model": model is not None, "effort": effort is not None}
    if followup is None and dispositions is not None:
        raise CrossReviewError(EXIT_INVALID_INPUT, "--dispositions needs --followup")
    if followup is not None:
        followup = Path(followup).absolute()
        previous_meta = _load_run_header(followup, EXIT_INVALID_INPUT, "follow up on")
        round_no = (previous_meta.get("round") or 1) + 1
        if reviewer is None:
            reviewer = previous_meta["reviewer"]
    context = _host_context(repo, previous_meta, host_context)
    if reviewer is None:
        raise CrossReviewError(EXIT_INVALID_INPUT, "--agent is required")
    _require_agent(reviewer)
    default_model, default_effort = DEFAULTS[reviewer]
    if previous_meta is not None and reviewer == previous_meta["reviewer"]:
        # Headers before value_source count every value as given.
        sources = previous_meta.get("value_source")
        sources = sources if isinstance(sources, dict) else {}
        for key, default in (("model", default_model), ("effort", default_effort)):
            if given[key]:
                continue
            if sources.get(key) == "default":
                if previous_meta[key] != default:
                    print("cross-review: reviewer default changed: %s %s -> %s"
                          % (key, previous_meta[key], default), file=sys.stderr)
                continue
            given[key] = True
            if key == "model":
                model = previous_meta["model"]
            else:
                effort = previous_meta["effort"]
                if effort == "max":
                    effort = "xhigh"
                    print("cross-review: effort max of the previous run is no longer accepted, "
                          "using xhigh", file=sys.stderr)
        if fast is None:
            fast = previous_meta.get("speed") == "fast"
    fast = bool(fast)
    excludes = validate_excludes(excludes)
    if previous_meta is not None:
        excludes = validate_excludes(_previous_excludes(previous_meta) + excludes)
    model = default_model if model is None else model
    effort = default_effort if effort is None else effort
    repo = Path(repo).resolve()
    session_id = str(uuid.uuid4()) if reviewer in ("claude-code", "pi") else None
    # Validate everything (including argv) before touching the filesystem: inputs,
    # then the CLI lookup, then the Codex trust paths, and only then the run directory.
    build_run_command(reviewer, repo, Path("/"), model, effort, session_id or "",
                      untrusted=[str(repo)], fast=fast)
    kind_ref = parse_target(target) if target else None
    brief_data = _read_brief(brief)
    brief_text = brief_data.decode("utf-8")
    mode_line = _MODE_RE.search(brief_text)
    mode = mode_line.group(1) if mode_line else "unspecified"
    additions, gaps = reviewer_brief_additions(brief_text)
    brief_data += additions.encode("utf-8")
    for gap in gaps:
        print("cross-review: review gap: %s" % gap, file=sys.stderr)
    extra = {"value_source": {key: "given" if given[key] else "default"
                              for key in ("model", "effort")}}
    if context:
        extra["host_context"] = context
    if mode_line and not _METHOD_RE.search(brief_text):
        extra["review_skill"] = SIBLING_SKILL
    elif mode_line:
        named = _METHOD_NAME_RE.search(brief_text)
        if named:
            extra["review_method"] = " ".join(part for part in named.groups() if part)
    if excludes:
        extra["excludes"] = excludes
    material_paths = [str(item) for item in materials or ()]
    if drop_materials and material_paths:
        raise CrossReviewError(EXIT_INVALID_INPUT, "--no-material cannot be combined with --material")
    inherited = False
    if not material_paths and previous_meta is not None and not drop_materials:
        material_paths = _previous_materials(previous_meta)
        inherited = bool(material_paths)
    try:
        material_list = compute_materials(material_paths)
    except CrossReviewError as exc:
        if not inherited or "review gap" in exc.message:
            raise
        raise CrossReviewError(exc.code, "%s (inherited from the previous round: pass --material "
                                         "FILE for a new one or --no-material to drop it)"
                               % exc.message) from exc
    if material_list:
        extra["materials"] = material_list
    if kind_ref is not None:
        info = compute_target(repo, *kind_ref, excludes=excludes)
        try:
            _screen_target(repo, info)
        except (OSError, RuntimeError) as exc:
            raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: unreadable selected file") from exc
        warning = range_base_warning(repo, info)
        if warning and not allow_diverged_base:
            raise CrossReviewError(EXIT_INVALID_INPUT, warning)
        if warning:
            print("cross-review: %s" % warning, file=sys.stderr)
        brief_data += format_target(repo, info).encode("utf-8")
        extra["target"] = {key: value for key, value in info.items()
                           if key not in ("files", "excluded", "untracked_sha256",
                                          "host_excludes", "host_excluded_sha256")}
        extra["target"]["ref"] = kind_ref[1]
        fingerprinted = dict(info)
        if material_list:
            fingerprinted["materials"] = material_list
        extra["target"]["fingerprint"] = hashlib.sha256(
            json.dumps(fingerprinted, sort_keys=True).encode("utf-8")).hexdigest()
    elif excludes:
        brief_data += ("\n## Excluded by the host (added by the cross-review runner)\n\n"
                       "Do not read these paths; each is a coverage gap: %s\n"
                       % ", ".join(excludes)).encode("utf-8")
    document_paths = dict(_previous_documents(previous_meta or {}))
    document_paths.update({kind: path for kind, path in (documents or {}).items() if path})
    if document_paths:
        extra["documents"] = compute_documents(document_paths)
        brief_data += format_documents(extra["documents"]).encode("utf-8")
    if material_list:
        brief_data += format_materials(material_list).encode("utf-8")
    if followup is not None:
        try:
            review = _read_private_file(followup / "review.md", 1 << 24).decode("utf-8")
        except (OSError, ValueError) as exc:
            raise CrossReviewError(EXIT_INVALID_INPUT,
                                   "cannot read the previous review.md: %s" % exc)
        _screen(review.encode("utf-8"), "previous reviewer output")
        if not review.strip():
            raise CrossReviewError(EXIT_INVALID_INPUT, "the previous review.md is empty")
        previous_ids = list(dict.fromkeys(item["id"] for item in read_findings(review)))
        previous_mode = _run_mode(followup, previous_meta)
        verdicts = read_verdicts(review, previous_mode if previous_mode in VERDICT_AXES
                                 else "implementation")
        # No finding to decide on: PASS alone needs no file, an UNASSESSED gap needs its text.
        values = set() if previous_ids else set(verdicts.values())
        clean = values == {"PASS"}
        unassessed = "UNASSESSED" in values and values <= {"PASS", "UNASSESSED"}
        if dispositions is None:
            if not clean:
                raise CrossReviewError(
                    EXIT_INVALID_INPUT, "--followup needs --dispositions unless every verdict of "
                    "the previous review is PASS and it has no findings%s"
                    % ("; it has: %s" % ", ".join(previous_ids) if previous_ids else
                       "; it has no findings but an UNASSESSED verdict: say in the file, "
                       "without rows, what changed about it" if unassessed else ""))
            disposition_text = "none: the previous round had no findings"
        else:
            disposition_text = _read_brief(dispositions, "dispositions").decode("utf-8")
            if not disposition_text.strip():
                raise CrossReviewError(EXIT_INVALID_INPUT, "the dispositions file is empty")
            for warning in validate_dispositions(disposition_text, previous_ids, clean,
                                                 unassessed):
                print("cross-review: %s" % warning, file=sys.stderr)
        streak = loop_streak(previous_meta, review, disposition_text)
        extra["loop"] = {"round": round_no, "streak": streak}
        for path, count in sorted(streak.items()):
            print("cross-review: round %d of %d: accepted Critical or Important findings "
                  "in %s %d round%s in a row"
                  % (round_no, MAX_ROUNDS, path, count, "" if count == 1 else "s"),
                  file=sys.stderr)
        looping = sorted(path for path, count in streak.items() if count >= 2)
        if looping and not continue_after_loop:
            raise CrossReviewError(
                EXIT_INVALID_INPUT,
                "review going in circles: accepted Critical or Important findings in %s "
                "two rounds in a row; stop and propose a design decision (narrow the input, "
                "move it to a separate issue, document the limit), or pass "
                "--continue-after-loop when the owner or a requested round count allows "
                "round %d" % (", ".join(looping), round_no))
        brief_data += FOLLOWUP_SECTION.format(
            round=round_no, previous_round=round_no - 1, review=review.rstrip("\n"),
            dispositions=disposition_text.rstrip("\n")).encode("utf-8")
        extra["followup_of"] = str(followup)
        if ((extra.get("target") or extra.get("documents") or extra.get("materials"))
                and extra.get("target") == previous_meta.get("target")
                and extra.get("documents") == previous_meta.get("documents")
                and extra.get("materials") == previous_meta.get("materials")):
            # The runner cannot read verdicts; the host decides whether the round is worth it.
            print("cross-review: target and documents unchanged since round %d"
                  % (round_no - 1), file=sys.stderr)
    _screen(brief_data)
    _require_cli(reviewer)
    untrusted = codex_untrusted_paths(repo) if reviewer == "codex" else None
    build_run_command(reviewer, repo, Path("/"), model, effort, session_id or "",
                      untrusted=untrusted, fast=fast)
    run_dir = _execute(
        reviewer, repo, model, effort, brief_data, env,
        lambda run_dir: build_run_command(reviewer, repo, run_dir, model, effort, session_id,
                                          untrusted=untrusted, fast=fast, env=env),
        session_id, extra, pass_env=pass_env, round_no=round_no, rounds_run=followup,
        mode=mode, fast=fast)
    _write_summary(run_dir, mode, _used_skill(extra))
    _say(reviewer, repo, round_no, run_dir, "end",
         _result_status(run_dir, mode) + " Передаю результат автору.", env)
    if extra.get("review_skill") or reviewer == "agy":
        # Exit 0 only means a non-empty answer; name what the host must ask for in a resume.
        try:
            lacking = missing_result_fields((run_dir / "review.md").read_text("utf-8", "replace"),
                                            mode if mode in VERDICT_AXES else "implementation")
        except OSError:
            lacking = []
        if lacking:
            print("cross-review: result lacks %s" % ", ".join(lacking), file=sys.stderr)
    return run_dir


def resume_review(run_dir: Path, prompt: str, env: Mapping[str, str],
                  pass_env=(), host_context=None) -> Path:
    """Send a follow-up to the session of a previous run; return the new run directory.

    Reviewer, repo, model, and effort come from the validated run.log header and the
    session from session.txt. The previous run directory is only read.
    """
    ensure_not_nested(env)
    pass_env = validate_pass_env(pass_env)
    if not isinstance(prompt, str) or not prompt.strip():
        raise CrossReviewError(EXIT_INVALID_INPUT, "prompt must be non-empty")
    previous = Path(run_dir).absolute()
    meta, session = _load_previous_run(previous)
    context = _host_context(meta["repo"], meta, host_context)
    _screen(prompt.encode("utf-8"), "resume prompt")
    for artifact in ("brief.md", "review.md"):
        try:
            _screen(_read_private_file(previous / artifact, 1 << 24), "prior " + artifact)
        except (OSError, ValueError):
            raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: cannot screen prior artifact")
    try:
        compute_documents(_previous_documents(meta))
        compute_materials(_previous_materials(meta))
        excludes = _previous_excludes(meta)
        if "target" in meta:
            target = meta["target"]
            if (not isinstance(target, dict) or target.get("kind") not in TARGET_KINDS
                    or "ref" not in target or (target["ref"] is not None
                                              and not isinstance(target["ref"], str))):
                raise ValueError("invalid target")
            tokens = [target["kind"]]
            if target["ref"] is not None:
                tokens.append(target["ref"])
            kind, ref = parse_target(tokens)
            _screen_target(Path(meta["repo"]), compute_target(Path(meta["repo"]), kind, ref, excludes))
    except (CrossReviewError, OSError, RuntimeError, ValueError) as exc:
        raise CrossReviewError(EXIT_INVALID_INPUT, "review gap: cannot recheck prior inputs") from exc
    reviewer, model, effort = meta["reviewer"], meta["model"], meta["effort"]
    repo = Path(meta["repo"])
    fast = meta.get("speed") == "fast"
    if reviewer == "codex" and _ends_spoken(previous):
        raise CrossReviewError(EXIT_NO_SESSION, "cannot resume %s: its answer ends with a spoken "
                               "summary the session would repeat; start a fresh run" % previous)
    mode = _run_mode(previous, meta)
    review_skill = _used_skill(meta)
    try:
        build_resume_command(reviewer, repo, Path("/"), model, effort, session,
                             untrusted=[str(repo.resolve())], fast=fast)
    except CrossReviewError as exc:
        raise CrossReviewError(EXIT_NO_SESSION, "cannot resume %s: %s" % (previous, exc.message))
    brief_data = _follow_up_brief(prompt).encode("utf-8")
    _screen(brief_data)
    _require_cli(reviewer)
    untrusted = codex_untrusted_paths(repo) if reviewer == "codex" else None
    build_resume_command(reviewer, repo, Path("/"), model, effort, session,
                         untrusted=untrusted, fast=fast)
    # A followup round may start from this run, so it keeps what such a round takes over.
    kept = {key: meta[key] for key in ("value_source", "excludes", "review_skill", "review_method",
                                            "documents", "materials", "target")
            if meta.get(key)}
    if context:
        kept["host_context"] = context
    run_dir = _execute(
        reviewer, repo, model, effort, brief_data, env,
        lambda new_dir: build_resume_command(reviewer, repo, new_dir, model, effort, session,
                                             untrusted=untrusted, fast=fast, env=env),
        session, dict({"resumed_from": str(previous), "resume_inputs_saved": True}, **kept),
        previous_run=previous,
        pass_env=pass_env, round_no=meta.get("round") or 1, rounds_run=previous,
        mode=mode, fast=fast)
    _write_summary(run_dir, mode, review_skill, answer=True)
    _say(reviewer, repo, meta.get("round") or 1, run_dir, "end",
         "Відповідь готова. Передаю результат автору.", env)
    return run_dir


# The session id variable of each host that has one.
_HOST_SESSIONS = {"claude-code": "CLAUDE_CODE_SESSION_ID", "codex": "CODEX_THREAD_ID"}


def say_decisions(run_dir: Path, accepted: int, rejected: int, fixed: int,
                  env: Mapping[str, str], host: Optional[str] = None) -> None:
    """Speak what the author decided about the findings of a round, in the author's own voice.
    host is the agent that decided; without it the only session id in the environment tells,
    and with none or both (one agent started from the other) the status goes out as Codex."""
    ensure_not_nested(env)
    if min(accepted, rejected, fixed) < 0:
        raise CrossReviewError(EXIT_INVALID_INPUT, "the numbers of findings cannot be negative")
    run_dir = Path(run_dir).absolute()
    meta = _load_run_header(run_dir, EXIT_INVALID_INPUT, "speak about")
    if host is None:
        named = [name for name, variable in _HOST_SESSIONS.items() if env.get(variable)]
        host = named[0] if len(named) == 1 else "codex"
    # The host's session id gives this status the voice of the host's own summaries.
    voice = env.get(_HOST_SESSIONS.get(host, ""))
    text = "Автор, cross-review, раунд %d. %s" % (
        meta.get("round") or 1, voice_status.decided(accepted, rejected, fixed))
    sent = voice_status.speak(text, host, voice or "cross-review:author:%s" % meta["repo"],
                              "%s:decisions:%d:%d:%d" % (run_dir, accepted, rejected, fixed), env)
    print("cross-review: voice: %s" % (text if sent else "no status was spoken"),
          file=sys.stderr)


def _ends_spoken(run_dir: Path) -> bool:
    try:
        return bool(voice_status.split_tail(
            _read_private_file(run_dir / "review.md", 1 << 24).decode("utf-8", "replace"))[1])
    except (OSError, ValueError):
        return False


def _used_skill(meta: Mapping) -> Optional[str]:
    """The review skill of a run header for the Used line: the installed one, or the name and
    the version the brief gave on its Review method line."""
    if meta.get("review_skill") == SIBLING_SKILL:
        return SIBLING_SKILL
    method = meta.get("review_method")
    return method if isinstance(method, str) and re.fullmatch(_METHOD_NAME, method) else None


def _run_mode(run_dir: Path, meta: Mapping) -> str:
    """The review mode of a previous run. Headers before 0.0.126 always say unspecified, so
    the mode line of that run's brief.md decides; the brief of a resume holds only its
    question, so the run it continues is read instead."""
    seen = set()
    while str(run_dir) not in seen:
        seen.add(str(run_dir))
        if meta.get("mode") in VERDICT_AXES:
            return meta["mode"]
        try:
            brief = _read_private_file(run_dir / "brief.md", 1 << 26).decode("utf-8")
            origin = meta.get("resumed_from")
            if not isinstance(origin, str) or not os.path.isabs(origin):
                match = _MODE_RE.search(brief)
                return match.group(1) if match else "unspecified"
            run_dir = Path(origin)
            meta = _load_run_header(run_dir)
        except (OSError, ValueError, CrossReviewError):
            break
    return "unspecified"


def _write_summary(run_dir: Path, mode: str, review_skill: Optional[str],
                   answer: bool = False) -> None:
    """Write summary.md for the host to show; a failure never changes the review outcome."""
    try:
        review = (run_dir / "review.md").read_text("utf-8", "replace")
        usage = _read_usage(run_dir)
        text = (render_summary(review, mode, usage, review_skill, run_dir / "review.md", answer)
                if mode in VERDICT_AXES else used_line(usage, review_skill) + "\n")
        fd = _create_private_file(run_dir / SUMMARY_FILE)
        try:
            os.write(fd, text.encode("utf-8"))
        finally:
            os.close(fd)
    except Exception as exc:
        print("cross-review: summary not written: %s" % exc, file=sys.stderr)


def _print_run(run_dir: Path) -> None:
    print("run_dir: %s" % run_dir)
    for name in ARTIFACTS:
        print("%s: %s" % (name, run_dir / name))
    usage = _read_usage(run_dir)
    if usage is not None:
        print("%s: %s" % (USAGE_FILE, run_dir / USAGE_FILE))
    try:
        summary = _read_private_file(run_dir / SUMMARY_FILE, 1 << 20).decode("utf-8")
        print("%s: %s" % (SUMMARY_FILE, run_dir / SUMMARY_FILE))
    except (OSError, ValueError):
        # A failed run has no summary; name what it cost all the same.
        try:
            summary = used_line(usage, None) if usage is not None else "usage: unknown"
        except Exception:
            summary = "usage: unknown"
    try:
        print("\n" + summary.rstrip("\n"))
    except UnicodeEncodeError:  # a stdout without UTF-8; summary.md holds the exact text
        print(summary.rstrip("\n").encode("ascii", "replace").decode("ascii"))
    sys.stdout.flush()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CrossReviewError(EXIT_INVALID_INPUT, message)


def main(argv=None) -> int:
    env = os.environ
    # SIGTERM stops the reviewer and keeps partial artifacts, like Ctrl-C.
    try:
        previous_sigterm = signal.signal(signal.SIGTERM, _raise_terminated)
    except ValueError:  # not the main thread; keep the default handler
        return _main(argv, env)
    try:
        return _main(argv, env)
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)


def _main(argv, env) -> int:
    try:
        # The loop guard runs before argument parsing, CLI lookup, metadata, and run-dir.
        ensure_not_nested(env)
        parser = _Parser(prog="cross_review.py")
        sub = parser.add_subparsers(dest="command", required=True)
        run = sub.add_parser("run", help="start a fresh review")
        # --reviewer and the values of _LEGACY_AGENTS are former names.
        run.add_argument("-a", "--agent", "--reviewer", dest="agent",
                         choices=sorted(set(REVIEWERS) | set(_LEGACY_AGENTS)))
        run.add_argument("--repo", required=True, type=Path)
        run.add_argument("--brief", required=True, type=Path)
        run.add_argument("-m", "--model")
        run.add_argument("-e", "--effort", choices=EFFORTS)
        run.add_argument("--fast", action="store_true",
                         help="the fast service tier of the Codex reviewer")
        run.add_argument("--no-fast", dest="fast", action="store_false",
                         help="a --followup round drops the fast tier of the previous round")
        run.set_defaults(fast=None)
        run.add_argument("--exclude", action="append", default=[], metavar="PATH")
        run.add_argument("--target", nargs="+", metavar="KIND")
        run.add_argument("--followup", type=Path, metavar="PREVIOUS_RUN_DIR")
        run.add_argument("--dispositions", type=Path)
        run.add_argument("--spec", metavar="PATH")
        run.add_argument("--plan", metavar="PATH")
        run.add_argument("--material", action="append", default=[], metavar="FILE")
        run.add_argument("--no-material", action="store_true",
                         help="a --followup round drops the materials of the previous round")
        run.add_argument("--continue-after-loop", action="store_true")
        run.add_argument("--allow-diverged-base", action="store_true",
                         help="review a range whose base is not an ancestor of its head")
        run.add_argument("--pass-env", action="append", default=[], metavar="NAME")
        resume = sub.add_parser("resume", help="ask a follow-up in the same session")
        resume.add_argument("--run-dir", required=True, type=Path)
        resume.add_argument("--prompt", required=True)
        resume.add_argument("--pass-env", action="append", default=[], metavar="NAME")
        for command in (run, resume):
            command.add_argument("--host-context", type=Path)
        voice = sub.add_parser("voice", help="speak the author's decisions about a round")
        voice.add_argument("--run-dir", required=True, type=Path)
        voice.add_argument("--host", choices=("claude-code", "codex", "pi"),
                           help="the agent that decided")
        for name in ("accepted", "rejected", "fixed"):
            voice.add_argument("--" + name, type=int, default=0, metavar="N")
        args = parser.parse_args(argv)
        if args.command == "voice":
            say_decisions(args.run_dir, args.accepted, args.rejected, args.fixed, env,
                          args.host)
            return EXIT_OK
        if args.command == "run":
            run_dir = run_review(_LEGACY_AGENTS.get(args.agent, args.agent), args.repo, args.brief, args.model,
                                 args.effort, env, target=args.target,
                                 followup=args.followup, dispositions=args.dispositions,
                                 pass_env=args.pass_env,
                                 documents={"spec": args.spec, "plan": args.plan},
                                 materials=args.material,
                                 continue_after_loop=args.continue_after_loop,
                                 drop_materials=args.no_material, fast=args.fast,
                                 excludes=args.exclude, host_context=args.host_context,
                                 allow_diverged_base=args.allow_diverged_base)
        else:
            run_dir = resume_review(args.run_dir, args.prompt, env, pass_env=args.pass_env,
                                    host_context=args.host_context)
    except CrossReviewError as exc:
        if exc.run_dir is not None:
            _print_run(exc.run_dir)
        print("cross-review: %s" % exc.message, file=sys.stderr)
        return exc.code
    except OSError as exc:
        # Backstop: no traceback for unexpected runtime I/O failures.
        print("cross-review: runtime error: %s" % exc, file=sys.stderr)
        return EXIT_REVIEWER_FAILED
    except (KeyboardInterrupt, _Terminated):
        print("cross-review: interrupted", file=sys.stderr)
        return EXIT_INTERRUPTED
    _print_run(run_dir)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
