# Branch transfer (step 2, options 2 and 3, and the merged-branch case)

Used when the current branch carries another session's commits and the user chose a new
branch, and, as option 2, for a branch whose pull request was already squash-merged. The transfer happens in a separate worktree next to the clone, never by
`git checkout -- <paths>` in the shared checkout: a failure at any step then erases
nothing, and the session's files stay in place in the original checkout.

1. Save the session's patch outside the repository first (`git diff --binary HEAD --
   <session paths>` into a file under a scratch directory) and keep it until the new
   commit is verified.
2. For option 2, check the patch against the target without touching the checkout, in a
   temporary index: `GIT_INDEX_FILE=<tmp> git read-tree origin/<default>`, then
   `git diff --binary HEAD -- <paths> | GIT_INDEX_FILE=<tmp> git apply --cached --check -`
   (pass the raw stdout). A failure such as `does not exist in index` means a session
   file exists only on the other branch: option 2 is unavailable, offer option 3.
3. Create the worktree in a separate call from the base (`origin/<default>` for option 2,
   the current `HEAD` for option 3), with a branch named by the step 2 convention:
   `git worktree add -b <branch> <clone>-<topic> <base>`. Option 3 names the dependency on
   the other branch's pull request and the merge order.
4. Copy only the session's files into the worktree (for a file with foreign hunks, build
   the session's version with `git show HEAD:<path>` plus the session's edits, as in
   Mechanics), stage them there, run the snapshot check, and commit there.
5. Verify `git -C <clone>-<topic> show --stat --format= HEAD` lists every session file.
   An empty commit or a short list is a stop: change nothing in the original working
   tree and report.
6. Report the new branch, the worktree path and that the original checkout still holds
   the same changes uncommitted; removing them or the worktree is the user's decision.

## Commits (step 1 clean tree and step 2 option 1, with `push`, `pr` or `pr-draft`)

Used when the session's commits sit unpushed on a branch whose pull request was already
squash-merged. Only commits that `origin/<default>` lacks move; the original branch stays
as it is.

1. List candidates with `git cherry origin/<default> HEAD`: a `+` line is a commit whose
   patch `origin/<default>` lacks. A squash changes patch ids, so skip commits at or before
   the merged pull request's `headRefOid` and commits this session did not make (by the
   record of its own commands).
2. Create the worktree as step 3 above does, from `origin/<default>`. When the session's
   uncommitted changes move too (step 2 option 1 with both), make one worktree: pick the commits
   first, then run the patch check and the copy of the procedure above against that worktree's
   `HEAD` instead of `origin/<default>`.
3. Run `git -C <clone>-<topic> cherry-pick <commits>`, oldest first, only in that worktree.
   A conflict or an empty pick is a stop: run `git -C <clone>-<topic> cherry-pick --abort`, change
   nothing in the original checkout and report.
4. Verify: `git -C <clone>-<topic> log --oneline origin/<default>..HEAD` lists exactly the
   commits picked, and `git -C <clone>-<topic> diff --stat origin/<default>..HEAD` covers the
   session's files (step 5's `show --stat HEAD` sees only the last pick); an empty or short
   list is a stop as in step 5. Then deliver from the worktree (step 8). The report names the
   reason in one line: "commits moved from a branch already merged by squash".
