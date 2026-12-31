# Finish Option Procedures

Five options, in fixed order: `MERGE_LOCALLY`, `PUSH_OR_PR`, `MERGE_ON_FORGE`, `KEEP`,
`DISCARD`. An option the environment does not permit is not offered. Determine availability from the detected
environment, not from what is usually possible.

## Availability

| Condition | Consequence |
| --- | --- |
| No remote configured | `PUSH_OR_PR` and `MERGE_ON_FORGE` are unavailable. |
| Remote present, no PR tooling | Push is available; pull request creation and `MERGE_ON_FORGE` are not. Offer push with an explicit handoff. |
| Detached HEAD, branch creation permitted | `MERGE_LOCALLY` requires a branch first; say so rather than silently creating one. |
| Detached HEAD, branch creation forbidden | Only `KEEP` with a platform handoff remains. |
| Harness-owned workspace | Workspace removal is unavailable regardless of the chosen option. |
| Normal checkout, no linked worktree | No worktree cleanup applies; this is an absence, not a refusal. |
| Merge state not `CLEAN` | Every option waits until the in-progress operation is reconciled. |

State why an unavailable option is unavailable. A user who is told "no pull request, because
this repository has no remote configured" can fix the situation; one who is shown three options
where they expected five cannot.

The user's choice is authoritative. The one exception is a choice already made in context: a
request phrased as implement this and open a pull request has already selected the PR path, and
asking again is noise.

## `MERGE_LOCALLY`

1. **Confirm fresh verification.** The verdict must be `PASS` and must describe the current
   feature tree. Anything else routes to `verify-gate` first.
2. **Identify the base** by the precedence in `environment-and-base.md`. Ambiguity stops the
   merge and asks.
3. **Ensure the destination workspace is safe.** The merge happens in a working tree that has
   the base checked out. Confirm that tree is clean before checking out the base there: an
   unrelated dirty state in the destination is a stop, not something to stash away.
4. **Integrate.** Merge the feature branch into the base. Do not run `git pull` or `git rebase`
   first as an automatic step; if the base is behind its remote, surface that and let the update
   be a decision.
5. **Resolve integration state if needed.** Classify each conflict `MECHANICAL` or `SEMANTIC`.
   Resolve mechanical conflicts and inspect the resulting diff. Preserve or abort on semantic
   conflicts and surface the decision.
6. **Run `verify-gate` on the merged tree.** The pre-merge `PASS` describes a tree that no
   longer exists. This step is not optional and not replaceable by reasoning that the merge was
   clean.
7. **Delete the feature branch if appropriate,** by the three branch conditions in
   `ownership-and-cleanup.md`.
8. **Remove an owned worktree if safe,** by the ownership gate in the same reference.

A failure at step 6 stops everything after it. The branch and the workspace stay exactly where
they are, because they are the recovery source, and the failure routes to `debug`.

## `PUSH_OR_PR`

1. **Confirm fresh verification,** as above.
2. **Inspect branch and remote state.** Is the branch already pushed, is the remote copy ahead,
   behind, or diverged, does a pull request already exist. Divergence is reported, never
   force-overwritten.
3. **Push safely.** Push the branch to the resolved remote. A rejected push means the remote
   moved: investigate and report. Force is not a repair and is not used without explicit
   authorization for this specific push.
4. **Create or update the pull request if the capability exists.** An existing pull request is
   updated or reported, never duplicated. After a push into a branch with an open pull request
   (or merge request), compare its title and description with `git log <base>..HEAD`; when they
   do not cover the new commits, update them (GitHub: `gh pr edit`; GitLab: the
   command below). A title for a pull request that will be squash-merged stays within 72 characters,
   because the squash commit takes it as its subject. Where creation tooling is absent, report the
   pushed branch and the exact next step available to the user.

   For GitLab read "GitLab API calls" in the installed `gh-switch` first, then write
   `{"title": "...", "description": "..."}` to a temporary file outside the repository (`mktemp`), run
   this, and delete the file:

   ```bash
   python3 <gh-switch>/scripts/gitlab_api.py --cwd <repo> --method PUT --input <file.json> \
     "projects/<group>%2F<project>/merge_requests/<iid>"
   ```

   The choice of this option covers the title and description of this branch's merge request and no
   other write. When the script is missing or refuses the call, leave the merge request as it is,
   report it, and never read `GITLAB_TOKEN` yourself.
5. **Report.** Name the pull request only if one exists, and name each pull request whose
   title or description was updated.

The workspace is preserved on this path. Review feedback is iterated in it, and removing it
turns the next round of comments into a re-setup task.

## `MERGE_ON_FORGE`

The pull request is merged by the forge, not by a local `git merge`. Offered when a remote and
forge tooling that can merge a pull request (such as `gh`) are both present.

1. **Confirm fresh verification** of the branch head, as above, and record that head's full
   SHA and tree (`git rev-parse <head> <head>^{tree}`).
2. **Find or create the pull request** as in `PUSH_OR_PR` steps 2-4: push only if the remote
   copy is behind, never duplicate a pull request.
