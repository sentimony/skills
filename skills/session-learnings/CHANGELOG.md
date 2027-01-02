# Changelog

## [0.0.30] - 2027-01-02 - [0.0.128]

### Changed

1. Step 1, `candidates.md` and `approval.md`: run `session_events.py` and `note_gate.py` by their path without `cd`, which could move the session's working directory into the skill; `-B` keeps `session_events.py` from leaving `__pycache__` there (ihororlovskyi/skills-aiassist#460).
2. Triage first checks for candidates after the last `Learnings:` report and offers an ordinary record when there are any; it never starts the record itself (ihororlovskyi/skills-aiassist#444).
3. Steps 1 and 10: events omitted by `--limit` are read or named as a gap; the report gives the range of session records, the skipped events with the reason, and one line per repository (ihororlovskyi/skills-aiassist#564).
4. Triage step 1 checks a recipe for completeness against the code and names the gaps in the item; step 4 reconciles the group counts with the files and offers an independent review for a PR with a recipe that changes a live or shared environment (ihororlovskyi/skills-aiassist#499).
5. Step 7, triage step 6 and the Security Model: a recipe that creates files or starts a server is checked in a temporary detached worktree, on a free port when the recipe allows it, stopping only its own process; a costly check may be replaced by `not checkable` or a successful run from this session; changes by others are reported and left alone (ihororlovskyi/skills-aiassist#501).

## [0.0.29] - 2026-12-31 - [0.0.127]

### Added

1. `approval.md` covers decisions, private draft storage and existing imports.
2. `scripts/note_gate.py` and `scripts/test_note_gate.py` check activation and replay.

### Changed

1. **Breaking:** Capture private drafts automatically and require explicit approval for setup and activation.
2. Bind each activation to the reviewed draft, check it for secrets again and serialize writes.
3. Review existing imports in place and preserve withheld notes and evidence in inactive history.

## [0.0.28] - 2026-12-29 - [0.0.127]

### Added

1. `scripts/excerpt_mask.py` provides the local filter used by `scripts/session_events.py`.
2. `scripts/synthetic_contract.py` and `scripts/test_secret_contract.py` exercise
   synthetic credentials, benign controls and excerpt boundaries.

### Changed

1. Mask credentials before shortening excerpts in both transcript views. Preserve withdrawal markers and harmless look-alikes.
2. Use sanitized evidence from the first draft through rereads. Skip quotes that rely on lost line breaks and treat withdrawn text only as history.

## [0.0.27] - 2026-12-29 - [0.0.127]

### Added

1. `session_events.py` marks a typed message the user withdrew by going back to an earlier point: `(rewound)`, or `(rewound, 5 tool calls after it)` when the agent had already acted on it; `--around` marks every record of such a turn. A turn counts as withdrawn when another message, a notification included, took its place. A compaction does not mark the messages before it. Codex transcripts carry no such links and are never marked (ihororlovskyi/skills-aiassist#442).

### Changed

1. `SKILL.md` and `candidates.md`: a rewound message is on its own no decision, correction or permission (ihororlovskyi/skills-aiassist#442).

## [0.0.26] - 2026-12-19 - [0.0.125]

### Changed

1. Step 5 and triage step 2: a skill whose installed copy links (`readlink`) into the session's own working tree is targeted by its source file path, and triage offers an edit of that source delivered with the other items of the repository (version bump, the skill's CHANGELOG) instead of an improvement request; copies and links into another repository keep the ban on editing the installed copy (ihororlovskyi/skills-aiassist#371).

## [0.0.25] - 2026-12-11 - [0.0.124]

### Changed

1. Notes keep only the rule and its `Target` in the imported file; `Rung`, `Confidence`, `Quote`, `Check` and the starting root with the session id go into `docs/session-learnings/evidence.md`, which nothing imports; triage reads and removes both by the rule's opening words; the chain measure counts only the draft's imported part; old-form notes stay valid and are never migrated on their own, triage offers moving the evidence of a surviving one as its own approval item (ihororlovskyi/skills-aiassist#104).
2. Triage trail: each removed note is logged in `docs/session-learnings/applied.md` (nothing imports it); a vanished note is looked up there and in `declined.md` (ihororlovskyi/skills-aiassist#119).
3. Triage with a PR delivery: the item names the delivery and its approval requests the branch, commit, push and PR; a note stays with `Pending: <PR>` until the rule is on the default branch, a closed PR returns it to the queue, the report lists such items, and a code item is its own PR (ihororlovskyi/skills-aiassist#123).
4. Triage of foreign notes folders: each is classified (confirmed wrong root, another session's own root, origin unknown) and only a confirmed wrong root is offered as a move (ihororlovskyi/skills-aiassist#118).
5. Checked, no change needed: the chain-contract paragraph of #112 and the foreign-target rules of #82 and #119 (reading the target repository's instructions, a worktree, `origin/<default>`, the set comparison, the report line) are already in the text; the agentflow side of #112.3 is outside this repository (ihororlovskyi/skills-aiassist#82, #112).
6. Step 8 and `notes.md`: on a non-default branch with an open PR or MR or an upstream, a missing setup uses the local variant (exclude file, no pointer, `not wired`) even when this session worked on the branch, so no tracked setup edit joins the branch's next commit; the report says the tracked setup waits for a triage on the default branch (ihororlovskyi/skills-aiassist#325).
7. Step 8, step 10 and the Security Model: when the environment forbids writing into the root (a background session, a refused edit), nothing is written around the ban; the notes go into the report in full as a ready block for `docs/session-learnings/AGENTS.md` with the reason and where to rerun the skill, and the run ends `Learnings: 0 -> none`; the writability is checked before step 7 so no chain is measured for such notes (ihororlovskyi/skills-aiassist#316).
8. Step 5, triage step 1, `notes.md` and `placement.md`: a lesson needed to work in a repository, also about the shell, Git, tools or accounts, targets that repository's instruction file; the global file is kept for what concerns no repository, with a one-line reason in the note; triage does not propose a convention into a global file but shows the repository target (one item per repository, or a request to the owning skill); a placement criterion says a repository must work after a fresh clone without global settings; approval of every edit is unchanged (ihororlovskyi/skills-aiassist#351).
9. Triage step 4 and step 7: batch triage when the notes are too many to read as full items (grouped by delivery, one line per item, exact diffs in a file outside the repository, one combined item for moving the evidence of old-form notes); step 7 allows one scripted prune when each note block matches once, the file is re-read before the write, notes absent at the start stay and a blank line is kept before every `## ` heading (ihororlovskyi/skills-aiassist#357).
10. Triage step 4, step 7 and `notes.md`: an approval of "all" does not cover an item or sub-number marked `Conflict:`, which waits for its own answer; a note whose rule goes to two targets is one item with a sub-number and a `Pending:` line per target and is pruned only when every target is applied; the `applied.md` line for a note removed without an edit of a target records `no edit:` with where the rule already is or the request link (ihororlovskyi/skills-aiassist#357).
11. Step 1, `candidates.md` and the Security Model: `scripts/session_events.py` (read-only, masked, bounded, no network, no writes) lists the typed messages, failed results with the later call that worked, and compactions after the previous report line or for the whole session, and prints a record with its neighbors with `--around`, replacing the hand-written transcript script; masking covers `gh[pousr]_` tokens, `Bearer` and `--token` values after a space and hyphenated names such as `PRIVATE-TOKEN`, a typed message saved as blocks is listed, a transcript with invalid UTF-8 is read with replacement characters and a tool call with a non-object input and a Codex record with a non-object payload are skipped, Codex assistant messages are read so a report line sets the boundary, `--limit` also cuts the compactions list, two session IDs that both resolve are listed as ambiguous (exit 3), and a Codex `bash -lc` command is matched by its script's program, and an exit line after header lines or a JSON `exit_code` after a long output marks a failure, and a name that merely contains a keyword (`KeyError`, `passed`) is not masked, a session ID that matches several files is ambiguous (exit 3), failed results next to typed text in one record are listed, `<tool_use_error>` results are named in the docs, a JSON `exit_code` counts only at the end of a result, a call without an ID is not mapped, and `--around` is described as masked and whitespace-collapsed; the Security Model names what it reads and prints (ihororlovskyi/skills-aiassist#228).

## [0.0.24] - 2026-12-08 - [0.0.122]

### Changed

1. The fallback chain-size recipe names the host, the file set and the source of the limit; when it disagrees with a project checker, incompatible figures are not added and no cut is proposed before the cause is found; the recipe prints the Codex chain and the notes file size apart (`notes=<bytes>`), never summed into a host's number (ihororlovskyi/skills-aiassist#117).
2. The orchestrated-call list in `SKILL.md` is replaced by a short paragraph: `--auto` applies to recording only, results go back to the caller, `triage --auto` runs as `triage`; the full chain contract stays with the calling workflow (ihororlovskyi/skills-aiassist#112).

## [0.0.23] - 2026-12-07 - [0.0.122]

### Changed

1. Recording and triage reports no longer end with a `Next step:` line: the report ends with `Learnings: <n> -> <file>`, and a chain over the size limit is reported as bytes over the limit with a note that a triage is due.

## [0.0.22] - 2026-12-02 - [0.0.120]

### Changed

1. The description and the orchestrated-call text no longer name another plugin's chain or its stages; an installed orchestrating workflow is described generically (ihororlovskyi/skills-aiassist#241).

## [0.0.21] - 2026-12-01 - [0.0.118]

### Changed

1. Triage for a target in another repository: check the default branch ref instead of the clone's working tree (no fetch), read that repository's instructions and put what the edit requires into the item, use a new worktree when the clone holds another session's work, and report those worktrees (ihororlovskyi/skills-aiassist#82).
2. Triage compares the notes with the shown list, names vanished notes with their fate, and keeps a note declined by another session declined; the report lists notes handled meanwhile. The `applied.md` trail is not added (ihororlovskyi/skills-aiassist#119).
3. Triage offers a higher-rung item with code as its own delivery item apart from prose lines (ihororlovskyi/skills-aiassist#123).
4. Chain size recipe for a draft: size on disk plus `len(draft.encode())`, taken before writing (ihororlovskyi/skills-aiassist#104).

## [0.0.20] - 2026-12-01 - [0.0.117]

### Changed

1. Triage step 4: items are numbered `N.` and their fields and separately approvable edits `N.1.`, `N.2.`, written as text; the record and triage reports use the same numbering (ihororlovskyi/skills-aiassist#226).
2. Step 8 and the root pointer recipe: with no root `CLAUDE.md` while the host already loads the root `AGENTS.md`, the pointer goes into `AGENTS.md` and no `CLAUDE.md` is created (ihororlovskyi/skills-aiassist#210).
3. Triage prune: a run section left without notes is removed with its heading by the same exact replacement, the file ends with one newline, and `declined.md` headings are created only when a note moves in; a heading with no notes counts as 0 notes (ihororlovskyi/skills-aiassist#193).
4. Chain size: `project_doc_max_bytes` bounds only the project chain; the Codex home file is shown as a separate figure, and the Claude Code import of the notes is a separate context cost (ihororlovskyi/skills-aiassist#117).
5. Triage moving a notes folder from another repository: every file is listed with its destination first, repository privacy rules keep the data there, and deletion is a separate approval item re-checked before applying; provenance metadata and test scenarios remain open (ihororlovskyi/skills-aiassist#118).

## [0.0.19] - 2026-11-23 - [0.0.116]

### Changed

1. Step 3: a rule that names a cause is checked against the cause (timestamps, log line, code), not by a documentation search. A cause not verified lowers confidence to `medium` with `cause not verified`, and triage checks the cause too (ihororlovskyi/skills-aiassist#122).

## [0.0.18] - 2026-11-16 - [0.0.114]

### Changed

- Mentions of renamed skills updated (`agent-instructions` to `maintain-agents-md`); no other change.

## [0.0.17] - 2026-11-15 - [0.0.113]

1. The `description` and the introduction no longer present the skill as the last link of the `agentflow` chain: it stands alone, and the chain is named only as one optional caller when installed. Triggers and boundaries are unchanged.

## [0.0.16] - 2026-11-15 - [0.0.112]

1. Moved from the `agentflow` plugin (`sentimony/agentic-workflow` v0.0.30, skill 0.0.15) to the `skills` plugin; the tree is otherwise unchanged except the points below.
2. The `agentflow` chain (`finalize`, `resolve-issue`) is optional context: the skill no longer links to the sibling `resolve-issue/run-contract.md` and says it does not need `agentflow`.

## [0.0.15] - 2026-11-13

1. Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.14] - 2026-11-13

1. Recording measures the chain with the draft before appending and ends with ``Next step: `/session-learnings` - triage, chain over limit by <n> B`` when the chain is over the limit or the margin is small; triage does the same when it stays over (`20261024-0224`).
2. The Codex chain measurement includes `~/.codex/AGENTS.md` or `$CODEX_HOME/AGENTS.md`.

## [0.0.13] - 2026-11-13

1. Description rewritten as a thesis followed by `Use when ...` without `You MUST`, cutting
   its context cost (`20261111-2220`).

## [0.0.12] - 2026-11-10

1. Drop `--auto` from the `argument-hint`, which is now `[triage]`: the flag comes only
   from an orchestrating chain and applies to recording only (`20261030-0358`).
2. Keep confidence for the strength of the evidence and record an unverified check as
   `Check: not checkable - <why>` without lowering the level; the report names broader
   triage-due conditions: many notes, conflicting or stale notes, and a lesson that
   repeats despite its rule (`20261029-2039`).

## [0.0.11] - 2026-11-07

1. Name `agent-instructions`, the new name of `maintaining-agent-context`.

## [0.0.10] - 2026-11-07 - [0.0.22](https://github.com/sentimony/agentic-workflow/releases/tag/v0.0.22)

1. State that `triage --auto` runs as plain `triage`, listing items and waiting for
   approval, and tie the `--auto` note to the `argument-hint` (`20261003-1418`).

## [0.0.9] - 2026-11-04 - [0.0.20](https://github.com/sentimony/agentic-workflow/releases/tag/v0.0.20)

1. Verify the full import chain to the notes before reporting `import`.

## [0.0.8] - 2026-11-03 - [0.0.19](https://github.com/sentimony/agentic-workflow/releases/tag/v0.0.19)

1. Triage re-reads the notes before pruning and removes each note by an exact single
   replacement, keeping notes appended meanwhile; it counts bulleted and numbered notes
   by structure and reports an unrecognized file instead of 0.
2. A skill defect gets the target `skill <name> (<repository>)` and becomes an
   improvement request in triage, never an edit of an installed copy; deduplication
   searches open requests for that skill.
3. When the project size check may not run in the notes root, recording measures the
   chain with the skill recipe, and the report says how the number was taken.
4. The skill size recipe walks only tracked or new non-ignored nested `AGENTS.md`
   files, so gitignored fixtures no longer inflate the number; recording measures the
   root target with `root-only` (that file plus the notes); the report names the
   heaviest leaf and does not present an ignored or `evals`/`workspace` leaf as a
   budget overrun.

## [0.0.7] - 2026-11-01

1. Use the shared manual/auto stage transition contract and return orchestrated results
   to resolve-issue; preserve current permissions, critical user decisions and delivery gates.

## [0.0.6] - 2026-11-01 - [0.0.15](https://github.com/sentimony/agentic-workflow/releases/tag/v0.0.15)

1. Use the agentflow plugin identity in current references while preserving skill
   behavior and historical state.

## [0.0.5] - 2026-10-29

- Under `--auto`, `finalize` starts this skill in the same turn after a successful
  `merge`, `squash`, `pr`, `keep`, or `discard`.
- The notes root is the main checkout of the session's repository: the Git repository of
  the directory the session started in, which a subagent inherits from its parent. A note
  about another repository goes into this root with `Target` naming it, never into a notes
  folder in that repository.
- Only a line ending in the bare path imports the notes. The report says `import`,
  `mention only`, or `not wired`; recording leaves a mention in a code span or without `@`
  as it is and adds no second pointer, and triage offers the replacement for approval.
- The chain-size recipe adds the notes only when the root imports them by a bare path.
- Triage first lists the notes files of the current root, of repositories its instruction
  files name, and of repositories the session opened, with the number of notes in each,
  without scanning the file system, and triages every non-empty one. A notes folder in
  another repository is offered as a move item for approval. The report adds
  `Notes files: <path> (<n>), ...`.

## [0.0.4] - 2026-10-27

- Rename only: the plugin `awf` is now `aw`; the text changes only that name.

## [0.0.3] - 2026-10-27

- Description drops how the notes are linked and what each note carries; the body still
  covers both.
- The notes root is the main checkout of the repository the work happened in (the first
  entry of `git worktree list`, or the clone from the brief), not the working directory of
  the process, so a subagent that worked in a worktree of another repository writes there.
  A note about a further repository goes into its notes when that folder already exists
  and is ignored there.
- In a checkout with someone else's uncommitted changes, on someone else's branch, on a
  detached HEAD, or mid-operation, setup changes no tracked file: the folder is ignored
  through the local exclude file (`--git-path info/exclude`), no pointer is added, and the
  report says the notes are not wired.
- The report names the chosen root, how the folder is ignored, and whether the notes are
  wired, and its last line before `Next step` is `Learnings: <n> -> <file>`.
- Notes and setup lines are written with the file edit or write tool, never a shell
  heredoc or `echo >>`.
- After a context compaction, quotes come from the session transcript (Claude Code JSONL
  or Codex thread), read with a script; the compaction summary is quoted only as a last
  resort, as `agent` with at most `medium` confidence.
- A recipe note is run in the form it is written before it is recorded, and again in
  triage once the user approves it; its flags are copied verbatim.
- Triage moves declined notes into `docs/session-learnings/declined.md`, which nothing
  imports, instead of leaving them in the loaded notes file.

## [0.0.2] - 2026-10-22

- Description opens with "You MUST use this when", names the end of the awf chain as a
  trigger, and separates the skill from `maintaining-agent-context`.
- Recording asks no questions: each learning goes, with its quote and intended target,
  into the gitignored `docs/session-learnings/AGENTS.md` of the session's repository.
  A one-time setup adds the `.gitignore` line, `docs/session-learnings/CLAUDE.md` with
  `@AGENTS.md`, and a link in the root `CLAUDE.md` (Claude Code) or `AGENTS.md` (Codex,
  Antigravity, or any host when the root `CLAUDE.md` only imports `AGENTS.md`).
- New triage mode (`triage` argument or a request to sort the notes): moves each note to
  its target after approval, measures the heaviest instruction chain through the target
  before and after the edit, and prunes applied notes.
- Every candidate carries a verbatim quote from the session and a confidence level;
  only text a person typed counts as a user correction, never hook output, system
  reminders, tool results, or a parent agent's prompt to a subagent.
- New step: each candidate is checked against the environment (remote, path, script,
  flag) with read-only means before it is drafted.
- New enforcement ladder: structure, type, check or lint, test, prose; mechanical rules
  are proposed as a check or a hook, and a learning that recurs moves up a rung.
- The target file is re-read right before each edit, and edits land on top of others'
  changes.
- Earlier notes are never rewritten: a corrected note is appended with `Supersedes:`, and
  triage removes the note it replaces.
- A repeat run in the same session collects only events after the previous report;
  deduplication also covers skill improvement requests the session already wrote.
- Rule form follows the failure: prohibition, recipe, template slot, or condition; rules,
  not stories of the session.
- More placement surfaces: files read during review, a glossary, a decision record for
  hard-to-reverse trade-offs, and a "why" comment beside the code.
- The result ends with `Next step: none - chain complete`.
- New `references/` (candidate records, ladder and placement, notes folder and chain
  size) and a `## References` section.

## [0.0.1] - 2026-10-18

- Initial release: candidates from actual session events, a four-part filter, placement
  by the narrowest scope including the user's global files and other repositories,
  deduplication against instructions, code, and configuration, drafts matched to the
  target file and its size limit, approval before any edit, and commits only on request.

[0.0.7]: https://github.com/sentimony/agentic-workflow/releases/tag/v0.0.18
