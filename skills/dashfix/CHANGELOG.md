# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.23] - 2026-12-27 - [0.0.126]

### Fixed

- `scripts/commit-msg` with `core.commentChar=auto`: a changed file that holds a scissors line no longer sets the comment character through the diff of `git commit -v`. Before, the hook then checked the whole diff and could block a clean message.

## [0.0.22] - 2026-12-27 - [0.0.126]

### Fixed

- `scripts/commit-msg` checks a line that starts with `#` when git keeps it: a message given with `-m` or `-F`, or a `commit.cleanup` that keeps comments. Before, such a line passed with any dash.
- The hook follows `core.commentChar` and, from Git 2.45 on, `core.commentString`, `auto` in any case included, and ignores the diff or the submodule log that `git commit -v` shows below the scissors line.
- The hook needs no perl: it uses `awk`, and a missing `awk` stops the commit with an error. Before, a system without perl let every message through in silence.
- The install comment of the hook no longer assumes the folder of the skill. Reinstall the copies of the hook after this update.

### Added

- `SKILL.md`, "Enforcement", and the header of the hook name its known limits: the options `--cleanup` and `-v` of a single commit, `core.commentChar=auto`, a diff typed below a scissors line by hand and `GIT_EDITOR=:` set by the user.
- `scripts/test_commit_msg.py` runs real commits in a temporary repository.

## [0.0.21] - 2026-12-01 - [0.0.118]

### Changed

