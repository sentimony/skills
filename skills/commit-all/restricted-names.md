# Restricted file names (steps 1, 5, 6, 7 and Mechanics)

Used when the repository's instructions (`AGENTS.md`, `CLAUDE.md`) restrict names from the
tree, the case step 5 describes. File names then stay out of the session as well as out of
the message: show counts per directory instead of lists.

1. Status (steps 1 and 6), instead of `git status --short` and its file list:
   `git status --short --untracked-files=all | awk '{s=($1=="??")?"A":substr($1,1,1); n=split($2,a,"/"); d=(n>2)?a[1]"/"a[2]"/":(n>1)?a[1]"/":"."; print s, d}' | sort | uniq -c`.
   Files outside the restricted directories may stay a list.
2. Snapshot (Mechanics): pipe `git diff --cached --name-status` (or `git diff HEAD
   --name-status -- <paths>` for a partial commit) through the same `awk` (it maps `??` to `A` and keeps the first letter of a status, so both listings count alike), and compare the
   counts with the step 6 counts; use `--shortstat` in place of `--stat`.
3. After the commit (step 7): `git log -1 --shortstat` in place of `git log -1 --stat`.
