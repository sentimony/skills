# Changelog

All notable changes to this skill will be documented in this file.

Entries before 0.0.12 were written in the `sentimony/cross-agent` repository; later entries end
with the `sentimony/skills` release that shipped the version.

## [0.0.19] - 2026-12-29 - [0.0.127]

1. `write` checks whether a new session in the checkout would find this skill (the checkout, the user's Claude Code and Codex folders, or a plugin copy). When it would not, the terminal command passes the full checkpoint path and asks to compare the saved Git state instead of `/transfer-context resume <id>`, `skill_missing_for` lists the host, and the host that saves gets a warning on stderr (ihororlovskyi/skills-aiassist#449).
2. When `--repo` names another repository than the working directory, `resume_command` and `resume_command_codex` carry `--repo <root>`, so they work from the current project.
3. `resume-check` fills `reason` for `blocked` with both repositories and, when the other checkout exists here, the `--repo` to use.
4. `SKILL.md` describes `--repo <checkout>` for save and resume, what a project named in the request means, one checkpoint per checkout, and asks about another repository first on `not-found`; `argument-hint` lists the option.
5. The Git commands in the resume block of a checkpoint list every untracked file (`status --porcelain --untracked-files=all`), as the saved state does, so a new untracked directory no longer looks like a difference.

## [0.0.18] - 2026-12-27 - [0.0.126]

1. The short forms are plain letters, `s`, `r [<path|id>]` and `c`, instead of `-s`, `-r` and `-c`: they stand for commands, not options. `argument-hint` is `[s|save | r|resume [<path|id>] | c|check]`. The script and its subcommands are unchanged.

## [0.0.17] - 2026-12-25 - [0.0.126]

1. The slash command takes the short forms `-s`, `-r [<path|id>]` and `-c` for `save`, `resume` and `check`; `argument-hint` is `[save|-s | resume|-r [<path|id>] | check|-c]`. The script and its subcommands are unchanged.
2. The `description` also triggers on the question whether the context is full enough to move to a new session, and excludes writing a prompt to paste into another running session. It grows from 168 to 283 characters (`skl-x cst`: about 61 to about 100 tokens). The two versions were compared against trigger cases by reading, not by a live run: requests to save, resume or check a checkpoint and to hand work to a new session match both; "is the context full enough to start a new session" matches only the new one; "write a prompt to paste into the other session" could match the old "hand work to a new session" wording and is excluded by the new one.
3. Save step 4 and Resume step 2 are split into numbered sub-steps; every condition is kept and no behavior changes.
4. `migration.md` names the install and remove steps without `npx skills` commands, which the skills.sh Snyk audit reported as an unverifiable external dependency (W012).

## [0.0.16] - 2026-12-11 - [0.0.124]

1. Resume says the verdict, `fresh` included, compares only the Git state of the checkpoint's worktree, and that claims about state outside it are checked before use and named in the report as not covered. Save records such claims in `State`, one line each with its check command, and `checkpoint-format.md` describes the form. `resume-check` is unchanged and does not print these claims (ihororlovskyi/skills-aiassist#338).

## [0.0.15] - 2026-12-02 - [0.0.121]

1. `resume-check` returns the verdict `not-found` (exit 1) with `reason` naming the checked path when the checkpoint file does not exist, and fills `reason` for `invalid` (parse or validation errors); `reason` is `null` for other verdicts. `SKILL.md` tells the agent to say the checkpoint may have been saved on another machine or store and ask where to get it. A new test covers `not-found`, `invalid` and the exit code (ihororlovskyi/skills-aiassist#254).

## [0.0.14] - 2026-12-02 - [0.0.120]

1. The skill no longer depends on the delegation tool: `facts` and `write` take the status of delegated sessions from a file given with `--delegated-sessions <file>` (format in `delegated-sessions.md`) and no longer look for a launcher next to the skill. Without the flag the checkpoint records `not_captured: no --delegated-sessions file`; a missing, unreadable or invalid file stops the command with exit code 1 and a message naming the flag, without a traceback. The replaced `--host-context` option is removed. `SKILL.md`, `install.md` and `migration.md` no longer name another plugin's skill.
2. The checkpoint format, the store path `~/.sentimony/cross-agent/context-transfer/` and the validation of existing checkpoints are unchanged: checkpoints that recorded a launcher reason or a session list still pass `validate` and `resume-check` (covered by a test).
3. New tests cover the status file in a checkpoint, the missing flag, the invalid and missing file, the absent launcher lookup and old checkpoints (ihororlovskyi/skills-aiassist#241, #264).

## [0.0.13] - 2026-11-15 - [0.0.113]

1. A single threshold mode: tokens decide the level (defaults 100000, 125000 and 150000 whether or not the window is known), and `percent` is informational when the window is known. A percentage flag or config value stays accepted: it is converted to tokens against a known window and replaced by the default token level when the window is unknown. `threshold_mode` is now always `tokens`; checkpoints that recorded `absolute` or `percentage` still validate. `hooks.md` needed no change: the hook acts only on the level names, and its tests pass unchanged.

## [0.0.12] - 2026-11-15 - [0.0.112]

1. Moved from the `cross-agent` plugin (`sentimony/cross-agent` v0.0.11, skill 0.0.11) to the `skills` plugin; the tree is otherwise unchanged except the points below. The default store keeps its `~/.sentimony/cross-agent/context-transfer/` path so existing checkpoints resume.
2. The delegated-session launcher is still looked up next to the skill (`../cross-agent/scripts/cross_agent.py`); `SKILL.md` and `install.md` no longer promise it in the same plugin, and a missing launcher records `not_captured: cross-agent launcher not installed next to this skill` (covered by a test).
3. Three test files gained `unittest.main()` so CI, which runs each file with `python <file>`, actually executes them.
4. Changelog headings use the `## [x.y.z]` form that CI checks.

## [0.0.11] - 2026-11-14

1. Add `migrate [--dry-run]` (legacy stores to the default store, validated copies, legacy
   left untouched); the `store` line names the command and warns about skipped legacy files.

## [0.0.10] - 2026-11-13

1. Move the five reference files from `references/` next to `SKILL.md` and update the links;
   no content change (request `20261111-2225`). `scripts/` stays.

## [0.0.9] - 2026-11-13

1. Rewrite the `description` as a thesis followed by "Use when ..." with fewer tokens; no
   behavior change (requests `20261009-2359`, `20261111-2220`).

## [0.0.8] - 2026-11-12

1. `resume-check` compares a checkpoint with the worktree where it was written when it runs
   from another worktree of the same repository. The result has `resumed_from_other_worktree`;
   the change of place is not drift. A removed worktree gives one `worktree-removed` entry
   (`20261110-2223`).

## [0.0.7] - 2026-11-10

1. Warn through `store_warning` in `facts --json` when the store lies under a temporary
   directory (`20261104-0624`).
2. Lighten the surface (`20261106-1735`): `argument-hint` is `[save | resume [<path|id>] | check]`;
   `write --auto` completes a draft with four sections; `write` prints
   `resume_command_terminal` and `resume_command_terminal_codex`; the usage check moves to
   `references/usage-check.md`; `list`, `validate` and `prune` are described in the
   checkpoint format reference.

## [0.0.6] - 2026-11-10

1. Add `references/migration.md`: what changed in the rename from `context-transfer`, what
   stays, and the steps for installed hooks and links.

## [0.0.5] - 2026-11-07

1. Rename `context-transfer` to `transfer-context`; invoke `/transfer-context` (`$transfer-context` in Codex)
   and run `scripts/transfer_context.py`. Only the name and its mentions changed. The store
   `~/.sentimony/cross-agent/context-transfer/`, `CONTEXT_TRANSFER_DIR` and the
   `context-transfer:resume-check` marker keep their names.

## [0.0.4] - 2026-11-07

1. Warn against pointing `--store` or `CONTEXT_TRANSFER_DIR` at a temporary
   directory such as `/tmp` (`20261104-0624`).

## [0.0.3] - 2026-11-05

1. Capture linked worktrees and local refs, and report drift and unverified facts.

## [0.0.2] - 2026-11-04

1. Document default context usage thresholds and overrides.

## [0.0.1] - 2026-11-04

1. Initial version.
