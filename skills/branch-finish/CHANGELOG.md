# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.29] - 2026-12-31 - [0.0.127]

### Changed

1. **Breaking:** Use `scripts/finish_policy.py` to pass squash subjects as data, reject blank titles and bidirectional controls and limit titles to 72 Unicode code points.
2. **Breaking:** Apply the same checks to immediate and later cleanup. The deletion checks refuse the base and default branch. Forced local deletion requires explicit permission for that branch and identical head and merge trees.
3. The Security Model of `SKILL.md` now lists commands that `finish-options.md` already used in 0.0.28: `gh pr edit`, `gh pr merge` and the GitLab merge request update through `gitlab_api.py` of `gh-switch`.

## [0.0.28] - 2026-12-29 - [0.0.127]

### Changed

1. Updating a merge request goes through `scripts/gitlab_api.py` of `gh-switch`, which sends the project's GitLab token only to the confirmed address, instead of an API call with `GITLAB_TOKEN`; without it the update is reported as not done (ihororlovskyi/skills-aiassist#488).

## [0.0.27] - 2026-12-08 - [0.0.122]

### Changed

1. Added switch-only and already-merged cleanup procedures; a switch request never implies merge permission and reports the pull request's actual state, and the cleanup keeps a remote branch whose tip moved after the merge and deletes it with that tip as the lease. Both fetch the base's remote by name and switch with `--no-overwrite-ignore`, so an ignored local file the base tracks stops the switch instead of being overwritten; the cleanup detaches on the full ref of the fetched base, never pulls into the local base, and deletes a remote branch only when the remote's fetch URL and all its push URLs name the pull request's head repository (ihororlovskyi/skills-aiassist#98).

## [0.0.26] - 2026-12-07 - [0.0.122]

### Changed

1. `MERGE_ON_FORGE` squash merges pass the message explicitly: the title and body are read with `gh pr view <n> --json title,body` right before the merge and given as `--subject` and `--body-file`, next to `--match-head-commit`, so the PR description becomes the squash commit body whatever the repository setting says; the report says the body came from the PR (sentimony/skills#157).

## [0.0.25] - 2026-12-02 - [0.0.119]

### Changed

- Renamed back from `finalize` (directory rename); the skill name and the mentions of renamed skills changed, no other content change. State, marker and data names recorded under either name keep working.

## [0.0.24] - 2026-12-01 - [0.0.118]

### Changed

1. A request to switch back or delete a branch no longer implies MERGE_ON_FORGE; each request maps to its own operation (ihororlovskyi/skills-aiassist#98).

## [0.0.23] - 2026-11-16 - [0.0.114]

### Changed

- Renamed from `branch-finish` (directory rename); the skill name and the mentions of renamed skills changed, no other content change. State, marker and data names recorded under the old name keep working.

## [0.0.22] - 2026-11-13 - [0.0.111]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.21] - 2026-11-13 - [0.0.106]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.20] - 2026-11-12 - [0.0.104]

### Changed

- `MERGE_ON_FORGE` covers a base checked out in another worktree: no `switch`, only
  `git fetch --prune` and a tree comparison with `origin/<base>`; the next branch starts
  from `origin/<base>`; exit 1 from `gh pr merge` with the "checked out in another
  worktree" message is checked with `gh pr view <n> --json state,mergeCommit`, not treated
  as a failed merge (20261110-2215).

## [0.0.19] - 2026-11-07 - [0.0.102]

### Changed

- Route to `plan-execution` (was `inline-plan-dev`), `plan-orchestration` (was `subagent-plan-dev`), renamed in 0.0.102.
- Route workspace isolation to `worktree-isolation`, the new name of `git-worktree-isolation`.

## [0.0.18] - 2026-11-07 - [0.0.101]

### Changed

1. `references/attribution.md` now says outcomes have six labels and names the separate
  `Cleanup: CLEANUP INCOMPLETE` status, matching `SKILL.md` and `finish-options.md`.

## [0.0.17] - 2026-11-04 - [0.0.99]

### Changed

1. `PUSH_OR_PR` step 4 and Idempotency spell out "updated": after a push into a branch with
  an open pull request or merge request, its title and description are checked against
  `git log <base>..HEAD` and refreshed; a squash title stays within 72 characters; the
  report names each pull request updated (`20261021-1938`).
- The text names the `subagent-plan-dev` state under `~/.sentimony/skills/subagent-plan-dev/`
  (legacy `.sdd/`) instead of only `.sdd/`.

## [0.0.16] - 2026-11-04 - [0.0.98]

### Changed

1. The LICENSE now names one copyright holder after a text-overlap review found no
  upstream text in this skill. This original workflow was informed by obra/superpowers ideas.

## [0.0.15] - 2026-10-31 - [0.0.96]

### Fixed

1. Pin the three local responsibility-boundary links in `references/attribution.md`
   to commit `61919613972e63f2c833c1c5ad4744d7c40ad05a` so they retain their source
   paths after a repository layout change.

## [0.0.14] - 2026-10-27 - [0.0.95]

### Fixed

- `references/attribution.md`: the links to `verification-gate`, `git-worktree-isolation`,
  and `review-resolution` point at `plugins/skills/skills/` instead of the `devflow` plugin
  path removed in 0.0.94. The skill instructions are unchanged.

## [0.0.13] - 2026-10-21 - [0.0.89]

### Added

- `MERGE_ON_FORGE`: a fifth finish option that merges the pull request on the forge. It
  waits for required checks instead of reaching for `--admin`, merges with
  `--match-head-commit` and the full verified SHA, syncs the base with `fetch --prune` and
  `pull --ff-only`, and carries the verification over only when the merged tree equals the
  verified tree. After a squash merge the local branch is force-deleted only on the user's
  request and only when its diff with the merge commit is empty.
- A request to squash, merge the pull request, delete the branch, or switch to the base
  selects `MERGE_ON_FORGE` without asking again.

## [0.0.12] - 2026-10-12 - [0.0.83]

### Changed

- The description is rewritten as trigger, scope, and boundary, without workflow detail.

### Fixed

- `scripts/inspect_finish_state.py` resolves merge, rebase, cherry-pick, and revert state
  only in the repository given by `--path`. It also checked the Git path against the
  caller's working directory, so a merge in progress there was reported for a clean
  target repository.

## [0.0.11] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.10] - 2026-10-10 - [0.0.77]

### Changed

- Moved to the `devflow` plugin; attribution links follow the new path.

## [0.0.9] - 2026-10-10 - [0.0.76]

### Changed

- Shorter body, same behavior: the body routes to its references; environment detection,
  base-branch precedence, finish options, ownership and cleanup detail, and the report
  templates live in `references/`.

## [0.0.8] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.7] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.6] - 2026-09-15 - [0.0.52]

### Fixed

- `CLEANUP INCOMPLETE` is no longer listed among the outcome labels. It is a separate
  cleanup status on its own `Cleanup:` line, which is how the report example and the
  refused-removal rule already used it; only the list disagreed.

## [0.0.5] - 2026-09-14 - [0.0.50]

### Changed

- Follow the `worktree-isolation` rename to `git-worktree-isolation` in the workflow, three
  references and the provenance docstring of `scripts/inspect_finish_state.py`.

## [0.0.4] - 2026-09-14 - [0.0.49]

### Changed

- Follow the `workspace-isolation` rename to `worktree-isolation` in the workflow, three
  references and the provenance docstring of `scripts/inspect_finish_state.py`.

## [0.0.3] - 2026-09-14 - [0.0.48]

### Changed

- The `Security model` section is now `Security Model` and states all four components in order.
  It previously covered only untrusted inputs and the instruction boundary, leaving the trusted
  inputs and the capability statement implicit: the skill holds push, merge, and delete
  authority, so what authorizes a remote mutation and which commands it runs are now named
  rather than inferred.

## [0.0.2] - 2026-09-13 - [0.0.46]

### Changed

- The `BRANCH PRESERVED` and `WORK HANDED OFF` report templates now show `Verification:
  <verdict>` instead of a literal `PASS`. Neither outcome requires a passing verdict: `KEEP`
  preserves a branch whatever its state, and a detached-HEAD handoff reports commits at risk,
  so the templates were instructing a verdict that may not exist.
- The `MERGE_BASE` precedence level now states that it answers only when exactly one other
  branch is a candidate, in both `SKILL.md` and `references/environment-and-base.md`. The
  previous wording, "the nearest common ancestor among candidates", invited ranking several
  candidates by distance, which `scripts/inspect_finish_state.py` deliberately does not do.

## [0.0.1] - 2026-09-13 - [0.0.43]

### Added

- Added an integration and completion layer that decides what happens to verified work,
  executes that decision safely, re-verifies the tree when integration changed it, and
  cleans up only what ownership and branch conditions allow.
- Added environment detection covering normal checkouts, linked worktrees, submodules and
  detached HEAD, with five prohibited assumptions stated explicitly.
- Added six-level base-branch resolution by evidence precedence, where an ambiguous result
  forbids automatic merge rather than prompting a guess.
- Added four environment-filtered finish options, merge-conflict classification, remote
  divergence handling, idempotent resumption and a seven-label outcome vocabulary.
- Added separate gates for workspace removal and branch deletion, with untracked work
  protected at the same weight as tracked work.
- Added `scripts/inspect_finish_state.py`, a read-only state inspector with a sibling test
  that guards against hardcoded branch or remote names and against mutating subcommands.
- Added reference guidance for environment and base resolution, finish option procedures,
  ownership and cleanup, harness handling, and upstream adaptation.
