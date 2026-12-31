"""Local preflight for a selected input. Never echo input or matching lines."""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

BINARY = re.compile(rb"(?m)^(?:GIT binary patch|Binary files .* differ)\r?$")
SHAPE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----\s+[A-Za-z0-9+/]{8,}"
    r"|(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_|glpat-|\bsk-|\bsk_(?:live|test)_)[\w-]{12,}"
    r"|(?:AKIA|ASIA)[A-Z2-7]{16}|AIza[\w-]{35}|(?<![A-Za-z0-9])npm_[A-Za-z0-9]{36}"
    r"|xox[bp]-\d+-\d+-[\w-]{16,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}")
FIELD = re.compile(
    r"""(?ix)(?:
    (?:token|secret(?:[_-]?(?:key|value))?|private[_-]?key|password|passwd|passphrase|
       credentials?|pwd|(?<![a-z])pass|(?:api|access|encryption|signing|hmac|session|master)[_-]?key|
       authorization|cookie)(?:\\?["'])?[ \t]*(?:=[ \t]*|:\s*)
    |--(?:password|token|secret|api-key|access-token)\s+
    |\bauthorization(?:\\?["'])?[ \t]*[:=]\s*["']?(?:bearer|basic)\s+
    |\b(?:bearer|basic)\s+(?=[a-z0-9_+/=.-]{20,})
    |(?:^|\s)(?:-u\s+|--user[= ])["']?[^\s:'"]*:
    |://[^\s/@:]*:(?=[^\s/@]+@)
    |[?&](?:amp;)?(?:t|code|sig|signature|X-Amz-Signature|X-Amz-Credential)=
    )
    (?![\w.]+\s*\()
    (?![a-z_$][\w$]*(?:\.[\w$]+)*\[)
    (?![a-z_$][\w$]*(?:\.[a-z_$][\w$]*)+(?=[\s,;)]|$))
    (?!SecretStr\b|SecretBytes\b)
    (?:\\?["'](?=[^\r\n"']{0,32}[^\s"'{}(),;\\]{8,}(?<![=:]))|[^\s"'{}(),;\\]{8,}(?<![=:]))""")


def gap(data):
    """Reject the whole input on a hit. Includes both sides of unified patches."""
    if b"\0" in data or BINARY.search(data):
        return "binary"
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        return "binary"
    # Diff markers must not break multi-line assignments.
    stripped = re.sub(r"(?m)^[+-]", "", text)
    if SHAPE.search(text) or FIELD.search(text) or SHAPE.search(stripped) or FIELD.search(stripped):
        return "possible secret"
    return None


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


def stored_context(repo):
    """Match the launcher state location, without importing another package."""
    # Coupled to the launcher state_dir contract. Keep the pinned fixture and
    # optional launcher test in sync when that on-disk layout changes.
    root = Path(repo).resolve()
    name = re.sub(r"[^A-Za-z0-9._-]", "-", root.name)[:48] or "repo"
    digest = hashlib.sha256(os.fsencode(str(root))).hexdigest()[:12]
    return (Path.home() / ".sentimony/cross-agent/cross-agent"
            / (name + "-" + digest) / "host.json")


def host_gap(path, repo=None, worktree=None):
    try:
        if not Path(path).is_file():
            return "invalid host context"
        doc = json.loads(Path(path).read_text("utf-8"), object_pairs_hook=unique)
        if repo and isinstance(doc, dict) and "workspace" in doc:
            if not isinstance(doc["workspace"], str) or not doc["workspace"]:
                return "wrong host workspace"
            allowed = {Path(repo).resolve()}
            if worktree is not None:
                allowed.add(Path(worktree).resolve())
            if Path(doc["workspace"]).resolve() not in allowed:
                return "wrong host workspace"
        if isinstance(doc, dict) and doc.get("require_mcp_isolation", False) is False:
            return None
        if isinstance(doc, dict) and doc.get("require_mcp_isolation") is True:
            return "MCP isolation required"
    except (OSError, ValueError, RecursionError):
        pass
    return "invalid host context"


if __name__ == "__main__":
    payload = sys.stdin.buffer.read()
    reason = gap(payload)
    print("%d bytes, %s" % (len(payload), "review gap: " + reason if reason else "no pattern hit"))
    sys.exit(int(bool(reason)))
