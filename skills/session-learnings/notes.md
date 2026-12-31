# Notes root, setup, note shape, declined notes, and chain size

Contents: which checkout is the root, the one-time setup and its local variant, the note
shape, draft and legacy evidence, decisions, and how to measure the instruction
chain they join.

The skill usually runs after the work is already squashed into the base branch, so a
tracked edit would need a branch and a pull request of its own. Recording therefore
writes to private drafts outside the imported files, and a later triage
moves each note to its real place.

## Where

The root is the main checkout of the session's repository: the Git repository of the
directory the session started in, not the repository where it edited files. A subagent
inherits that directory from its parent, so it writes into the same root even after
working in a worktree of another repository. Take as `<dir>` the session's starting
directory (for a subagent, the one it inherited) and run this with `bash -s -- <dir>`:

```bash
dir=$1
gitdir=$(git -C "$dir" rev-parse --path-format=absolute --git-dir)
common=$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir)
if [ "$gitdir" = "$common" ]; then
  root=$(git -C "$dir" rev-parse --show-toplevel)
else
  first=$(git -C "$dir" worktree list --porcelain | sed -n '1s/^worktree //p')
  [ -n "$first" ] && root=$(git -C "$first" rev-parse --show-toplevel 2>/dev/null)
fi
echo "${root:-no main checkout}"
```

A main checkout prints itself, and a linked worktree prints its main checkout (the work
tree of the first `git worktree list` entry), also for a submodule. A linked worktree of a
bare repository or of a clone with a separate Git directory prints `no main checkout`:
then use the worktree itself, and say in the report that notes in a worktree are lost
when it is removed. When the starting directory is outside a Git repository, use it as
the root and skip the ignore step, saying so in the report.

A note about another repository, also one the session worked in, goes into the root's
notes with `Target` naming that repository. Never write into a notes folder in another
repository, even one that already exists and is ignored there: triage offers to move such
a folder into the root.

```text
<root>/.gitignore                         docs/session-learnings/
<local exclude file>                      docs/session-learnings/   (instead of .gitignore,
                                          in a checkout with someone else's work; path:
                                          git -C <root> rev-parse --path-format=absolute
                                            --git-path info/exclude)
<root>/docs/session-learnings/CLAUDE.md   @AGENTS.md
<root>/docs/session-learnings/AGENTS.md   active notes only
<root>/docs/session-learnings/declined.md notes triage declined, never imported
<root>/docs/session-learnings/evidence.md  legacy evidence only, never imported
<root>/docs/session-learnings/drafts/<32-hex>.json   draft and evidence, never imported
<root>/docs/session-learnings/drafts/history.jsonl   draft decisions, never imported
<root>/docs/session-learnings/drafts/legacy/<snapshot-sha256>/   archive, never imported
<root>/docs/session-learnings/.writing/   temporary writer lock, never imported
<root>/docs/session-learnings/applied.md   trail of removed notes, never imported
<root>/CLAUDE.md                          @docs/session-learnings/CLAUDE.md   (Claude Code)
<root>/AGENTS.md                          pointer line   (Codex, Antigravity, or any host
                                                         when CLAUDE.md is only @AGENTS.md
                                                         or absent, AGENTS.md loaded)
```

## Setup, each step only when missing

Follow [approval](approval.md) first for permission, storage and locking.
Write every line below with the file edit or write tool, never a shell heredoc or
`echo >>`. First decide whether the root checkout holds someone else's work:

```bash
git -C <root> status --porcelain --untracked-files=no
git -C <root> branch --show-current
git -C <root> symbolic-ref --short refs/remotes/origin/HEAD
```

The checkout is someone else's when the first command lists changes this session did not
make, or the current branch is neither the default branch (the third command without
`origin/`; when it fails, `main`, or `master` when there is no `main`) nor one this
session worked on. A detached HEAD (the second command prints nothing) or a merge, rebase,
or cherry-pick in progress counts too, unless this session caused it. Then use the local
variant below instead of steps 1 and 4. The variant also applies on a branch this session
worked on when it is not the default one, has an open PR or MR or an upstream, and the setup
is still missing: a tracked setup edit would join the branch's next commit and its PR. The
report says the setup was left local and the tracked setup waits for a triage on the default
branch.

