# Restricted file names (steps 1, 5, 6, 7 and Mechanics)

Used when the repository's instructions (`AGENTS.md`, `CLAUDE.md`) restrict names from the
tree, the case step 5 describes. File names then stay out of the session as well as out of
the message: show counts per directory instead of lists.

1. Status (steps 1 and 6), instead of `git status --short` and its file list:
   `git -c core.quotePath=false status --short --untracked-files=all | awk '{n=split($2,a,"/"); d=(n>2)?a[1]"/"a[2]"/":(n>1)?a[1]"/":"."; print $1, d}' | sort | uniq -c`.
   A rename counts under its old path's directory, and a name with spaces lands in an odd
   bucket; that is accepted for counts. Files outside the restricted directories may stay a list. The step 1 `git diff --stat` and
   `git diff --staged --stat` use `--shortstat` instead, since `--stat` prints every name.
2. Snapshot (Mechanics): pipe `git diff --cached --name-status` (or `git diff HEAD
   --name-status -- <paths>` for a partial commit) through the same `awk` (with `-c
   core.quotePath=false`), and compare the per-directory totals with the step 6 counts, summed
   over the status codes, since `??` and `MM` in step 6 are `A` and `M` in the snapshot; use `--shortstat` in place of `--stat`.
3. After the commit (step 7): `git log -1 --shortstat` in place of `git log -1 --stat`.
