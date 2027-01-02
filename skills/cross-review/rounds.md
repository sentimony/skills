# Repeat rounds

The full rules of step 8 of [SKILL.md](SKILL.md): when a round starts by itself, what it
covers, and when to stop. Read this before starting round 2 or deciding not to.

Automatic rounds:

- **Start.** After review intake decides that another round is needed (an accepted
  material change, security, data loss, public contract, or several interacting fixes),
  start the next `cross-review` round of the same mode yourself, without asking, up to
  and including the default limit of 10 rounds of the same target. Each round is a fresh
  `run --followup` with a new fingerprint and the previous findings with their
  dispositions. With several reviewers, each follows up on its own previous run, and its
  dispositions file lists its own findings. A reviewer whose previous round was clean (every
  verdict PASS, no findings) needs no dispositions file. When it had no findings but an
  UNASSESSED verdict, the file has no rows: it says in plain text what changed about that gap,
  and invents no ID. When a reviewer with a clean round reviews a delta that closes
  another reviewer's findings, its `Round scope` names the range without the foreign IDs, and
  the text of those findings goes into the brief when it is needed.
- **Count.** Every round of the target counts, including the first automatic one and
  rounds the user requested. The target is the plan and spec paths in `plan` mode, and
  the base and branch in `implementation` mode.
- **Skip.** Do not start a round automatically when the last round had no accepted
  Critical or Important finding, when the round was `unavailable`, or when the user said
  not to repeat the review for this target. An explicit request on an unchanged target
  after a clean round follows step 1. A goal of zero findings of every severity, set by
  the user or the project (for example `3xPASS, 3x0`), overrides **Skip** after accepted
  Minor fixes: run the round on the fixed tree.
- **Not re-reviewed.** When a round is skipped but findings of any severity from the
  previous round were accepted and fixed, the report carries
  `Not re-reviewed: <base>..<head> (fixes for <IDs>)`, where `<base>` is the head the
  reviewers saw and `<head>` the fixed tree, and asks the user one question: whether to run
  a round on that delta. The round is `run --followup` with `--target range <base>..<head>`
  for the delta, or the full target range when the fixes also change code the delta cannot
  show. Never describe the fixed tree as cross-reviewed.
- **Round scope.** The automatic round after accepted fixes reviews the delta of the fixes
  by default: `run --followup` with `--target range <head the reviewers saw>..<new head>`,
  or `--target working-tree <that head>` for uncommitted fixes. The brief's `Round scope`
  field names the range and the finding IDs the delta closes and asks the reviewer to
  confirm each is closed, to check that the delta added no defect, and to raise nothing
  outside the delta. Review the full target only when a fix changed a contract the delta
  does not show, when the earlier reviewed state was uncommitted and no head marks it
  (never commit only to get one), or when the user asks. The round report names the scope
  and the reason, and a clean delta round does not make the tree cross-reviewed in full:
  it lists the range each round covered (`Coverage: R1 <base>..<head1> full; R2
  <head1>..<head2> delta`).
- **Merged base.** After the base is merged into a reviewed branch, an earlier clean result
  does not cover the new tree, so it is no reason to skip the next round. That round covers
  the full `--target range <new base>..<head>`. The brief names the merged PRs and asks the
  reviewer to check the interaction, in particular whether the rules and guards the base
  brought also hold for the new code of the branch. The same range may get a narrower task,
  only that interaction and not the whole diff again, when all of these hold, and the round
  report gives the reason: no conflict was resolved by hand; `git diff <base> <head> | git
  patch-id --stable` gives the same ID before and after the merge; the merged changes touch no
  file or contract of the branch (a script or contract that the branch's docs describe counts,
  with no shared line too). A project rule or the user's word for a full repeat wins. The
  target stays the same, so its round count goes on, and a goal has to be met on the new tree.
- **Closing full round.** Before the target is called reviewed (a merge decision, or a goal
  of zero findings), run one round on the full target when more than three rounds saw only
  deltas, or when the fixes together changed more than half as many lines as the first
  round's diff. A full round that brings accepted findings goes back to delta rounds; the
  round limit still applies.
