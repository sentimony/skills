"""Pure checks for a host with independently verified PR and permission data."""

import re


def full_oid(value):
    return (isinstance(value, str) and bool(value.strip("0"))
            and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value) is not None)


def squash_args(repository, number, verified_sha, title, body_file):
    """Build argv only. The host checks authorization, account and PR identity first."""
    if not full_oid(verified_sha) or type(number) is not int or number < 1:
        raise ValueError("Expected a PR number and full head SHA")
    if not isinstance(title, str) or not title.strip() or not title.isprintable():
        raise ValueError("Expected a single printable PR title")
    return ["gh", "pr", "merge", str(number), "--repo", repository, "--squash",
            "--match-head-commit", verified_sha, "--subject=" + title, "--body-file", str(body_file)]


def deletion_allowed(*, verified_sha, tip, destination_matches, authorized, tree_verified):
    """Necessary checks only. A remote deletion still needs a lease at execution."""
    return (full_oid(verified_sha) and tip == verified_sha and destination_matches is True
            and authorized is True and tree_verified is True)


def worktree_removal_allowed(*, ownership, files_safe, authorized):
    return ownership == "SKILL_OWNED" and files_safe is True and authorized is True
