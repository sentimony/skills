# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.23] - 2026-12-28 - [0.0.126]

### Fixed

1. The sample `Used` line of `SKILL.md` no longer holds a dollar sign before a digit, which Claude Code replaces with an argument of the slash command.

## [0.0.22] - 2026-12-27 - [0.0.126]

### Added

1. Step 8 shows the result in one form: a `Readiness` line, a table with the four verdicts and the finding counts, **Details**, and a `Used` line with the model, the skill version, tokens, and cost.

### Changed

1. One rule for `UNASSESSED` on all four verdicts: a gap in the changed behavior that neither the diff, a test, nor host evidence with its command and output covers. A covered gap gives `PASS` with its basis and a line under `Review gaps` (ihororlovskyi/skills-aiassist#412).
2. The brief asks for the `ID:`, `Severity:`, and `Location or context:` labels in English on lines of their own, whatever the language of the prose, and the ID as one word, such as `F1`.

## [0.0.21] - 2026-12-19 - [0.0.125]

### Added

1. The result and the handoff carry `target_current` (`yes`, `no` or `unknown`), recaptured before the handoff; the reviewer brief lists it, and a reviewer without a shell leaves the value to the host's recapture (ihororlovskyi/skills-aiassist#95).

## [0.0.20] - 2026-12-08 - [0.0.122]

### Changed

1. The handoff carries `independence` and `coverage` as separate results. (ihororlovskyi/skills-aiassist#95).

## [0.0.19] - 2026-12-02 - [0.0.120]

### Changed

1. The skill names no other skill: the composition table is a list of roles, specialists are described without names, and the next party is "whoever handles the findings" (ihororlovskyi/skills-aiassist#241).

## [0.0.18] - 2026-12-02 - [0.0.119]

### Changed

- Mentions of renamed skills updated (`plan-craft` to `plan-crafting`, `implement` to `inline-plan-dev`, `finalize` to `branch-finish`); no other change.

## [0.0.17] - 2026-12-01 - [0.0.118]

### Changed

1. The review result reports independence, and a same-implementer review leaves a required independent review open (ihororlovskyi/skills-aiassist#95).

## [0.0.16] - 2026-11-16 - [0.0.114]

### Changed

- Renamed from `review-request` (directory rename); the skill name and the mentions of renamed skills changed, no other content change. State, marker and data names recorded under the old name keep working.

## [0.0.15] - 2026-11-13 - [0.0.110]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.14] - 2026-11-13 - [0.0.105]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.13] - 2026-11-07 - [0.0.102]

### Changed

- Route to `plan-execution` (was `inline-plan-dev`), `plan-orchestration` (was `subagent-plan-dev`), renamed in 0.0.102.
- Route workspace isolation to `worktree-isolation`, the new name of `git-worktree-isolation`.

## [0.0.12] - 2026-11-07 - [0.0.101]

### Changed

- A coverage gap now names its verdict: the affected verdict is `UNASSESSED` (or `FINDINGS`
  when the gap is a defect), never a full `PASS` (`20260915-1939`).

## [0.0.11] - 2026-11-04 - [0.0.99]

### Changed

- A text-only review keeps one severity set: the `prose-crafting` levels `High`, `Medium`,
  `Low` map to `Critical`, `Important`, `Minor`, and its ID, quote and verdict fields stay in
  the finding (`20261003-0939`).

## [0.0.10] - 2026-11-04 - [0.0.98]

### Changed

- The LICENSE now names one copyright holder after a text-overlap review found no
  upstream text in this skill. This original workflow was informed by obra/superpowers ideas.

## [0.0.9] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.8] - 2026-10-10 - [0.0.76]

### Changed

- Shorter body, same behavior: sections 2, 6, and 7 keep their rules in the body; the git
  inspection block, severity definitions, and staleness detail live in `references/`.

## [0.0.7] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.6] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.5] - 2026-09-15 - [0.0.52]

### Changed

- Use one `UNASSESSED` literal across all four verdicts. The risk/domain verdict read
  `NOT ASSESSED` in SKILL.md and in the reviewer brief template, so a reviewer reproducing
  the block verbatim had to guess which spelling the enum wanted.

## [0.0.4] - 2026-09-14 - [0.0.50]

Renamed skill reference.

### Changed

- Follow the `worktree-isolation` rename to `git-worktree-isolation` in the composition table

## [0.0.3] - 2026-09-14 - [0.0.49]

Renamed skill reference.

### Changed

- Follow the `workspace-isolation` rename to `worktree-isolation` in the composition table

## [0.0.2] - 2026-09-14 - [0.0.48]

Documented the skill's security model as a dedicated section.

### Changed

- Moved the instruction-boundary rule out of the workflow into a new `Security Model`
  section covering trusted inputs, untrusted inputs, the instruction boundary, and the
  skill's capability bounds; step 5 keeps a pointer to it.

## [0.0.1] - 2026-09-11 - [0.0.36]

Initial release.

### Added

- A compact workflow for preparing and dispatching independent code review.
- Exact committed and working-tree review boundaries with relevant untracked files.
- Requirements-backed reviewer briefs, explicit verdict axes, risk routing, finding
  severity, review gaps, stale detection, and review-resolution handoff.
