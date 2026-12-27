# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.31] - 2026-12-27 - [0.0.126]

### Changed

1. Security model: `cross-review` starts one reviewer CLI by default, the opposite one.

## [0.0.30] - 2026-12-08 - [0.0.122]

### Changed

1. Whole-branch cross-agent review completes intake, including clean rounds. (skills-aiassist#295)

## [0.0.29] - 2026-12-02 - [0.0.120]

### Changed

1. The mention of another plugin's skill as an example of a skill an implementer runs is removed (ihororlovskyi/skills-aiassist#241).

## [0.0.28] - 2026-12-02 - [0.0.119]

### Changed

- Mentions of renamed skills updated (`plan-craft` to `plan-crafting`, `implement` to `inline-plan-dev`, `finalize` to `branch-finish`); no other change.

## [0.0.27] - 2026-12-01 - [0.0.117]

### Changed

- `state-and-dependencies.md`: resume after a context compaction first reconciles `state.json` with the actual state (git log, working tree, pull requests and tags) (ihororlovskyi/skills-aiassist#110).

## [0.0.26] - 2026-11-21 - [0.0.115]

### Changed

- Mentions of the renamed skill updated (`md-preview` to `doc-preview`); no other change.

## [0.0.25] - 2026-11-16 - [0.0.114]

### Changed

- Renamed from `plan-orchestration` (directory rename); the skill name and the mentions of renamed skills changed, the only other change is that a recorded `plan-orchestration` execution mode is named as this skill's earlier name, so existing plans keep working.

## [0.0.24] - 2026-11-15 - [0.0.113]

### Changed

- The final verification matrix of six rows is the default set, not a fixed one: `verification-gate` owns the final applicable matrix, as in `plan-execution` (section 13, `verification-and-completion.md`, `attribution.md`; the `subagent-plan-dev` item of 20260915-1939).

## [0.0.23] - 2026-11-15 - [0.0.112]

### Changed

- Section 9 and `review-and-escalation.md` state when the separate task review may be skipped (risk `LOW` or `MEDIUM`, diff identical to reviewed plan code, decision recorded in state); the whole-branch review in section 13 stays mandatory and the closing step says so when task reviews were skipped (20261003-0944).
- Section 5 and `state-and-dependencies.md` make state proportional: the full `tasks/` and `verification/` layout only for a parallel wave, a long plan, or no agent resume; otherwise one `state.json` line per task.

## [0.0.22] - 2026-11-13 - [0.0.111]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.21] - 2026-11-13 - [0.0.106]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.20] - 2026-11-12 - [0.0.104]

### Changed

- Section 13 finds and applies the project's plan-closing rule (the plan folder's
  `README.md`, then `AGENTS.md`) before the completion workflow; section 1 keeps the
  execution record whenever the project requires one, not only when the plan already has
  it (20261110-2215).

## [0.0.19] - 2026-11-07 - [0.0.102]

### Changed

- Renamed `subagent-plan-dev` to `plan-orchestration`; invoke `/plan-orchestration`. Only the
  name and its mentions changed, so the state root is now
  `~/.sentimony/skills/plan-orchestration/`. A plan whose `Execution mode` records
  `subagent-plan-dev` is recognized as this skill, and resume also searches
  `~/.sentimony/skills/subagent-plan-dev/` and continues a run there without moving it.
- Route workspace isolation to `worktree-isolation`, the new name of `git-worktree-isolation`.
- Preview handoff names `doc-preview`, the new name of `scope-check`.

## [0.0.18] - 2026-11-07 - [0.0.101]

### Changed

- A parallel wave is now nominated by this skill and `parallel-agents` gives the final
  go/no-go, in the wave section, the delegation table and
  `references/dispatch-and-roles.md` (`20260915-1939`).
- Preview handoff names `scope-check` again; `doc-preview` is removed in 0.0.101.

## [0.0.17] - 2026-11-05 - [0.0.100]

### Changed

1. Preserve numbered and bulleted task checkboxes, execution mode, and current preview handoff state.
2. Serialize controller preview edits and reconcile active work before changing mode.

## [0.0.16] - 2026-11-04 - [0.0.99]

### Changed

- The controller alone writes the execution record and `state.json`; an implementer returns
  any record line in its report instead of editing the files (`20261027-0338`).
- `20261104-0706`: state moves from `.sdd/<plan-id>/` with a `.gitignore` rule to
  `~/.sentimony/skills/subagent-plan-dev/<project>/<plan-id>/`; resume searches the new root,
  then `.sdd/` of the project and every worktree, and updates stale worktree paths.
  `scripts/project_slug.py` prints the state root.

## [0.0.15] - 2026-11-04 - [0.0.98]

### Changed

- The LICENSE now names one copyright holder after a text-overlap review found no
  upstream text in this skill. This original workflow was informed by obra/superpowers ideas.

## [0.0.14] - 2026-10-21 - [0.0.89]

### Changed

- The whole-branch review runs `cross-review` when at least one of its reviewer CLIs is
  available, and the Security Model names its default destinations: the opposite agent CLI
  and Antigravity, and their vendor APIs.

## [0.0.13] - 2026-10-12 - [0.0.83]

### Changed

- Pre-flight inspects the existing test setup before choosing verification commands;
  Vitest-covered tasks load `vitest` alongside `tdd`; acceptance of user-facing interface
  tasks includes `frontend-crafting` quality criteria, with `web-debug` for browser
  evidence; the final matrix loads `vitest` when runner knowledge is needed.
- The description is rewritten as trigger, scope, and boundary, without workflow detail.

## [0.0.12] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.11] - 2026-10-10 - [0.0.76]

### Changed

- Shorter body, same behavior: sections 2, 5, 7, 8, and 13 keep their rules in the body;
  the dependency example, state files, resume, status line rationale, and the matrix
  example live in `references/`.

## [0.0.10] - 2026-10-10 - [0.0.75]

### Changed

- Implementation review rounds follow the `cross-review` Automatic rounds rule: the next
  round starts without asking up to and including round 3 of the same target.

## [0.0.9] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.8] - 2026-10-04 - [0.0.65]

### Added

- `base_sha`, `repo_root`, and `initial_dirty_paths` in `.sdd/<plan-id>/state.json`,
  written once in pre-flight. Resume keeps the recorded base, checks the boundary after a
  repository, worktree, or rebase change, and asks the user when no trustworthy base
  exists.
- A `cross-review` row in the routing table (section 12).

### Changed

- The whole-branch review (section 13) runs through `cross-review` in `implementation`
  mode when it is available, and through `review-request` otherwise, with findings going
  to `review-resolution`. Per-task review gates are unchanged.
- The Security Model names the diff that the whole-branch review may send through
  `cross-review` to the other agent CLI and its vendor API.
- `references/state-and-dependencies.md` documents the review base fields and the resume
  rule; `references/verification-and-completion.md` documents the whole-branch review
  through `cross-review` or `review-request`.

## [0.0.7] - 2026-10-01 - [0.0.63]

### Fixed

- `references/attribution.md` points at the research file under its new
  `YYYYMMDD-HHMM-` name in the maintainer repository.

## [0.0.6] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.5] - 2026-09-15 - [0.0.52]

### Added

- Report plan progress as a counted status line at each task boundary, optionally carrying the current risk level. It reads the task
  states already tracked, introduces no new state and no file, and carries no percentage:
  tasks are not equal in weight, and the fix loop and the escalation ladder move such a number least while costing the most.
  The line is ordinary report text and depends on no vendor-specific output channel, so it
  behaves the same in any harness.

## [0.0.4] - 2026-09-14 - [0.0.50]

### Changed

- Follow the `worktree-isolation` rename to `git-worktree-isolation` in the workflow, the
  dispatch reference and the attribution notes

## [0.0.3] - 2026-09-14 - [0.0.49]

### Changed

- Follow the `workspace-isolation` rename to `worktree-isolation` in the workflow, the
  dispatch reference and the attribution notes

## [0.0.2] - 2026-09-14 - [0.0.48]

### Changed

- Renamed the `Instruction hierarchy` section to `Security Model` and completed it with
  trusted inputs, untrusted inputs and a capability statement, bounded by risk-driven
  verification depth, the scope check and the proof required for a parallel wave.

## [0.0.1] - 2026-09-13 - [0.0.42]

### Added

- An orchestration workflow for executing an existing implementation plan through scoped
  subagents under a controller, with sequential execution as the safe default.
- The core invariant that no task is accepted on an implementer's own report, and that
  acceptance requires controller-owned verification run against the tree.
- Three role contracts covering controller, implementer and reviewer, with an explicit
  rule that a reviewer does not become an implementer.
- A pre-flight pass that validates plan concreteness, scans for cross-task conflicts,
  builds the dependency model, classifies risk, detects harness capabilities, and
  initializes state.
- An explicit dependency model over five keys, serving execution order, drift detection,
  load-bearing findings, review context and the parallel-wave decision.
- Per-task risk classification on a three-level scale, driving implementer and review
  strength, verification depth, specialist review and integration checks, with file count
  ruled out as a basis.
- Semantic harness capability detection over six keys, where a missing capability changes
  the mechanism rather than the guarantee.
- Plan-scoped durable state in `.sdd/<plan-id>/`, with six task states, a deterministic
  `plan-id`, and a resume that reconciles the record against history and the working tree.
- A per-task loop with a targeted pre-task drift check, a scoped brief, a deterministic
  scope check against the real diff, general review, conditional domain review, and
  controller-owned verification.
- A three-value reviewer verdict, and domain review selected by discovery rather than a
  hardcoded mapping.
- Four stagnation signals and a four-step escalation ladder ending in a circuit breaker
  that is a last resort rather than the primary detection mechanism.
- A parallel wave permitted under five stated conditions and delegated to `parallel-agents`
  and `workspace-isolation`.
- A fixed six-row final verification matrix in which an inapplicable row is stated rather
  than dropped, and handoffs to `verification-gate` and `branch-finish`.
