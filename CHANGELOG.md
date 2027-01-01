# Changelog

Repository-level changelog. Versions here are repository git tags (`v0.0.N`); each skill
has its own `CHANGELOG.md` and `metadata.version`. Numbering restarted at
`0.0.1`: releases `v1.0.0` to `v1.58.18` are `0.0.1` to `0.0.97` in order (`1.37.0` had
no tag and is part of `0.0.51`), and each skill's versions count its own
`CHANGELOG` entries from `0.0.1`.

## [0.0.127] - 2027-01-01

### Security

1. `gh-switch` 0.0.20 sends the project's GitLab token only to the HTTPS address the user confirmed in `~/.sentimony/skills/gh-switch/gitlab-hosts.md`; before, the token went to whatever host the remote named. `--exec` runs only built-in `gh` commands and refuses those that print a stored token (skills-aiassist#488).
2. `branch-finish` 0.0.28 updates merge requests through `gitlab_api.py` of `gh-switch` instead of its own call with the token (skills-aiassist#488).
3. `agent-browser-debug` 0.0.16, `playwright-debug` 0.0.25 and `debug` 0.0.27 keep credentials and raw page content out of captured evidence: output is sanitized, reduced to safe fields or omitted (sentimony/skills#189).
4. `session-learnings` 0.0.28 masks credentials before it shortens transcript excerpts (sentimony/skills#191).
5. `verify-gate` 0.0.20 scans scope changes locally, shows sanitized output and reports what it could not analyze as a coverage gap (sentimony/skills#190).
6. `cross-review` 0.0.32 screens the selected inputs before a review leaves the machine and keeps a flagged reviewer answer local (sentimony/skills#194).

### Added

1. `gh-switch` 0.0.20 adds `scripts/gitlab_api.py` for project-scoped GitLab API calls and `--account` for one command in a repository the helper does not check (skills-aiassist#488).
2. `cross-review` 0.0.31 names the reviewer, model, effort and round before it starts and, with the Chytanka hook connected to Codex, speaks short statuses beside the review (skills-aiassist#397, #483).
3. `session-learnings` 0.0.27 marks typed messages the user withdrew in Claude Code transcripts; Codex transcripts do not record it (skills-aiassist#442).

### Changed

1. **Breaking:** `gh-switch` 0.0.20 stops GitLab calls until the user adds the project's `API` row to `gitlab-hosts.md`, with `SSH_HOST` for an SSH alias; an `http://` remote has to move to SSH or HTTPS. GitLab failures have their own exit codes 7, 8 and 9 (skills-aiassist#488).
2. **Breaking:** `gh-switch` 0.0.20 runs a write through `--exec` only when its repository is a remote of the project and the account is clear, or when `--account` names the account; it turns off the prompts of `gh` for the write and always refuses aliases and extensions. `--exec` now runs `gh` in the `--cwd` directory instead of the current one (skills-aiassist#488).
3. **Breaking:** `gh-switch` 0.0.20 no longer looks for an old `GH_ACC` line in `.env/.env` during a check and adds a missing account row only on stronger evidence. When it adds none, put the project's row into `accounts.md` before a write (skills-aiassist#488).
4. **Breaking:** `session-learnings` 0.0.29 keeps new notes as private drafts; setup and each activation need explicit approval (sentimony/skills#192).
5. **Breaking:** `agent-browser-debug` 0.0.16 no longer signs in through `fill` or passes gateway headers through `--headers` or `set headers`: the user signs in by hand, or a separate local browser process reads the values itself. Snapshots and other captures need a local sanitizer or are omitted (sentimony/skills#189).
6. **Breaking:** `playwright-debug` 0.0.25: `LOGIN` in `console_audit.py` takes only a path and the user signs in by hand in a headed browser from an interactive terminal; a page that leaves the approved origin counts as a navigation error; `with_server.py` no longer writes server log files and discards the output of the command it runs, so the automation has to write its own sanitized artifact; the example in `SKILL.md` needs `BROWSER_EVIDENCE_DIR` for it (sentimony/skills#189).
7. **Breaking:** `cross-review` 0.0.32 needs the Git worktree root in `--repo` when `--target` is given, leaves untracked `.env/` files and paths that are not regular files out of a working-tree target, and does not resume a review that lacks a record of its inputs or whose requirement document, material file or target revision is gone (sentimony/skills#194). Since 0.0.31 it also does not resume a Codex review that ends with a spoken paragraph (skills-aiassist#397).
8. **Breaking:** `branch-finish` 0.0.29 forces the deletion of a local branch only with explicit permission for force deletion that names the branch, and only when the trees are equal; it refuses the base and default branch. It passes the squash title as data and rejects one that is blank, holds control characters or bidirectional controls, or is longer than 72 characters (sentimony/skills#196).
9. `gh-switch` 0.0.21 says once after each switch that it affects every session sharing the `gh` configuration (sentimony/skills#193).
10. `transfer-context` 0.0.19 names the checkout with `--repo` and hands over a checkpoint when the new session lacks the skill (skills-aiassist#449).
11. `maintain-agents-md` 0.0.33 and `gh-switch` 0.0.19 use made-up names in tests (sentimony/skills#187).
12. `AGENTS.md` asks to open `agent-cli-gotchas` before writing a brief for an agent too (sentimony/skills#195).

### Fixed

1. `cross-review` 0.0.31: the spoken paragraph of the Chytanka hook no longer lands in `review.md` of a Codex review (skills-aiassist#397, #482).
2. README: the Antigravity install command names `v0.0.127`.

## [0.0.126] - 2026-12-28

### Added

1. `cross-review` 0.0.29-0.0.30 ends every review with one result block: `Readiness`, a table with the four verdicts and the finding counts, details, and a `Used` line with the model, skill versions, tokens and cost. It adds the reviewers `pi` and `opencode`, `--fast` for Codex, `--exclude`, a closing full round after several delta rounds, and names the unreviewed commits of a branch with an open pull request (sentimony/skills#181 and skills-aiassist#304, #406, #411, #423).
2. `request-review` 0.0.22-0.0.23 shows the same result block and asks the reviewer for English finding labels and one-word IDs (sentimony/skills#181).

### Changed

1. `cross-review` 0.0.29-0.0.30 runs one reviewer by default, the opposite CLI; `agy` (formerly `antigravity`) runs only when named. It takes the short flags `-a`, `-m` and `-e` or the same words without flags, drops the effort `max`, and defaults the Claude reviewer to `claude-opus-5-6`. The rules for rounds and the short path moved from `SKILL.md` to `rounds.md` and `short-path.md` (skills-aiassist#93, #177, #366, #376, #405, #423).
2. `cross-review` 0.0.29 and `request-review` 0.0.22 share one rule for `UNASSESSED`: host evidence with its command and output closes a gap (skills-aiassist#412).
3. `plan-crafting` 0.0.38, `inline-plan-dev` 0.0.29 and `subagents-implement` 0.0.31 name one default reviewer in their security models (sentimony/skills#181).
4. `received-review` 0.0.25 moves the hashing recipe to a reference (skills-aiassist#67).
5. `transfer-context` 0.0.17-0.0.18 adds the short commands `s`, `r` and `c` and a sharper description, and names the migration steps without `npx skills` commands (sentimony/skills#178, sentimony/skills#179).
6. `AGENTS.md` gains numbered rules for branches, worktrees and replies (sentimony/skills#182).

### Fixed

1. `dashfix` 0.0.22-0.0.23: the `commit-msg` hook checks the comment lines git keeps, follows `core.commentChar` and `core.commentString`, skips the diff of `git commit -v`, and needs `awk` instead of perl. Reinstall the copies of the hook after this update (sentimony/skills#180, sentimony/skills#183).
2. `cross-review` 0.0.29 reads findings with unusual or missing IDs that earlier versions lost (sentimony/skills#181).
3. README: the Antigravity install command names `v0.0.126`.

## [0.0.125] - 2026-12-19

### Added

1. `playwright-debug` 0.0.24 adds a shell quoting rule for URLs, a recipe for a render error gone from the final DOM, computed-style and animation comparisons, an `iframe` host page through `page.route`, and an observation profile in the `console_audit.py` checkpoint (skills-aiassist#100, #341, #368).
2. `request-review` 0.0.21 carries `target_current` in the result and the handoff (skills-aiassist#95).

### Changed

1. `commit-all` 0.0.31 shortens the arguments to `pr-d`, `pr-r` and `ses`, accepting the old forms in this version, and `push` refreshes the title and description of an open pull request (sentimony/skills#173).
2. `agent-browser-debug` 0.0.15 checks the top element before a synthetic event, waits for Chrome's CDP prompt, closes only its own tabs and points to computed styles for colours (skills-aiassist#125, #328, #331).
3. `cross-review` 0.0.28 requires an ancestor range base, checks the Antigravity result format and lets the host set `target_current` (skills-aiassist#307, #365, #373).
4. `maintain-agents-md` 0.0.32 reports a repeated audit as a delta (skills-aiassist#367).
5. `plan-crafting` 0.0.37 keeps fixture values synthetic and clarifies symbol closure (skills-aiassist#86).
6. `session-learnings` 0.0.26 targets a skill linked into the session's own working tree by its source file (skills-aiassist#371).

### Fixed

1. README: the Antigravity install command names `v0.0.125`.

## [0.0.124] - 2026-12-12

### Added

1. `agent-browser-debug` 0.0.13-0.0.14 names its session after the skill and gains an automation profile, visual comparison, clipboard, iframe and tab recipes (sentimony/skills#164 and skills-aiassist#71, #317, #326, #328, #331, #345).
2. `playwright-debug` 0.0.23 adds a visual comparison and colors section and the dependency-free `png_colors.py` reader (skills-aiassist#125, #341).

### Changed

1. `commit-all` 0.0.30 delivers unpushed commits of the session across repositories, moves post-squash commits to a new branch, stops on foreign changes being written and handles restricted file names (skills-aiassist#203, #215, #217, #229, #289, #299, #319, #323, #354).
2. `gh-switch` 0.0.18 adds `--exec` for `gh` calls, a GitLab API recipe, stops write commands without a known account and treats more `pr` subcommands as writes (skills-aiassist#324, #333, #355, #360).
3. `secret-hygiene` 0.0.12 adds a keyring-account recipe for `gh` output (skills-aiassist#300).
4. `transfer-context` 0.0.16 checks claims about state outside the worktree on resume (skills-aiassist#338).
5. `cross-review` 0.0.27 adds a short path for tiny diffs, out-of-tree evidence, round scope, `--material`, runner-appended brief sections and a loop stop (skills-aiassist#81, #304, #307, #335, #336, #337).
6. `maintain-agents-md` 0.0.31 checks `package.json` scripts, linked Markdown files and skill names, adds the global-settings dependency check and `reference_outline.py` (skills-aiassist#107, #194, #352, #358, #364).
7. `session-learnings` 0.0.25 keeps evidence in a separate file, logs triage in `applied.md`, delivers through pull requests, targets the repository by default and adds `session_events.py` (skills-aiassist#104, #118, #119, #123, #228, #316, #325, #351, #357).

### Fixed

1. README: the Antigravity install command names `v0.0.124`.

## [0.0.123] - 2026-12-08

### Added

1. `reverse-cross-review` 0.0.1 compares independent Codex and Claude Code patches
   with an Antigravity read-only review and an evidence-based host decision
   (sentimony/skills#159).

### Fixed

1. README: the Antigravity install command names `v0.0.123`.

## [0.0.122] - 2026-12-08

### Changed

1. `cross-review` 0.0.24-0.0.26 shares the review method, raises the default round limit
   to ten, and uses the Carbon default for Antigravity. Follow-ups refresh defaults,
   accept annotated disposition authors and complete intake after each round
   (sentimony/skills#153 and skills-aiassist#238, #295, #296, #297).
2. `skills-workflow` 0.0.2 routes clean cross-agent reviews through intake (skills-aiassist#295).
3. `branch-finish` 0.0.26-0.0.27 uses the pull request title and body for squash and
   adds switch-only and already-merged cleanup paths (sentimony/skills#157 and skills-aiassist#98).
4. `commit-all` 0.0.26-0.0.29 accepts explicit natural-language requests, handles draft
   and ready transitions, prepares the PR body for squash and resolves delivery when
   the tree is already clean or the finishing skill is unavailable (sentimony/skills#160).
5. `gh-switch` 0.0.17 and `secret-hygiene` 0.0.11 keep credential values out of shell
   variables and describe local transcript cleanup (sentimony/skills#150).
6. `session-learnings` 0.0.23-0.0.24 ends reports with the learning count and file path,
   and clarifies chain sizing and orchestrated recording (sentimony/skills#152, #160).
7. `plan-crafting` 0.0.35-0.0.36 clarifies RED examples and joins `inline-plan-dev`
   0.0.28 and `subagents-implement` 0.0.30 in running intake after every completed
   cross-agent round (skills-aiassist#92, #295).
8. `maintain-agents-md` 0.0.30 improves scoped updates, ignored-directory sizing and
   reference diagnostics (sentimony/skills#160).
9. `playwright-debug` 0.0.22 binds console audit checkpoints to the checkout and requires
   an explicit deployed URL before using it (sentimony/skills#160).
10. `request-review` 0.0.20 separates independence and coverage, `tdd` 0.0.23 clarifies
    new-API RED, and `verify-gate` 0.0.19 makes capture evidence conditional and shows
    the claim delta (sentimony/skills#160).
11. `received-review` 0.0.24 records zero decisions for a complete clean review and
    leaves automatic round limits with the review runner and caller (skills-aiassist#295).

### Fixed

1. `doc-preview` 0.0.14 renders YAML front matter in a code block (sentimony/skills#149).

## [0.0.121] - 2026-12-02

### Changed

1. `gh-switch` 0.0.16: the migration hint and `--migrate` output name the project's `--cwd`, and an unreadable `git remote -v` stops the github.com check instead of skipping the switch (ihororlovskyi/skills-aiassist#252, #169).
2. `transfer-context` 0.0.15: `resume-check` reports `not-found` for a missing checkpoint file and a `reason` for `invalid` (ihororlovskyi/skills-aiassist#254).
3. `cross-review` 0.0.23: step 8 reports fixes that no reviewer saw, lets a zero-findings goal override **Skip**, and stops recurring findings with a design decision (ihororlovskyi/skills-aiassist#239, #253).

### Fixed

1. `skills-workflow` 0.0.1: the `description` is quoted, so the frontmatter parses as YAML and `gh skill publish` accepts the skill; the text is unchanged and the skill, not published before, keeps its version.
2. README: the version column shows `cross-review` 0.0.23, `gh-switch` 0.0.16 and `transfer-context` 0.0.15, and the Antigravity install command names `v0.0.121`.

## [0.0.120] - 2026-12-02

### Added

1. `skills-workflow` 0.0.1: an index of the skills plugin workflow (skillflow), with the order of the skills, a transition table and the mapping of review consequence types to skills. The README section "Agentic Workflow" is now "Skills Workflow" (ihororlovskyi/skills-aiassist#241).
2. `scripts/check_skill_refs.py` and its test: CI fails when a skill names a current skill of another plugin, and when `request-review` or `received-review` names any other skill. The foreign names come from the committed snapshot `scripts/foreign-skills.json` (source commits and date), so the check needs no network; a separate step compares the snapshot with the live `main` of both sources and only warns (ihororlovskyi/skills-aiassist#241, #264).
3. `transfer-context` 0.0.14 no longer depends on the `cross-agent` launcher: delegated sessions come from a file given with `--delegated-sessions <file>`, and the CI waiver for `transfer-context` is removed.

### Changed

1. Skills of this plugin no longer name or depend on skills of the `agentflow` and `cross-agent` plugins: `debug` 0.0.26, `doc-preview` 0.0.13, `inline-plan-dev` 0.0.27, `parallel-agents` 0.0.22, `plan-crafting` 0.0.34, `session-learnings` 0.0.22, `subagents-implement` 0.0.29, `tdd` 0.0.22 and `worktree-isolation` 0.0.19.
2. `request-review` 0.0.19 and `received-review` 0.0.23 name no other skill and work as independent skills; `received-review` names the consequence of a resolution by type (`verification`, `spec change`, `plan change`) instead of a skill.

## [0.0.119] - 2026-12-02

### Changed

1. `plan-craft` is renamed back to `plan-crafting` 0.0.33, `implement` to `inline-plan-dev` 0.0.26 and `finalize` to `branch-finish` 0.0.25 by directory rename, with no other content change; `plan-craft`, `implement` and `finalize` move to the `Deprecated` group. A recorded `implement` or `plan-execution` execution mode keeps working in `inline-plan-dev`. The `agentflow` plugin keeps its own `plan-craft`, `implement` and `finalize`.
2. Mentions of the renamed skills are updated in `commit-all` 0.0.25, `cross-review` 0.0.22, `debug` 0.0.25, `parallel-agents` 0.0.21, `received-review` 0.0.22, `request-review` 0.0.18, `scope-triage` 0.0.23, `secret-hygiene` 0.0.10, `skill-crafting` 0.0.16, `subagents-implement` 0.0.28, `tdd` 0.0.21, `verify-gate` 0.0.18 and `worktree-isolation` 0.0.18.

## [0.0.118] - 2026-12-01

### Changed

1. `commit-all` 0.0.24: editor settings directories (`.vscode/`, `.idea/`, `.zed/`) go into a commit that has no `session` limit, and the report names them (ihororlovskyi/skills-aiassist#230).
2. `cross-review` 0.0.21: the secret scan runs before the diff is read; a model name or family that belongs to one reviewer selects it without `--agent`; a requested count with a goal stops when the goal is met (ihororlovskyi/skills-aiassist#158, #103).
3. `session-learnings` 0.0.21: triage of a target in another repository (default-branch check, that repository's rules, a new worktree), notes that vanished or were declined by another session, a separate delivery item for code, and the chain-size recipe for a draft (ihororlovskyi/skills-aiassist#82, #119, #123, #104).
4. `maintain-agents-md` 0.0.29: a deferred recommendation carries a measurable condition, each recommendation gets one of three states, and a directory split is judged after the stale fixes (ihororlovskyi/skills-aiassist#132, #148).
5. `scope-triage` 0.0.22: Route B is a checkable compatibility question, an override holds for the rest of the same task, and a non-interactive run proceeds on Route B when it can check the question itself (ihororlovskyi/skills-aiassist#87).
6. `finalize` 0.0.24: a request to switch back to the base or to delete a branch no longer selects `MERGE_ON_FORGE`; each request maps to its own operation (ihororlovskyi/skills-aiassist#98).
7. `parallel-agents` 0.0.20: one invocation dispatches one wave and returns the remaining units to the controller; read-only help for an inline executor is apart from mutating delegation (ihororlovskyi/skills-aiassist#90).
8. `request-review` 0.0.17: the result reports independence, and a same-implementer pass leaves a required independent review open (ihororlovskyi/skills-aiassist#95).
9. `received-review` 0.0.21: deferred evidence stays pending behavioral evidence with task, criterion and owner and goes to the final gate; the read of a review source is bounded to the named source and its context (ihororlovskyi/skills-aiassist#96).
10. `verify-gate` 0.0.17: an attributable check run earlier can be accepted by the controller, reuse is decided per claim, and the capture-time rule is the same in the body and the reference (ihororlovskyi/skills-aiassist#97).
11. `dashfix` 0.0.21: guidance for a single dash with no partner and a comma before `so` or `but` (ihororlovskyi/skills-aiassist#157).

## [0.0.117] - 2026-12-01

### Changed

1. `commit-all` 0.0.22: `push`, `pr` and `pr-draft` push the branch and open or refresh the pull request themselves (#140).
2. `commit-all` 0.0.23: a message file for hosts without shell stdin, the list form of commit and PR bodies taken from the user's and the repository's instructions, a report line when `pr-draft` finds a ready pull request, and a `HEAD` re-check before the commit (ihororlovskyi/skills-aiassist#203, #232, #229, #215).
3. `session-learnings` 0.0.20: `N.` and `N.1.` numbering of triage items, the pointer in `AGENTS.md` when there is no root `CLAUDE.md`, removal of an emptied run section, the Codex home file kept out of the project chain size, and a file listing with a separate approval before a foreign notes folder is deleted (ihororlovskyi/skills-aiassist#226, #210, #193, #117, #118).
4. `agent-browser-debug` 0.0.12: quoted URLs and route patterns, a login recipe that keeps credentials out of the output, actions on elements without a ref and a render-delay measurement (ihororlovskyi/skills-aiassist#201, #204, #212).
5. `playwright-debug` 0.0.21: recon behind a login stays inside the target container, the server's checkout identity is noted, mocked and real evidence stay apart, and a second clean run no longer hides a single anomaly (ihororlovskyi/skills-aiassist#121, #100).
6. `cross-review` 0.0.20: a gitignored instruction file missing from a linked worktree is named in the brief and no longer stops the reviewer; the Codex limit says the read-only sandbox still executes repository code (ihororlovskyi/skills-aiassist#216, #159).
7. `maintain-agents-md` 0.0.28: the checked-reference count is compared after content moves behind a pointer; global files get a separate surface measurement and rule classification (ihororlovskyi/skills-aiassist#194, #137).
8. `debug` 0.0.24: cleanup keeps evidence artifacts apart from temporary instrumentation, and repeated probes get an information-gain checkpoint (ihororlovskyi/skills-aiassist#94).
9. `plan-craft` 0.0.32: separate staging recipes for plain `mv`/`rm` and for `git mv`/`git rm` (ihororlovskyi/skills-aiassist#86).
10. `implement` 0.0.25: an initial dirty path does not hide this run's own edits from the final review (ihororlovskyi/skills-aiassist#88).
11. `subagents-implement` 0.0.27: resume after a context compaction reconciles `state.json` with the actual state first (ihororlovskyi/skills-aiassist#110).
12. `tdd` 0.0.20: the mutation check restores only its own change and verifies the restoration (ihororlovskyi/skills-aiassist#92).
13. `negafix` 0.0.18: a Ukrainian rewrite example in Write mode (ihororlovskyi/skills-aiassist#221).
14. `frontend-craft` 0.0.18: the reviewer reads files with line numbers (ihororlovskyi/skills-aiassist#161).
15. `vitest` 0.0.20: the audit recipe says how covered lines come from `coverage-final.json` (ihororlovskyi/skills-aiassist#147).

## [0.0.116] - 2026-11-23

### Changed

1. `gh-switch` 0.0.15: `--no-switch` prints the `GH_TOKEN="$(...)"` prefix alone on stdout and the explanation on stderr (ihororlovskyi/skills-aiassist#105).
2. `commit-all` 0.0.21: bare-word arguments `main`, `session`, `repo` with the old flags still accepted for one version, a squash-merged branch check, a foreign untracked file rule, and `push`/`pr` without `finalize` (ihororlovskyi/skills-aiassist#124, #108, #136, #145).
3. `maintain-agents-md` 0.0.27: reflow never starts a line with a list marker, separate diffs for content and reflow, and the scope of approval given on the Phase 4 report (ihororlovskyi/skills-aiassist#106, #138).
4. `plan-craft` 0.0.31: a task that deletes or moves an artifact names its consumers (ihororlovskyi/skills-aiassist#109).
5. `session-learnings` 0.0.19: a cause is verified against logs or code, otherwise confidence is `medium` (ihororlovskyi/skills-aiassist#122).
6. `implement` 0.0.24: aggregate gate coverage check and the execution record after a merge into a protected branch (ihororlovskyi/skills-aiassist#84, #85).

## [0.0.115] - 2026-11-21

### Changed

1. `md-preview` is renamed back to `doc-preview` 0.0.12 by directory rename, with no other content change; `md-preview` moves to the `Deprecated` group. State, marker and temp-directory names (`doc-preview-<uid>`, `.doc-preview-root`) kept the old name all along and are unchanged.
2. Mentions of the renamed skill are updated in `implement` 0.0.23, `plan-craft` 0.0.30, `scope-triage` 0.0.21 and `subagents-implement` 0.0.26.

## [0.0.114] - 2026-11-16

### Changed

1. Fourteen skills are renamed by directory rename, with a patch bump each and no other content change (except that `implement` and `subagents-implement` accept a recorded `plan-execution` or `plan-orchestration` execution mode as their earlier name): `agent-instructions` to `maintain-agents-md` 0.0.26, `plan-crafting` to `plan-craft` 0.0.29, `plan-execution` to `implement` 0.0.22, `plan-orchestration` to `subagents-implement` 0.0.25, `debugging` to `debug` 0.0.23, `review-request` to `request-review` 0.0.16, `review-resolution` to `received-review` 0.0.20, `verification-gate` to `verify-gate` 0.0.16, `branch-finish` to `finalize` 0.0.23, `doc-preview` to `md-preview` 0.0.11, `prose-crafting` to `prose-craft` 0.0.13, `frontend-crafting` to `frontend-craft` 0.0.17, `web-debug` to `playwright-debug` 0.0.20, `webapp-debugger` to `agent-browser-debug` 0.0.11. `plan-craft`, `implement` and `finalize` share their names with skills of the `agentflow` plugin; skill texts that mention both name the plugin. State, marker and temp-directory names recorded under the old names (for example `~/.sentimony/skills/plan-orchestration/` and `doc-preview-<uid>`) are unchanged.
2. Mentions of the renamed skills are updated in `commit-all` 0.0.20, `cross-review` 0.0.19, `echarts` 0.0.22, `negafix` 0.0.17, `parallel-agents` 0.0.19, `scope-triage` 0.0.20, `secret-hygiene` 0.0.9, `session-learnings` 0.0.18, `skill-crafting` 0.0.15, `tdd` 0.0.19 and `worktree-isolation` 0.0.17.
3. `skills.sh.json` follows the `agentflow` format: the "Skills" group lists every skill in README order, and the last group is `Deprecated` (it replaces `Renamed skills`) with every earlier name, `old → new`. CI and `scripts/check_plugin_layout.py` read the new title.
4. `README.md` is reduced to the install commands, a numbered skill table and the workflow line; the plugin description in the three manifests is the same short sentence. `AGENTS.md` records the rename and `skills.sh.json` rules.

## [0.0.113] - 2026-11-15

### Changed

1. `transfer-context` 0.0.13: one threshold mode. Tokens decide the usage level (defaults 100000, 125000 and 150000 whether or not the window is known); `percent` is informational, and a percentage flag or config value stays accepted, converted to tokens against a known window (20261106-1735, point 4).
2. `webapp-debugger` 0.0.10: screenshots are written only to an absolute path outside the repository, and the report lists those paths (20261026-2027).
3. `plan-orchestration` 0.0.24: the six-row final matrix is the default set and `verification-gate` owns the final applicable matrix, as in `plan-execution`. `parallel-agents` 0.0.18: `dispatch-and-briefs.md` no longer anchors the width on "three or four" domains (remaining items of 20260915-1939).
4. `session-learnings` 0.0.17: the `description` and introduction stand alone and name the `agentflow` chain only as an optional caller when installed.
5. `AGENTS.md` states that a plan or spec improving one of this repository's skills contains a `skill-tuning` task for that skill.

## [0.0.112] - 2026-11-15

### Added

1. `transfer-context` 0.0.12 moved here from the `cross-agent` plugin (`sentimony/cross-agent` v0.0.11, skill 0.0.11) and `session-learnings` 0.0.16 from the `agentflow` plugin (`sentimony/agentic-workflow` v0.0.30, skill 0.0.15). Both go to the "Skills" group of `skills.sh.json`; the source plugins drop them in their next releases and `sentimony/marketplace` pins the three new tags together. `transfer-context` keeps looking for the `cross-agent` launcher next to the skill and records `not_captured` without it; `session-learnings` treats the `agentflow` chain as optional context.

### Changed

1. `agent-instructions` 0.0.25: `instruction_refs.py` resolves a path that the root does not hold in the clone `repositories/<owner>/<repo>` named in the same list item or paragraph, and reports a path found in exactly one clone as `skipped (external repo: <clone>)`; Phase 2 says what to do without the script (20261114-0447).
2. `gh-switch` 0.0.14: the helper and `gh` are joined with `&&` in one call, never `;` or a newline (20261114-0448).
3. `cross-review` 0.0.18: every dispositions row names its author (`host`, or `owner` with a date and words); the runner rejects rows without one, the briefs forbid attributing `host` decisions to the owner, and the round report names host-rejected findings (20261112-1757). The plan targeted 0.0.19, but the skill stood at 0.0.17 and this release changes it once.
4. `plan-orchestration` 0.0.23: a rule for skipping the task review and proportional state (20261003-0944). `plan-crafting` 0.0.28: explicit RED and GREEN steps only for self-contained plans (remainder of 20260915-1939; its `scope-triage`, `skill-crafting` and `dashfix` items were already present).
5. CI rejects an unquoted `argument-hint` that starts with `[` and now has tests for the whole `argument-hint` check (20261003-1418, `skills` part).

## [0.0.111] - 2026-11-13

### Changed

1. Flat layout for the 12 remaining skills that still had `references/`: every file moved next to `SKILL.md` and the empty directory removed, with links and path mentions updated and no other content change. `scripts/` stays. Each skill gets a patch bump and its own changelog entry: `agent-instructions` (7 files), `branch-finish` (5 files), `commit-all` (1), `cross-review` (3 files), `dashfix` (4 files), `negafix` (2 files), `plan-orchestration` (5 files), `skill-crafting` (2 files), `typescript` (6 files), `vitest` (1), `web-debug` (1), `worktree-isolation` (4 files). Test and script paths follow the move in `agent-instructions` (`test_contract.py`) and `dashfix` (`test_commit_guard.py`, `dashfix-commit-guard` header); `worktree-isolation/workspace-detection.md` names `scripts/inspect_workspace.py`.

## [0.0.110] - 2026-11-13

### Changed

1. Flat layout for the 13 skills that have no `scripts/` directory: every file of `references/` moved next to `SKILL.md` and the empty directory removed, with links and path mentions updated and no other content change (the second wave after the `cross-agent` pilot). Each skill gets a patch bump and its own changelog entry: `debugging` (2 files), `echarts` (1), `frontend-crafting` (8), `parallel-agents` (4), `plan-crafting` (1), `plan-execution` (4), `prose-crafting` (6), `review-request` (3), `review-resolution` (3), `scope-triage` (2), `secret-hygiene` (3), `tdd` (2), `verification-gate` (4). Mentions of `review-request/references/reviewer-brief.md` in `cross-review` briefs now name `review-request/reviewer-brief.md`, and `cross-review` 0.0.16 follows that path.

## [0.0.109] - 2026-11-13

### Changed

1. `commit-all` 0.0.18 starts only through `/commit-all` (`disable-model-invocation: true`, `agents/openai.yaml` with `allow_implicit_invocation: false`), gains `push` and `pr` handoffs (to `finalize` or `branch-finish`, never run by the skill), `--only-this session|repo`, several repository paths, repositories with only foreign changes, linked-worktree units, preconditions named before the step 0 question, and a stop for a foreign revert of a recent commit; a session file missing from `origin/<default>` is moved to a new branch through a separate worktree (`references/branch-transfer.md`).
2. `agent-instructions` 0.0.23 keeps the effective Codex limit of a trusted project apart from the default-limit compatibility budget, adds the read-only `scripts/instruction_refs.py` path and command check, a Phase 5 size preflight on a temporary copy (`references/proposal-preflight.md`), whole-paragraph reflow with a word-diff proof (`references/paragraph-reflow.md`), and offers the personal-repository declaration when the local limit exceeds the default.
3. `web-debug` 0.0.18 adds a "Network mocking" section and lets the port check skip the server log; `webapp-debugger` 0.0.9 adds user-browser work over CDP with `--pin-tab`, deployed apps behind an access gateway (headers on every `open`, read-only), long `eval` through `--stdin`, and an opt-in persistent profile; `gh-switch` 0.0.13 names an SSH alias that `ssh -G` cannot resolve.
4. `review-resolution` 0.0.18 allows one read-only `gh api` or `gh pr view` fetch of the review source for a URL argument (Security Model updated).
5. `parallel-agents` 0.0.16: an ordering constraint found only at integration is a newly discovered dependency for later waves (small-fixes batch `20260915-1939`).

## [0.0.108] - 2026-11-13

### Changed

1. Descriptions of `doc-preview` 0.0.10, `echarts` 0.0.20, `frontend-crafting` 0.0.15, `web-debug` 0.0.17 and `webapp-debugger` 0.0.8 are rewritten as a thesis plus "Use when ..." without "You MUST" (`skl cost`, chars/3, name plus description: 586 to 545 tokens for the five skills). Trigger conditions and neighbor routing are kept.

## [0.0.107] - 2026-11-13

### Changed

1. Descriptions of `agent-instructions` 0.0.22, `skill-crafting` 0.0.13, `commit-all` 0.0.17,
   `gh-switch` 0.0.12, `debugging` 0.0.21, `tdd` 0.0.17, `typescript` 0.0.23 and `vitest`
   0.0.18 are rewritten as a thesis plus "Use when ..." without "You MUST"
   (`skl cost`, chars/3, name plus description: 938 to 797 tokens for the eight skills).
   Trigger conditions and neighbor routing are kept. `commit-all` changes only its description.

## [0.0.106] - 2026-11-13

### Changed

1. Descriptions of `plan-crafting` 0.0.26, `plan-execution` 0.0.20, `plan-orchestration`
   0.0.21, `scope-triage` 0.0.18, `parallel-agents` 0.0.15, `worktree-isolation` 0.0.15 and
   `branch-finish` 0.0.21 are rewritten as a thesis plus "Use when ..." without "You MUST"
   (`skl cost`, chars/3, name plus description: 671 to 615 tokens for the seven skills).
   Trigger conditions and neighbor routing are kept.

## [0.0.105] - 2026-11-13

### Changed

1. Descriptions of `verification-gate` 0.0.14, `secret-hygiene` 0.0.7, `dashfix` 0.0.19,
   `negafix` 0.0.15, `prose-crafting` 0.0.11, `review-request` 0.0.14, `review-resolution`
   0.0.17 and `cross-review` 0.0.15 are rewritten as a thesis plus "Use when ..." without
   "You MUST", at a lower token cost (`skl cost`, chars/3, name plus description: 894 to
   736 tokens for the eight skills). Trigger conditions and neighbor routing are kept.

## [0.0.104] - 2026-11-12

### Changed

1. `doc-preview` 0.0.9: bare `<sup>`, `<sub>`, `<kbd>` and `<br>` tags without attributes
   render as markup; any other raw HTML is still displayed as text. Previews get mirror
   paths, table of contents, links between Markdown files, folder indexes and a favicon;
   JSON, YAML, TOML, CSV and text files are supported; JSON, YAML and TOML are highlighted
   by a built-in tokenizer (no highlight.js). `<details>` and `<summary>` render as
   accordions. The reply shows the preview address as a Markdown link with short text.
2. `parallel-agents` 0.0.14: roles with both skill names, source-coverage levels for corpus
   research, read-only wave shortcut.
3. `debugging` 0.0.20: agentflow counterparts in the boundaries table; route for live hangs
   and blocked processes. `worktree-isolation` 0.0.14: agentflow counterparts in the
   remaining prose.
4. `branch-finish` 0.0.20: base checked out in another worktree. `plan-orchestration` 0.0.20:
   project plan-closing rule.
5. `typescript` 0.0.22: narrowing `as <Type>` casts in the audit.
6. `scope-triage` 0.0.17, `plan-crafting` 0.0.25 and `agent-instructions` 0.0.21: dated
   artifact names `YYMMDDTHHMM-<name>.md`.

## [0.0.103] - 2026-11-10

### Changed

1. The three platform manifests are back (`.claude-plugin/`, `.codex-plugin/`,
   `.antigravity-plugin/` `plugin.json`) in the standard layout, and the root
   `plugin.json` is removed. In Claude Code 2.1.322 a `git-subdir` marketplace source with
   `path: "."` installs only the repository's top-level files, so the marketplace pins the
   plugin with a `url` source. `check_plugin_layout.py` requires the three manifests and
   rejects a root one; the CI Unicode scan covers the three directories.
2. `agent-instructions` 0.0.20, `dashfix` 0.0.18, `prose-crafting` 0.0.10, `echarts` 0.0.19,
   `typescript` 0.0.21 and `vitest` 0.0.17: `argument-hint: "[audit]"` and the sentence that
   names the `audit` word.
3. `agent-instructions` 0.0.20: inbound-reference search before moving a section, and
   delegated read-only readers whose findings the host verifies.
4. `commit-all` 0.0.16: snapshot check before the commit, and stops for a foreign plan
   journal hunk and a suspicious foreign hunk.

## [0.0.102] - 2026-11-07

### Changed

1. `doc-preview` 0.0.8: rename `scope-check` to `doc-preview`, as announced in 0.0.101.
2. Renames move the skill directory and change only the name and its mentions. The old
   names are listed in the Renamed skills group of `skills.sh.json`, and no files remain
   under them.
3. `scope-triage` 0.0.16, `plan-crafting` 0.0.24, `plan-execution` 0.0.19 and
   `plan-orchestration` 0.0.19: the preview handoff names `doc-preview`.
4. `worktree-isolation` 0.0.13: rename `git-worktree-isolation` to `worktree-isolation`.
5. CI rejects a directory for a name in the Renamed skills group.
6. `branch-finish` 0.0.19, `debugging` 0.0.19, `parallel-agents` 0.0.13, `review-request` 0.0.13,
   `review-resolution` 0.0.16, `verification-gate` 0.0.13, `plan-execution` 0.0.19 and
   `plan-orchestration` 0.0.19: workspace isolation routes to `worktree-isolation`.
7. `agent-instructions` 0.0.19, `plan-execution` 0.0.19 and `plan-orchestration` 0.0.19: rename
   `maintaining-agent-context`, `inline-plan-dev` and `subagent-plan-dev`.
8. `maintaining-agent-context`, `inline-plan-dev` and `subagent-plan-dev` are listed in the
   Renamed skills group.
9. Skills that referenced the old names now route to the new ones; the `plan-orchestration` state
   root is `~/.sentimony/skills/plan-orchestration/`.
10. `plan-execution` and `plan-orchestration` recognize their earlier names in a recorded
    `Execution mode`, and `plan-orchestration` resume also searches the state root before the
    rename, `~/.sentimony/skills/subagent-plan-dev/`.

## [0.0.101] - 2026-11-07

### Changed

1. The root `plugin.json` is the only plugin manifest: it carries `skills` and the Codex
   `interface` under `extensions.com.openai`; no hidden manifests remain. Claude Code,
   Codex and Antigravity installed the plugin and invoked a skill from it (host-matrix-v2).
2. `doc-preview` is removed, and `scope-check` 0.0.7 is the preview skill again; it previews any
   saved Markdown file. The next release renames `scope-check` to `doc-preview`.
3. `web-debug` 0.0.16: Reference Files lists `references/attribution.md`.
4. `scope-triage` 0.0.15: the Step 0 rule applies to requests that activate the skill (`20260915-1939`).
5. `plan-crafting` 0.0.23: the task-level commit is an optional checkpoint (`20260915-1939`).
6. `inline-plan-dev` 0.0.18: the six-row final matrix is the default set; `verification-gate`
   owns the applicable matrix (`20260915-1939`).
7. `subagent-plan-dev` 0.0.18: the skill nominates a wave and `parallel-agents` gives the final
   go or no-go (`20260915-1939`).
8. `review-request` 0.0.12: a coverage gap yields `UNASSESSED` or `FINDINGS`, never a full
   `PASS` (`20260915-1939`).
9. `cross-review` 0.0.13: the review mode is not an argument (`20261003-1418`).
10. `review-resolution` 0.0.15: review and capture times are informational (`20260915-1939`).
11. `verification-gate` 0.0.12: no reruns for ceremony; capture time only when the claim depends
   on it (`20260915-1939`).
12. `branch-finish` 0.0.18: attribution names six outcome labels and the separate cleanup status.
13. `prose-crafting` 0.0.8: the text-only rewrite rule names the notes it keeps (`20261003-1418`).
14. `dashfix` 0.0.17: language examples drop the unverified Polish and German claim (`20261003-1418`).
15. `negafix` 0.0.14: `argument-hint` `[audit|fix] [<path>...]` and the mode words after
   `/negafix` (`20261003-1418`).
16. `skill-crafting` 0.0.11: one-sentence boundary with `maintaining-agent-context`.
17. `echarts` 0.0.18: when to open the bundled examples.
18. `frontend-crafting` 0.0.14: early non-visual checks on partial work (`20261003-1418`).
19. `vitest` 0.0.16: `--help` for `--script` mentions pre/post hooks.
20. `typescript` 0.0.20: the inspect line names the native or next compiler.
21. `secret-hygiene` 0.0.6: a filled-in `grep` example.
22. `debugging` 0.0.18: agentflow `specify`, `implement`, `plan-craft` and `verify` next to the
   standalone routes (`20261027-1500`).
23. `tdd` 0.0.15: agentflow names in the composition table (`20261027-1500`).
24. `git-worktree-isolation` 0.0.12: agentflow names in the boundaries table and `finalize` as a
   cleanup owner (`20261027-1500`).
25. `parallel-agents` 0.0.12: owners named by role with the agentflow and standalone skills
   (`20261022-0252`).
26. `gh-switch` 0.0.11: an unresolved SSH alias gets a `ssh -G <alias>` hint (`20261101-1223`).
27. `commit-all` 0.0.15: hands off to agentflow `finalize`; push and PR go through its gate
   (`20261027-0444`).
28. `maintaining-agent-context` 0.0.18: claims about another repository are checked against its
   default branch (`20261029-2011`).
29. `webapp-debugger` 0.0.7: checks the connection mode with `agent-browser session info` before
   the first navigation (`20261101-0117`).

## [0.0.100] - 2026-11-05

### Changed

1. `doc-preview` 0.0.6: rename `scope-check` and add browser opening, accessible
   code copying, explicit request previews, and independent preview opt-outs.
2. `scope-check`: replace the old skill with an unversioned migration notice and list it
   in the new Renamed skills group.
3. `scope-triage` 0.0.14 and `plan-crafting` 0.0.22: add localized conclusions,
   state-aware next-step prompts, and previews after saving or editing specs and plans.
4. `inline-plan-dev` 0.0.17 and `subagent-plan-dev` 0.0.17: preserve numbered and
   bulleted task checkboxes, execution mode, and preview handoff state.
5. Place ungrouped skills above the groups so the Renamed skills group remains last.

## [0.0.99] - 2026-11-04

### Changed

1. `commit-all` 0.0.14: add the `repo-only` argument to commit only the current repository
   without the step 0 question (`20261104-0507`); step 0 offers the session-only option
   only when a repository holds foreign changes (`20261030-0400`).
2. `gh-switch` 0.0.10: keep the project-to-account mapping in
   `~/.sentimony/skills/gh-switch/accounts.md` (`20261104-0706`); recognise SSH alias
   remotes that `ssh -G` resolves to github.com (`20261101-1223`); document that `--target`
   does not cover commands without `-R`. Breaking: `GH_ACC` and `GL_ACC` are read from
   `accounts.md`; migrate the old `.env/.env` values with `--migrate`.
3. `maintaining-agent-context` 0.0.17: `agents_chain_size.py` skips nested checkouts and
   linked worktrees; snapshot the original in the writing command (`20261101-1221`).
4. `subagent-plan-dev` 0.0.16: keep the state under
   `~/.sentimony/skills/subagent-plan-dev/<project>/<plan-id>/` instead of `.sdd/` in the
   project (`20261104-0706`; the legacy `.sdd/` is still found on resume), and let the
   controller alone write the execution record (`20261027-0338`). `branch-finish` 0.0.17 and
   `inline-plan-dev` 0.0.16 name the new state location.
5. `inline-plan-dev` 0.0.16: optional per-task cross-review and a per-repository `BASE_SHA`
   (`20261104-0912`, `20261104-0915`); reconcile the spec on accepted divergence
   (`20261019-0728`).
6. `plan-crafting` 0.0.21: compute formatting-dependent expected output by script
   (`20261024-2246`).
7. `prose-crafting` 0.0.7 (description without a language list, `20261030-0448`),
   `review-request` 0.0.11 (text-only review severity mapping, `20261003-0939`),
   `scope-check` 0.0.5 (the report names the document kind, `20261031-2038`).
8. `cross-review` 0.0.12, `review-resolution` 0.0.14, `scope-triage` 0.0.13,
   `parallel-agents` 0.0.11, `verification-gate` 0.0.11, `git-worktree-isolation` 0.0.11,
   `debugging` 0.0.17, `tdd` 0.0.14, `skill-crafting` 0.0.10, `dashfix` 0.0.16,
   `negafix` 0.0.13, `secret-hygiene` 0.0.5, `typescript` 0.0.19, `vitest` 0.0.15,
   `web-debug` 0.0.15, `webapp-debugger` 0.0.6, `frontend-crafting` 0.0.13,
   `echarts` 0.0.17: one small text improvement each; see each skill's `CHANGELOG`.

## [0.0.98] - 2026-11-04

### Changed

1. `scope-triage` 0.0.12 and `plan-crafting` 0.0.20: rewrite the skill text to remove
   passages shared with the upstream skill. `plan-crafting` also gives the execution
   choice after a saved plan as a numbered list in the reply text, never an interactive
   question tool (`20261024-2327`).
2. `branch-finish` 0.0.16, `debugging` 0.0.16, `git-worktree-isolation` 0.0.10,
   `inline-plan-dev` 0.0.15, `parallel-agents` 0.0.10, `plan-crafting` 0.0.20,
   `review-request` 0.0.10, `review-resolution` 0.0.13, `scope-triage` 0.0.12,
   `subagent-plan-dev` 0.0.15, `tdd` 0.0.13, `verification-gate` 0.0.10: the LICENSE names
   one copyright holder after a word-run comparison with the upstream skills found no shared
   run of six or more words. `tdd` also renames three headings shared with the upstream.
3. README: add the Plugins table and a Version column in the skills table.
4. Renumber versions from `0.0.1`: the plugin by git tag (`v1.58.18` was `0.0.97`, this release
   is `0.0.98`) and each skill by its own `CHANGELOG` entries. Every skill heading ends with
   the new plugin number. A `v0.0.N` tag is added on each of those commits;
   the old `v1.x.y` tags are kept.

## [0.0.97] - 2026-11-01

1. Move the plugin root and its shared `skills/` directory to the repository root,
   preserving every skill file and version. Add portable and Antigravity metadata,
   retain the Codex compatibility interface, and update active paths and CI checks.
   Three-host installation and invocation verification remains unverified. The owner
   accepted that release risk; follow-up: https://github.com/sentimony/agentic-workflow/issues/29.

## [0.0.96] - 2026-10-31

### Fixed

1. `branch-finish` 0.0.15 and `review-resolution` 0.0.12: pin the six local
   responsibility-boundary attribution links to commit
   `61919613972e63f2c833c1c5ad4744d7c40ad05a`, preserving their targets before a
   repository layout change.

## [0.0.95] - 2026-10-27

### Added

- `commit-all` 0.0.13: a path to another repository's root scopes the run to that
  repository (`20261024-2032`); step 1 stops on an interrupted merge, cherry-pick,
  revert, or rebase and never runs `--abort` (`20261025-0142`), and waits for a
  background writer of the session or commits a `checkpoint` (`20261025-1745`).
- `webapp-debugger` 0.0.5: network mocking before `open`, with `--body` routes ahead of
  the catch-all `--abort` because agent-browser takes the first matching route
  (`20261022-0353`), and a hidden-page check of `document.visibilityState` before timing
  conclusions (`20261022-0041`).

### Changed

- `commit-all` 0.0.13: a clean current repository no longer needs the step 0 question when
  only one other repository has changes (`20261024-2355`); actions after the commit name
  the `aw` plugin instead of `awf`.
- `gh-switch` 0.0.9: no warning about the shared account switch and no offer to switch
  back, anywhere in the workflow (`20261024-2354`).
- `dashfix` 0.0.15: the agent-session hook becomes the bundled perl guard
  `scripts/dashfix-commit-guard`, which judges only the commit message, so a
  dash-replacement script or a heredoc in the same tool call no longer blocks the commit
  (`20261025-2100`).
- `maintaining-agent-context` 0.0.16: `agents_chain_size.py` reports an `@`-imported notes
  folder such as `docs/session-learnings/` outside the Codex budget instead of as an
  `OVER` chain (`20261024-2348`).

### Fixed

- `branch-finish` 0.0.14 and `review-resolution` 0.0.11: `references/attribution.md` links
  point at `plugins/skills/skills/` instead of the `devflow` plugin path removed in
  0.0.94.

## [0.0.94] - 2026-10-27

### Changed

- All 28 skills are in the one `skills` plugin again: the skills of `devflow`, `writing`,
  `skill-crafting`, and `echarts` move to `plugins/skills/skills/`, and those four plugins
  are removed. No skill changes: every `SKILL.md` and skill version stays as in 0.0.93.
- Breaking for plugin installs: this repository no longer hosts a marketplace
  (`.claude-plugin/marketplace.json` is removed, with its stale `awf` entry). The `sentimony`
  marketplace now lives in `sentimony/marketplace`; README "Migrating from 0.0.93" lists the
  uninstall and install commands. `npx skills add` and `skl-x add` are unaffected.
- CI no longer checks a local marketplace: it requires `plugins/skills` to be the only
  plugin and no `.claude-plugin/` at the root.

## [0.0.93] - 2026-10-27

### Added

- `gh-switch` 0.0.8: a missing GH_ACC is added to a gitignored `.env/.env` without asking
  when the account is unambiguous - the only github.com remote owner that is a logged-in
  account, or the one GH_ACC every sibling clone of the same owner names. The helper
  writes the header and the line at the top, keeps every other line byte for byte, and
  reports the addition; otherwise it prints the no-GH_ACC line as before.

### Changed

- `commit-all` 0.0.12: actions after the commit go to awf `finalize`, or to
  `branch-finish` where awf is not installed; `argument-hint` lists the explicit path
  scope the body already accepts.

## [0.0.92] - 2026-10-26

### Changed

- Marketplace: the `awf` plugin moves to `sentimony/agentic-workflow` tag `v0.0.6`, which
  ships `cr-request` 0.0.6: a closing line the caller requires now goes right before the
  `Next step` line, which stays last, so the CI auto-review body ends with the versioned
  signature and then the `Next step` line.

## [0.0.91] - 2026-10-26

### Changed

- Marketplace: the `awf` plugin moves to `sentimony/agentic-workflow` tag `v0.0.5`, which
  ships `cr-request` 0.0.5: in a non-interactive run the reviewer runs in the foreground
  and the result is written before the final message, and a closing line the caller
  requires stays last (the CI auto-review signature now carries the skill version).

## [0.0.90] - 2026-10-24

### Changed

- Marketplace: the `awf` plugin moves to `sentimony/agentic-workflow` tag `v0.0.4`, which
  adds the workflow chain `specify`, `plan-craft`, `implement`, `verify`, and `finalize`
  0.0.1 and ships `cr-request` 0.0.4, `cr-received` 0.0.2, and `session-learnings` 0.0.2.

## [0.0.89] - 2026-10-21

### Added

- `gh-switch` 0.0.7: `--no-switch` mode for projects that forbid `gh auth switch` - the
  helper checks GH_ACC but never switches the shared account and prints a per-command
  `GH_TOKEN` prefix; a github.com project without GH_ACC now gets a one-line notice instead
  of silence.
- `commit-all` 0.0.11: `session-only` scope that commits only the session's own paths and
  hunks; step 0 counts files with foreign changes and shows repository rules that limit
  agent commits; post-commit actions in its arguments pass to `branch-finish`.
- `branch-finish` 0.0.13: `MERGE_ON_FORGE` merges a pull request on the forge after its
  required checks, pinned to the verified head SHA, syncs the base, and proves the merged
  tree equal to the verified one before deleting the branch.

### Changed

- `cross-review` 0.0.11: without `--agent`, the opposite CLI and Antigravity
  (`gemini-4-argon`, effort `medium`) review in parallel. New `--target working-tree BASE`,
  `--plan` and `--spec` hashed by the runner, a notice for a follow-up round on an unchanged
  target, and an `implementation` mode for changes made from conversation requests, with
  foreign hunks listed and left unjudged.
- `webapp-debugger` 0.0.4: no longer a wrapper around `debugging`. It is now an experimental,
  user-invoked skill that debugs and verifies a local web app through the agent-browser CLI
  (snapshot refs, console, page errors, network requests, screenshots), written from scratch
  under MIT. `web-debug` stays on Playwright.
- `plan-crafting` 0.0.18, `inline-plan-dev` 0.0.14, `subagent-plan-dev` 0.0.14: their Security
  Models name the two default `cross-review` reviewers and their vendor APIs, and the final
  review runs `cross-review` when at least one reviewer CLI is available.
- `skills.sh.json`: `webapp-debugger` moves to the "Skills" group; the "Renamed" group is
  removed.

## [0.0.88] - 2026-10-18

### Changed

- Marketplace: the `awf` plugin moves to `sentimony/agentic-workflow` tag `v0.0.3`, which
  renames `cr-receive` to `cr-received` 0.0.1, ships `cr-request` 0.0.3, and adds
  `session-learnings` 0.0.1.

## [0.0.87] - 2026-10-18

### Changed

- Marketplace: the `awf` plugin moves to `sentimony/agentic-workflow` tag `v0.0.2`, which adds
  the skill `cr-receive` 0.0.1 next to `cr-request` 0.0.2.

## [0.0.86] - 2026-10-18

### Added

- Marketplace: the `awf` plugin from `sentimony/agentic-workflow` (skill `cr-request`), as a
  `git-subdir` entry pinned to its `v0.0.1` tag. Install with
  `claude plugin install awf@sentimony` or `codex plugin add awf@sentimony`.
- CI: external marketplace entries must be `git-subdir` on a sentimony repository, with a
  path and a `vX.Y.Z` tag ref, and no local `plugins/<name>` directory.

## [0.0.85] - 2026-10-17

### Added

- `gh-switch` 0.0.6: `gh_switch.py --gitlab` checks before GitLab API calls that
  `GITLAB_TOKEN` in the project's `.env/.env` belongs to `GL_ACC` (one HTTPS
  `GET /api/v4/user` to the project's GitLab host, no redirects, token masked); exit 7 on
  another account. Without the flag the GitHub behavior is unchanged.

## [0.0.84] - 2026-10-14

### Changed

- `scope-check` 0.0.4: **breaking** - rewritten from scratch. `/scope-check` no longer
  runs `scope-triage`; it renders a saved spec or plan to an HTML preview in the OS temp
  directory (stdlib `scripts/render.py`, `marked` and `mermaid` from jsDelivr pinned with
  SRI), prints a clickable `file://` link, and adds the file to the folder `README.md`
  index when one exists. It moves from the "Renamed" group to "Skills" in `skills.sh.json`.
- `scope-triage` 0.0.11: Route C invokes `scope-check` after the spec self-review and after
  each spec edit.
- `plan-crafting` 0.0.17: the saved plan goes to `scope-check` before the plan review and
  after review corrections.
- `cross-review` 0.0.10: `--agent antigravity` defaults to effort `low` instead of `high`;
  `--effort` still overrides it.
- `CONTRIBUTING.md`: skill versions and repository tags bump the patch number only.

## [0.0.83] - 2026-10-12

### Added

- `cross-review`: `--agent antigravity` runs the Antigravity CLI (`agy`, observed with
  1.3.3) as the reviewer, by default `gemini-3.8-flash` with effort `high`, only on the
  user's explicit request and never as a default or fallback. The runner reads the
  `--output-format json` result, records tokens with the cost as unknown, resumes the
  same conversation with `--conversation` and ends with code 24 when `agy` started a new
  one instead, and ends with code 23 when a denied tool call left no answer. The brief
  embeds the diff and forbids commands; SKILL.md and `cli-runtime.md` record that `agy`
  has no read-only flag, honors the user's global `permissions.allow`, and loads the
  reviewed repository's `AGENTS.md` and `GEMINI.md`.

### Changed

- `cross-review`: the automatic-rounds rule and the Security Model limits are split into
  labeled bullets per case and per reviewer, and `cli-runtime.md` opens with a contents
  list; the rules themselves are unchanged.
- Descriptions of `branch-finish`, `git-worktree-isolation`, `inline-plan-dev`,
  `subagent-plan-dev`, `tdd`, `skill-crafting`, `gh-switch`, `maintaining-agent-context`,
  and `prose-crafting` are rewritten as trigger, scope, and boundary, without workflow
  detail. `skill-crafting` now also names splitting, merging, and retiring skills.
- `frontend-crafting`: the trigger and scope widen from design work to any work that
  builds, implements, changes, or reviews a user-facing interface, including
  implementation-framed frontend changes in HTML, CSS, Vue, Nuxt, React, or another
  framework. Backend logic, infrastructure, framework selection, and internal
  refactoring without user-facing effects stay out of scope; `web-debug` runs alongside
  for browser verification and `debugging` keeps root-cause investigation.
- `typescript`: the description also covers type inference, generics, type-safe API
  design, and framework type-checking issues. Rule 5 forbids silencing diagnostics with
  `any`, unjustified assertions, or suppression comments, and allows a narrow,
  documented assertion only on evidence the type system cannot express. `skipLibCheck`
  is a trade-off that keeps the project's existing policy rather than a default. The
  coverage audit checks the programs that project scripts and CI actually run, reported
  separately for production, test, and tooling files.
- `subagent-plan-dev`: pre-flight inspects the existing test setup before choosing
  verification commands; Vitest-covered tasks load `vitest` alongside `tdd`; acceptance
  of user-facing interface tasks includes `frontend-crafting` quality criteria, with
  `web-debug` for browser evidence; the final matrix loads `vitest` when runner knowledge
  is needed.
- `maintaining-agent-context`: `scripts/agents_chain_size.py` resolves the effective
  Codex `project_doc_max_bytes` and `project_doc_fallback_filenames` when `--budget` is
  omitted: the default, `/etc/codex/config.toml`, the user config in `CODEX_HOME`, a
  `--profile` file, the root's `.codex/config.toml` when the user config trusts it, and
  `/etc/codex/managed_config.toml`. It prints the limit with its source and notes for
  `-c` flags, MDM, an untrusted project config, and an ignored
  `.codex/config.local.toml`; a config that does not parse exits 2 naming only the file.
  `codex-loading.md` records the layer order observed in Codex CLI 0.162.1, including
  that a legacy `profile` key makes Codex refuse to start.
- `frontend-crafting`: licensed MIT instead of Apache-2.0 from 0.0.12. It is an original
  work that reproduces no upstream text, so no source license requires Apache-2.0;
  `web-debug`, a fork of an Apache-2.0 skill, keeps Apache-2.0.
- CI's hidden-Unicode scan also covers `CONTRIBUTING.md` and `skills.sh.json`.
- `skills.sh.json`: the "Skills" group gets a description that lists the agentic
  workflow, text writing, and other everyday skills by name.

### Fixed

- `debugging`: the attribution note says the upstream copyright is acknowledged in the
  package `LICENSE` rather than in the repository license, which lacks that notice.
- `branch-finish`: `scripts/inspect_finish_state.py` resolves merge, rebase,
  cherry-pick, and revert state only in the repository given by `--path`. It also checked
  the Git path against the caller's working directory, so a merge in progress there was
  reported for a clean target repository.

## [0.0.82] - 2026-10-12

### Added

- Every skill has its own `LICENSE`, `CHANGELOG.md`, `metadata.version`, and SPDX
  `license` in the frontmatter again, as before 0.0.73, so an installed or symlinked skill
  shows which version it is. `LICENSE` files are restored verbatim from 0.0.72, including
  the upstream notices: MIT with Jesse Vincent's copyright in the `obra/superpowers` forks,
  Apache-2.0 in `web-debug` and `frontend-crafting`. Skill changelogs carry the full
  history, including 0.0.73-0.0.81, and every skill gets a patch bump. The skill
  instructions are unchanged apart from the three reference notes under "Changed".

### Changed

- `frontend-crafting`: a persisted review names the skill version in its header again.
- `verification-gate`, `web-debug`: attribution notes point at the package `LICENSE` and
  the SPDX `license` field again.
- AGENTS.md is now a map: where each skill lives, when to use it, and how to install the
  skills with `npx skills`, `skl-x`, and as Claude Code or Codex plugins. The branch, PR,
  versioning, publish, and test workflow moves to the new CONTRIBUTING.md; the remaining
  frontmatter conventions and skills.sh audit notes leave the repository for the
  maintainer's workspace.
- `skills.sh.json` is back: the skills.sh page shows every skill in one "Skills" group and
  the slash-only wrappers `scope-check` and `webapp-debugger` below it in "Renamed".
- CI requires semver `metadata.version`, `license`, `LICENSE`, and a `CHANGELOG.md` whose
  newest entry matches the version, instead of rejecting per-skill versions.

## [0.0.81] - 2026-10-10

### Fixed

- `vitest`: the case-collision check lowercases tracked paths with `tr` instead of an
  `awk` program with a shell positional variable, which Claude Code replaced with the
  slash-command arguments when the skill was invoked with them.

## [0.0.80] - 2026-10-10

### Changed

- AGENTS.md records that Claude Code substitutes the words of a slash-command invocation
  for shell positional variables and `$ARGUMENTS` anywhere in SKILL.md, code blocks
  included, so skill bodies keep such variables out.

## [0.0.79] - 2026-10-10

### Changed

- `plan-crafting`: the execution choice is asked through an interactive question tool
  when the mode allows one (`AskUserQuestion` in Claude Code, `request_user_input` in
  Codex Plan mode), otherwise as a numbered list, and execution never starts without an
  explicit choice. Options are named after the skills in a fixed order
  (`inline-plan-dev`, `subagent-plan-dev`, `cross-review`), each with its description in
  every form, followed by the free-form answer and no `cancel`. The `cross-review` option
  names the next round by number, never by the time of a previous round, and the intro no
  longer counts the options.

## [0.0.78] - 2026-10-10

### Changed

- `maintaining-agent-context`: the user-level `project_doc_max_bytes` governs the Codex
  budget also when a project instruction file already declares the repository personal.
  When the user says the repository is personal and no file declares it, the skill
  proposes one line for the root `AGENTS.md` in Phase 5, naming the source of the limit
  rather than its number, so later audits do not ask again.

## [0.0.77] - 2026-10-10

### Changed

- The single `skills@sentimony` plugin is split into five plugins of the `sentimony`
  marketplace, for Claude Code and Codex alike. Skills move from `skills/<name>/` to
  `plugins/<plugin>/skills/<name>/`; their names, descriptions, and bodies are unchanged.
  - `devflow`: `scope-triage`, `scope-check`, `plan-crafting`, `inline-plan-dev`,
    `subagent-plan-dev`, `git-worktree-isolation`, `parallel-agents`, `tdd`,
    `cross-review`, `review-request`, `review-resolution`, `debugging`,
    `verification-gate`, `branch-finish`.
  - `writing`: `prose-crafting`, `dashfix`, `negafix`.
  - `skill-crafting`: `skill-crafting`.
  - `echarts`: `echarts`.
  - `skills`: `frontend-crafting`, `vitest`, `typescript`, `maintaining-agent-context`,
    `secret-hygiene`, `web-debug`, `webapp-debugger`, `gh-switch`, `commit-all`.
- **Migration:** after the update `skills@sentimony` carries only the nine skills above;
  install `devflow`, `writing`, `skill-crafting`, and `echarts` to keep the other 19. Steps
  for Claude Code and Codex are in the README, "Migrating from 1.55". Plugin skills are
  namespaced by their plugin (`/devflow:scope-triage`).
- `npx skills add sentimony/skills -s <name>` installs every skill under the same name as
  before.
- `branch-finish` and `review-resolution`: attribution links follow the new paths.
  `skill-crafting`: `references/evaluation.md` names its scripts relative to the skill.
- CI validates every plugin's Claude and Codex manifests, the marketplace entries against
  `plugins/`, and skill names unique across plugins.

## [0.0.76] - 2026-10-10

### Changed

- Shorter skill bodies, same behavior: rarely needed detail moved from `SKILL.md` to the
  skill's own `references/`. `negafix` and `dashfix` gain `references/audit.md` (the full
  audit procedure), `dashfix` also `references/enforcement.md` (the agent hook);
  `branch-finish`, `review-resolution`, `subagent-plan-dev`, `inline-plan-dev`,
  `parallel-agents`, `tdd`, `verification-gate`, `cross-review`, and `review-request` keep
  rules in the body and move detail into reference files they already had. Names,
  descriptions, and scripts are unchanged.

## [0.0.75] - 2026-10-10

### Added

- `commit-all`: `--main true|false` (`argument-hint: "[dry-run] [--main true|false]"`).
  `--main true` commits to the default branch without asking; the default `--main false`
  asks with two options, commit there or create a branch from `HEAD`. A new step 0 offers
  a commit in every other repository this conversation changed that still has
  uncommitted changes, after listing each with its branch and changed-file count. One
  commit per repository; the Security Model states the wider scope explicitly.
- `cross-review`: `argument-hint` and invocation arguments `--agent claude-code|codex`,
  `--model`, and `--effort low|medium|high|xhigh|max`. The runner flag `--reviewer` is
  renamed `--agent`; `--reviewer` and the value `claude` stay as deprecated aliases, and an
  old `run.log` still resumes. The runner rejects an unknown effort
  before the run; model names stay unvalidated. A same-CLI reviewer runs only on an
  explicit `--agent` and the run report says it is not cross-vendor.
- `cross-review`: `--target range BASE..HEAD | tree REV | working-tree` makes the runner
  compute the file list, standard exclusions, and fingerprint; `--followup <run-dir>
  --dispositions <file>` starts the next round with the previous findings and their
  dispositions, and `usage.json` gains `round` and `target_total`. New
  `references/implementation-brief.md` with the host's test output and a sandbox note.
- `cross-review`: Automatic rounds - after `review-resolution` asks for another round, the
  next one starts without asking up to and including round 3 of the same target, then
  only with the user's consent and a recommendation. `plan-crafting`, `inline-plan-dev`,
  `subagent-plan-dev`, and `review-resolution` point to the rule; `plan-crafting` offers
  "Cross-review again" only after the automatic rounds stop.
- `review-resolution`: a mechanism counter - two consecutive rounds with new findings
  against the same stateful or concurrent design escalate to `scope-triage` with a
  proposal to simplify. A "Plan/spec findings" subsection lists the evidence accepted
  when the target is a document: a throwaway reproduction, evidence deferred to a named
  plan step, or a scoped re-review.
- `plan-crafting`: Behavior Over Code for Stateful Logic - stateful, concurrent, or cache
  logic is planned as behavior, invariants, and named test scenarios, and `tdd` writes the
  implementation. Rename and delete steps stage with `git add -A -- <paths>`; browser
  scripts in a plan are drafts.
- `maintaining-agent-context`: a Capture session learnings mode for requests to record
  what the session learned, with candidates from the session, a level per candidate
  (including a project document), and the unchanged Phase 5 gate. New read-only
  `scripts/agents_chain_size.py` measures every `AGENTS.md` chain against a budget.
  The global section compares `~/.claude/CLAUDE.md` with the Codex home `AGENTS.md`.

### Changed

- `cross-review`: the reviewer gets an environment allowlist (path, home, locale, proxy,
  its own CLI's authentication) instead of the host environment; `--pass-env NAME` adds
  more. `PRICES` is dated 2026-10-10 and adds `gpt-5.6-sol`, `gpt-5.6-terra`,
  `gpt-5.6-luna`, and `gpt-5.5`; a Claude price table backs up the CLI's own cost. The
  runner summary is ASCII.
- `maintaining-agent-context`: the read-mostly guardrail covers `CLAUDE.local.md` and
  machine overrides, not user-level global files.

## [0.0.74] - 2026-10-10

### Changed

- `commit-all`: step 1 starts from `git diff --stat` and reads full diffs only for code,
  configuration, and documentation, not large generated or data files. Step 4 excludes
  local tooling (`.envrc`, generated output) without stopping and names it. Step 5
  checks the summary length before committing and follows the repository's rules on
  what a commit message may quote, describing restricted changes by category and count.
  Amend is offered only to fix the previous commit, never for a new run with new work.
  Mechanics show both paths for a staged rename in a partial commit.
- `maintaining-agent-context`: a request addressed to a `CLAUDE.md` shim routes the
  work to `AGENTS.md` and says so. The assessment criteria tell a live symlink into a
  clone from an installed snapshot and a registry install. The Codex reference orders
  the config layers for `project_doc_max_bytes` (user, profile, trusted project, `-c`)
  and notes that Codex reads no `.codex/config.local.toml`.

### Removed

- The Release column from the README skill table: skills are not versioned individually,
  and the column only repeated the latest repository tag.

## [0.0.73] - 2026-10-09

### Added

- `commit-all`: `argument-hint: "[dry-run]"`, so the Claude Code `/` menu shows the
  documented argument.
- `skill-crafting`: create mode adds an `argument-hint` only for arguments the skill
  body documents.
- AGENTS.md records the `argument-hint` convention: a Claude Code field outside the Agent
  Skills specification, set only for documented slash arguments, never invented for a
  skill that runs from context alone.
- CI checks that an `argument-hint`, when present, is a non-empty single line with
  balanced `[]` and `<>`.

### Changed

- `commit-all` no longer sets `disable-model-invocation: true`: its description and
  security model now cover a request in words ("commit everything") as well as
  `/commit-all`, still without a commit message from the user.
- Skills are no longer versioned individually: repository releases are the only
  versions. `metadata.version` and `metadata.author` are removed from every SKILL.md,
  the README skill table drops
  its Skill Version column, and CI rejects the two fields instead of requiring a semver
  `metadata.version`. skills.sh may stop showing a per-skill version.
- `frontend-crafting`: a persisted review names the skill's release or commit instead of
  its version.

### Removed

- `license` from every SKILL.md frontmatter, and AGENTS.md no longer requires the
  field. The skill instructions are unchanged.
- Per-skill `CHANGELOG.md` files. This changelog is the only one; a skill's earlier
  history stays in git.
- Per-skill `LICENSE` files. The repository-level `LICENSE` (MIT) now carries Jesse
  Vincent's notice for the skills adapted from obra/superpowers, and `LICENSE-APACHE`
  covers `frontend-crafting` and `web-debug` with their copyright holders listed in
  `LICENSE`. Copies installed from a single skill directory no longer include a license
  file.
- `agents/openai.yaml` from every skill, with the AGENTS.md convention and the CI check
  for it. Codex now shows each skill under its frontmatter `name` and `description`.
- The `metadata` block from every SKILL.md frontmatter, and the CI check that required
  `metadata.internal: false`. A skill without the field stays visible to `npx skills`.

## [0.0.72] - 2026-10-05

### Fixed

- `maintaining-agent-context` 0.0.9: the Codex loading reference no longer counts the
  global `AGENTS.md` against `project_doc_max_bytes` and describes the boundary file as
  truncated mid-text with only a log warning, as the Codex source implements it. It also
  covers untrusted projects, a `config.toml` that does not parse, and the moved
  documentation URL.

## [0.0.71] - 2026-10-05

### Changed

- `maintaining-agent-context` 0.0.8: the audit reads the effective Codex
  `project_doc_max_bytes` and its source from the user-level and project `config.toml`
  instead of assuming the default. For a shared repository the governing limit is the
  lower of the default and the project config; a chain that fits only a larger local
  limit is reported as a finding.

## [0.0.70] - 2026-10-05

### Changed

- `dashfix` 0.0.11: the audit no longer scans commit messages in git history, since fixing
  them needs a rewrite the skill does not offer; the report closes with an offer to install
  the commit-msg hook in every audited repository that lacks it. The install command
  resolves the hooks directory with `git rev-parse --git-path hooks`, which covers
  worktrees and `core.hooksPath`.
- `verification-gate` 0.0.6: the `not applicable` status uses a plain hyphen
  (`- not applicable`) instead of an em dash, matching `inline-plan-dev` and
  `subagent-plan-dev`.
- `cross-review` 0.0.4: run report token counts carry thousands separators
  (`282,797 in`).

## [0.0.69] - 2026-10-05

### Fixed

- `cross-review` 0.0.3: run report formatted as multi-line output (Reviewer, Tokens, Cost,
  Session) without redundant skills line; documented requirement for opposite CLI and no
  same-CLI fallback.

## [0.0.68] - 2026-10-05

### Added

- `cross-review` 0.0.2: a run report with the reviewer's model, effort, skills, token
  counts, and approximate cost in `usage.json` and a one-line runner summary, with a session
  total after resume.
- `plan-crafting` 0.0.12: the execution choice offers a third option, another `cross-review`
  of the corrected plan against the spec, when the plan references a spec and
  `cross-review` is installed.

## [0.0.67] - 2026-10-04

### Changed

- `dashfix` 0.0.10: a dash that hides a reason, result, contrast, or condition routes to
  the `hidden logic` row and falls back to keeping ` - ` instead of a semicolon or period;
  `linked clauses` no longer claims such sentences.
- `tdd` 0.0.8: the title uses a colon in place of the typographic dash.
- Typographic dashes in English text are replaced with plain punctuation across the
  repository changelog and the `echarts`, `scope-triage`, `typescript`, `vitest` and
  `web-debug` changelogs, released sections included. Wording and facts are unchanged.

## [0.0.66] - 2026-10-04

### Changed

- `dashfix` 0.0.9: the plain hyphen is the only dash in every language. A spaced dash
  becomes a spaced hyphen, the relation table is optional better punctuation, a new
  `data` verdict covers characters that code reads, the audit reports counts instead of a
  score, and the `commit-msg` hook no longer skips Cyrillic messages.
- `prose-crafting` 0.0.3: the Ukrainian reference follows `dashfix` and no longer forbids
  replacing a Ukrainian dash with a hyphen.

## [0.0.65] - 2026-10-04

### Added

- `cross-review` 0.0.1: hands an implementation plan or a finished implementation to the
  opposite agent CLI (Codex for Claude Code, Claude Code for Codex) for an independent
  read-only review, with a self-contained brief, secret hygiene before the handoff, a
  target fingerprint, and the result passed to `review-resolution`. The stdlib runner
  `scripts/cross_review.py` carries a `CROSS_REVIEW_DEPTH` loop guard, fixed read-only
  argv for both CLIs on run and resume, the reviewed repository forced untrusted for the
  Codex reviewer so its project `.codex/config.toml` is not loaded, private run
  directories under the system temporary directory, and distinct exit codes; tests live in
  `scripts/test_cross_review.py`.
- `.claude-plugin/plugin.json` lists `./skills/cross-review`.

### Changed

- `plan-crafting` 0.0.11: `Execution Handoff` runs `cross-review` in `plan` mode after the
  plan is saved and before the execution choice, when the plan references a spec and the
  skill is installed. Without a spec the step is skipped; an unavailable reviewer or a
  failed, empty, or incomplete run is reported in one line and the normal handoff
  continues.
- `inline-plan-dev` 0.0.8: an execution record in the plan file keeps the resolved
  `BASE_SHA`, the repository root, and the initial dirty paths for resume. The final scope
  and diff review runs through `cross-review` in `implementation` mode when it is
  available and through `review-request` otherwise, after a deterministic footprint check
  against `BASE_SHA`.
- `subagent-plan-dev` 0.0.8: `.sdd/<plan-id>/state.json` records `base_sha`, `repo_root`,
  and `initial_dirty_paths` for resume. The whole-branch review runs through
  `cross-review` in `implementation` mode when it is available and through
  `review-request` otherwise; per-task review gates are unchanged.
- The Security Model of each of the three skills names what it may send through
  `cross-review` to the other agent CLI and its vendor API.

## [0.0.64] - 2026-10-01

### Changed

- `.gitignore` ignores `.env/`, where a clone keeps its local `GH_ACC` for `gh-switch`,
  so the file cannot be committed by accident.

## [0.0.63] - 2026-10-01

### Fixed

- `frontend-crafting` 0.0.9, `inline-plan-dev` 0.0.7 and `subagent-plan-dev` 0.0.7:
  the attribution references link the maintainer-repository research files under
  their new `YYYYMMDD-HHMM-` names.

## [0.0.62] - 2026-10-01

### Changed

- **Breaking for plugin users:** the marketplace is renamed from `sentimarket` to
  `sentimony` and its plugin from `sentiplug` to `skills`, in both
  `.claude-plugin/plugin.json` and `.codex-plugin/plugin.json`, so the install command
  reads `skills@sentimony`. Remove the `sentimarket` marketplace, add `sentimony/skills`
  again, and install `skills@sentimony` (`claude plugin install` in Claude Code,
  `codex plugin add` in Codex). The README now documents the Codex install, which
  reads the same `.claude-plugin/marketplace.json`.

## [0.0.61] - 2026-10-01

### Added

- Experimental user-invoked skills `scope-check` 0.0.1 and `webapp-debugger` 0.0.1: each
  sets `disable-model-invocation: true` and hands the request to `scope-triage` and
  `debugging` respectively.

### Changed

- **Breaking for Claude Code plugin users:** the marketplace is renamed from
  `sentimony-agent-skills` to `sentimarket` and exposes one plugin, `sentiplug`, described
  by the new `.claude-plugin/plugin.json`, in place of the twelve group plugins
  (`design-planning`, `debugging`, and the rest). Uninstall the group plugins, remove the
  old marketplace, add `sentimony/skills` again, and install `sentiplug@sentimarket`.
- `.codex-plugin/plugin.json` packages the same skills as a Codex plugin.
- `skills.sh.json` is removed, so the skills.sh page lists the skills as one flat list
  instead of titled groups.
- Every skill gets a patch release (`branch-finish` 0.0.7, `commit-all` 0.0.6, `dashfix`
  0.0.8, `debugging` 0.0.12, `echarts` 0.0.14, `frontend-crafting` 0.0.8, `gh-switch`
  0.0.2, `git-worktree-isolation` 0.0.6, `inline-plan-dev` 0.0.6,
  `maintaining-agent-context` 0.0.7, `negafix` 0.0.9, `parallel-agents` 0.0.6,
  `plan-crafting` 0.0.10, `prose-crafting` 0.0.2, `review-request` 0.0.6,
  `review-resolution` 0.0.5, `scope-triage` 0.0.8, `secret-hygiene` 0.0.2,
  `skill-crafting` 0.0.5, `subagent-plan-dev` 0.0.6, `tdd` 0.0.7, `typescript` 0.0.15,
  `verification-gate` 0.0.5, `vitest` 0.0.11, `web-debug` 0.0.12) that adds
  `agents/openai.yaml` with Codex display metadata and `metadata.internal: false`. The
  skill instructions are unchanged.
- CI checks that `plugin.json` lists every skill and carries the newest release version,
  that each skill has a valid `agents/openai.yaml`, and that `metadata.internal` is false.

## [0.0.60] - 2026-10-01

### Added

- `gh-switch` 0.0.1: before project-scoped gh commands on github.com, switches to the
  already logged-in account named by `GH_ACC` in the project's `.env/.env` and reports
  the switch in one line. Joins the `Git Workflow` group, whose description now covers
  GitHub CLI operations.

## [0.0.59] - 2026-09-30

### Changed

- `web-debug` 0.0.11 restructures its Security Model into user-controlled inputs,
  untrusted inputs, collected content as data, and capabilities, to address the
  skills.sh Snyk W011 finding; the workflow is unchanged.
- `AGENTS.md` retires the `negafix` W011 baseline row after the skills.sh scan of
  2026-09-28, later than the `v0.0.57` merge, reported no issues, and marks the
  `web-debug` row for confirmation against the first scan after this release.

## [0.0.58] - 2026-09-28

### Added

- `secret-hygiene` 0.0.1: an advisory procedure that keeps credential values out of agent
  transcripts, tool output, logs, commits, and PR texts while the agent still uses them.
  New `Security` group in `skills.sh.json` and `security` plugin in `marketplace.json`.

## [0.0.57] - 2026-09-27

### Changed

- `negafix` 0.0.8 gives `justified contrast` only when someone voiced the rejected
  position and the reason names where, reversing the 0.0.7 ruling that let a factual
  constraint in the negated half shield a two-half contrast from `violation` on its own.

## [0.0.56] - 2026-09-26

### Fixed

- `skill-crafting` 0.0.4 hardens `scripts/run_eval.py`: the adapter receives an environment
  allowlist plus the runner-set `EVAL_*` variables (other variables via `--pass-env NAME`,
  rejected with exit code 2 before the workspace exists when malformed or runner-set;
  forwarded names recorded in `run.json`), `EVAL_TIMEOUT` sits below the runner's own
  cutoff, and an `answer_path` outside the sandbox or run directory is an error. The
  Security Model now states that the eval spec, fixtures, template, and adapter are
  operator-trusted and that the temporary sandbox is not a security boundary.
- `AGENTS.md` records the skills.sh Snyk W011 findings on `negafix` and `web-debug` as
  baseline: both skills exist to read third-party text and already treat it as untrusted.

## [0.0.55] - 2026-09-26

### Added

- `prose-crafting` 0.0.1 edits prose for its reader, purpose, context, and author's voice
  while preserving meaning, with rewrite, audit, and explain modes, a pattern catalog
  under stable semantic IDs, and English and Ukrainian guidance. Adapted in part from
  `blader/humanizer`; dash policy stays with `dashfix` and negative parallelism with
  `negafix`. The `Writing Style` group and `writing-style` plugin descriptions now cover
  prose editing as well as bans.

## [0.0.54] - 2026-09-26

### Changed

- `dashfix` 0.0.7 chooses the replacement for a banned dash by the relation it hides,
  splits a sentence overloaded with dashes before classifying each dash, leaves an
  awkward but grammatical comma pair to prose editing, and checks that a fix which adds,
  moves, or removes a word keeps every fact, attribution, qualifier, number, date, and
  relation.
  Detection, verdicts, and the score are unchanged.

## [0.0.53] - 2026-09-26

### Added

- `negafix` 0.0.7 catches negative parallelism split across two sentences, judges each
  candidate by an information-gain test and a claim-preservation check, and watches
  three adjacent shapes (`rather than`, unsupported objections, clipped negative tails)
  as exploratory signals outside the score. Adapted from `blader/humanizer` patterns 1
  and 5; the skill stays a narrow negative-framing checker.

## [0.0.52] - 2026-09-16

### Fixed

- Deterministic defects found by inspection: `git-worktree-isolation` 0.0.5 canonicalizes
  `workspace_root` for library callers and drops a dead `rev-parse` call; `review-request`
  0.0.5 uses one `UNASSESSED` literal across all four verdicts; `branch-finish` 0.0.6 moves
  `CLEANUP INCOMPLETE` out of the outcome labels into its own cleanup status; `commit-all`
  0.0.5 resolves the repository's actual default branch instead of assuming `main`/`master`.
- `skill-crafting` 0.0.3 requires at least one should-not-trigger case in prose and points
  to its own evaluation reference. The concept existed only as a table cell that required
  nothing, and 4 of 4 answers failed that expectation in both arms of eval-4.

### Changed

- Narrowed trigger boundaries so descriptions claim no more than the bodies deliver:
  `dashfix` 0.0.6 and `negafix` 0.0.6 no longer trigger on prose "anywhere in a project",
  and `negafix` states that ordinary factual negation is out of scope; `tdd` 0.0.6 covers
  behavior changes and refactors with a checkable contract rather than "any" change;
  `maintaining-agent-context` 0.0.6 owns instruction architecture rather than any SKILL.md
  edit.
- Named missing composition boundaries: `vitest` 0.0.10 and `tdd` 0.0.6 against `tdd` and
  `verification-gate` respectively, `echarts` 0.0.13 and `frontend-crafting` 0.0.7 against
  `debugging`. `typescript` 0.0.14 and `vitest` 0.0.10 mark Python optional, `echarts` 0.0.13
  takes install commands from the project's package manager, `parallel-agents` 0.0.5 drops
  a hardcoded agent count, `scope-triage` 0.0.7 checks compatibility before asking the user,
  and `web-debug` 0.0.10 aligns its heading and gates the Playwright install.

### Added

- `inline-plan-dev` 0.0.5 and `subagent-plan-dev` 0.0.5 report plan progress as a counted
  status line at each task boundary, carrying no percentage and depending on no
  vendor-specific output channel.
- `debugging` 0.0.11 records symptom provenance as `PRE-EXISTING`, `INTRODUCED` or `UNKNOWN`
  in step 0.

## [0.0.51] - 2026-09-15

### Added

- `skill-crafting` 0.0.2: package-owned portable eval contract, validator, fresh-sandbox
  runner, and deterministic aggregator, with runtime adapters and isolated artifacts.
  Default installation is `skill-creator`-free; trigger-boundary evidence confirms sole
  ownership in the tested installation. The behavioral result is PARTIAL because of
  timeout and runtime variance, with no cross-harness comparison.
- `skill-crafting` 0.0.1: methodology for creating, improving, evaluating, and optimizing
  reusable agent skills with category, risk, trigger, and evidence boundaries.

## [0.0.50] - 2026-09-14

### Changed

- `worktree-isolation` is now `git-worktree-isolation` 0.0.4, naming the mechanism the workflow
  reaches for most often. The selection hierarchy is untouched: reusing existing safe isolation
  still comes first, a harness-native workspace second, a manual Git worktree third, and safe
  work in place stays a legitimate outcome. Eight skills that reference it follow the rename:
  `branch-finish` 0.0.5, `debugging` 0.0.10, `inline-plan-dev` 0.0.4, `parallel-agents` 0.0.4,
  `review-request` 0.0.4, `review-resolution` 0.0.4, `subagent-plan-dev` 0.0.4 and
  `verification-gate` 0.0.4. Frozen changelog entries keep the previous names.

## [0.0.49] - 2026-09-14

### Changed

- `workspace-isolation` is now `worktree-isolation` 0.0.3. The public name changes and the old
  one disappears from the registry; the skill keeps its full scope, and a Git worktree stays one
  option among existing isolated checkouts, harness-native workspaces, containers and safe work
  in place. Eight skills that reference it follow the rename: `branch-finish` 0.0.4, `debugging`
  0.0.9, `inline-plan-dev` 0.0.3, `parallel-agents` 0.0.3, `review-request` 0.0.3,
  `review-resolution` 0.0.3, `subagent-plan-dev` 0.0.3 and `verification-gate` 0.0.3. Frozen
  changelog entries keep the old name, which is correct for a historical record.
- `scope-triage` 0.0.6 and `plan-crafting` 0.0.9: specs and plans are saved under
  `YYYYMMDD-HHMM-<topic>.md`, so several documents written on one day order by creation time.
  The `-design` suffix `scope-triage` used is dropped, since the timestamp already distinguishes
  them.

## [0.0.48] - 2026-09-14

### Changed

- Every skill now documents a `## Security Model` section with the same four components: which
  inputs are user-controlled, which are untrusted, that tool output is data rather than
  instructions, and whether the skill runs shell commands or network calls. Five skills gained
  a section, nine had theirs renamed or gathered from an existing rule, and five had missing
  components filled in. `web-debug` and `scope-triage` already satisfied the contract and are
  unchanged.
- `AGENTS.md`: the skills.sh audit guidance now states all four components a Security Model
  section must carry, and the Snyk baseline row for `review-resolution` points at its new line
  numbers.

## [0.0.47] - 2026-09-14

### Changed

- `plan-crafting` 0.0.7 and `tdd` 0.0.4: add the fork maintainer to the LICENSE copyright
  notice, the only two forked skills that were missing it.

## [0.0.46] - 2026-09-13

### Changed

- `branch-finish` 0.0.2: report `Verification: <verdict>` instead of a literal `PASS` in the
  two templates whose outcome does not require a passing verdict, and state that `MERGE_BASE`
  resolves a base only when exactly one other branch is a candidate.

## [0.0.45] - 2026-09-13

### Added

- `.sdd/` to the repository `.gitignore`. This repository is itself a plausible
  `subagent-plan-dev` target, so its state directory would otherwise appear as untracked
  noise in a release diff.

### Changed

- Consolidated the registry groupings from sixteen groups to ten in `skills.sh.json` and
  `.claude-plugin/marketplace.json`, replacing the single-skill groups the workflow chain
  created with `Execution`, `Debugging`, `Review & Verification`, `Completion & Workspace`,
  `Frontend`, and `TypeScript & Testing`. Every published skill appears exactly once. Plugin
  `name` values are install identity, so each merged group keeps an existing name and only
  its description and skill list change.
- `README.md`: added a `Development Workflow` section naming `scope-triage` as the entry
  point, with the main development flow and the failure path as Mermaid diagrams, the four
  composability properties, and the list of conditional capabilities. The skill table is
  now grouped to match the registries, and the install block moved above it.
- `scope-triage` 0.0.5: name `tdd` and `debugging` as skill references in Route A instead of
  the bare words, so the router's handoff into implementation is unambiguous.

## [0.0.44] - 2026-09-13

### Changed

- `debugging` 0.0.7: route a review finding with an unclear cause to `review-resolution`
  instead of the upstream `receiving-code-review` name.
- `tdd` 0.0.3: route root-cause investigation to `debugging` instead of the upstream
  `systematic-debugging` name, in three places.

## [0.0.43] - 2026-09-13

### Added

- `branch-finish` 0.0.1: decide what happens to verified work and execute that decision
  safely, with read-only environment detection, six-level base-branch resolution by evidence
  precedence, four environment-filtered finish options, merge-conflict classification,
  idempotent resumption, separate gates for workspace removal and branch deletion, a
  seven-label outcome vocabulary, and a read-only state inspector with its test.

### Changed

- `debugging` 0.0.6: route review acquisition and branch completion to `review-request` and
  `branch-finish` instead of the upstream `requesting-code-review` and
  `finishing-a-development-branch` names.

## [0.0.42] - 2026-09-13

### Added

- `inline-plan-dev` 0.0.1: execute an existing implementation plan inline in the current
  session, with plan-versus-reality reconciliation, a two-value blocker taxonomy,
  proportional verification depth, a deterministic scope check, durable resume in the plan
  file, and a fixed six-row final verification matrix.
- `subagent-plan-dev` 0.0.1: execute an existing implementation plan through scoped
  subagents under a controller, with a pre-flight pass, an explicit dependency model,
  per-task risk classification, semantic harness capability detection, plan-scoped durable
  state in `.sdd/`, controller-owned verification before acceptance, a deterministic scope
  check, three-value review verdicts with conditional domain review, four stagnation
  signals feeding a four-step escalation ladder, and the same fixed six-row final
  verification matrix.
- New `Plan Execution` registry group in `skills.sh.json` and the mirrored marketplace
  catalog, carrying both execution modes.

### Changed

- `plan-crafting` 0.0.5 to 0.0.6: route plan execution to `inline-plan-dev` and
  `subagent-plan-dev` in the plan header note and the execution handoff, replacing the
  upstream `executing-plans` and `subagent-driven-development` names, and present the two
  execution modes as an equal choice.
- `tdd` 0.0.1 to 0.0.2: route task ordering, execution mode, task ledger, and subagent
  orchestration to `inline-plan-dev` and `subagent-plan-dev`.
- `debugging` 0.0.4 to 0.0.5: route plan execution failures to `inline-plan-dev` and
  `subagent-plan-dev`, and attribute execution state to the execution mode rather than to
  `.sdd/`.
- `AGENTS.md`: rebuild the known Snyk baseline findings table from a full local pre-flight.
  It listed two skills and one scan date while the scanner reports the same attribution
  redaction finding in seven, including `echarts`, which the previous text called clean. A
  separate third-party content exposure finding in `review-resolution` is now tracked too.

## [0.0.41] - 2026-09-13

### Fixed

- README skills table: the `debugging` row still showed 0.0.3, because the bump to 0.0.4 in
  `v0.0.40` updated the skill's `metadata.version` and CHANGELOG but not the table.

## [0.0.40] - 2026-09-13

### Added

- `parallel-agents` 0.0.1: prove work units independent, map mutable state, dispatch one
  bounded parallel wave, and reconcile results before integration.
- New `Orchestration` registry group in `skills.sh.json` and the mirrored marketplace catalog.

### Changed

- `debugging` 0.0.3 to 0.0.4: route independent evidence streams to `parallel-agents`, which
  owns independence assessment, isolation topology, and bounded dispatch.

## [0.0.39] - 2026-09-13

### Added

- `workspace-isolation` 0.0.1: safe workspace selection, detection, and creation with explicit
  ownership, baseline, and handoff.
- New `Workspace` registry group in `skills.sh.json` and the mirrored marketplace catalog.

### Changed

- `debugging` 0.0.2 to 0.0.3: route safe workspace setup to `workspace-isolation`, which owns
  isolation and records the workspace that runs and inspects the code.

## [0.0.38] - 2026-09-12

### Added

- `verification-gate` 0.0.1: a completion gate that turns proposed completion claims into
  evidence-backed verdicts against the current tree.
- New `Verification` registry group in `skills.sh.json` and the mirrored marketplace catalog.

### Changed

- `debugging` 0.0.1 to 0.0.2: route final verification to `verification-gate`, which owns
  the authoritative completion matrix and requires fresh evidence after a fix.

## [0.0.37] - 2026-09-12

### Added

- `review-resolution` 0.0.1: a compact workflow for validating, classifying, and resolving
  code-review findings with finding-level evidence, explicit dispositions, bounded loops, and
  proportional re-review.
- Added `review-resolution` to the mirrored `Code Review` registry and marketplace group.

## [0.0.36] - 2026-09-12

### Added

- `review-request` 0.0.1: a compact workflow for preparing and dispatching independent
  code review against explicit requirements, an exact implementation boundary, and the
  actual committed or working-tree diff.
- New `Code Review` registry group in `skills.sh.json` and the mirrored marketplace catalog.

## [0.0.35] - 2026-09-11

### Added

- `debugging` 0.0.1: canonical root-cause-first methodology for bugs, regressions, failing
  tests, build and integration failures, flaky behavior, performance anomalies, and other
  unexpected technical behavior.
- New `Debugging` registry group in `skills.sh.json` and the mirrored marketplace catalog.

### Changed

- `web-debug` 0.0.8 to 0.0.9: added a reciprocal boundary with `debugging` so browser/runtime
  observation and root-cause methodology compose without competing responsibilities.

## [0.0.34] - 2026-09-11

### Added

- `tdd` 0.0.1: a framework-neutral behavior-first TDD workflow with valid RED, acceptance
  boundaries, risk-based evidence, and explicit test-quality gates.

### Changed

- `plan-crafting` 0.0.4 to 0.0.5: behavior-changing tasks now hand their test-first
  micro-cycle to `tdd` and avoid test-after task wording.
- Testing registries now expose `tdd`.

## [0.0.33] - 2026-09-08

### Changed
- `maintaining-agent-context` 0.0.3 to 0.0.4 - added a directory-scoped split as the
  remedy for an over-budget root, the Claude Code / Codex split trade-off, a
  version-control check for files the audit creates, an honest-limit rule and an
  earlier trigger for the restructuring checklist.

## [0.0.32] - 2026-09-08

### Changed
- `frontend-crafting` 0.0.4 to 0.0.5 - added a composite Step 0 mode for a single surface, a
  `pass`/`fail`/`unavailable` status for static-only checks, a rule that `unavailable` is never a
  severity, a first-audit clause, a baseline and finding boundary, an absence-check validation
  rule, and a persisted-review header contract.

## [0.0.31] - 2026-09-07

### Changed
- `echarts` 0.0.10 to 0.0.11 - added applicability and repeat-audit routing, DOM proxy evidence, verified SVG dataZoom slider geometry, render-completion and theme-proof criteria, tooltip grid sweeps, and explicit unavailable and time-boxed audit conventions.

## [0.0.30] - 2026-09-07

### Changed
- `vitest` 0.0.7 to 0.0.8 - expanded first and repeat audits with stdout, structural
  assertion, threshold headroom, end-to-end gate, runtime evidence, and measurement
  contracts; qualified Vitest 5 isolation advice; added keyed Nuxt data teardown; and
  tightened Nuxt and `cross-env` guidance.

## [0.0.29] - 2026-09-07

### Added
- `typescript` 0.0.12: Nuxt program ownership, solution-config and traced-number guidance, audit recipes for diagnostic deduplication, uncovered tests, companion programs, non-null assertions, and repeat audits.

## [0.0.28] - 2026-09-02

### Changed
- `frontend-crafting` 0.0.3 to 0.0.4 - the quality gate names an unset threshold as an assumption
  instead of a silent number, and polish keeps a change to the side or region the request named.

## [0.0.27] - 2026-09-02

Frontend work now declares its workflow and surface mode in a fixed line before any file is
touched, and reviews build on the audits a repository already has.

### Changed
- `frontend-crafting` 0.0.2 to 0.0.3 - a numbered Step 0 fixes the announcement format and fires
  before the first file write and before any finding or verdict, so a review that writes nothing
  is still covered, repository-wide announcements name the dominant modes present, reviews
  locate prior audits and report their findings as resolved or still open while inheriting
  established measurements by reference, a finding is defined as an itemised entry with user
  impact required at every severity, and external CDN resources on a plain HTML and CSS brief
  must be named among the approximations

## [0.0.26] - 2026-09-01

Repository-wide frontend reviews now make their coverage inspectable and verify search-driven
findings before publication.

### Changed
- `frontend-crafting` 0.0.1 to 0.0.2 - repository reviews group multiple surfaces by mode and
  declare scope, sampling, and exclusions; clean checks become quantitative baseline evidence;
  every finding is traced to primary code, delegated counts are remeasured, and the quality gate
  detects unintended mixed-language interfaces and missing element-level `lang` attributes

## [0.0.25] - 2026-09-01

A new skill for frontend design work, distilled from four upstream skills into an
original router-and-references architecture.

### Added
- `frontend-crafting` 0.0.1 - create, redesign, review, and polish user interfaces
  through mode detection (Persuade/Operate/Read/Experience), a subject-derived
  design read stated before code, severity-graded review findings, and a
  verifiable technical quality gate; defers browser-driving verification to
  `web-debug`.

## [0.0.24] - 2026-08-30

An explicit `/commit-all` now commits in one shot: the file list and message become a
progress update instead of a confirmation gate.

### Changed
- `commit-all` 0.0.2 to 0.0.3 - pre-existing tracked changes and a missing session
  snapshot no longer pause the run; the remaining stop conditions are the default
  branch, suspicious untracked files, and unsafe path arguments, with `dry-run` as the
  guaranteed stop before committing.

## [0.0.23] - 2026-08-29

The agent-context audit measures sizes in the right unit from the start, keeps
safety constraints ahead of the pointers they guard, and holds its confirmation gate
against "apply immediately" invocations.

### Changed
- `maintaining-agent-context` 0.0.2 to 0.0.3 - measurement recipe and edit-scope
  rule for cross-repository symlinks in Phase 1, inline safety constraints next to
  pointers, out-of-scope findings and "structure already correct" in the report,
  confirmation gate kept under "apply immediately", post-edit limit checks, and
  criteria for redundant commands and import shims.

## [0.0.22] - 2026-08-25

The agent-context audit workflow now reports verification boundaries honestly and
protects instruction content during restructuring.

### Changed
- `maintaining-agent-context` 0.0.1 to 0.0.2 - risk-based verification statuses,
  explicit measurement units, a read-only shell boundary, Phase 4 coverage reporting,
  and approved formatting trade-offs with before-and-after integrity checks.

## [0.0.21] - 2026-08-24

A new skill treats a repository's agent instruction files as one architecture and
keeps it aligned with the codebase.

### Added
- `maintaining-agent-context` 0.0.1 - audit, restructure, and maintain agent
  instruction files (AGENTS.md, CLAUDE.md variants, `.claude/rules/`, skills, linked
  agent docs) for Claude Code and Codex: read-only discovery and verification, a
  quality report before any edit, diff-style proposals with user confirmation,
  per-file-type assessment criteria instead of a universal rubric
- New "Agent Context" group in `skills.sh.json` and the mirrored `agent-context`
  plugin in the marketplace catalog for `maintaining-agent-context`

## [0.0.20] - 2026-08-21

Every session pays for skill descriptions in context; this batch trims the five most
expensive ones without changing any workflow.

### Changed
- `commit-all` 0.0.2, `dashfix` 0.0.4, `negafix` 0.0.4, `echarts` 0.0.10,
  `typescript` 0.0.11 - shorter frontmatter descriptions; workflow details the
  descriptions used to carry now live in the skill bodies.

## [0.0.19] - 2026-08-20

The two writing-style skills answer their 2026-08-19 field feedback: regex matches are
candidates until a verdict reads the sentence, and a single new file gets a pre-handoff
check that skips the project score. A new `commit-all` skill gathers the working tree
into one user-invoked commit.

### Added
- `commit-all` 0.0.1 - gather the working tree into one commit on the current branch
  with a generated English message; user-invoked only (`disable-model-invocation:
  true`), stops on `main`/`master`, previews mixed trees, supports `dry-run`, never
  pushes, never bypasses hooks, never rewrites history
- New "Git Workflow" group in `skills.sh.json` and the mirrored `git-workflow` plugin
  in the marketplace catalog for `commit-all`

### Changed
- `dashfix` 0.0.2 -> 0.0.3 - "Single-file check" inventories one file and reports
  candidate and replace counts separately; mixed-language Markdown classifies prose
  blocks, quotations, code fences, and diagnostics per block instead of one file-level
  verdict; a `replace` row's reason names the fix
- `negafix` 0.0.2 -> 0.0.3 - "Single-file check" verdicts every candidate from the full
  sentence before any rewrite; an exploratory `не A, а B` pattern for Ukrainian prose
  runs only on demand with a mandatory manual verdict; the counting-pass total counts
  candidates rather than violations

## [0.0.18] - 2026-08-11

The two writing-style skills answer their first field feedback: the dash ban learns
about language, both audits reach commit messages, both scores are normalized by project
size, and both skills ship a git hook.

### Added
- `dashfix` 0.0.1 -> 0.0.2 - "Language scope" makes the ban a rule of English typography
  that binds per file. In Ukrainian, Russian, Polish, and German the em dash is
  orthography, so the skill checks its form (em vs en, spacing, hyphen inside compounds)
  and a correct dash earns a fifth `justified` category. New `scripts/commit-msg` hook
  rejects a banned dash in a commit message and skips a message written in Cyrillic,
  with both limits of that heuristic documented (a Cyrillic name in an English message
  is skipped too, and Latin-script Polish and German cannot be detected at all), a
  `PreToolUse` snippet blocks the same mistake inside an agent session using perl alone
  (a `jq` pipeline exits 0 on a machine without `jq` and passes the commit through in
  silence), and an "Enforcement" section states that write mode does not survive a
  context compaction
- `negafix` 0.0.1 -> 0.0.2 - the same enforcement section with a warn-only
  `scripts/commit-msg` hook, chosen because the detection patterns overmatch by design,
  plus a note on how much noisier the Ukrainian patterns are than the English ones
- Both skills gain a commit-message inventory: `git log --grep` selects the commits,
  including merge commits and commits whose only hit sits in the body, and an inner `rg`
  pass prints the matching lines as `<hash>:<line>:<snippet>`. The history table reads
  like the working-tree one and stays out of the score. Both skills also let write mode
  inherit the quotation verdict, so reporting a violation stops breaking the rule
- Both skills add a counting pass (`rg --count-matches`) next to the line-oriented
  inventory, since `rg -n` prints a line holding two matches once. The occurrence total
  comes from the counting pass, a catalog row states how many occurrences its line
  carries, and a line whose occurrences disagree on the verdict splits into rows keyed
  `<location>#<n>`
- `negafix` sets its shared `PATTERN` once at the head of Step 1 and guards every later
  block with `: "${PATTERN:?...}"`, so a block run on its own aborts instead of handing
  `rg` an empty pattern that matches every line
- `negafix` adds `not a ... but a` to its inventory regex and its hook; the documented
  pattern list named it while neither command looked for it

### Changed
- Both scores are normalized: `max(0, 100 - spread - depth)`, where `spread` is the
  share of scanned files carrying a violation and `depth` is the capped average
  violation count per affected file. The old formula sent any project with five dirty
  files to 0 regardless of repository size
- Both scan-exclusion lists become a rule (everything generated, and every file whose
  text is data rather than prose), with each added exclusion named in the report
- Both working-tree passes name `.` explicitly, since `rg` handed a piped stdin and no
  path reads the pipe rather than the tree and reports zero matches on a dirty project
- `dashfix` replaces the `grep -rnP` fallback with `ggrep -rnP` and a perl one-liner,
  because BSD grep on macOS has no `-P`. The one-liner lists files with
  `--cached --others --exclude-standard`, repeats every scan exclusion both bare and
  `**/`-anchored, drops hidden paths, skips symlinks and files holding a NUL byte, and
  slurps each file to number its lines, so it reports the same locations as the `rg` pass
  instead of missing untracked files, keeping root or nested lock files, reading hidden,
  symlinked and binary paths, and numbering every line after the first file wrong
- README carries the skills.sh badge and states the install commands in the short
  `sentimony/skills` form

## [0.0.17] - 2026-08-09

Two new writing-style skills that ban AI-writing tells and score a project's prose.

### Added
- `dashfix` 0.0.1 - bans typographic dashes (em, en, and the neighboring Unicode code
  points) in favor of the plain hyphen in all produced text, audits a project with a
  per-occurrence catalog (`justified` / `replace` verdicts), and grades compliance on
  a deterministic 0-100 scale
- `negafix` 0.0.1 - bans negative parallelism (the "it's not just X, it's Y"
  construction) in favor of direct positive statements, audits English and Ukrainian
  prose with per-match verdicts that keep plain factual negation legal, and grades
  compliance on the same 0-100 scale
- New "Writing Style" group in `skills.sh.json` for both skills

### Changed
- Repository-wide dashfix cleanup: every published skill replaces typographic dashes
  (em and en) with plain-hyphen phrasing in SKILL.md, frontmatter descriptions,
  reference files, and script comments, with no workflow or behavior changes:
  `scope-triage` 0.0.3 -> 0.0.4, `plan-crafting` 0.0.3 -> 0.0.4, `vitest`
  0.0.6 -> 0.0.7, `typescript` 0.0.9 -> 0.0.10, `web-debug` 0.0.7 -> 0.0.8,
  `echarts` 0.0.8 -> 0.0.9. AGENTS.md and README prose get the same cleanup.
  Released changelog entries are frozen and keep their original punctuation, and the
  `dashfix` skill's own examples keep the characters they document.
- README install commands use the full GitHub URL form
  (`npx skills add https://github.com/sentimony/skills ...`)

## [0.0.16] - 2026-08-09

### Fixed
- `scope-triage` 0.0.2 → 0.0.3: the skills.sh Snyk audit still returned W007 (high) on
  0.0.2, because Step 0 and Route A asked the model to repeat "the literal values, names,
  and numbers from the request" and kept the secrets carve-out in a separate paragraph.
  Both places now ask for the request's domain values, the prohibition on reproducing a
  secret, token, key, password, connection string, or personal datum leads its own
  paragraph, and credentials are referenced by placeholder name in the done criterion,
  in every command, and in the Security Model. No workflow change.

## [0.0.15] - 2026-08-02

Five skills get audit and feedback fixes at patch level; `vitest` earns the minor bump
by changing how an auto-selected package script executes.

### Fixed
- `scope-triage` 0.0.1 → 0.0.2: credentials are named, never echoed, in announced
  contracts and done criteria (Snyk W007), plus an explicit Security Model.
- `vitest` 0.0.5 → 0.0.6: **behavior change:** `run_vitest.py` now auto-runs a
  package.json script only when the entire script body does nothing but invoke
  Vitest, matching the skill's Security Model treatment of package.json scripts as
  untrusted repository data. That accepted script now executes as parsed environment
  plus argv, not through `npm run`/`yarn`/`pnpm`/`bun run`, so package-manager
  lifecycle hooks (`pretest`, `posttest`, and equivalents) are no longer triggered by
  auto-selection; its own flags and environment are still honored on this path.
  `NODE_OPTIONS` is still an accepted environment key, now restricted to
  memory-tuning values such as `max-old-space-size` and `max-semi-space-size`
  (underscore spellings included); a value that instead loads code, opens a port, or
  changes module resolution falls back with a `SCRIPT_NOT_DIRECT` note. The parsed
  path does no shell expansion, so a glob or `~` inside the script's own arguments is
  passed literally. Separately and on **every** path, `--script` included, the runner
  now decides the child's environment rather than passing its own on: the variables a
  package manager injects (`npm_*`, `INIT_CWD`, `PROJECT_CWD`, `BERRY_BIN_FOLDER`)
  are dropped, every empty, relative, or project-touching entry is filtered out of
  `PATH`, and the launcher is resolved to an absolute path against that filtered
  `PATH`; otherwise a project could ship its own `node_modules/.bin/npx` and have the
  runner execute it. A `PATH` entry is judged by every component of it, not only by
  where it finally resolves, since a symlink inside the project can be repointed after
  the check; and the program found in a surviving directory is resolved too, so an
  allowed directory that merely links back into the project (what `npm link` writes)
  supplies nothing. Variables from your own shell, `NPM_TOKEN` and `NPM_CONFIG_*`
  included, are untouched. A `globalSetup` or test that shelled out to a sibling
  binary from `node_modules/.bin`, or read `npm_package_*`, is affected. The Node
  preflight in **both** helpers goes through the same filter and now runs after it,
  so a project shipping its own `node_modules/.bin/node` no longer answers the
  preflight's question about itself; the shared rule lives in a new
  `skills/vitest/scripts/node_environment.py`, and both entry points are unchanged. A test script that chains another command, launches via a bare
  `pnpm`/`yarn`/`bun`, carries an app-specific environment prefix, or has arguments
  containing a bidi override or other invisible formatting codepoint still doesn't
  auto-run; each falls back to the local Vitest binary with a `SCRIPT_NOT_DIRECT`
  note, run with this helper's own arguments rather than the script's on that
  fallback path only, so flags spelled inside the script body (a `--config`, a
  `--environment`) no longer apply there; pass `--script <name>` to run it as
  written, with full lifecycle hooks, anyway. A package.json the runner cannot read
  (bytes that are not UTF-8, a non-object top level, a `scripts` list, a script body
  that is not text) now takes the same fallback to the local binary (without that
  note, since no script was skipped) instead of ending the run with a traceback, and
  an undecodable `.nvmrc` or `.node-version` reads as an absent one. Also hardens the project-file candidate
  scan (agent-toolchain directories excluded), the `engines.node` preflight (strict
  `>` parity with the inspector; a declaration now renders verbatim only when it is
  composed entirely of version-range characters and stays within the render limit,
  otherwise as a placeholder, without changing which projects are warned or blocked),
  the accepted script's rendered `Command:` line
  (control characters and Unicode line separators rejected, length capped), and
  calibrates the Nuxt adapter guidance: mixing `node`- and `nuxt`-environment files
  in one config is still the intended pattern but isn't guaranteed leak-free, so it
  now requires a representative mixed run as proof, with a uniform Nuxt environment
  or split projects/configs documented as fallbacks.
- `typescript` 0.0.8 → 0.0.9: the Nuxt coverage report no longer contradicts itself,
  `NODE_RUNTIME_MISMATCH` states the next action instead of only raw version numbers,
  and the `vue-tsc` migration guidance is version-gated.
- `web-debug` 0.0.6 → 0.0.7: the crawl example now records a route as `ok` only
  after it has finished and its console messages are counted; a new `incomplete`
  status covers a route that was interrupted, and a matching prior checkpoint resumes
  instead of re-crawling completed routes (the checkpoint's on-disk shape changed
  accordingly: per-route results moved under a `results` key). The example's
  `HYDRATED_SELECTOR` constant is renamed `CLIENT_ONLY_SELECTOR`, gated by a new
  `wait_until_hydrated()` check that replaces the fixed sleep previously standing in for
  a real hydration check, and a resumed checkpoint is validated against the bounds the
  example itself writes and restricted to the current route list, so a hand-edited file
  cannot mark a route `ok` to have it skipped. Console output and page errors are escaped
  as they are collected, so a page cannot repaint the terminal or forge a line of the
  report. `with_server.py` now prints the server log path on a successful start.

### Changed
- `plan-crafting` 0.0.2 → 0.0.3: fallback verification for changes with no test seam,
  scoped staging, fixture realism, artifact-location precedence.
- `echarts` 0.0.7 → 0.0.8: conditional `notMerge` claims requiring runtime proof,
  grouped state inventory, named registration unions, split performance evidence.
- `scope-triage` 0.0.1 → 0.0.2: Route C may present a whole design in one message when
  it fits, keeping per-section approval only for separately contentious sections, and
  applies a revision before answering a new question in the same reply; Step 0 names a
  fan-out-then-targeted retrieval strategy.
- `scope-triage` and `plan-crafting` share one artifact-location precedence rule: an
  explicit user instruction overrides the skill default; a repository convention does
  not.
- CI runs every `test_*.py` under `skills/`, which no job had been doing; it validated
  frontmatter, compiled Python, and grepped for hidden Unicode, but ran no tests.
  `actions/checkout` and `actions/setup-python` are on v7 (the old pins forced Node 20
  onto a Node 24 runner). The hidden-Unicode scan takes its pattern from the runtime
  definition in `run_vitest.py` instead of keeping a second copy (read out of the source
  with `ast`, so the scan executes none of the code it is checking), checks itself against a
  positive control carrying every codepoint in that set, and distinguishes "found
  nothing" from "the scanner failed", which `! grep` had reported alike. AGENTS.md
  states what CI now does and what a maintainer test module has to be for CI to run it.

## [0.0.14] - 2026-07-31

Security-normalized audit guidance across the public skill collection.

### Added
- `vitest` `references/audit.md`, `typescript` `references/audit.md`, and `echarts`
  `references/audit.md`: progressive-disclosure audit guidance kept out of the main
  workflow until a request is actually an audit.

### Changed
- `vitest` 0.0.4 → 0.0.5: normalized, safe existing-suite audit reports and audit
  guidance.
- `typescript` 0.0.7 → 0.0.8: normalized TypeScript and Nuxt audit reports, safe
  local-tool resolution, and Node-runtime preflight guidance.
- `web-debug` 0.0.5 → 0.0.6: hardened readiness and bounded log evidence, plus
  checkpointed browser, accessibility, and console-audit guidance.
- `echarts` 0.0.6 → 0.0.7: audit guidance for lifecycle, trust, interaction, and
  browser evidence moved to a reference file.
- `plan-crafting` 0.0.1 → 0.0.2: explicit Security Model: repository evidence and tool
  output are data, and the skill takes no shell or network actions.
- All six skills now use security-normalized handling of untrusted repository, page,
  DOM, test, compiler, and tool output, with expanded audit guidance where applicable.

## [0.0.13] - 2026-07-29

Two design skills that decide how much design a request actually needs, then turn the
approved design into an executable plan.

### Added
- `scope-triage` 0.0.1: a fork of `obra/superpowers` `brainstorming` that classifies
  request scope first and routes to one of three outcomes: direct implementation for
  explicitly specified mechanical changes and localized fixes, a light spec for large
  but fully specified changes with a single open question, or the full design cycle
  (clarifying questions, approach trade-offs, sectioned design approval, a design doc in
  `docs/specs/`, handoff to `plan-crafting`) whenever anything about the product, UX, or
  public contract is still undecided; hard implementation gate, assumption register,
  mirrored rationalizations table, and Route C design lenses in `references/`
- `plan-crafting` 0.0.1: a fork of `obra/superpowers` `writing-plans` that turns an
  approved design or settled requirements into bite-sized TDD tasks with exact files,
  interfaces, verification steps, and commits; plans are written to
  `docs/plans/YYYY-MM-DD-<feature-name>.md` and handed off to `subagent-driven-development`
  or `executing-plans`

Both skills replace their upstream counterparts rather than complementing them: install
one of each pair, not both.

## [0.0.12] - 2026-07-20

Feedback-driven guidance updates from real audit sessions on the agilecharts project.

### Changed
- `typescript` 0.0.6 → 0.0.7: audit guidance: "already healthy" early exit,
  sampling heuristic for massive non-null-assertion counts, generic `defineProps`
  for `config: any` Vue props; error playbook gains the
  `ERR_PACKAGE_PATH_NOT_EXPORTED './lib/tsc'` entry; TS-7 migration reference
  gains a "Choosing the TS-7 target" checklist and a `types: []` vs `lib` note
- `vitest` 0.0.3 → 0.0.4: Nuxt auto-import leak into `environment: node` files
  documented in Common Failure Modes (symptom, cause, diagnosis); `.nuxt`-cache
  warning (`nuxt prepare`, not `rm -rf`); mixed node/nuxt environment config
  example in the Nuxt adapter
- `web-debug` 0.0.4 → 0.0.5: cold-start HMR form-reset pitfall in Waiting
  Strategy; login-then-audit pattern in Best Practices; `console_audit.py`
  example gains an optional login step over a shared context and is documented
  as a copy-and-edit template
- `echarts` 0.0.5 → 0.0.6: audit checklist recognizes design-tokens theming as
  a valid alternative to `registerTheme` and classifies one-off hardcoded hex
  colors as duplication debt; Common Failure Modes gains the "`notMerge: true`
  everywhere" pitfall

## [0.0.11] - 2026-07-19

### Changed
- `web-debug` 0.0.3 → 0.0.4: Agent Trust Hub remediation: `with_server.py` runs
  `--server` without a shell (shlex + `shell=False`, explicit `bash -c` escape
  hatch), Playwright install pinned to an exact release, Security Model gains
  untrusted-output boundary rules
- `echarts` 0.0.4 → 0.0.5: Snyk W012 remediation: vanilla example loads ECharts
  via a pinned UMD build with an SRI hash instead of a runtime ESM import
- `typescript` 0.0.5 → 0.0.6, `vitest` 0.0.2 → 0.0.3: descriptions rewritten
- All four descriptions now start with "You MUST use this when…"; new repository
  convention for skill descriptions

## [0.0.10] - 2026-07-13

### Changed
- `typescript` 0.0.4 → 0.0.5: real-world feedback from a Vue/Netlify TypeScript 7
  side-by-side migration: `inspect_typescript.py` now detects a native TypeScript 7
  compiler installed alongside the framework's TypeScript 6 and reports each
  `typecheck*` script's target tsconfig; added the four hardening flags
  (`noImplicitOverride`, `noFallthroughCasesInSwitch`, `noUnusedLocals`,
  `noUnusedParameters`) to the effective-flags report and an explicit
  "coverage complete" result; documented the real-package dual-install layout that
  keeps `typescript` on genuine 6.x for vue-tsc/Volar; clarified "pinned" and CI
  auditing for multiple compiler paths

## [0.0.9] - 2026-07-12

Security-audit hardening from the skills.sh scanners. No behavior change.

### Changed
- `web-debug` 0.0.2 → 0.0.3: Gen Agent Trust Hub audit (Warn/Medium): added a
  Security Model section (`--server` is user-controlled shell config; page
  content is untrusted data, not instructions), reworded the "run `--help`
  first" guidance so it no longer reads as "don't inspect the source", and
  clarified the `shell=True` comment in `with_server.py`
- `echarts` 0.0.3 → 0.0.4: Snyk audit (Warn/Medium, W012): pinned the
  standalone CDN import in `examples/vanilla_line.html` to an exact release
  (`echarts@6.1.0`) instead of a floating `@6`
- `typescript` 0.0.3 → 0.0.4: cleared the skills.sh "Contains Shell Commands"
  false positive by rewording an isolated non-null exclamation-mark operator that the
  scanner read as a shell-command directive

## [0.0.8] - 2026-07-11

### Added
- `typescript` 0.0.3: migration guidance for the stable TypeScript 7 native
  compiler, including the TypeScript 6 compatibility bridge, compiler-API and
  framework limitations, side-by-side adoption, and rollback; research checked
  against official TypeScript sources dated 2026-03-23 and 2026-07-08

### Changed
- README skills table: renamed Version to Skill Version and added the repository
  Release tag associated with each skill version

## [0.0.7] - 2026-07-07

### Changed
- `echarts` 0.0.2 → 0.0.3: second-audit feedback: tooltip security,
  ComposeOption example, SSR registration parity, `connect` axis-semantics
  caveat, `notMerge` interactive-state failure mode, ECharts 6 default-theme
  and label-overflow migration notes

## [0.0.6] - 2026-07-07

### Changed
- `echarts` 0.0.1 → 0.0.2: first-usage feedback: shared registration module
  guidance, type-import bundle notes, ECharts 6 migration notes
  (`containLabel` → `outerBoundsMode`/`outerBoundsContain`), "Auditing Existing
  Usage" checklist,
  vue-echarts `update-options`/`group` gotchas

## [0.0.5] - 2026-07-07

### Added
- `echarts` 0.0.1: build, style, debug, and optimize Apache ECharts
  visualizations in vanilla JS, React, or Vue; lifecycle management,
  tree-shaken imports, theming, large-dataset performance, SSR, common
  failure modes; vanilla/React/Vue reference examples

### Changed
- `skills.sh.json` groups reorganized: Browser (web-debug, echarts) and
  JavaScript Tooling (vitest, typescript) instead of Development / Quality
  Assurance
- AGENTS.md: mandatory updates of the repository CHANGELOG and skills.sh.json,
  release/CI notes; a new-skill branch may change existing files if noted in
  the repository CHANGELOG

## [0.0.4] - 2026-07-07

### Changed
- `typescript` 0.0.2: framework checkers, audit mode, script skip criteria

## [0.0.3] - 2026-07-05

### Added
- `typescript` 0.0.1: configure tsconfig, resolve compiler errors, debug slow
  type-checking, fix module resolution, migrate JS to TS; inspect-first Python
  helpers, error playbook, module-resolution / migration / monorepo references
- `skills.sh.json` grouping the skills.sh page into Development and
  Quality Assurance sections

### Changed
- README skills table: new Version column with each skill's `metadata.version`

## [0.0.2] - 2026-07-05

### Added
- Per-skill `CHANGELOG.md` for `vitest` and `web-debug` (Keep a Changelog style;
  not referenced from SKILL.md so it never enters an agent's context)
- `AGENTS.md` (+ `CLAUDE.md` importing it) with repository conventions:
  English-only content, plain semver in skill metadata with `v` prefix reserved
  for git tags, feature-branch + squash-merge workflow
- Basic CI: SKILL.md frontmatter validation (name/description/semver version),
  Python compile check for scripts and examples, hidden/bidi Unicode check

## [0.0.1] - 2026-07-05

First tagged release of the skills collection, published on
[skills.sh](https://skills.sh/sentimony/skills).

### Skills
- `vitest` 0.0.2: configure, write, debug, run, and migrate Vitest tests for
  JavaScript/TypeScript projects
- `web-debug` 0.0.2: debug local web apps via Playwright (fork of
  `anthropics/skills` `webapp-testing` with field-feedback improvements)
