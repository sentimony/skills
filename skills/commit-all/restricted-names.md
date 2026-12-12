# Restricted file names (steps 1, 5, 6, 7 and Mechanics)

Used when the repository's instructions (`AGENTS.md`, `CLAUDE.md`) restrict names from the
tree, the case step 5 describes. File names then stay out of the output shown to the user and
out of the message: show counts per directory instead of lists. Reading the diff itself to
write the message is the one exception.

1. Status (steps 1, 6 and 7), instead of `git status --short` and its file list:
   `git -c core.quotePath=false status --short --untracked-files=all | awk '{n=split($2,a,"/"); d=(n>1)?a[1]"/":"."; print d}' | sort | uniq -c`.
   Files outside the restricted directories may stay a list.
2. Snapshot (Mechanics): pipe `git -c core.quotePath=false diff --cached --name-status` (or
   `git -c core.quotePath=false diff HEAD --name-status -- <paths>` for a partial commit) through the same `awk`, and compare the
   counts with the step 6 counts; use `--shortstat` in place of `--stat`.
3. Step 1 diffs: `git diff --shortstat` and `git diff --staged --shortstat` in place of `--stat`.
4. After the commit (step 7): `git log -1 --shortstat` in place of `git log -1 --stat`.
