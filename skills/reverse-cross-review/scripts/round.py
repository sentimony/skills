"""Prepare isolated review worktrees and validate local delegation artifacts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile


WRITERS = {"A": "codex", "B": "claude-code"}
CANDIDATES = tuple(WRITERS)
REVIEWER = "antigravity"
WORKTREES = (*CANDIDATES, "review")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ARTIFACT_LIMIT = 1024 * 1024


class Unavailable(ValueError):
    pass


def git(repo, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    command = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
               "-C", str(repo), *args]
    result = subprocess.run(command, capture_output=True, env=env)
    if result.returncode:
        raise ValueError(f"Git {args[0]} failed (exit {result.returncode}); check it locally")
    return result.stdout


def check_base(repo, base):
    if not COMMIT.fullmatch(base):
        raise ValueError("base must be a full Git commit ID")
    if git(repo, "rev-parse", "--show-toplevel").rstrip(b"\n") != os.fsencode(repo):
        raise ValueError("the host path must be the Git worktree root")
    if git(repo, "rev-parse", "HEAD").strip() != base.encode("ascii"):
        raise ValueError("host HEAD differs from the pinned base")
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
                   "rebase-apply", "sequencer", "BISECT_START"):
        path = git(repo, "rev-parse", "--path-format=absolute", "--git-path", marker)
        if Path(os.fsdecode(path.rstrip(b"\n"))).exists():
            raise ValueError(f"host Git operation is in progress ({marker})")
    if git(repo, "config", "--type=bool", "--default=false", "--get",
           "core.sparseCheckout").strip() == b"true":
        raise ValueError("sparse checkout is outside the supported patch boundary")
    if any(entry.startswith(b"S ") or entry[:1].islower()
           for entry in git(repo, "ls-files", "-v", "-z").split(b"\0")):
        raise ValueError("host index has sparse or assume-unchanged entries")
    if git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all",
           "--ignore-submodules=none"):
        raise ValueError("host checkout must be clean")


def check_transport(transport):
    if not transport.is_file():
        raise Unavailable("select a trusted local delegation entrypoint with --patch-base")
    try:
        result = subprocess.run([sys.executable, str(transport), "run", "--help"],
                                capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unavailable("could not verify delegation entrypoint support") from exc
    if result.returncode or not re.search(rb"(?m)^\s+--patch-base\s+\S+", result.stdout):
        raise Unavailable("the selected delegation entrypoint lacks --patch-base")


def private_directory(path):
    path = path.resolve(strict=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700 or info.st_uid != os.getuid():
        raise ValueError("use a private directory owned by the host (mode 0700)")
    return path


def private_bytes(root, path):
    if not path.is_absolute() or not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("artifact path is outside its private root")
    for parent in path.parents:
        if not parent.is_relative_to(root):
            break
        if parent.is_symlink():
            raise ValueError("artifact path traverses a symlink")
        private_directory(parent)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_uid != os.getuid() or info.st_nlink != 1):
            raise ValueError("artifact must be a private regular file (mode 0600)")
        data = stream.read(ARTIFACT_LIMIT + 1)
    if len(data) > ARTIFACT_LIMIT:
        raise ValueError("artifact exceeds the 1 MiB local intake limit")
    return data


def write_private(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(data)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git_path(repo, *args):
    return Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", *args).removesuffix(b"\n")))


def file_fingerprint(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("expected regular Git metadata file")
    return [stat.S_IMODE(info.st_mode), digest(path.read_bytes())]


def hook_fingerprints(directory):
    if directory.is_symlink():
        raise ValueError("expected a regular Git hooks directory")
    if not directory.exists():
        return {}
    fingerprints = {}
    for hook in sorted(directory.iterdir()):
        if hook.is_symlink():
            fingerprints[hook.name] = ["symlink", digest(os.fsencode(os.readlink(hook)))]
        elif hook.is_file():
            fingerprints[hook.name] = file_fingerprint(hook)
        elif hook.is_dir():
            # Git executes hook files directly from this directory.
            fingerprints[hook.name] = ["directory"]
        else:
            raise ValueError("unexpected file type in Git hooks directory")
    return fingerprints


def worktree_listing(repo):
    return git(repo, "worktree", "list", "--porcelain", "-z")


def effective_git_identity(repo, workspaces):
    refs = git(repo, "show-ref", "--head").splitlines()
    local_refs = []
    for line in refs:
        ref = line.partition(b" ")[2]
        if ref != b"refs/stash" and not ref.startswith(b"refs/remotes/"):
            local_refs.append(line)
    selected = {b"worktree " + os.fsencode(tree) for tree in workspaces}
    registrations = [record for record in worktree_listing(repo).split(b"\0\0")
                     if record.partition(b"\0")[0] in selected]
    return {
        "refs": digest(b"\n".join(local_refs)),
        "worktrees": digest(b"\0\0".join(sorted(registrations))),
        "config": {str(tree): digest(git(tree, "config", "--null", "--list", "--includes"))
                   for tree in workspaces},
    }


def metadata_snapshot(repo, root):
    workspaces = [repo, *(root / label for label in WORKTREES)]
    common = git_path(repo, "--git-common-dir")
    git_dirs = {str(tree): git_path(tree, "--absolute-git-dir") for tree in workspaces}
    paths = {common / "config"}
    for tree in workspaces:
        paths.add(git_dirs[str(tree)] / "config.worktree")
        if not (tree / ".git").is_dir():
            paths.add(tree / ".git")
    return {
        "files": {str(path): file_fingerprint(path) for path in sorted(paths)},
        "hooks": {"path": str(common / "hooks"), "entries": hook_fingerprints(common / "hooks")},
        "git_dirs": {tree: str(path) for tree, path in git_dirs.items()},
        "identity": effective_git_identity(repo, workspaces),
    }


def check_round_metadata(plan):
    metadata = plan["metadata"]
    # Check raw metadata before asking Git to read the effective configuration or status.
    for path, expected in metadata["files"].items():
        if file_fingerprint(Path(path)) != expected:
            raise ValueError("shared or worktree-local Git metadata changed during the round")
    hooks = metadata["hooks"]
    if hook_fingerprints(Path(hooks["path"])) != hooks["entries"]:
        raise ValueError("Git hooks changed during the round")
    repo = Path(plan["repo"])
    workspaces = [Path(tree) for tree in metadata["git_dirs"]]
    current = effective_git_identity(repo, workspaces)
    for field, reason in (
        ("config", "effective Git configuration changed during the round"),
        ("refs", "host HEAD or shared Git refs changed during the round"),
        ("worktrees", "host or round worktree registration changed"),
    ):
        if current[field] != metadata["identity"][field]:
            raise ValueError(reason)


class PreparationFailed(ValueError):
    def __init__(self, cause, state, retained):
        super().__init__(str(cause) if type(cause) is ValueError else type(cause).__name__)
        self.state = state
        self.retained = retained


def remove_worktrees(repo, root, labels, git_dirs=None):
    try:
        records = worktree_listing(repo).split(b"\0")
    except (OSError, ValueError):
        return [str(root / label) for label in labels]
    retained = []
    for label in labels:
        worktree = root / label
        try:
            if b"worktree " + os.fsencode(worktree) in records:
                if (git_dirs is not None
                        and (worktree.is_symlink()
                             or git_path(worktree, "--absolute-git-dir") != Path(git_dirs[str(worktree)]))):
                    raise ValueError("worktree path no longer resolves to its assigned Git directory")
                git(repo, "worktree", "remove", "--force", "--", str(worktree))
            elif worktree.exists() or worktree.is_symlink():
                raise ValueError("unexpected path remains where a worktree was created")
        except (OSError, ValueError):
            retained.append(str(worktree))
    return retained


def prepare(repo, base, parent, transport, reviewer, writers):
    if "antigravity" in writers or reviewer in WRITERS.values():
        raise Unavailable("that distinct reviewer pairing would require Antigravity as a writer")
    if writers != tuple(WRITERS.values()) or reviewer != REVIEWER:
        raise Unavailable("supported pairing is Codex and Claude Code writers with Antigravity review")
    check_transport(transport)
    check_base(repo, base)
    parent = private_directory(parent)
    # Check every linked checkout, including the primary checkout when the host is linked.
    records = worktree_listing(repo).split(b"\0")
    roots = (Path(os.fsdecode(record[len(b"worktree "):])).resolve() for record in records
             if record.startswith(b"worktree "))
    if any(parent.is_relative_to(root) for root in roots):
        raise ValueError("round state must be outside every checkout of this repository")
    root = Path(tempfile.mkdtemp(prefix="reverse-review-", dir=parent))
    plan = {"repo": str(repo), "base": base}
    attempted = []
    try:
        for label in WORKTREES:
            attempted.append(label)
            git(repo, "worktree", "add", "--detach", "--", str(root / label), base)
        plan["metadata"] = metadata_snapshot(repo, root)
        check_base(repo, base)
        write_private(root / "round.json", json.dumps(plan).encode("utf-8"))
    except (OSError, ValueError) as exc:
        retained = remove_worktrees(repo, root, list(reversed(attempted)))
        if not retained:
            try:
                (root / "round.json").unlink(missing_ok=True)
                root.rmdir()
            except OSError:
                retained.append(str(root))
        raise PreparationFailed(exc, root, retained) from exc
    return {"state": str(root), "base": base, "worktrees": {
        label: str(root / label) for label in WORKTREES
    }}


def recipient(dispatch, family, role, profiles, identity):
    if dispatch.get("schema_version") != 1:
        raise ValueError("unexpected dispatch schema")
    if dispatch.get("status"):
        stop_status(dispatch["status"])
    items = dispatch.get("results")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise ValueError("expected exactly one transport recipient")
    item = items[0]
    if item.get("status") != "COMPLETED":
        stop_status(item.get("status"))
    if item.get("family") != family:
        raise ValueError("dispatch recipient differs from the selected family")
    if (item.get("role") != role or item.get("profile") not in profiles
            or dispatch.get("target_identity") != identity):
        raise ValueError("dispatch role, profile or target differs from the host request")
    return item


class DispatchStopped(ValueError):
    def __init__(self, status):
        self.status = status


def stop_status(status):
    if status not in ("CONSULTATION_REQUIRED", "USER_INPUT_REQUIRED", "BLOCKED",
                      "FAILED", "UNAVAILABLE", "CANCELLED"):
        raise ValueError("unknown dispatch status")
    raise DispatchStopped(status)


def load_object(data):
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def proposal(root, label, dispatch_path, artifact_root):
    plan = load_object(private_bytes(root, root / "round.json"))
    identity = {"base": plan["base"], "round": root.name, "slot": label}
    item = recipient(load_object(private_bytes(root, dispatch_path)), WRITERS[label],
                     "execution", ("no-network", "full"), identity)
    check_round_metadata(plan)
    metadata = item.get("patch")
    artifacts = item.get("artifacts")
    if (not isinstance(metadata, dict) or metadata.get("base") != plan["base"]
            or not isinstance(artifacts, dict) or not isinstance(artifacts.get("patch"), str)):
        raise ValueError("completed writer lacks the captured patch at the pinned base")
    path = Path(artifacts["patch"])
    if (not path.is_absolute() or ".." in path.parts or path.name != "changes.patch"
            or path.parent.parent.resolve() != artifact_root):
        raise ValueError("captured patch must be inside its transport run directory")
    # Canonicalize only the supplied artifact root. The run directory and file
    # must still pass the symlink and permissions checks under that root.
    patch = private_bytes(artifact_root, artifact_root / path.parent.name / path.name)
    patch_digest = digest(patch)
    if metadata.get("sha256") != patch_digest:
        raise ValueError("captured patch digest mismatch")
    if not isinstance(item.get("output"), str) or not item["output"].strip():
        raise ValueError("completed writer lacks its check report")
    check_base(root / "review", plan["base"])
    if patch:
        with tempfile.TemporaryDirectory(dir=root) as scratch:
            candidate = Path(scratch) / "candidate.patch"
            write_private(candidate, patch)
            git(root / "review", "apply", "--check", "--", str(candidate))
    output = root / f"{label}.patch"
    write_private(output, patch)
    write_private(root / f"{label}.sha256", patch_digest.encode("ascii"))
    return {"patch": str(output), "sha256": patch_digest, "empty": not patch}


def completed_review(root, dispatch_path):
    plan = load_object(private_bytes(root, root / "round.json"))
    identity = {"base": plan["base"], "round": root.name, "slot": "review"}
    item = recipient(load_object(private_bytes(root, dispatch_path)), REVIEWER, "review",
                     ("read-only",), identity)
    check_round_metadata(plan)
    check_base(root / "review", plan["base"])
    if not isinstance(item.get("output"), str):
        raise ValueError("review answer is missing")
    report = load_object(item["output"])
    fingerprints = {}
    for label in WRITERS:
        fingerprints[label] = digest(private_bytes(root, root / f"{label}.patch"))
        if fingerprints[label].encode("ascii") != private_bytes(root, root / f"{label}.sha256"):
            raise ValueError("proposal changed after capture intake")
    if report.get("base") != plan["base"] or report.get("patches") != fingerprints:
        raise ValueError("review answer does not cover this proposal pair")
    verdicts = report.get("verdicts")
    if (not isinstance(verdicts, dict) or set(verdicts) != set(WRITERS)
            or any(value not in ("PASS", "FINDINGS", "UNASSESSED") for value in verdicts.values())):
        raise ValueError("review needs one valid verdict per candidate")
    findings = report.get("findings")
    if not isinstance(findings, list):
        raise ValueError("review findings must be a list")
    ids = set()
    for finding in findings:
        if (not isinstance(finding, dict) or finding.get("candidate") not in CANDIDATES
                or finding.get("severity") not in ("Critical", "Important", "Minor", "Suggestion")
                or not all(isinstance(finding.get(field), str) and finding[field].strip()
                           for field in ("id", "location", "evidence"))
                or finding["id"] in ids):
            raise ValueError("review findings need unique IDs, candidates, severities and evidence")
        ids.add(finding["id"])
    affected = {finding["candidate"] for finding in findings if finding["severity"] != "Suggestion"}
    if any((label in affected) != (verdict == "FINDINGS")
           for label, verdict in verdicts.items() if verdict != "UNASSESSED"):
        raise ValueError("review verdicts disagree with the findings")
    if (report.get("selection") not in ("A", "B", "parts", "reject")
            or not all(isinstance(report.get(field), str) and report[field].strip()
                       for field in ("coverage", "rationale"))):
        raise ValueError("review needs coverage, rationale and an A/B/parts/reject recommendation")
    if report["selection"] == "parts":
        parts = report.get("parts")
        if (not isinstance(parts, list) or not parts
                or any(not isinstance(part, dict) or part.get("candidate") not in CANDIDATES
                       or not all(isinstance(part.get(key), str) and part[key].strip()
                                  for key in ("path", "hunk")) for part in parts)):
            raise ValueError("parts recommendation needs candidate, path and hunk for each part")
    assessment_complete = "UNASSESSED" not in verdicts.values()
    return {"status": "READY_FOR_INTAKE", "selection": report["selection"],
            "verdicts": verdicts, "findings": len(findings), "assessment_complete": assessment_complete}


def cleanup(root):
    plan = load_object(private_bytes(root, root / "round.json"))
    repo = Path(plan["repo"])
    # Worktree registrations can already have disappeared on a repeat cleanup.
    for path, expected in plan["metadata"]["files"].items():
        filename = Path(path)
        if (filename.name in ("config", "config.worktree") and filename.parent.is_dir()
                and file_fingerprint(filename) != expected):
            raise ValueError("Git configuration changed; retain the round for inspection")
    retained = remove_worktrees(repo, root, WORKTREES, plan["metadata"]["git_dirs"])
    if retained:
        raise PreparationFailed(ValueError("unable to remove every assigned worktree"), root, retained)
    return {"worktrees_removed": True, "state": str(root)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("prepare")
    start.add_argument("--repo", type=Path, required=True)
    start.add_argument("--base", required=True)
    start.add_argument("--state-parent", type=Path, required=True)
    start.add_argument("--transport", type=Path, required=True)
    start.add_argument("--reviewer", default=REVIEWER)
    start.add_argument("--writers", nargs=2, default=tuple(WRITERS.values()))
    for name in ("proposal", "review", "cleanup"):
        command = commands.add_parser(name)
        command.add_argument("--state", type=Path, required=True)
        if name != "cleanup":
            command.add_argument("--dispatch", type=Path, required=True)
        if name == "proposal":
            command.add_argument("--candidate", choices=WRITERS, required=True)
            command.add_argument("--artifact-root", type=Path, required=True)
        if name == "cleanup":
            command.add_argument("--delegates-stopped", action="store_true", required=True)
    check = commands.add_parser("check-base")
    check.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.repo.resolve(), args.base, args.state_parent,
                             args.transport.resolve(), args.reviewer, tuple(args.writers))
        elif args.command == "check-base":
            root = private_directory(args.state)
            plan = load_object(private_bytes(root, root / "round.json"))
            check_round_metadata(plan)
            check_base(Path(plan["repo"]), plan["base"])
            result = {"base": plan["base"], "clean": True}
        else:
            root = private_directory(args.state)
            if args.command == "proposal":
                result = proposal(root, args.candidate, args.dispatch,
                                  private_directory(args.artifact_root))
            elif args.command == "review":
                result = completed_review(root, args.dispatch)
            else:
                result = cleanup(root)
    except DispatchStopped as exc:
        print(json.dumps({"status": exc.status, "reason": "Inspect the private dispatch record locally"}))
        return 2
    except Unavailable as exc:
        print(json.dumps({"status": "UNAVAILABLE", "reason": str(exc)}))
        return 2
    except PreparationFailed as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc), "retained": exc.retained,
                          "state": str(exc.state) if exc.retained else None}))
        return 2
    except (OSError, ValueError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps({"status": "BLOCKED", "reason": reason}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
