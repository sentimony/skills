# Implementation Review Brief

Use this template for `implementation` mode. Replace every placeholder, omit empty
sections, and keep the brief self-contained: the reviewer has no skills and no
conversation history. Without another review skill named by the user, the reviewer reviews
by `request-review`, which stays the source of the review method and the finding contract.
A Claude, Pi, or OpenCode reviewer runs without skills and a Codex or agy reviewer gets
none from this host, so the brief carries that content itself: the runner adds it (see "Review method and
result format").

## Requirement sources

The spec defines required behavior, and the plan defines the agreed tasks and constraints.
Pass both paths to the runner as `--spec` and `--plan`, which appends their content hashes,
and tell the reviewer to read them before any code. For a change made from conversation
requests with no spec or plan, set both to `none` and fill `Requirement sources
(conversation)` with quotes only: the user's requests and decisions, each with its date. Your
own reading of them goes into `Host interpretation`, never among the quotes. A finding that
the reviewer marks as resting only on that reading leads to a question to the user or a
corrected brief. The fingerprint then needs no document hashes. Only a
Codex reviewer may read files outside the repository root; for any other embed the
full content of any source stored there, under its path. Copy into the brief the repository rules from
`AGENTS.md` that bear on the review.

## Boundary

Pass `--target` to the runner: `working-tree BASE` for `git diff BASE` with untracked
files, `range BASE..HEAD` for committed changes, `working-tree` for changes against `HEAD`,
or `tree HEAD`. The runner then appends the file list, the fingerprint, and the standard
exclusions to the brief, so do not repeat them. Fill the boundary fields by hand from
`review-boundaries.md` only for a boundary none of these express.

Boundary check for `range BASE..HEAD`: BASE must be an ancestor of HEAD. Run `git
merge-base --is-ancestor BASE HEAD`; exit `1` means the branch lags the base, and the
diff from the base tip shows the base's own changes as deletions. Then take
`git merge-base BASE HEAD` as BASE and name that in the round report, or merge the base into
the branch first (the runner exits `2` with the same advice). A merge base chosen this way
for the pair of SHAs in hand is the check's result, not a guess of the target branch.

List hunks inside the boundary that this session did not make (the user's or another
session's uncommitted edits) under `Foreign changes in scope`, by file and line.

For any reviewer but Codex, embed the complete selected diff and the content of
each selected untracked file, because none of them may run Git. A Codex reviewer runs Git
itself. Tell an agy reviewer to use only its file read and search tools: `agy`
denies any command or file write and then ends the turn without an answer.

## Out-of-tree evidence

A verdict can rest on text that is not in the tree, such as the limits of a native check
written only in the PR description. Put the excerpt the verdict depends on verbatim in
`Out-of-tree evidence`, with its source link and publication state (published, draft, not
yet published), so the reviewer checks the wording itself and does not accept the host's
summary. On a later round take the current text again. Run the secret scan on the excerpt
before the brief leaves the host. When the artifact is still being prepared or its text
cannot be passed, name the criterion in `Known review gaps` as a coverage gap instead.
Example: the PR description alone says that the native check covers the `build` job and
not `deploy`; the field holds that sentence and the PR link, so the reviewer can judge the
wording without opening GitHub.

The field also holds the host's facts about excluded paths, which the reviewer may not
read: counts, date ranges, whether a file exists, never contents, each with the command
that produced it. Collect them before the first round when `Known deviations to verify`
point at excluded data; without them a reviewer can only call the verdict UNASSESSED.

A finding about out-of-tree evidence (the PR description promises a response code the page
does not return) closes only when the host updates the source and starts a new round with a
fresh excerpt. In the dispositions it is `accepted` with the note "source outside the
tree", so the next round checks the updated text and the finding does not repeat unnoticed.

## Proposal not applied

When the review target includes a diff that is not applied yet, pass the applied part with
`--target working-tree [BASE]` and each diff file with `--material <file>`. The runner
hashes it every round and adds its path and hash to the brief; the `Proposal (not applied)`
field says what state of the tree the diff applies to and where to read the files as they
will be after it. Only a Codex reviewer may read a path outside the
repository, so for any other embed the diff in the brief too, after the secret scan.

## Round scope

The first round has `Round scope: none`. The automatic round after accepted fixes reviews
the delta of the fixes (SKILL.md, step 8): fill `Round scope` with the range of the delta,
`--target range <head the reviewers saw>..<new head>` or `--target working-tree <that
head>`, and the IDs of the findings it closes. When the change came from a suggestion or the
user's request and not from a finding, name that source in place of the IDs and invent none.
A full-target round says `full target` and why. After a merged base ([rounds.md](rounds.md))
the field also names the merged PRs.

## Short brief

On the short path (SKILL.md, "Short path") fill only the role, mode, target identity,
objective, `Host evidence`, and the rules, exclusions and out-of-tree evidence that bear on
the change, and add the line: "Read only the changed files and their direct neighbours
(files they reference or import, files in the same directory); do not search the whole
repository."

## Template

    You are an independent reviewer called by another agent. Inspect and report only.
    Do not modify files, create fixes, commit, start other agents or CLIs, or run skills:
    the review method of request-review is carried below, so a skill would only dispatch
    another reviewer.

    Review mode: implementation
    Respond in the language of the user's conversation: <language>.
    Result format (the sections that end this brief give it): start with the Required result
    fields; the Independence line, the four verdicts, and an ID and a Severity (Critical,
    Important or Minor) on every finding are mandatory.

    Target identity:
    - Repository root: <path>
    - Branch or worktree: <name>
    - Base: <sha and how it was chosen> | runner-computed (--target)
    - HEAD: <sha> | runner-computed (--target)
    - Spec: <path> | runner-computed (--spec) | none
    - Plan: <path> | runner-computed (--plan) | none

    Read the requirement sources first, in this order: <spec>, <plan>. Only then inspect
    the diff and the code it touches.

    Requirement sources (conversation): <quotes of the user's requests and decisions,
    numbered, each with its date> | none
    Host interpretation: <how the host understood the quotes> | none
    Judge the requirements by the quotes. You may dispute the interpretation; when a finding
    rests only on it, say so in the finding's Issue.
    Requirements changed since the previous round: <what and why> | none

    Foreign changes in scope (not under review): <file:line - the user's or another
    session's edit> | none
    Do not judge these hunks against the requirements or the boundary; report one only
    when it breaks the reviewed changes.

    Repository rules:
    <rules copied from AGENTS.md>

    Missing instruction files (ignored by Git, intentionally absent in this worktree):
    <paths> | none
    Do not search for them or treat them as blockers: record each under Review gaps and
    still give every verdict.

    Excluded paths (do not read them): <paths and reason> | none

    Host evidence (output the host already produced; do not rerun it to confirm):
    <test, lint, or build output with the command that produced it> | none

    Sandbox note: a read-only Codex sandbox can block mktemp, writes to a temp
    directory, and stdin for diff. When you cannot reproduce a finding by running it,
    mark the finding "not verified by running" and give the reasoning instead.

    Objective: <what the implementation must achieve>
    Acceptance criteria: <relevant criteria> | none
    Plan intent: <intent and constraints the plan sets> | none
    Scope inclusions / exclusions: <what is in and out of scope> | none
    Constraints and non-goals: <user, project, architecture, security constraints> | none
    Known deviations to verify: <claims, not facts> | none
    Out-of-tree evidence (accepted by the host, not in the diff): <source link and
    publication state: published | draft | not yet published>
    <the excerpt the verdict depends on, verbatim> | none
    Judge a requirement that rests on this text by the excerpt, not by a summary.
    Proposal (not applied): <path of the diff, passed with --material; embedded below
    for any reviewer but Codex> | none
    Applies on: <sha or tree state the diff applies to> | none
    Resulting files: <where to read the files as they will be after the diff> | none
    Round scope: none | full target (<why>) | delta <base>..<head> closing <finding IDs>,
    or from <suggestion or user's request> | interaction with merged <PRs> only (<why>)
    On a delta round: review only the delta. Confirm that each listed finding is closed
    and that the delta added no defect; do not raise findings outside the delta.
    Merged into the branch since the previous round: <PRs> | none
    Check how the change interacts with them, in particular whether the rules and guards
    they brought also hold for the new code of the branch. On an interaction round check
    only that, not the whole diff again.
    Risk level and domain focus: <low | medium | high, with domains such as security,
    data, API compatibility, concurrency, frontend> | none
    Known review gaps: <gaps> | none

## Review method and result format

The runner appends these to a brief that has a `Review mode:` line, so do not copy them:
the "Review method" block (`review-method.md` of this skill) unless the brief already has
a `Review method:` line, and the `Required result`, `Finding contract`, `What to inspect`,
and `Bias and instruction safety` sections of the installed
`request-review/reviewer-brief.md`, unchanged, for each the brief lacks or holds with no
text under its heading. Its four verdicts apply as written, and the `Required result`
section includes the `Independence` line: a cross-review reviewer reports `independent`.
The runner reads them only from the skill directory next to its own, never from a path
in the brief. Without an installed `request-review` the run continues and the runner
names the gap in the brief and on stderr; put it in the round report.

When the user names another review skill, put its method under a line
`Review method: <name> <version>` and its sections under the same four headings; the runner then
adds nothing and shows that name and version in the `Used` line. Leave the version out when the
skill has none.

## Follow-up rounds

A later round of the same target uses the same brief, refreshed for the current
fingerprint, and runs with `--followup <previous-run-dir> --dispositions <file>`. After
accepted fixes the boundary is the delta by default (see "Round scope"); on a full-target
round with uncommitted fixes the boundary stays `--target working-tree BASE`; the runner rehashes
the previous round's `--spec` and `--plan` paths. After a round with every verdict PASS and
no findings leave `--dispositions` out; with no findings but an UNASSESSED verdict the file
says in plain text what changed about that gap, with no rows. Otherwise the
dispositions file lists each prior finding's ID, decision from the intake record, reason
and author. `(host, <intake skill>: <decision>)` identifies intake decisions and
`(host, own judgment)` identifies decisions made directly by the host. The short form
`(host)` is also accepted. Owner decisions carry the date and the owner's words.
Attribute host decisions to the host. Raise a prior rejected finding again if the
current evidence still supports it.
The runner appends the previous `review.md` and that file to the brief and asks the
reviewer for a status of each previous finding: resolved, partially resolved, or not
resolved.