3. **Wait for required checks.** Watch them (`gh pr checks <n> --watch --required`). A merge
   refused by branch policy while checks run is a wait, not an obstacle. The forge may suggest
   `--admin` or another bypass; it runs only with the user's explicit permission for this pull
   request. A failed check stops the path and routes to `debug`.
4. **Merge with the chosen method,** pinned to the verified head:
   `gh pr merge <n> --squash --match-head-commit <full sha>`. Take the method from the user's
   request or the repository's history convention; do not assume squash. For a squash, pass
   the message explicitly. Immediately before merging, recheck the authorized repository,
   PR number, base, head repository, head branch and full head SHA against fresh forge data.
   Stop on missing or changed identity. Read the title and body from the same JSON response.
   Write the body to a private temporary file and remove it afterwards. Use the already
   authorized account and repository. Every host must apply all `squash_args` checks
   and construct the same argument vector. Reject titles without a visible
   character, titles over 72 Unicode code points and any title containing Unicode categories Cc, Cs, Zl or Zp or
   a character with the Unicode `Bidi_Control` property. A visible character is a letter,
   number, punctuation mark or symbol other than the empty glyphs U+115F, U+1160, U+2800,
   U+3164 and U+FFA0. The limit applies to the PR title
   itself, without any `(#<n>)` suffix on the final commit subject. Pass
   `--subject=<title>` as one argument without a shell, preserving the exact title.
   Hosts without Python must implement these same checks and arguments or stop.
   In a Python host load `scripts/finish_policy.py` from this trusted installation as
   `policy`. With trusted identifiers and a checked body file:

   ```python
   args = policy.squash_args(repository, number, verified_sha, pr["title"], body_file)
   subprocess.run(args, shell=False, check=True)
   ```

   Never paste the title into shell source. Reconcile a nonzero exit before retrying.
   The PR description then becomes the squash commit body whatever the repository's
   `squash_merge_commit_message` says. If the title fails validation, only edit it with
   permission to update the PR, then recheck the PR before merging. Otherwise stop
   and report the validation failure.
   The report says the body came from the PR. `--match-head-commit` takes only
   a full SHA; a short one fails. Leave out `--delete-branch`: it also deletes the local
   branch before the merged tree is checked. Step 7 handles authorized deletion.
   A pull request that changed after verification fails the pin: stop and re-verify.
   `gh pr merge` can print `Base branch <base> is checked out in another worktree ...
   skipping local delete` and exit 1 although the merge happened. That exit code with that
   message is not a failed merge only when both hold together: that message, and
   `gh pr view <n> --json state,mergeCommit` showing state `MERGED` with a merge commit
   present. Any other exit 1, or that message without `MERGED` and a merge commit, stays a
   failed merge. Step 6 still proves the merged tree.
5. **Sync the base.** `git fetch --prune`, switch to the base in a clean working tree, then
   `git pull --ff-only`. A refused fast-forward means local base commits that are not on the
   remote: stop and report them.
   When the base is checked out in another worktree (`git worktree list --porcelain`), do
   not switch to it and do not touch that worktree. Run `git fetch --prune`, then leave the PR
   branch at once, before step 6: `git switch --detach origin/<base>` (Git also refuses to
   delete a checked-out branch in step 7), or start the next branch by the recipe below. Updating
   the local base stays with the owner of that worktree, and the report names that worktree and
   says so. To continue the work, start the next branch from `origin/<base>`, not from the local
   base: `git switch -c <name> origin/<base>`, then `git branch --unset-upstream`.
6. **Prove or re-verify the merged tree.** The verification may carry over without a new run
   only when the merge commit's tree equals the verified tree
   (`git rev-parse <merge sha>^{tree}` is the tree from step 1). A squash on a base that did
   not move since the branch was verified gives exactly that. Record both hashes in the report
   as the evidence. Different trees mean the base moved: run `verify-gate` on the merged
   base. When another worktree holds the base, "merged base" means `origin/<base>`, not the
   local base. Compare the tree of the merge commit (`mergeCommit` from
   `gh pr view <n> --json mergeCommit`) with the verified tree, not the tree of the current
   `origin/<base>`, which may have moved after the merge. A re-verification runs on a checkout
   of that merge commit (`git switch --detach <merge sha>`): confirm `git rev-parse HEAD` equals
   it before running `verify-gate`, never on the old PR branch, and name that SHA in the
   report as the commit verified.
7. **Delete only as authorized** after step 6. Apply the shared deletion gate in
   `ownership-and-cleanup.md` to each requested deletion. A merge grants no cleanup rights.
8. **Remove an owned worktree if safe,** by the ownership gate in `ownership-and-cleanup.md`.

A branch built on another branch that was already squash-merged shows false conflicts in its
pull request. Resolving them with `git merge -s ours <base>` is safe only when the tree of the
squash commit equals the tree of the merged branch's head; otherwise the conflicts are real
and follow the conflict rules above.

## Switch only

A request to switch back to the base, with no request to merge, runs only this procedure and
never implies permission to merge.

1. **Check the state.** `git status --porcelain` shows a clean working tree; otherwise stop and
   name the changes, and preserve them.