1. `.gitignore`: when `git -C <root> check-ignore -q docs/session-learnings/AGENTS.md`
   fails, append the line `docs/session-learnings/` to the root `.gitignore` (create it
   when missing). If the folder is already tracked, stop before setup or recording.
   Report safe proposals only and leave tracked content in place.
2. `docs/session-learnings/CLAUDE.md`: exactly one line, `@AGENTS.md`. Claude Code resolves
   an import relative to the file that holds it, so this loads the notes beside it, not
   the root `AGENTS.md`. In a fresh clone the folder is absent, and the root import of a
   missing file is skipped without an error.
3. `docs/session-learnings/AGENTS.md`: start it with this header, in the language of the
   root instruction file; the notes below it use the same language:

   ```markdown
   # Session learnings

   Only rules approved for activation belong here. They apply until triage moves,
   rewrites or drops them. Pending drafts are inactive and must never be imported.
   These notes are local to this checkout.
   ```

4. Root pointer. First complete the existing-import review in [approval](approval.md).
   Only wire an empty or fully approved file after a separate setup decision.
   Recheck under the lock. Any undecided rule or change leaves the file unwired.
   - When the root `CLAUDE.md` holds only `@AGENTS.md`, leave it untouched and add the
     bullet below to the root `AGENTS.md`, whatever the host. Claude Code imports the notes
     through that chain, and Codex reads the bullet as a pointer.
   - When there is no root `CLAUDE.md` and the host already loads the root `AGENTS.md`
     (its content is among the project instructions in context), add the bullet below to
     it and create no `CLAUDE.md`. Create `CLAUDE.md` with the import only when the host
     loads no root instruction file, and say so in the report.
   - Otherwise, by the host the session runs on: Claude Code adds the line
     `@docs/session-learnings/CLAUDE.md` at the end of the root `CLAUDE.md`; Codex or
     Antigravity adds the bullet below at the end of the root `AGENTS.md`.

   The bullet, in the language of the root `AGENTS.md`:

   ```markdown
   - Unsorted learnings from earlier sessions, read them before starting work: @docs/session-learnings/AGENTS.md
   ```

   Keep the path bare and last on its line: Claude Code skips an import inside a code span
   or followed by punctuation (a trailing `;` breaks it). Search for the path first, in
   the file this branch edits, and name the result in the report:
   - `import`: a line there ends in the bare path (`@docs/session-learnings/AGENTS.md`,
     or `@docs/session-learnings/CLAUDE.md` in the root `CLAUDE.md`); add nothing.
     Before reporting `import`, follow the actual chain from the root `CLAUDE.md` through
     the root `AGENTS.md` when `CLAUDE.md` holds only `@AGENTS.md`, to the notes file;
     if a link is missing, report `mention only` or `not wired` as appropriate.
   - `mention only`: the path is there only in a code span, without `@`, or followed by
     other text. Leave that line as it is and add no second pointer: the owner may have
     dropped the import on purpose. Triage offers the replacement as an approval item.
   - `not wired`: the path is not there; add the pointer above, or, in the local variant
     below, report it.

   A pointer in the other root file does not count.

### Local variant: a checkout that holds someone else's work

No tracked file changes, so nothing lands in the other session's commit. When
`docs/session-learnings/` is already tracked there, write no notes: put them in the
report in full, say they were not written and why, and end with `Learnings: 0 -> none`.

1. Ignore: when `git -C <root> check-ignore -q docs/session-learnings/AGENTS.md` fails,
   append the line `docs/session-learnings/` to the local exclude file, the path that
   `git -C <root> rev-parse --path-format=absolute --git-path info/exclude` prints
   (create it when missing). Create only the approved empty folder first, acquire the
   setup lock, then recheck and add the exclude before writing any files.
