"""Pure checks for a host with independently verified PR and permission data."""

import os
import re
import unicodedata


# Unicode Bidi_Control. Preserve ordinary RTL letters and emoji joiners.
_BIDI_CONTROL = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
# Hangul fillers and the blank Braille pattern are letters or symbols that render empty.
_BLANK_GLYPHS = frozenset("\u115f\u1160\u2800\u3164\uffa0")


def full_oid(value):
    return (isinstance(value, str) and bool(value.strip("0"))
            and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value) is not None)


def _has_visible_character(text):
    return any(unicodedata.category(c)[0] in "LNPS" and c not in _BLANK_GLYPHS for c in text)


def squash_args(repository, number, verified_sha, title, body_file):
    """Build argv only. The host checks authorization, account and PR identity first."""
    if not full_oid(verified_sha) or type(number) is not int or number < 1:
        raise ValueError("Expected a PR number and full head SHA")
    # Shape only. The host verifies the exact destination, including any enterprise host.
    if not isinstance(repository, str) or not re.fullmatch(
            r"(?:[A-Za-z0-9][A-Za-z0-9.-]*(?::[0-9]+)?/)?"
            r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9_.-]+", repository
    ) or repository.rsplit("/", 1)[-1] in {".", ".."}:
        raise ValueError("Expected GitHub [HOST/]OWNER/REPO")
    if (not isinstance(title, str) or not _has_visible_character(title) or len(title) > 72
            or _BIDI_CONTROL.search(title)
            or any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} for c in title)):
        raise ValueError("Expected a single-line PR title of at most 72 characters")
    if not isinstance(body_file, (str, os.PathLike)):
        raise ValueError("Expected a body file path")
    path = os.fspath(body_file)
    if not isinstance(path, str) or not path.strip() or path.startswith("-") or "\0" in path:
        raise ValueError("Expected a body file path")
    return ["gh", "pr", "merge", str(number), "--repo", repository, "--squash",
            "--match-head-commit", verified_sha, "--subject=" + title, "--body-file", path]


def _branch_ref(value):
    return isinstance(value, str) and re.fullmatch(r"refs/heads/\S+", value) is not None


def deletion_allowed(*, target_ref, base_ref, default_ref, verified_sha, tip,
                     destination_matches, authorized, tree_verified):
    """Refs are full branch refs read by the host. Remote deletion still needs a lease."""
    return (all(_branch_ref(ref) for ref in (target_ref, base_ref, default_ref))
            and target_ref not in (base_ref, default_ref)
            and full_oid(verified_sha) and tip == verified_sha and destination_matches is True
            and authorized is True and tree_verified is True)


def force_deletion_allowed(*, branch, authorized_branch, head_tree, merge_tree,
                           target_ref, base_ref, default_ref, verified_sha, tip,
                           destination_matches, authorized, tree_verified):
    """Only for local cleanup after squash or rebase. No permission inferred from merge."""
    return (isinstance(branch, str) and bool(branch.strip()) and branch == authorized_branch
            and target_ref == "refs/heads/" + branch
            and full_oid(head_tree) and head_tree == merge_tree
            and deletion_allowed(target_ref=target_ref, base_ref=base_ref,
                                 default_ref=default_ref, verified_sha=verified_sha, tip=tip,
                                 destination_matches=destination_matches,
                                 authorized=authorized, tree_verified=tree_verified))


def worktree_removal_allowed(*, ownership, files_safe, authorized):
    return ownership == "SKILL_OWNED" and files_safe is True and authorized is True