2. **Sync the base.** `git fetch --prune <remote>` with the base's remote from
   `environment-and-base.md`, then `git switch --no-overwrite-ignore <base>`: a clean
   `git status` does not show ignored files, and a plain switch overwrites an ignored file
   that the base tracks. When the base is checked out in another worktree, do not switch to
   it and do not touch that worktree: use
   `git switch --no-overwrite-ignore --detach refs/remotes/<remote>/<base>`. When the
   switch refuses,
   stop and name the files.
3. **Stop.** Do not run `git merge`, `gh pr merge`, or any branch deletion. Report the pull
   request's state as `gh pr view <n> --json state` gives it, if there is one.

## Cleanup of an already merged pull request

Applies when `gh pr view <n> --json state,mergeCommit` shows state `MERGED` with a merge commit
present, and the user asked to clean up. No merge runs again.

1. **Sync the base.** `git fetch --prune <remote>` with the base's remote from
   `environment-and-base.md`, then `git switch --no-overwrite-ignore --detach
   refs/remotes/<remote>/<base>` (the full ref: a local branch named `<remote>/<base>` would
   win over the short form). The cleanup does not pull into the local base: a pull can overwrite an
   ignored file and follow another upstream than the fetched remote. When the switch
   refuses, stop and name the files.
2. **Prove the merged tree.** As step 6: compare the tree of the merge commit with the verified
   tree; different trees route to `verify-gate` on the merged base, checked out with
   `git switch --no-overwrite-ignore --detach <merge sha>`.
3. **Delete only as authorized.** Apply the shared deletion gate in
   `ownership-and-cleanup.md` to each requested deletion, exactly as in step 7.
4. **Remove an owned worktree if safe,** by the ownership gate in `ownership-and-cleanup.md`.

## `KEEP`

No integration operation runs. Confirm nothing is left half-done: an in-progress merge is
reconciled even here, because leaving `MERGE_HEAD` in place hands the user a repository in a
state they did not choose.

Report branch, HEAD, workspace path, and verification status. This is a successful outcome with
the label `BRANCH PRESERVED`, not a partial one.

## `DISCARD`

A separate destructive operation. It runs only on explicit user confirmation, or on an explicit
prior instruction to discard this specific work. Finishing work is not permission to destroy it,
and an inference that the user has lost interest is not authorization.

Before discarding, show the impact:

```text
This will permanently delete:

Branch: <branch>
Commits: <list, oldest first>
Uncommitted files: <list, or none>
Untracked files: <list, or none>
Worktree: <path, or none>
Remote branch: <reference, or none>
```

Then wait. On confirmation, remove only the artifacts named in that block. Broad cleanup
commands are forbidden: `git clean -fd`, `git reset --hard`, and recursive deletes by pattern
all reach beyond the scope shown to the user.

If part of the discard fails, report what was and was not removed. A partial discard reported
accurately is recoverable; one reported as complete is not.

## Report templates

Every outcome follows this shape: the label, then the facts a reader needs to act on, then the
state of every resource the operation touched.

`MERGE_LOCALLY`, fully successful:

```text
Branch Finish

Outcome: MERGED AND VERIFIED
Source: <branch>
Base: <branch>
Integrated HEAD: <sha>
Verification: PASS
Source branch: removed
Worktree: removed
Remote changes: none
```

`PUSH_OR_PR` with a pull request:

```text
Branch Finish

Outcome: PR CREATED
Branch: <branch>
Remote: pushed
Verification: PASS
Workspace: preserved
PR: <reference>
```

`PUSH_OR_PR` where creation tooling is absent:

```text
Branch Finish

Outcome: BRANCH PUSHED
Branch: <branch>
Remote: <name>
Verification: PASS
Workspace: preserved
PR: not created, no pull request tooling detected
Next: open the pull request against <base> manually
```

`MERGE_ON_FORGE`, with the tree carried over:

```text
Branch Finish

Outcome: MERGED AND VERIFIED
Source: <branch>
Base: <branch>, synced with <remote>
PR: <reference>, <method> merge
Merge commit: <full sha>
Verification: PASS, merged tree <tree> equals verified tree
Source branch: removed on <remote> and locally
Worktree: <removed, or preserved with ownership value>
```

`KEEP`:

```text
Branch Finish

Outcome: BRANCH PRESERVED
Branch: <branch>
HEAD: <sha>
Verification: <verdict>
Workspace: <path>
```

A detached-HEAD handoff:

```text
Branch Finish

Outcome: WORK HANDED OFF
State: detached HEAD, branch creation unavailable in this environment
HEAD: <sha>
Commits at risk: <list>
Verification: <verdict>
Workspace: preserved, <ownership value>
Next: <platform-appropriate handoff>
```

A successful merge with refused cleanup:

```text
Branch Finish

Outcome: MERGED AND VERIFIED
Cleanup: CLEANUP INCOMPLETE
Reason: untracked files remain in <path>
Files: <list>
Workspace: preserved
```

`DISCARD`, after confirmation:

```text
Branch Finish

Outcome: WORK DISCARDED
Branch: <branch>, deleted
Commits: <count> discarded
Worktree: <path>, removed
Remote branch: <reference, deleted or none>
```
