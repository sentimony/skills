# Short path

The short procedure of [SKILL.md](SKILL.md) for a small diff without code.

A small diff gets a short path instead of the full procedure, so the skill is run and
not bypassed. It applies in `implementation` mode when the boundary diff has at most 20
changed lines (insertions plus deletions plus the lines of selected untracked files) and
no changed file is code (source, scripts, workflows, tests): settings, configuration and
docs only. The same runner, secret hygiene, `--target`, result check and report format
apply. Complete [handoff checks](cli-runtime.md#handoff-checks) before reading even
one changed line or letting the reviewer open neighbours. The differences follow.

1. The brief is short: role, mode, target identity, objective, `Host evidence`, and the
   repository rules, excluded paths and out-of-tree evidence that bear on the change.
   The runner still adds the method, the sections, the file list and the fingerprint.
2. The brief limits the reviewer to the changed files and their direct neighbours (files
   they reference or import and files in the same directory) and tells it not to search
   the whole repository.
3. One round when the result is clean or has only Minor findings; the user may ask for
   another. An accepted Critical or Important finding starts the next round by itself, as in
   [rounds.md](rounds.md). A round count or a goal the user states ("N rounds", "3x0") wins
   over the one round. "Merge if the review passes" means a result on the tree that gets
   merged: after fixes it needs a new round.
4. A round with findings goes through review intake as usual; a round with none records
   `Review intake: <skill or host> - 0` without invoking the skill.
5. The report starts with `Short path: <N> changed lines in <files>`.

Shortening the procedure beyond this path is not running this skill, and the report says so.
