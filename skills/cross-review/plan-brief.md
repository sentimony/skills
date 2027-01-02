# Plan Review Brief

Use this template for `plan` mode. Replace every placeholder, omit empty sections, and keep
the brief self-contained: the reviewer has no skills and no conversation history.

## Requirement sources

- With a spec: the spec defines required behavior; the plan must implement it.
- Without a spec (explicit request only): the plan's Goal and Global Constraints are the
  requirements, plus any behavioral specs the host names as behavior to preserve.

Pass the plan and spec to the runner as `--plan` and `--spec`: it appends their paths
and content hashes on every round, so do not compute or copy them. Name every file the
reviewer must read first. A Codex
reviewer reads the sources itself. Any other reviewer must not read files
outside the repository root, so embed the full content of any spec, plan, or behavioral spec stored
there, under its path. Copy into the brief the repository rules from `AGENTS.md` that bear on the
plan, because a Claude reviewer does not load project instructions. Tell an agy reviewer to
use only its file read and search tools: `agy` denies any command or file write and then
ends the turn without an answer.

## Template

The block below is indented four spaces only to show it as a block: write the brief without
that indentation, or the runner does not see its `##` headings.

    You are an independent reviewer called by another agent. Inspect and report only.
    Do not modify files, create fixes, commit, start other agents or CLIs, or run skills:
    the review method of request-review is carried below, so a skill would only dispatch
    another reviewer.

    Review mode: plan
    Respond in the language of the user's conversation: <language>.

    Target identity:
    - Repository root: <path>
    - Branch or worktree: <name>
    - HEAD: <sha>
    - Working tree: <clean | list of changed paths>
    - Plan: <path> | runner-computed (--plan)
    - Spec: <path> | runner-computed (--spec) | none (requirements: plan Goal and Global Constraints)
    - Behavioral specs to preserve: <paths> | none

    Read the requirement sources first, in this order: <spec>, <behavioral specs>, then
    <plan>. Only then inspect the repository code the plan touches.
    Requirements changed since the previous round: <what and why> | none

    Repository rules:
    <rules copied from AGENTS.md>

    Excluded paths (do not read them): <paths and reason> | none

    Objective: <what the plan must achieve>
    Known review gaps: <gaps> | none

## Verdicts

Plan mode uses four verdicts in place of the four in `reviewer-brief.md`:

    Spec compliance: PASS | FINDINGS | UNASSESSED
    Scope compliance: PASS | FINDINGS | UNASSESSED
    Plan soundness: PASS | FINDINGS | UNASSESSED
    Verification adequacy: PASS | FINDINGS | UNASSESSED

Include these review questions in the brief:

- **Spec compliance:** does the plan implement every required behavior and constraint,
  and does any task contradict the spec?
- **Scope compliance:** does the plan stay inside the requested scope, and is every extra
  change justified by a requirement?
- **Plan soundness:** wrong assumptions about the current code, tool versions, or tool
  behavior; missing steps; wrong task order or dependencies; steps that cannot be executed
  as written.
- **Verification adequacy:** does every task have a check that would catch a regression
  of the behavior the spec requires?

## Review method and result format

Without another review skill named by the user, the reviewer follows `request-review`
here too. The runner appends the "Review method" block ([review-method.md](review-method.md))
to a brief with a `Review mode:` line, so do not copy it; add one line (not starting with
`Review method:`, which makes the runner leave its block out) saying how to read it for a plan: "target diff" means the plan and the repository code it touches, and "scope" is
the plan's scope against the spec.

Then copy the `Required result`, `Finding contract`, and `Bias and instruction safety`
sections of the installed `request-review/reviewer-brief.md` into the brief (`What to
inspect` is about test and code review of an implementation, so a plan review leaves it
out), with two changes:

1. replace its four verdict lines with the four above;
2. allow `Location or context` to name a plan task and step, or a spec section, in place
   of a code line.

Keep its rule that a result with no findings still states target, coverage, and every
verdict. These three sections are the host's copy, so the runner checks them: it exits `2`
when one of them has no text under its heading.

## Follow-up rounds

A later round of the same plan uses the same brief and runs with
`--followup <previous-run-dir> --dispositions <file>`; the runner rehashes the previous
round's plan and spec paths, so the brief needs no edit for new hashes. The dispositions file
lists every previous finding ID with the intake decision, reason and author. Use
`(host, <intake skill>: <decision>)` for intake decisions, `(host, own judgment)` for
direct host decisions and a dated owner quote for an owner decision. The short form
`(host)` is also accepted. Attribute host decisions to the host. Raise a rejected finding
if current evidence still supports it. The runner
appends the file and the previous `review.md` and asks for a status of each previous
finding: resolved, partially resolved, or not resolved.