- **Recurring findings.** When one reviewer gives accepted Critical or Important findings in
  the same component two rounds in a row, each after the fixes of the previous ones, stop
  before the next round and propose a design decision (narrow the input format, move it to a
  separate issue, document the limit) with a recommendation. With an explicit round count or
  without a user channel, put it in the round report and pick the narrowest option yourself.
  The runner enforces it from the finding-contract lines of the previous `review.md` and
  the dispositions (a finding it cannot place in a file is not counted): a `--followup`
  round exits `2` when accepted Critical or Important findings fell in the same file two
  rounds in a row, and starts only with `--continue-after-loop`, which the host passes after
  the design decision, an explicit round count or the owner's word. Its stderr line
  `round N of M: accepted Critical or Important findings in <file> K rounds in a row` goes
  into the round report.
- **After the limit.** Ask before every further round and give a recommendation with its
  reason: worth it when the last round found an accepted Critical or Important finding
  whose fix changed a contract; can stop when only Minor, rejected, or deferred findings
  remain or when running tests catches the remaining risk better. Without a user channel,
  stop at the limit and put the recommendation in the report.

- **Requested count.** A round count or reviewer sequence the user states explicitly
  authorizes that many rounds without further questions, even on an unchanged target and
  beyond the limit; **Skip** and step 1 do not apply to them. Once the requested rounds are
  done, the usual rules apply. The round counter is kept per target, not per reviewer, so
  a second reviewer's first round continues the target's count.
- **Count with a goal.** A count with a condition ("up to N", "N rounds, goal ...") is an
  upper bound: stop as soon as the goal is met and name that round in the report. A goal
  in another reviewer's form (the Auto Reviewer's `3xPASS, 3x0`) names no axes of this
  skill: read it as every verdict of the brief PASS (the risk verdict may be UNASSESSED
  with a reason) and zero findings of every severity. A count
  without a condition works as in **Requested count**.

From round 3 each round report also shows `Recurring: <file or component> - N rounds` for
every place where accepted findings repeat.

The round counter lives in the conversation, separate from intake's fix-attempt and
mechanism counters. Build the dispositions file from the intake record, with every prior
finding's ID, decision, reason and author. Use `(host, <intake skill>: <decision>)` for
intake decisions and `(host, own judgment)` for direct host decisions. The runner also
accepts the short form `(host)`. Attribute an owner decision with the date and the
owner's words, for example `R4: deferred (owner 2026-11-15: "later") - <reason>`.
A row without an author stays valid: the runner passes it on as `author unknown` and names
it on stderr. A malformed author is an error. Copy each ID from the previous `review.md`
as it is written there (`R3-F1: accepted (host, received-review: ACCEPT) - fixed in a1b2c3d`),
never your own label: the runner names every ID of that review that has no row. Add an accepted **Recurring
findings** design decision as its own row with the same authorship convention.
Place the author before the first ` - ` outside parentheses, which starts the explanation.

## Changed requirements

When the requirements in the brief changed between rounds, a corrected `Host interpretation`
included, the next brief names what changed and why in `Requirements changed since the
previous round`, and the round report repeats it to the user.

### Requirement changed during a round

1. Do not edit the tree until every reviewer that reads it has finished or been stopped.
2. Stop the runners that still work when the change touches the reviewed files; otherwise wait
   for them.
3. Check the findings of the reviewers that finished against the new requirement, then pass
   them through intake.
4. The next round covers the full target with the new requirement in the brief. An interrupted
   reviewer starts without `--followup`.
5. The report has a line on the interrupted round: its reason, and that it counts as one round
   of the target.

## Unchanged target

When the previous round passed with no findings, check whether anything changed since: base, `HEAD`, the working tree, the plan, and the spec. A runner
`--followup` round prints `target and documents unchanged since round N` on stderr when
they match. When nothing changed, do not rerun as is: say so in one line and offer what
can add information (a higher `--effort` or another `--model`, another `--agent` under the
reviewer rules, or a brief narrowed to a named risk or file). Run only after the user
chooses; a confirmed repeat runs unchanged.

## Several reviewers

With several reviewers, check each result on its own and merge the blocks: one table with a
leading `Reviewer` column and a row per reviewer, the lowest readiness of them, and one
`Used` line each. Differing verdicts never collapse into one PASS. Then collect all findings
for intake in one list. Prefix each finding ID with its reviewer (`codex F1`, `agy F1`) and
mark findings more than one reviewer raised about the same location and defect as one,
citing each.

## Intake without a skill

When the intake skill is unavailable, validate each claim and its proposed fix separately
against the current tree. Keep evidence and a disposition for every finding. Write a
coverage line in addition to the decision count: `Review intake: no installed skill, host decided`
when missing, or `Review intake: <skill> unavailable, host decided` when invocation fails.
