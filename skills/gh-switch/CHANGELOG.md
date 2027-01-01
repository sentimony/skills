# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.21] - 2026-12-31 - [0.0.127]

### Changed

1. Explain once after each confirmed account switch that it affects all sessions sharing the `gh` configuration.

## [0.0.20] - 2026-12-29 - [0.0.127]

### Security

- The GitLab token went to whatever host the project's remote named, and the port of an HTTPS remote was lost. It now goes only to the HTTPS address the user confirmed by hand in `~/.sentimony/skills/gh-switch/gitlab-hosts.md` (mode 0600; the skill only reads it). Every non-GitHub remote, fetch and push, must match that address before `.env/.env` is read and again before each request; a foreign or similar host, another port, `http://`, an unconfirmed SSH alias, and a forged `.git` file stop with exit 2 (ihororlovskyi/skills-aiassist#488).
- The token parser accepts only 16 or more letters, digits, and `._~+/=-`, with at least one letter other than `e` or `E`. Masking also covers the token inside a longer Base64 string.

### Added

- `--account LOGIN` uses the account that the user or the instructions in effect named for one command whose repository the helper does not check: another repository, `gh repo`, GraphQL.
- `scripts/gitlab_api.py` sends project-scoped GitLab API calls: `GET`, `POST`, `PUT`, `DELETE`, a strict UTF-8 JSON body from a file or stdin, and `--all-pages`. It takes no header, follows no redirect or link, retries nothing, and says when the result of a write is unknown.

### Changed

- **Breaking:** `--gitlab` and GitLab API calls stop until the user adds the `API` row for the project. Add `SSH_HOST` for an SSH alias, and change an `http://` remote to SSH or HTTPS.
- **Breaking:** no `gh` check opens `.env/.env` any more, not even to look for an old `GH_ACC` line. A missing row is added only when every owner of the remotes has evidence (a `gh` account of that name or a row of a sibling clone) and all of it names one login with valid credentials; beside a `.env/.env` a sibling row has to confirm every owner. A fork with the remote of an organization needs a row once.
- **Breaking:** with `--exec` a `gh` command that is not a known read runs only when the helper can tell its repository, that repository is a remote of the project, and the account is clear. Before, only some `pr`, `issue` and `release` subcommands counted as writes, and one for another repository, outside Git, or without a row ran under the active account. Commands that read go on.
- When the helper cannot parse a GitHub remote, it adds no account row. Writes can still select a known remote explicitly with a clear account. Reads that cannot use a row report `gh-switch: unrecognized GitHub remote; account unchanged` (check exits 0).
- **Breaking:** a write through `--exec` runs with `GH_PROMPT_DISABLED=1`, because an answer to a question of `gh` can lead to another target. A command that used to ask, such as `gh pr create` without `--title`, now needs its values as flags.
- Built-in `ls` aliases count as reads. Ordinary titles, bodies and release notes can contain URLs without changing the target.
- `--exec` refuses the `gh auth` commands that print a stored token: `token`, `status --show-token`, `git-credential`.
- **Breaking:** `--exec` runs only built-in commands of `gh`, also with `--account`. An alias, an extension, `extension exec` and `copilot` stop with exit 2, because they could print the token; run the built-in command an alias stands for. Commands newer than `gh` 2.81.0 need the version that was checked to have them (2.106.1).
- **Breaking:** `--exec` runs `gh` in the `--cwd` directory; it ran in the current one.
- The account of one named repository serves that command and is no longer added as the row of the checkout. `--target` cannot hide another `GH_REPO`.
- **Breaking:** GitLab failures have their own exit codes: 7 also for a rejected token (401), 8 for an HTTP error, 9 for no usable reply. They were 5.
- `SKILL.md` no longer tells the agent to read the token in its own script or to `source` `.env/.env`, and names `glab` and other scripts as unprotected.
- `--migrate` in a project with any remote other than github.com or a local path stops until that remote matches the confirmed address.
- The line for a clone without a github.com remote names `gitlab_api.py` instead of `--gitlab`.

## [0.0.19] - 2026-12-29 - [0.0.127]

### Changed

- The tests use made-up account names, SSH aliases and repository names; the helper and the instructions are unchanged.

## [0.0.18] - 2026-12-11 - [0.0.124]

### Added

