# Restricted file names (steps 1, 5, 6, 7 and Mechanics)

Used when the repository's instructions (`AGENTS.md`, `CLAUDE.md`) restrict names from the
tree, the case step 5 describes. File names then stay out of the session as well as out of
the message: show counts per directory instead of lists, and run no command that prints
names (`git status --short`, `--stat`, `--name-status`) without the pipes below. The two
layouts differ (porcelain status has `XY path`, `--name-status` has `S<TAB>path`, and a
rename or copy carries two paths), so each pipe reads its own NUL-delimited records; `tr`
makes the delimiter portable to the awk of macOS.

1. Status (steps 1 and 6), instead of `git status --short` and its file list:
   `git status --porcelain=v1 -z --untracked-files=all | tr '\0' '\001' | awk 'BEGIN{RS="\001"} skip{skip=0; next} {c=substr($0,1,2); p=substr($0,4); if (c ~ /[RC]/) skip=1; n=split(p,a,"/"); d=(n>2)?a[1]"/"a[2]"/":(n>1)?a[1]"/":"."; print c, d}' | sort | uniq -c`.
   Files outside the restricted directories may stay a list. Use `git diff --shortstat` and
   `git diff --staged --shortstat` in place of `--stat`.
2. Snapshot (Mechanics), instead of `git diff --cached --name-status` (or `git diff HEAD
   --name-status -- <paths>` for a partial commit):
   the same command with `-z`, piped through
   `tr '\0' '\001' | awk 'BEGIN{RS="\001"} need==0{s=substr($0,1,1); need=(s=="R"||s=="C")?2:1; next} {need--; if(need==0){n=split($0,a,"/"); d=(n>2)?a[1]"/"a[2]"/":(n>1)?a[1]"/":"."; print s, d}}' | sort | uniq -c`.
   Compare the counts with the step 6 counts (a rename counts under its new directory in
   both); use `--shortstat` in place of `--stat`.
3. After the commit (step 7): `git log -1 --shortstat` in place of `git log -1 --stat`.