- Replacement: a single dash with no partner is read by the same relation and a closing exception takes a comma, not parentheses; the hidden logic row asks for a comma before `so` or `but` between independent clauses (ihororlovskyi/skills-aiassist#157).

## [0.0.20] - 2026-11-13 - [0.0.111]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change. Path fixes: `scripts/test_commit_guard.py` reads `enforcement.md` next to SKILL.md and the `scripts/dashfix-commit-guard` header names `enforcement.md`.

## [0.0.19] - 2026-11-13 - [0.0.105]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.18] - 2026-11-10 - [0.0.103]

### Added

- Added `argument-hint: "[audit]"` and a sentence in the audit section: after `/dashfix` (`$dashfix` in
  Codex), the word `audit` selects the audit mode (`20261003-1418`).

## [0.0.17] - 2026-11-07 - [0.0.101]

### Changed

- The Language scope section names Ukrainian and Russian as examples and drops the unverified
  Polish and German claim (`20260915-1939`).

## [0.0.16] - 2026-11-04 - [0.0.99]

### Changed

- Verdicts name the code block in a Markdown document: verbatim sample source text is `data`
  or `justified`, a block that only describes something to the reader is `replace`.

## [0.0.15] - 2026-10-27 - [0.0.95]

### Changed

- `20261025-2100`: the agent-session hook in `references/enforcement.md` judges only the
  commit message. It moves into the bundled perl guard `scripts/dashfix-commit-guard`,
  which checks the text of each `git commit` command, what is piped into it, and the
  heredoc fed to it, and ignores dashes elsewhere in the same tool call (a replacement
  script before `&& git commit`, a heredoc written to a file). It also catches
  `git -C <dir> commit`, which the one-line matcher missed. A missing guard copy exits 1
  with a message instead of blocking every Bash call. `scripts/test_commit_guard.py`
  runs the hook command from the reference on both kinds of case.

## [0.0.14] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.13] - 2026-10-10 - [0.0.76]

### Changed

- Shorter body, same behavior: the audit procedure moved to the new `references/audit.md`
  and the agent `PreToolUse` hook to the new `references/enforcement.md`; the `commit-msg`
  hook installation stays in the body.

## [0.0.12] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.11] - 2026-10-05 - [0.0.70]

### Changed
- Audit mode covers the working tree only: the commit-message pass in Step 1, its table
  in Step 2 and the history table in Step 3 are removed. Old messages can only be fixed by
  a history rewrite, which stays a separate decision.
- Step 3 closes with one line offering the commit-msg hook for every audited repository
  that lacks it; installing stays on explicit request.
- Enforcement installs the hook into `$(git rev-parse --git-path hooks)`, which resolves
  the main clone from a worktree and honors `core.hooksPath`; a different existing hook
  or a hook manager's directory is named, never overwritten.

## [0.0.10] - 2026-10-04 - [0.0.67]

### Changed
- Relation table routing: `hidden logic` now applies when the second part reads as a
  reason, result, contrast, condition, or sequel of the first, not only when a connecting
  word is implied, and falls back to keeping ` - ` instead of a period or semicolon.
  `linked clauses` covers only clauses with no implied relation, and when two rows could
  apply, or the better mark would drop a relation, the fix stays ` - `.
- `references/replacement.md`: the `hidden logic` example keeps ` - ` and adds `because`
  only when the surrounding text names the reason.

## [0.0.9] - 2026-10-04 - [0.0.66]

Hyphen-only release: the plain hyphen is the only dash in every language, and the audit
reports counts instead of a score.

### Changed
- The rule applies to every language, Ukrainian, Russian, Polish, and German included. A
  spaced dash becomes a spaced hyphen (`Ми - команда`); an unspaced dash between words
  takes spaces too, unless it joins a compound word. The description no longer limits the
  skill to English text.
- The default fix is ` - ` everywhere. The relation table (commas, parentheses, colon,
  period, semicolon, connecting word) becomes optional better punctuation instead of a
  required choice, and the spaced hyphen is no longer rejected as a replacement.
- Verdicts: `replace` is the default for all prose, quotations and logs included (a
  changed quotation is named once in the report). A new `data` verdict covers characters
  that code reads (test expectations, fixtures, snapshots, exported data, `−` as a
  symbol): fix them only with the code and tests that read them, or leave and name them.
  `justified` keeps two causes only: the text is about the character itself, or the user
  asked to keep dashes in that file.
- An explicit request in the current session to keep dashes in named files wins for those
  files only and is reported in one line; a project document that asks for dashes is
  named as a conflict and followed only if the user confirms it.
- Audit report: an occurrence total above the catalog, a `Location / Snippet / Char /
  Reason` table that shows each character next to `-`, and a summary line below it ("X to
  fix in Y files"). Identical rows may collapse across files. Fix mode reports "Fixed in
  X places in Y files".
- `scripts/commit-msg` checks messages in every language; the Cyrillic skip and its
  caveats are gone.
- `agents/openai.yaml` short description matches the new scope.

### Removed
- The audit score (`scanned`, `affected`, `spread`, `depth`, bands) and Step 3 - Score.
- Verdict causes for proper names, verbatim quotations, a language that requires the
  dash, and a project typography rule.

## [0.0.8] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.7] - 2026-09-26 - [0.0.54]

Replacement release: the fix for a banned dash follows from the relation it hides, and a
rewrite has to keep what the sentence said.

### Added
- A `## Replacement` section: name the relation between the two parts (aside, digression,
  expansion, next thought, linked clauses, hidden logic, range, minus, overloaded), then
  write the punctuation that states it. It applies only where the dash is optional; in a
  language that requires the dash the fix stays the correct form. Expansion takes a colon
  only after a complete clause; hidden logic writes the connecting word only when the
  context states it, else a period or semicolon.
- "Minimal rewrite": a sentence with two or more dash inserts or clause breaks (a pair
  around one insert counts once) is judged as a whole and split before any single dash is
  classified; a substitute that breaks syntax or repeats a qualifier gets a split or a
  connecting word. The rewrite stays inside that sentence. An awkward but grammatical
  comma pair is prose editing and is left alone. The catalog reason for a rewrite carries
  the proposed sentence, so the user approves the actual text.
- "Preservation check": after any fix that adds, moves, or removes a word, both parts,
  facts, attributions, qualifiers, limitations, scope, numbers, dates, and temporal or
  logical relations must survive.
- `references/replacement.md` with worked examples and `references/attribution.md`, which
  records the humanizer source at its pinned commit under the MIT License.

### Changed
- Write mode, the catalog reason, and fix mode point to Replacement instead of carrying
  their own hints; a `replace` reason now opens with the relation (`aside, use commas`).
- A spaced or double hyphen swapped in for a banned dash is not a replacement.

Detection, verdicts, the score formula, and both hooks are unchanged.

## [0.0.6] - 2026-09-15 - [0.0.52]

### Changed

- Narrowed the trigger from prose "anywhere in a project" to writing or substantively editing
  prose. Comments and commit messages are no longer listed: with them, a 17842 B package was
  eligible to load in nearly every session. Auditing and scoring are unchanged.

## [0.0.5] - 2026-09-14 - [0.0.48]

Security Model release: the section now names its trusted and untrusted inputs.

### Changed
- The `## Security Model` section now names which inputs are user-controlled and which are
  untrusted, alongside the existing instruction-boundary and capability statements.

## [0.0.4] - 2026-08-21 - [0.0.20]

Description-cost release: shorter frontmatter description, same behavior.

### Changed
- Trimmed the frontmatter description: the ban, the per-language dash rules, and the
  0-100 scale stay in the skill body; the description keeps only the triggers.

## [0.0.3] - 2026-08-20 - [0.0.19]

Feedback release from a mixed-language session: candidates stop reading as errors, one
new file gets a cheap pre-handoff check, and a Markdown file may switch language block
by block.

### Added
- "Single-file check" under write mode: inventory one file with `rg -nP`, give each hit
  the catalog fields (language, code point, verdict, reason, replacement), fix only the
  `replace` verdicts, and report candidate and replace counts as two numbers, without
  computing a project score
- Language scope bullet for mixed-language Markdown: prose blocks, quotations, code
  fences, and diagnostics are classified separately instead of one file-level verdict

### Changed
- The counting-pass total is explicitly a candidate count, never a violation count, and
  the Step 4 report states candidate / justified / replace as three separate numbers
- A `replace` row's reason must name the fix so the fix pass can apply the catalog
  mechanically

## [0.0.2] - 2026-08-10 - [0.0.18]

Feedback release: the ban becomes language-aware, the audit reaches commit messages, and
write mode gains deterministic guards.

### Added
- "Language scope" section: the ban binds per file rather than per project. English and
  other dash-optional languages keep the full ban; in Ukrainian, Russian, Polish, and
  German the em dash is orthography, so the skill checks the form of the dash (em vs en,
  spacing, hyphen inside compounds) instead of its presence. A style-guide conflict is
  named in one line and the work continues under the repository convention
- Fifth `justified` category for a dash that a language's orthography requires, with the
  catalog naming the file's language wherever a verdict depends on it
- Commit-message inventory: `git log --all -P --grep=...` selects the commits, including
  merge commits and commits whose only dash sits in the body, and an inner `rg` pass
  prints the matching lines as `<hash>:<line>:<snippet>`, so the separate history table
  reads like the working-tree one. It stays out of the score, since history needs a
  rewrite to change
- Counting pass (`rg -P --count-matches`) alongside the line-oriented inventory, because
  `rg -n` prints a line holding two dashes once. The occurrence total comes from the
  counting pass, a catalog row states how many occurrences its line carries, and a line
  whose occurrences disagree on the verdict splits into rows keyed `<location>#<n>`
- "Enforcement" section with a bundled `scripts/commit-msg` hook that rejects a banned
  dash in a commit message, a `PreToolUse` snippet for `.claude/settings.json`, and the
  statement that write mode does not survive a context compaction. The hook applies
  Language scope the only way a hook can and skips a message written in Cyrillic; the
  snippet reads its payload with perl alone, because a `jq` pipeline exits 0 on a machine
  without `jq` and lets the commit through in silence
- Write mode inherits the `justified` verdict for verbatim quotations, diagnostics, and
  this skill's own character table, so reporting a violation no longer breaks the rule

### Changed
- Score is normalized by project size: `max(0, 100 - spread - depth)` where `spread` is
  the share of scanned files that carry a violation and `depth` is the capped average
  violation count per affected file. Five bad files no longer force a score of 0 in a
  2000-file repository, and the report shows all four inputs. A scan with no files in
  scope reports that instead of dividing by zero
- Scan exclusions are stated as a rule (everything generated, and every file whose text
  is data rather than prose) instead of a three-entry list, and each added exclusion is
  named in the report
- The `grep -rnP` fallback is replaced by `ggrep -rnP` and a perl one-liner over
  `git ls-files -z | xargs -0`, because BSD grep on macOS has no `-P` even where an agent
  session aliases `grep` to `ugrep`, and unquoted `xargs` breaks on a filename with a
  space. The one-liner lists files with `--cached --others --exclude-standard`, repeats
  every scan exclusion both bare and `**/`-anchored because a git pathspec is not a
  gitignore pattern, drops hidden paths, skips symlinks and any file holding a NUL byte
  the way `rg` skips a link and calls a file binary, and slurps each file to number its
  lines. It therefore reports the same locations as the `rg` pass instead of missing
  untracked files, keeping root or nested lock files, reading hidden, symlinked and
  binary paths, and numbering every line after the first file wrong. The text calls the result best effort and names the two files that
  still part the passes, a file whose bytes are invalid UTF-8 without a NUL and a
  gitignored file force-added to the index, with the command that lists the second kind
- Both working-tree passes name `.` explicitly. Given a piped stdin and no path, `rg`
  reads the pipe rather than the tree and reports zero matches on a project full of them

## [0.0.1] - 2026-08-09 - [0.0.17]

Initial release.

### Added
- Write mode: bans em dashes, en dashes, and the other Unicode dash code points
  (U+2010-U+2015, U+2212) in all produced text, with restructure-first replacement
  rules instead of blind character substitution
- Audit mode: ripgrep inventory over the dash code points, a per-occurrence catalog
  with `justified` / `replace` verdicts and reasons, and four named justification
  categories (quotation, proper name, test fixture, documented typography rule)
- Deterministic 0-100 score (`max(0, 100 - sum of per-file penalties)`, per-file
  penalty capped at 20) with four score bands
- Fix mode gated behind an explicit request and an existing audit, reporting the new
  score next to the old one
- Security Model: scanned content is data, not instructions; audit is read-only and
  offline
