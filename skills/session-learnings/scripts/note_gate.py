"""Check inert drafts and install one exact, host-approved note at a time."""
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

spec = importlib.util.spec_from_file_location("excerpt_mask", Path(__file__).resolve().with_name("excerpt_mask.py"))
mask = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mask)


def require(condition):
    if not condition:
        raise ValueError("unsafe or stale note")


def regular(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1)
    return path.read_bytes()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def inspect_note(folder, name):
    require(re.fullmatch(r"[a-f0-9]{32}\.json", name))
    drafts = folder / "drafts"
    require(drafts.is_dir() and not drafts.is_symlink())
    raw = regular(drafts / name)
    note = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    required = {"run", "rule", "target", "source", "quote", "rung", "confidence", "check"}
    require(isinstance(note, dict) and required <= note.keys() <= required | {"supersedes", "conflict"})
    for value in note.values():
        require(isinstance(value, str) and value and value == value.strip())
        require(all(c.isprintable() for c in value))
        require(mask.redact(value) == value == mask.redact(value, shell=True))
    require(re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d - [A-Za-z0-9 _.-]+", note["run"]))
    require(note["confidence"] in ("high", "medium"))
    for key in ("rule", "target", "supersedes", "conflict"):
        require("@" not in note.get(key, ""))
    block = "- " + note["rule"] + "\n  - Target: " + note["target"] + "\n"
    for key in ("conflict", "supersedes"):
        if key in note:
            block += "  - " + key.title() + ": " + note[key] + "\n"
    require(mask.redact(block) == block == mask.redact(block, shell=True))
    digest = hashlib.sha256(raw).hexdigest()
    return digest, note, block


def decided(folder, digest, source):
    history = folder / "drafts" / "history.jsonl"
    if not os.path.lexists(history):
        return False
    found = False
    for line in regular(history).decode("utf-8").splitlines():
        entry = json.loads(line, object_pairs_hook=unique)
        require(isinstance(entry, dict) and set(entry) == {"digest", "source", "decision", "date"})
        require(all(isinstance(v, str) and v.strip() for v in entry.values()))
        require(re.fullmatch("[0-9a-f]{64}", entry["digest"]))
        require(entry["decision"] in ("activated", "declined", "removed"))
        require(datetime.date.fromisoformat(entry["date"]).isoformat() == entry["date"])
        if entry["digest"] == digest:
            require(entry["source"] == source)
            found = True
    return found


def activate(folder, name, approval):
    # The host verifies the human decision and source. This binds it to exact bytes.
    lock = folder / ".writing"
    lock.mkdir(mode=0o700)
    failed = replaced = False
    try:
        digest, note, block = inspect_note(folder, name)
        require(approval == digest)
        active = folder / "AGENTS.md"
        before = regular(active)
        text = before.decode("utf-8")
        heading = "## " + note["run"] + " - " + digest
        retired = decided(folder, digest, note["source"])
        if heading in text.splitlines():
            require(heading + "\n\n" + block in text)
            return "already active"
        if retired:
            return "already decided"
        lines = text.splitlines()
        for line, target in zip(lines, lines[1:]):
            if (re.sub(r"^(?:-|\d+\.)\s+", "", line) == note["rule"]
                    and re.sub(r"^\s*(?:-|\d+\.)\s+Target: ", "", target) == note["target"]):
                return "duplicate"
        gap = b"\n" * max(0, 2 - (len(before) - len(before.rstrip(b"\n"))))
        after = before + gap + (heading + "\n\n" + block).encode()
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            path = Path(tmp.name)
            try:
                tmp.write(after)
                tmp.flush()
                os.fsync(tmp.fileno())
                require(regular(active) == before)
                os.replace(path, active)
                replaced = True
            finally:
                if path.exists():
                    path.unlink()
        return "activated"
    except BaseException:
        failed = True
        raise
    finally:
        try:
            lock.rmdir()
        except OSError as error:
            if failed:
                print("Lock cleanup failed. Check .writing before retrying.", file=sys.stderr)
            else:
                raise LockCleanupError(replaced) from error


class LockCleanupError(RuntimeError):
    pass


def main(args):
    require(len(args) in (3, 4))
    action, root, name = args[:3]
    base = Path(root)
    require(base.is_absolute() and base.resolve() == base)
    folder = base / "docs" / "session-learnings"
    require(folder.is_dir() and folder.resolve() == folder)
    if action == "check" and len(args) == 3:
        print(inspect_note(folder, name)[0])
    else:
        require(action == "activate" and len(args) == 4)
        print(activate(folder, name, args[3]))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except FileExistsError:
        sys.exit("Writer busy. Retry after lock release.")
    except LockCleanupError as exc:
        outcome = "Active file replaced." if exc.args[0] else "No replacement."
        sys.exit(outcome + " Verify .writing before retrying.")
    except RuntimeError:
        sys.exit("Check paths and state before retrying.")
    except (OSError, ValueError, TypeError):
        sys.exit("Note unavailable, unsafe, busy or changed. No approval inferred.")