2. Steps 2 and 3 as above.
3. No root pointer and no new root file. When no pointer is there yet, the report says
   `not wired` (or `mention only`): the next session will not load the notes until a
   triage or the owner of the branch adds the pointer.

Check: `git -C <root> status --porcelain --untracked-files=no` prints the same before and
after, and `git -C <root> status --porcelain -- docs/session-learnings` prints nothing.

## Note shape

For approved activations use one section per rule, with heading
`## <YYYY-MM-DD HH:MM> - <host> - <digest>`. Split off only the final
` - ` plus 64 lowercase hexadecimal characters and verify against the draft.
Keep ambiguous legacy headings for manual review.
Keep its evidence in the original unimported JSON. The legacy format follows:

```markdown
## <YYYY-MM-DD HH:MM> - <host>

- <rule the next agent should follow>
  - Target: <file and section (the repository's own file by default), other repository path, global file only for what no repository needs, the source file of a skill whose installed copy links into this root, or check/hook/test>
```

For digest-linked rules, read the starting root, session and event from the verified
JSON draft's `source` field. See [approval](approval.md). Never create a separate
evidence entry for a draft. Treat missing or inconsistent roots as unknown.

### Legacy evidence only

Older runs stored evidence in `docs/session-learnings/evidence.md`, which
nothing imports, under the same run heading, one entry per note that starts with the
note's rule line cut at 60 characters (the legacy lookup key, used only with a unique heading and prefix match):

```markdown
## <YYYY-MM-DD HH:MM> - <host>

Session: <session id when the host shows one>; started in: <absolute root path>

- <rule line, cut at 60 characters>
  - Rung: <structure | type | check | test | prose> - <why not higher>
  - Confidence: <high | medium> - <what the session evidence rests on, not the Check result>
  - Quote: "<verbatim excerpt>" - <user | command | tool | agent>
  - Check: <environment check and result, or not checkable - why>
```

The `Session` line is the local record of the starting root that triage uses to tell a
wrongly placed folder from another session's own root. Keep this record for legacy notes. A note written in the old
form (Rung, Confidence, Quote, and Check inside the imported file) stays valid and is
read as it is; recording never rewrites it, and a folder with only old-form notes has no
starting-root record, so its origin stays unknown. Keep inline evidence with retained notes,
including conflicts and pending items. Treat `evidence.md` as read-only. Use the
one-time review in [approval](approval.md) to preserve inline evidence before pruning.

Optional lines in the imported file: `Conflict: <file and rule>` when it contradicts an
existing rule, `Supersedes: <heading and rule of the earlier note>` when it corrects or
sharpens one, and `Pending: <PR link>` added by triage while the rule waits for a merge. Earlier sections are never edited: a correction starts as a draft and needs approval, and
triage removes the note it supersedes. The date belongs in the heading only; the rule
line stays free of dates and branch names.

## Declined notes

Triage moves each declined note, whole, into `docs/session-learnings/declined.md` with a
`Declined: <date>` line added, under the heading of the section it came from, created only
when a note moves into it. Nothing imports this file, so it does not count toward the
chain size and is never read as a rule; recording and triage search it only to avoid
proposing the same note again. New evidence makes a new inactive draft that names the
declined one.

## Applied notes

When triage removes a note (applied, superseded, or filed as a request), it appends one
line to `docs/session-learnings/applied.md`: date, the first line of the rule, the target,
and the place in the target. A note removed without an edit of a target (its rule is already
there, or it was filed as a request) gets `no edit: <where the rule already is>` (the path
and place, or the request link) in place of the target and place, so the line records why
the note went without a change. Nothing imports the file, so it does not count toward the
chain size and is never read as a rule. A note that vanished while a triage list waited is
looked up here and in `declined.md`.

## Counting notes

A note is a top-level item of a run section (legacy or digest-suffixed as above), bulleted
(`- `) or numbered (`1. `), in whatever form the user keeps. Its fields (Target, Rung,
Confidence, Quote, Check, Supersedes, Conflict, Pending) are part of it even when they are
numbered too. A file with only its header, or a run heading with no notes under it, has 0 notes; a
non-empty file whose structure matches neither form is read by hand and reported as
`unknown structure`, never as 0.

