# Restricted file names (steps 1, 5, 6, 7 and Mechanics)

Used when the repository's instructions (`AGENTS.md`, `CLAUDE.md`) restrict names from the
tree, the case step 5 describes. File names then stay out of the session as well as out of
the message: show counts per directory instead of lists, and print no command output that
carries names (`git status --short`, `--stat`, `--name-status`) except through the pipes
below. The two layouts differ (porcelain status has `XY path`, `--name-status` has
`S<TAB>path`, and a rename or copy carries two paths), so each pipe reads its own
NUL-delimited records with `perl -0`, which keeps any byte of a file name data.

1. Status (steps 1, 6 and the re-read in step 7), instead of `git status --short` and its file list:
   `git status --porcelain=v1 -z --untracked-files=all | perl -0ne 'if ($skip) { $skip = 0; next } $c = substr($_, 0, 2); $skip = 1 if $c =~ /[RC]/; @a = split m{/}, substr($_, 3); $d = @a > 2 ? "$a[0]/$a[1]/" : @a > 1 ? "$a[0]/" : "."; $d =~ s/\\/\\\\/g; $d =~ s/\n/\\n/g; print "$c $d\n"' | sort | uniq -c`.
   Files outside the restricted directories may stay a list. Use `git diff --shortstat` and
   `git diff --staged --shortstat` in place of `--stat`.
2. Snapshot (Mechanics), instead of `git diff --cached --name-status` (or `git diff HEAD
   --name-status -- <paths>` for a partial commit) and its `--stat`: the same command with `-z`,
   piped through
   `perl -0ne 'if (!$need) { $s = substr($_, 0, 1); $need = $s =~ /[RC]/ ? 2 : 1; next } if (--$need == 0) { @a = split m{/}, $_; $d = @a > 2 ? "$a[0]/$a[1]/" : @a > 1 ? "$a[0]/" : "."; $d =~ s/\\/\\\\/g; $d =~ s/\n/\\n/g; print "$s $d\n" }' | sort | uniq -c`.
   Compare the counts with the step 6 counts (a rename counts under its new directory in
   both); use `--shortstat` in place of `--stat`.
3. After the commit (step 7): `git log -1 --shortstat` in place of `git log -1 --stat`.
