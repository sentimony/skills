# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.33] - 2027-01-02 - [0.0.128]

### Added

1. `rounds.md` says what round follows after the base is merged into a reviewed branch: the full range, or a narrower check of the interaction when nothing overlaps; an earlier clean result never replaces it (ihororlovskyi/skills-aiassist#492).
2. `rounds.md` covers a requirement that changes while a round runs: no edits under a working reviewer, whom to stop, what the next round covers, and how the interrupted one counts (ihororlovskyi/skills-aiassist#523).
3. The brief keeps the user's dated quotes in `Requirement sources (conversation)` and the host's reading in `Host interpretation`, and names the requirements changed since the previous round (ihororlovskyi/skills-aiassist#506).
4. `--allow-diverged-base` reviews on purpose a range whose base is not an ancestor of its head (ihororlovskyi/skills-aiassist#596).

### Changed

1. **Breaking:** `--target range BASE..HEAD` exits with code 2 before the reviewer starts when BASE is not an ancestor of HEAD; before, it only warned. Step 3 asks for `git fetch` before a round on a branch to be merged (ihororlovskyi/skills-aiassist#596).
2. On the short path an accepted Critical or Important finding starts the next round, and a stated round count or goal wins over the one round (ihororlovskyi/skills-aiassist#466).
3. The body of `SKILL.md` is under 500 lines again: the list of reference files is gone, since the steps link each of them.

### Fixed

1. A dispositions file without rows after a clean round gets an error that says to omit `--dispositions`; after a round with no findings and an `UNASSESSED` verdict it is accepted and its text goes to the reviewer. The brief guide says what `Round scope` holds when the change came from a suggestion or the user's request (ihororlovskyi/skills-aiassist#464).
2. A verdict with a short note in parentheses between its name and the separator is read, and the review method asks for the note after the value (ihororlovskyi/skills-aiassist#583).

## [0.0.32] - 2026-12-31 - [0.0.127]

### Added

1. Screen selected inputs locally with the new review guard and check explicit host policy with the `--host-context` option.

### Changed

1. **Breaking:** With `--target`, pass the Git worktree root to `--repo`. A subdirectory now stops the review with exit code 2. Working-tree targets exclude untracked files inside `.env/` and untracked paths that do not resolve to regular files.
2. **Breaking:** Resuming a review now stops with a coverage gap if a previous requirement document, material file or target revision is no longer available.
3. The runner checks the launcher's saved `host.json` for the requested directory and its nearest Git worktree when present, even without `--host-context` or `--target`.
4. If screening flags the reviewer's answer after the CLI runs, the runner exits with code 2 and keeps the answer local. Do not forward or reuse it.
5. **Breaking:** Start a fresh review instead of continuing a legacy resume that lacks input provenance. Explicit host policies may name the requested directory or its nearest worktree root.

### Fixed

1. Stop sensitive and binary handoffs before review, including short reviews and continuations. Require a separate sanitized set when originals could be reread. Report required MCP isolation as unavailable.

## [0.0.31] - 2026-12-28 - [0.0.127]

### Added

1. The runner names the reviewer, model, effort, and round on stderr before the reviewer CLI starts, and says which values were given and which are defaults (ihororlovskyi/skills-aiassist#483).
2. With the Chytanka hook connected to Codex, the runner speaks a short status when a review starts and ends, and `cross_review.py voice` speaks the author's decisions. The status travels beside the review and never enters its artifacts (ihororlovskyi/skills-aiassist#397).

### Changed

1. **Breaking:** `resume` refuses a Codex run whose `review.md` ends with a spoken paragraph (exit code 24), because the session goes on imitating it; start a fresh `run` instead.

### Fixed

1. The spoken paragraph that Chytanka's `UserPromptSubmit` hook asks for no longer lands in `review.md` of a Codex review, on `run` and `resume`: only that hook is off for the reviewer. Every other hook, one that checks prompts or a `PreToolUse` guard included, keeps running (ihororlovskyi/skills-aiassist#397, ihororlovskyi/skills-aiassist#482).

## [0.0.30] - 2026-12-28 - [0.0.126]

### Fixed

1. The sample `Used` line of `SKILL.md` no longer holds a dollar sign before a digit, which Claude Code replaces with an argument of the slash command.

## [0.0.29] - 2026-12-27 - [0.0.126]

### Added

1. The runner writes `summary.md` and prints it last: `Readiness` (`Ready`, `Ready with fixes`, `Not ready`), a table with the four verdicts and the finding counts, **Details** with one line per finding, and `Used` with the model, skill versions, tokens, and cost. A finding without a severity marks each count as a minimum (`1+`), and a review skill named on the `Review method:` line of the brief appears in `Used`. The host shows the block as it is; it replaces the `Reviewer:` and `Tokens:` report.
2. Reviewers `pi` and `opencode`, only when named, each with a read-only policy (ihororlovskyi/skills-aiassist#423).
3. `--fast` for the fast service tier of the Codex reviewer, kept by follow-up rounds until `--no-fast` (ihororlovskyi/skills-aiassist#423).
4. `--exclude <path>`: host exclusions leave the computed file list and are marked `(host)`; follow-up rounds keep them and add their own (ihororlovskyi/skills-aiassist#411).
5. Step 3 names the unreviewed commits of a branch with an open PR or MR before a working-tree boundary and proposes the whole range (ihororlovskyi/skills-aiassist#406).
6. A closing full round after more than three delta rounds, or when the fixes outgrew half of the first diff (ihororlovskyi/skills-aiassist#304).

### Changed

1. One reviewer by default, the opposite CLI. `agy` (formerly `antigravity`, still accepted) runs only when named, and several names run in parallel (ihororlovskyi/skills-aiassist#423).
2. Short flags `-a`, `-m`, `-e` and the same words without flags; effort `max` is gone, and a follow-up of an old `max` run uses `xhigh` (ihororlovskyi/skills-aiassist#423). When the user names no target and several fit, the chosen one is named before the run.
3. The Claude reviewer defaults to `claude-opus-5-6` with `medium`; prices of 2026-12-27.
4. A model of the host's own family counts as an explicit choice of the same CLI (ihororlovskyi/skills-aiassist#405).
5. One rule for `UNASSESSED`, and host evidence with its command and output closes a gap (ihororlovskyi/skills-aiassist#412).
6. `--followup` needs no `--dispositions` after a clean review (ihororlovskyi/skills-aiassist#366). A row without an author stays valid as `author unknown`, and previous IDs without a row are named on stderr (ihororlovskyi/skills-aiassist#177).
7. The `run.log` header records the review mode (ihororlovskyi/skills-aiassist#93), and the check for missing result fields covers every reviewer and the plan verdicts.
8. `SKILL.md` is down to 500 lines: the round rules moved to `rounds.md`, the short path to `short-path.md` (ihororlovskyi/skills-aiassist#376).

### Fixed

1. Findings in numbered lists, with bold labels, with the ID as a title above the severity, or with both on one line are read, and verdicts in a table too. An ID is any one word, taken whole, and a finding without an ID is counted as `?` and reported as a missing field. Before, the loop check of `--followup` missed most findings of Codex reviews. The status list of earlier findings is no longer read as new findings.

## [0.0.28] - 2026-12-19 - [0.0.125]

### Changed

1. Step 3 and the implementation brief's boundary check: `--target range BASE..HEAD` needs BASE to be an ancestor of HEAD (`git merge-base --is-ancestor`); otherwise take the merge base and name it in the round report. The runner prints a stderr warning with both SHAs and the merge base for a non-ancestor range base, with tests (ihororlovskyi/skills-aiassist#373).
2. After exit 0 the runner checks an Antigravity `review.md` for the `Independence` line, the four verdicts and the `ID:` and `Severity:` finding lines and prints `cross-review: result lacks <fields>` on stderr, with tests; step 7 points to the `resume` text and the `--followup` directory in `cli-runtime.md` and has the host set `target_current` from its own recheck; the implementation brief template states the result format near the top (ihororlovskyi/skills-aiassist#365).
3. Implementation brief: the `Out-of-tree evidence` field also holds host facts about excluded paths (counts, ranges, presence, with the command), and a finding about out-of-tree evidence closes when the host updates the source and runs a new round with a fresh excerpt, recorded as accepted with the note "source outside the tree" (ihororlovskyi/skills-aiassist#307).

## [0.0.27] - 2026-12-11 - [0.0.124]

### Added

1. Short path for a diff of at most 20 changed lines in files without code: same runner and report, a short brief, a reviewer limited to the changed files and their direct neighbours, one round, and the report names the path; shortening beyond it is not running the skill (ihororlovskyi/skills-aiassist#336).
2. `Out-of-tree evidence` field in the implementation brief for text a verdict depends on that lives outside the tree (the PR description), with source, publication state and a coverage gap when it cannot be passed, plus an example (ihororlovskyi/skills-aiassist#307).
3. `Round scope` field in the implementation brief and a step 8 rule: the automatic round after accepted fixes reviews the delta of the fixes by default, the full target only for a changed contract the delta does not show or on request, and the report lists the range each round covered (ihororlovskyi/skills-aiassist#304).
4. `run --material <file>` (repeatable) hashes a file outside the tree every round, adds its path and hash to the brief, the fingerprint and the unchanged check, and the template gets a `Proposal (not applied)` block (ihororlovskyi/skills-aiassist#81).
5. The runner appends the review method (`review-method.md`) and, in `implementation` mode, the four `request-review/reviewer-brief.md` sections that a brief with a `Review mode:` line lacks or holds empty, only from the skill directories next to itself; a missing `request-review` is a named gap in the brief and on stderr. A `plan` brief with an empty required section exits `2` (ihororlovskyi/skills-aiassist#337).
6. `run --followup` counts rounds in a row with accepted Critical or Important findings per file, prints `round N of M: ... K rounds in a row` on stderr, and exits `2` for a third round on the same file unless `--continue-after-loop` is given; a loop eval case is added; a finding path keeps its leading dot (`.github/...`) in the loop line, and a `not accepted` decision does not count as accepted, and the material section says a reviewer that cannot open a path outside the repository gets the content embedded by the host, and `plan-brief.md` says to write the template without its four-space indentation `--followup --no-material` drops the previous round's materials (it cannot be combined with `--material`, and an inherited material that is gone says so in the error), the runner says on stderr when a `Review method:` line keeps its method block out, and the plan reading line must not start with `Review method:` (ihororlovskyi/skills-aiassist#335).

## [0.0.26] - 2026-12-08 - [0.0.122]

### Changed

1. Complete review intake before fixes, further rounds or completion, including when
   a round has no findings. A host validates against evidence when the intake skill
   is unavailable. This replaces recommending intake at the end of the report
   (skills-aiassist#295).

## [0.0.25] - 2026-12-08 - [0.0.122]

### Changed

- Antigravity defaults to `gemini-4-carbon` with effort `medium` in `REVIEWERS`, checked with `agy` 1.5.26; `carbon` and `neon` join `argon` as model words that select the Antigravity reviewer (ihororlovskyi/skills-aiassist#238).
- A `--followup` round keeps only the model and effort the user gave: the `run.log` header records `value_source`, a value that was only the default comes from `REVIEWERS` again, and a changed default prints `reviewer default changed` on stderr for the round report; `resume` keeps its session's values and carries `value_source` on (ihororlovskyi/skills-aiassist#296).
- A dispositions author may be `(host, <note>)`, such as `(host, received-review: PARTIAL)`, and `Rejected by host` leaves out rows whose note names the review skill's decision; the author must stand in the decision, before the ` - ` of the explanation, and the first top-level block that starts like an author must be one, with balanced parentheses and nothing unmatched after it, so an inner `(host)` cannot pass for an outer block left open, while a note or owner quote may hold balanced parentheses; an author in another form (an empty note, an owner date without words) gets its own error with the accepted forms in place of "has no author" (ihororlovskyi/skills-aiassist#297).

## [0.0.24] - 2026-12-07 - [0.0.122]

### Changed

- New reviewer defaults in `REVIEWERS`: Codex `gpt-6.2-sol` with effort `medium` (with a `PRICES` row), Claude Code `claude-opus-5-5` with `medium`, Antigravity `gemini-4-neon` with `medium`. The table in `scripts/cross_review.py` is the only place the defaults are written: `SKILL.md`, `cli-runtime.md` (production commands use placeholders), and the tests read or point to it (sentimony/skills#153).
- Without another review skill named, the reviewer reviews by `request-review`: both brief templates carry its review method and copy its result format, finding contract, inspection, and instruction-safety sections, for all three CLIs; the plan template keeps its own verdicts and locations (sentimony/skills#153).
- The round report ends with a recommendation to run `/received-review`, also when there are no findings, and drops the cost, session, and target cost lines; the runner's `usage:` summary prints only `Reviewer` and `Tokens`, and `usage.json` keeps `cost_usd` and the totals (sentimony/skills#153).
- The default maximum is 10 rounds per target in place of 3; an explicit count still replaces it and a goal reached earlier still ends the review (sentimony/skills#153).

## [0.0.23] - 2026-12-02 - [0.0.121]

### Changed

- Step 8 gets three rules: a skipped round after accepted fixes reports `Not re-reviewed: <base>..<head> (fixes for <IDs>)` and asks whether to review that delta, a user or project goal of zero findings overrides **Skip** after Minor fixes (ihororlovskyi/skills-aiassist#239); findings that recur in one component two rounds in a row stop the rounds and propose a design decision, the report shows `Recurring:` from round 3, and the decision goes into the dispositions file as its own row (ihororlovskyi/skills-aiassist#253).

## [0.0.22] - 2026-12-02 - [0.0.119]

### Changed

- Mentions of renamed skills updated (`plan-craft` to `plan-crafting`, `implement` to `inline-plan-dev`, `finalize` to `branch-finish`); no other change.

## [0.0.21] - 2026-12-01 - [0.0.118]

### Changed

- Step 2 sets the order for the secret scan: `git diff --stat` and a pattern scan that prints only path and line come before the diff is read (ihororlovskyi/skills-aiassist#158).
- A model name or family that belongs to one reviewer selects that reviewer without `--agent`, and a requested count with a goal is an upper bound that stops when the goal is met, and a goal in the Auto Reviewer form reads as every verdict of the brief PASS and zero findings (ihororlovskyi/skills-aiassist#103).

## [0.0.20] - 2026-12-01 - [0.0.117]

### Changed

- Step 5 and `implementation-brief.md` name gitignored instruction files that a linked worktree lacks, so the reviewer records them as a review gap and still gives every verdict; step 7 finishes an `UNASSESSED` round caused only by such a file with `resume` (ihororlovskyi/skills-aiassist#216).
- Security Model, Limits: the read-only Codex sandbox blocks writes but the reviewer can still run the reviewed repository's code (ihororlovskyi/skills-aiassist#159).

## [0.0.19] - 2026-11-16 - [0.0.114]

### Changed

- Mentions of renamed skills updated (`plan-crafting` to `plan-craft`, `plan-execution` to `implement`, `plan-orchestration` to `subagents-implement`, `review-request` to `request-review`, `review-resolution` to `received-review`, `verification-gate` to `verify-gate`); no other change.

## [0.0.18] - 2026-11-15 - [0.0.112]

### Changed

- Step 8 requires an author in every dispositions row (`R3: rejected (host) - <reason>; owner not asked`, or `owner` with a date and the owner's words). Both briefs forbid attributing a `host` decision to the owner and allow raising a host-rejected finding again; the round report (step 7) names host-rejected findings in a separate line (20261112-1757).
- `cross_review.py` rejects a dispositions row without an author, naming the row, and a file without rows; the brief section is titled "Prior dispositions (author per row)".

## [0.0.17] - 2026-11-13 - [0.0.111]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.16] - 2026-11-13 - [0.0.110]

### Changed

- Paths to the `review-request` reviewer brief and review boundaries follow its flat layout (`reviewer-brief.md`, `review-boundaries.md` next to its SKILL.md); no other content change.

## [0.0.15] - 2026-11-13 - [0.0.105]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.14] - 2026-11-07 - [0.0.102]

### Changed

- Route to `plan-execution` (was `inline-plan-dev`), `plan-orchestration` (was `subagent-plan-dev`), renamed in 0.0.102.

## [0.0.13] - 2026-11-07 - [0.0.101]

### Changed

- The arguments section states that the review mode (`plan` or `implementation`) is not an
  argument and comes from the request and the target (`20261003-1418`).

## [0.0.12] - 2026-11-04 - [0.0.99]

### Changed

- Repeat rounds gain a "Requested count" rule: a round count or reviewer sequence the user
  states explicitly authorizes that many rounds without questions, even on an unchanged
  target and after round 3; the counter is per target, not per reviewer (`20261021-1951`).

## [0.0.11] - 2026-10-21 - [0.0.89]

### Changed

- Without `--agent`, two reviewers run in parallel by default: the opposite CLI and
  Antigravity; their findings reach `review-resolution` in one list with reviewer-prefixed
  IDs, and a failed reviewer is a named coverage gap. `--agent` picks one reviewer.
- Antigravity defaults to `gemini-4-argon` with effort `medium`, checked with `agy` 1.4.2.

### Added

- `--target working-tree BASE`: `git diff BASE` (committed, staged, and unstaged) plus
  selected untracked files, fingerprinted by the base, `HEAD`, and the diff hash; the
  default boundary of the final review and of later rounds with uncommitted fixes.
- `--plan` and `--spec`: the runner hashes both files into the brief and the `run.log`
  header, and a `--followup` round rehashes the previous round's paths.
- A `--followup` round whose target and documents match the previous round prints
  `target and documents unchanged since round N`; the skill asks before repeating a clean
  round on an unchanged target and offers another effort, model, agent, or focus.
- `implementation` mode for a change made from conversation requests, with
  `Requirement sources (conversation)` and `Spec`/`Plan: none`, and a `Foreign changes in
  scope` field for hunks the session did not make, which the reviewer does not judge.

## [0.0.10] - 2026-10-14 - [0.0.84]

### Changed

- `--agent antigravity` defaults to effort `low` instead of `high`; `--effort` still
  overrides it.

## [0.0.9] - 2026-10-12 - [0.0.83]

### Added

- `--agent antigravity` runs the Antigravity CLI (`agy`, observed with 1.3.3) as the
  reviewer, by default `gemini-3.8-flash` with effort `high`, only on the user's explicit
  request and never as a default or fallback. The runner reads the `--output-format json`
  result, records tokens with the cost as unknown, resumes the same conversation with
  `--conversation` and ends with code 24 when `agy` started a new one instead, and ends
  with code 23 when a denied tool call left no answer. The brief embeds the diff and
  forbids commands; SKILL.md and `references/cli-runtime.md` record that `agy` has no
  read-only flag, honors the user's global `permissions.allow`, and loads the reviewed
  repository's `AGENTS.md` and `GEMINI.md`.

### Changed

- The automatic-rounds rule and the Security Model limits are split into labeled bullets
  per case and per reviewer, and `references/cli-runtime.md` opens with a contents list;
  the rules themselves are unchanged.

## [0.0.8] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.7] - 2026-10-10 - [0.0.76]

### Changed

- Shorter body, same behavior: step 6 keeps the exit-code actions in the body; the
  exit-code table, environment allowlist, and artifacts live in
  `references/cli-runtime.md`.

## [0.0.6] - 2026-10-10 - [0.0.75]

### Added

- `argument-hint` and invocation arguments `--agent claude-code|codex`, `--model`, and
  `--effort low|medium|high|xhigh|max`. The runner flag `--reviewer` is renamed
  `--agent`; `--reviewer` and the value `claude` stay as deprecated aliases, and an old
  `run.log` still resumes. The runner rejects an unknown effort before the run; model
  names stay unvalidated. A same-CLI reviewer runs only on an explicit `--agent` and the
  run report says it is not cross-vendor.
- `--target range BASE..HEAD | tree REV | working-tree` makes the runner compute the file
  list, standard exclusions, and fingerprint; `--followup <run-dir> --dispositions
  <file>` starts the next round with the previous findings and their dispositions, and
  `usage.json` gains `round` and `target_total`. New `references/implementation-brief.md`
  with the host's test output and a sandbox note.
- Automatic rounds: after `review-resolution` asks for another round, the next one starts
  without asking up to and including round 3 of the same target, then only with the
  user's consent and a recommendation.

### Changed

- The reviewer gets an environment allowlist (path, home, locale, proxy, its own CLI's
  authentication) instead of the host environment; `--pass-env NAME` adds more.
- `PRICES` is dated 2026-10-10 and adds `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`,
  and `gpt-5.5`; a Claude price table backs up the CLI's own cost. The runner summary is
  ASCII.

## [0.0.5] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.4] - 2026-10-05 - [0.0.70]

### Changed
- Run report token counts use thousands separators (`282,797 in (245,504 cached)`).

## [0.0.3] - 2026-10-05 - [0.0.69]

### Fixed

- Run report: multi-line format (Reviewer, Tokens, Cost, Session) instead of single-line;
  removed redundant skills line (always "none detected" for Codex, "none (disabled by policy)"
  for Claude).
- Documentation: clarify that opposite CLI is required and no same-CLI fallback is supported
  to preserve read-only isolation and prevent circular dependencies.

## [0.0.2] - 2026-10-05 - [0.0.68]

### Added

- Run report: the runner writes `usage.json` with the reviewer's model, effort, skills
  (detected from `SKILL.md` reads for Codex, disabled by policy for Claude), token counts,
  and an approximate cost (Codex from a dated price table in the runner, Claude from the
  CLI's list-price total), plus a session total across resumed runs, and prints a one-line
  summary. Step 7 shows it as a run report above the verdicts.

### Changed

- Codex runs with `--json` and its session id comes from the `thread.started` event; Claude
  runs with `--output-format json` and `review.md` holds the parsed `result`.

## [0.0.1] - 2026-10-04 - [0.0.65]

### Added

- Initial release: hand an implementation plan or a finished implementation to the
  opposite agent CLI (Codex for Claude Code, Claude Code for Codex) for an independent
  read-only review, with a self-contained brief, secret hygiene before the handoff, a
  target fingerprint, and the result passed to review-resolution.
- `scripts/cross_review.py`: stdlib runner with a `CROSS_REVIEW_DEPTH` loop guard, fixed
  read-only argv for both CLIs on run and resume, the reviewed repository forced untrusted
  for the Codex reviewer so its project `.codex/config.toml` is not loaded, private run
  directories under the system temporary directory, and distinct exit codes; tests in
  `scripts/test_cross_review.py`.
- `references/plan-brief.md` for plan mode and `references/cli-runtime.md` for host launch
  mechanics, production commands, and exit codes.
- `agents/openai.yaml` with the Codex display name and short description.