## Chain size

With Claude Code the notes load in every session through the import, so they count
toward its instruction size; with Codex the agent reads them on demand. When the project
limits instruction size (a check script or a documented limit), run its check after
approved changes to the active chain and report the number; over the limit, recommend a triage instead of trimming
the notes yourself. When that check may not run in the notes root (its instructions
forbid it there, or it needs dependencies the root lacks), measure with the recipe below,
with the root `AGENTS.md` as the target, and report the number as measured by the skill
recipe, not by the project check. A plain sum of two files is not a chain size.

For a Codex chain, `project_doc_max_bytes` bounds only the project chain; the home file
`~/.codex/AGENTS.md` (or `$CODEX_HOME/AGENTS.md`) does not count against it: show its size
as a separate figure and never add it to the project chain. For a target in the home file
measure the heaviest Codex chain of the current repository without it, showing the number
next to the home file size in the approval item. The Claude Code import of the notes is a
separate context cost, not part of the Codex budget. Before activation, measure with the
approved addition included, so that a write that crosses the limit is seen before it
happens: add the bytes of the draft (`len(draft.encode())`; only the part that goes into the
imported file, including separators, heading, digest, rule, target and optional
fields), taken before activation, to the figure that counts the notes: the project check's number when it counts
them, else the recipe's `notes`, never the recipe's Codex chain.

In triage, an edit to a file changes every chain that passes through it: the file plus
each nested instruction file below it. Measure the heaviest of those chains before and
after the edit. Prefer the project's own check script; otherwise, for `AGENTS.md` chains,
run this from the repository root with `bash` (zsh does not split an unquoted file list,
and `cat $files | wc -c` then prints 0). It walks nested instruction files that are
tracked or new and not ignored (`--exclude-standard`): a gitignored `AGENTS.md`, such as a
fixture under `docs/evals/**/workspace/`, is no instruction chain and is not walked. The ignored notes are reported apart, as `notes=<bytes>`. A nested repository
shows as one directory entry and is not entered. When measuring setup with the root `AGENTS.md`
as the target, pass `root-only` as the second argument: it measures only that file plus
the notes and walks no nested leaf. It also prints the size of the notes file as `notes=<bytes>` (`notes=0` without
it). The first number is the Codex chain; report `notes` as its own figure and never add it
to either host's number, since what Claude Code loads depends on the actual import chain:

```bash
bash -s -- <target> [root-only] <<'EOF'
target=$1
mode=$2
dir=$(dirname "$target")
max=0
heaviest=
if [ "$mode" = root-only ]; then leaves=$target
else leaves=$( { echo "$target"; git ls-files -c -o --exclude-standard -- "$dir" | grep -E '(^|/)AGENTS\.md$'; } | sort -u); fi
for leaf in $leaves; do
  files=AGENTS.md
  path=
  for part in $(dirname "$leaf" | tr / ' '); do
    [ "$part" = . ] && continue
    path=${path:+$path/}$part
    [ -f "$path/AGENTS.md" ] && files="$files $path/AGENTS.md"
  done
    size=$(( $(cat $files | wc -c) ))
  [ "$size" -gt "$max" ] && max=$size heaviest=$leaf
done
notes=docs/session-learnings/AGENTS.md
extra=0
[ -f "$notes" ] && extra=$(( $(wc -c < "$notes") ))
echo "$max $heaviest notes=$extra"
EOF
```

It prints the Codex size in bytes, the deepest file of the heaviest chain, and the notes
file size. Show both the
before and after numbers in the approval item. Name the heaviest leaf next to the number
in every report. When it is gitignored (`git check-ignore -q <leaf>`) or lies under an
`evals` or `workspace` folder, say so and do not present the number as a budget overrun:
such a file is not part of the repository's instruction chain.

The recipe is a fallback: name the host (Codex or Claude Code), the file set summed and
the source of the limit next to every number it produces. When it disagrees with a project
checker, report both numbers with their basis, never add incompatible figures, and propose
no cut before the cause of the difference is found.