- `--no-switch --exec -- gh ARGS...` runs `gh` itself with the arguments passed through unparsed (no shell, no re-splitting) and the stored token in the environment of that one process only; it returns the exit code of `gh` and never prints the token. `SKILL.md` prefers it and limits the `eval "$P gh ..."` form to arguments without spaces, quotes or shell syntax. New tests use a fake `gh` on a private `PATH`; write detection skips the value of `-R`, `--repo` and `--hostname`, so `gh pr -R o/r merge 7` counts as a write; the GitLab recipe says that sourcing `.env/.env` runs it as shell code, and `--exec` takes the repository from `-R`/`--repo` in the `gh` arguments when `--target` is absent (exit 2 when they differ), and for a write in a project without a row the text says to run `--no-switch --write` first, `-R` glued to a value needs a slash so a body such as `-Rough draft` is no repository, and the exit-code table says that a code without a `gh-switch:` line after `--exec` is the one of `gh`, a `--target` that differs from `-R` stops with a `gh-switch:` line, `--exec` prints `gh-switch: running gh as <login>` instead of the prefix sentence (a flag value such as `--body "-R x/y"` is no repository, the write list is stated to be partial, `--exec` is stated to skip the table's tell-and-ask steps, `running gh under the active account` when there is no prefix; an added `accounts.md` row is still reported, and a failing `gh auth token` stops the run) and the exit-code table says gh's own codes are passed through, and the no-remote line is documented for a clone without an `accounts.md` row (ihororlovskyi/skills-aiassist#333).
- A "GitLab API calls" section names the allowed way to call the API after `--gitlab`: a script file that loads `GITLAB_TOKEN` from the clone's `.env/.env` inside its own process, never exported to the session, never in argv, never printed. The "environment variable" ban now means the session environment, and the Security Model states the two token paths (ihororlovskyi/skills-aiassist#324).
- `--no-switch` (and `--exec`) in a clone with no github.com remote print one stderr line, `gh-switch: no github.com remote in <dir>; nothing to check (GitLab: run with --gitlab)`; stdout stays empty and the exit code 0; `SKILL.md` names the case beside `--no-switch`, and a test covers a GitLab-only clone (ihororlovskyi/skills-aiassist#355).
- When `accounts.md` has no row for the project but its `.env/.env` has a `GH_ACC` line, `--no-switch --exec` stops with exit 2 and a line pointing at `--migrate` before `pr` (`create`, `edit`, `ready`, `merge`, `close`, `reopen`, `comment`, `review`, `update-branch`, `lock`, `unlock`), `issue` (`create`, `edit`, `close`, `reopen`, `comment`, `delete`, `transfer`, `lock`, `unlock`, `pin`, `unpin`, `develop`) and `release` (`create`, `edit`, `delete`, `upload`) writes, `api -X PATCH|POST|PUT|DELETE` and `api` with `-f`, `-F`, `--field`, `--raw-field` or `--input` and no method (gh defaults to POST; `-X GET` keeps it a read); plain `--no-switch` does the same with the new `--write` flag; the presence check reuses the existing `.env/.env` reader and prints no value. `SKILL.md` says an empty prefix before a write command is a stop and the helper's stderr is not silenced. New tests use a temporary fixture directory (ihororlovskyi/skills-aiassist#360).

## [0.0.17] - 2026-12-07 - [0.0.122]

### Changed

- "Tokens stay out of this workflow" forbids assigning the output of `gh auth token` to a shell variable, a list, or a loop item (#150).

## [0.0.16] - 2026-12-02 - [0.0.121]

### Changed

- The migration hint printed with exit 0 now ends with `--cwd <dir>`, the directory of the failing call, and `--migrate` reports `nothing to migrate for <main checkout>/`, so the project it worked on is named in every line; `SKILL.md` documents both (ihororlovskyi/skills-aiassist#252).
- The github.com check stops with exit 5 and `could not read the Git remotes` when `git remote -v` fails, as the GitLab check does, instead of returning no remotes and skipping the switch silently; a sibling clone that cannot be read is still skipped. New tests cover both changes (ihororlovskyi/skills-aiassist#169).

## [0.0.15] - 2026-11-23 - [0.0.116]

### Changed

1. `--no-switch` prints the prefix `GH_TOKEN="$(gh auth token ...)"` alone on stdout and the explanation on stderr, and with no prefix to print (no row, no project config) stdout stays empty and the explanation goes to stderr; `SKILL.md` gives a working `P=$(...) && eval "$P gh ..."` example and says the prefix is a shell expression, not a token value; the tests check both streams (ihororlovskyi/skills-aiassist#105).

## [0.0.14] - 2026-11-15 - [0.0.112]

### Changed

- "Run the helper" gives the one-call form `gh_switch.py ... && gh ...`, forbids `;` or a newline between the helper and `gh` in one call, and requires each further `gh` in the call to be joined with `&&` or preceded by its own helper run (20261114-0448).

## [0.0.13] - 2026-11-13 - [0.0.109]

### Changed

- The "no project config for this target" line now names an SSH alias that `ssh -G` could not resolve (or that resolves to itself) and points at `ssh -G <alias>` and the `Include` and `Match` entries of the SSH config.

### Added

- Regression tests for unresolved aliases, aliases that must not be diagnosed, `--no-switch` with an alias remote (no `gh auth switch`), and an alias remote in a worktree.

## [0.0.12] - 2026-11-13 - [0.0.107]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.11] - 2026-11-07 - [0.0.101]

### Changed

- `20261101-1223`: the exit 0 "no project config" row now tells the agent that an SSH alias
  `ssh -G` did not resolve to github.com counts as not GitHub, that the helper does not
  diagnose `Include` or `Match`, and to suggest checking `ssh -G <alias>`.

## [0.0.10] - 2026-11-04 - [0.0.99]

### Changed

- `20261104-0706`: the project-to-account mapping moves to
  `~/.sentimony/skills/gh-switch/accounts.md` (a table of `<main checkout>/ | GH_ACC=<login>`
  and `... | GL_ACC=<user>` rows, exact match, worktrees map to the main checkout). The helper
  appends an unambiguous `GH_ACC` row itself under a file lock, parses the table fail-closed,
  refuses symlinks and foreign owners, and `--migrate [--yes]` imports `GH_ACC` and `GL_ACC`
  from `.env/.env` after confirmation without overwriting a differing row. `GH_ACC` and
  `GL_ACC` no longer pick an account from `.env/.env` (a leftover line only prompts the
  migration); `GITLAB_TOKEN` stays there. A GitLab remote
  without a `GL_ACC` row now stops `--gitlab` (exit 2) instead of staying silent.
- `20261101-1223`: a remote through an SSH alias (`git@github-<acc>:owner/repo.git`) is
  recognised when `ssh -G <alias>` resolves its `hostname` to github.com; the owner and
  repository come from the remote, never the alias name. Any other resolution, an `ssh`
  failure, a timeout, or a missing `ssh` leaves the remote ignored. HTTPS remotes are not
  resolved. The Security Model lists the new command. Follow-ups not in this change:
  diagnosing unsupported or ambiguous `Include`/`Match` configuration explicitly.
- `--target` documentation notes that commands without `-R`/`--repo` (`gh api repos/O/R/...`,
  `gh pr view <URL>`) are not covered, so no target-mismatch error is produced for them.

## [0.0.9] - 2026-10-27 - [0.0.95]

### Changed

- `20261024-2354`: a confirmed switch is the skill's authority. "Run the helper" now says
  not to warn that the account changed for other sessions and not to offer, suggest, or
  run a switch back, for the user or for the agent itself; the rule covers the whole
  workflow instead of only the failed-command steps. Security Model calls the shared
  switch expected and limits the report to the helper's line. A contract test in
  `test_gh_switch.py` checks both sentences.

## [0.0.8] - 2026-10-27 - [0.0.93]

### Added

- A missing GH_ACC is added to a gitignored `.env/.env` without asking when the account is
  unambiguous: the only github.com remote owner that is a logged-in account, or the one
  GH_ACC every sibling clone of the same owner names. The helper writes the
  `# used by gh-switch skill` header and the line at the top, keeps every other line
  byte for byte, and reports `gh-switch: GH_ACC=<login> added to .env/.env; ...`. Without
  such an account, under a token override, or with a tracked `.env/.env` it prints the
  no-GH_ACC line as before.

## [0.0.7] - 2026-10-21 - [0.0.89]

### Added

- `--no-switch` mode for projects whose instructions forbid `gh auth switch`: the helper
  checks GH_ACC as before but never switches the shared active account, and prints the
  per-command `GH_TOKEN="$(gh auth token --hostname github.com --user <login>)"` prefix.
- A project with a github.com remote but no GH_ACC now gets the line
  `gh-switch: no GH_ACC in .env/.env; account unchanged, do not switch by hand` instead of
  silence, which agents read as a matching account.

### Changed

- A manual `gh auth switch` after an access error, and switching back afterwards, are
  named as trying another account; exit 4 is documented as a session-wide override only.

## [0.0.6] - 2026-10-17 - [0.0.85]

### Added

- `--gitlab` mode: in a project whose .env/.env names GL_ACC, the helper checks before
  GitLab API calls that GITLAB_TOKEN belongs to that account, with one HTTPS
  `GET /api/v4/user` to the single non-GitHub remote host, no redirects, and the token
  masked in every message; exit 7 when the token belongs to another account, and exit 5
  when the Git remotes cannot be read, so the check is never skipped silently. Without the
  flag the helper behaves as in 0.0.5 and does not read the GitLab keys.

## [0.0.5] - 2026-10-12 - [0.0.83]

### Changed

- The description is rewritten as trigger, scope, and boundary, without workflow detail.

## [0.0.4] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.3] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.2] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.1] - 2026-10-01 - [0.0.60]

### Added
- Initial release: before project-scoped gh commands on github.com, switch to the
  already logged-in account named by GH_ACC in the project's .env/.env and report the
  switch in one line; a stdlib helper with tests on a fake gh.
