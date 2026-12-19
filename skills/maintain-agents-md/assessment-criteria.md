# Assessment criteria by file type

Read this during Phase 3 (context architecture analysis) and when writing the Phase 4
quality report. Read selectively: only the sections for surface types present in your
Phase 1 map, plus "Cross-cutting checks" and "Quality report structure" at the end.
There is no universal rubric: each file type earns its place in context
differently, so judge each against its own criteria. Prefer evidence-based findings with
a severity and a concrete action; use a numeric score only when the user asks for one or
when comparing two versions of the same file.

## Root project instructions (AGENTS.md, CLAUDE.md at repo root)

Loaded in every session, so every line pays rent every turn. Judge by:

- **Navigation**: does it orient the agent in the codebase - key directories, entry
  points, module boundaries - without narrating structure that one `ls` reveals?
- **Core commands**: a command belongs here only when the environment cannot answer
  it cheaply and unambiguously - several similar scripts with one canonical choice,
  a required working directory or ordering, non-obvious arguments, or safety
  constraints; a script that `package.json` states plainly needs no copy. Commands
  that are documented must be current and copy-paste runnable; verify against
  package scripts and CI config, not by running them. Absence of a command is a gap
  only when the environment leaves the right workflow genuinely unclear. A command
  that is verified but restates what the environment answers cheaply is *redundant*,
  a category of its own between verified and stale: correct today, drifting
  tomorrow, and the action is removal rather than refresh.
- **Universal gotchas**: quirks that bite in most sessions (ordering constraints,
  environment traps, "why we do it this way" for unusual patterns).
- **Cache discipline**: anything restating package scripts, config files, or directory
  listings is a cache of an environment lookup. Keep it only when the lookup is
  genuinely expensive or unreliable; otherwise the environment is the source of truth
  and the copy will go stale.
- **Branch purity**: instructions that apply only to some task types belong behind a
  pointer or a conditional rule, not inline.
- **Import shims**: a one-line import or symlink shim (a `CLAUDE.md` holding only
  `@AGENTS.md`) is a correct target structure, not an empty file. Assess it by
  whether the import resolves and whether anything duplicates the imported body,
  never by its own content volume.

### Directory-scoped split

When the root approaches its platform limit or a repository-set budget, a split is the
remedy to evaluate before compression. Nested instruction files are a scoping mechanism
of any repository, not only monorepos; an over-budget root with no nested file yet is
still a root finding, and the action is to create them.

1. Map each root section to the directory whose files it describes. A section that
   maps to no single directory, or a constraint that must hold before a guarded file
   is opened (data boundaries, no-publish rules, permission gates), stays in root.
2. The unit that moves is not necessarily a section: a section describing two
   directories is divided between them along that boundary.
3. Every new nested `AGENTS.md` gets a sibling `CLAUDE.md` shim, either holding
   `@AGENTS.md` or symlinked to it. Without the shim Claude Code never loads the
   nested file on demand and the content is invisible to both agents.
4. The root keeps a repository map whose rows state what each nested file contains,
   not merely that it exists, so an agent starting at the root knows whether to open
   it.
5. The limit applies to the deepest root-to-cwd chain, not to the root alone: a
   Codex session started deep in the tree loads the root plus every nested file on
   its path.

Minimum size is a criterion, not a number: a nested file smaller than its own pointer
plus shim plus repository-map row is inlined into the nearest parent instead.

In a mixed Claude Code / Codex repository the split is a trade-off, not a pure win: a
Codex session started outside the subtree loses automatic access to that content,
since its chain is fixed at start. The repository map bounds that loss before it is
weighed: a session starting at the root reads the map and knows which nested file
covers the directory it is about to touch, so what it loses is one file read, not the
content. Weigh the split against that bounded loss, not against the bare loss of
auto-loading; rejecting the split on the loss alone, without naming what the map
recovers, is an incomplete evaluation. Having weighed it, say so in the report and in
the pull request description, where a reviewer need not know the loading mechanics.

## Global instructions (user-level, e.g. `~/.claude/CLAUDE.md`)

Loaded in every session of every project. Judge by stability and universality: durable
user-wide preferences and workflow rules belong here; anything project-specific or
likely to change with the current job does not. Flag project details that leaked
upward - they will silently apply to unrelated repositories.

Measure the always-loaded global surface of each agent separately (the file plus its
imports, with the bytes of each section), since the repository scripts take a repository
root. Classify every rule: needed before any action (stays), needed only during a named
action (a reference document behind a pointer that states that action as its condition),
specific to one agent (that agent's file), specific to one set of repositories (their
files), or already covered by an installed skill (remove after checking the skill text).

When both Claude Code and Codex are in scope, compare the pair `~/.claude/CLAUDE.md` and
the Codex home `AGENTS.md`: list shared rules present in only one of them as a drift
finding. A shared body with a thin per-agent adapter (the Claude file importing the
Codex file and adding only its own lines) is a target to evaluate; confirm that the
installed Claude Code resolves an import from the home directory before proposing it.

## Local instructions (e.g. `CLAUDE.local.md`, other gitignored overrides)

Personal or machine-specific: local ports, private paths, personal habits. Judge by
whether each line is genuinely machine- or person-bound; anything the whole team needs
belongs in the shared file. Never propose committing these or copying secrets out of
them.

## Package-specific and nested instructions

Loaded only when the agent works in that subtree. Judge by locality: local conventions,
commands, and boundaries for that package only. Flag content that duplicates the root
file (the root is the single source of truth for shared rules) and root content that
belongs down here instead.

## Conditional rules (e.g. `.claude/rules/*.md` with glob frontmatter)

Judge by trigger precision:

- Does the glob match exactly the files the rule is about? Too broad wastes tokens on
  unrelated work; too narrow means the rule silently never fires.
- Is the rule's body self-contained for its trigger, without depending on another file
  that may not be loaded?
- A rule without any trigger condition is always-loaded content in disguise - assess it
  as root instructions.

## Linked references (docs reached via pointers from instruction files)

Judge the pair, pointer plus target:

- **Discoverability**: does the pointer state what the material is and the distinct
  conditions for reaching it? A must-read target behind a vague pointer is a
  reliability bug - sharpen the pointer before inlining the material.
- **Narrow scope**: one topic per file; a grab-bag target defeats conditional loading.
- **Currency**: linked docs go stale quietly because no session forces them into view;
  spot-check claims against the code they describe.
- Verify every link resolves - and that the target is intact: a pointer that resolves
  to an empty, truncated, or garbled file is a broken pointer with extra steps.

## Skills (SKILL.md and bundled resources)

- **Invocation accuracy**: the description is the always-loaded pointer; it should name
  the distinct trigger branches without restating the workflow, and without synonym
  padding.
- **Workflow reliability**: steps in order, each with a completion criterion the agent
  can check.
- **Progressive disclosure**: SKILL.md carries what every invocation needs; material
  only some branches reach lives in a sibling file behind clear read-when conditions.
- **Bundled scripts**: deterministic, documented, and actually referenced from the
  workflow.
- **Installed copies** (repositories that ship or consume skills): tell three cases
  apart before trusting `.agents/skills/<name>` or `.claude/skills/<name>` as the
  current version - a symlink into a local clone (live, follows the clone's HEAD), a copy
  installed from a local path (a snapshot from install time), and a registry install
  (the published release). Check with `readlink` and the source recorded in
  `skills-lock.json`. Instructions that call a copy the live version are a stale-risk
  finding. In a repository that ships skills, a missing note on installing a skill from
  the local clone (the command with a local path and a skill selector, and how it
  differs from a registry install) is a finding to propose, not to write silently.

## Cross-cutting checks (all file types)

- **Duplication**: the same rule in two surfaces (AGENTS.md vs CLAUDE.md, root vs
  package, rule vs skill). Name which file should be the single source of truth and
  what the other becomes (a pointer, or nothing).
- **Contradiction**: two surfaces disagreeing; when one surface describes another
  repository, compare with that repository's default branch first (see Phase 2).
  The agent's behavior then depends on load order. Severity follows impact: critical
  when it steers commands, safety rules, or architecture boundaries; lower when the
  disagreement is cosmetic.
- **Derived values**: test counts, issue counts, file inventories, tool versions
  that a command can produce - remove rather than refresh. Versions that are
  themselves the contract (a pinned toolchain requirement, a release version a
  process depends on) are rules, not derived values - keep them.
- **Stability**: would this line survive the next normal refactor? Temporary states
  and in-flight migrations need a date or removal.
- **Actionability**: could an agent act on this line without guessing? "Be careful
  with the API layer" fails; "API handlers must not import from `db/` directly -
  go through `services/`" passes.
- **No-ops**: generic best practices the model already follows by default spend
  tokens to change nothing.
- **Line width**: a paragraph with a line past the file's target width, or an unfilled
  line in the middle of it, is a formatting finding naming the file, the paragraph's first
  line and its line count. Procedure and fix: [paragraph-reflow.md](paragraph-reflow.md).

### Fresh clone without global settings

Imagine the repository cloned onto a new machine, in CI, or by another contributor, with no
global files. Every rule the agent needs to work correctly here must then come from the
chain (or a reference behind its pointers). Compare the user's global files and their
references with the chain: a convention the repository depends on that only a global file
states is a finding, and so is a rule the repository's files point to but that lives only in
a global reference. A rule that serves no repository (a personal preference with no effect
on the work here) is not a finding. For each finding propose the move (a file of the right
scope or a reference behind a pointer) with the chain bytes before and after, and after the
move either removing the rule from the global file, when no other repository needs it, or a
short pointer there; global edits need their own Phase 5 approval. Rules that stay global:
those that concern no repository.

## Quality report structure

Present the Phase 4 report in this shape:

```
## Agent Context Audit

### Instruction surfaces
| File | Agent(s) | Scope | Loading |
(one row per discovered file; Loading = always / conditional-on-<trigger> / on-demand via pointer)

### Findings
Grouped by severity (critical / important / minor). Each finding: file, evidence,
concrete action. Cover: stale or wrong content, duplication, contradictions,
always-loaded content that should move down, missing must-know context, weak pointers.

### Verification coverage and residual uncertainty
State whether Phase 2 verification was exhaustive or risk-based spot-checked. For
spot-checked verification, name every high-risk claim covered, define the
representative sample and its scope, and list claims unverifiable at this depth.

### Dependencies on global settings
Only when global files are in scope: the count of conventions the repository needs that
only global files state, and the list (convention, global source, proposed target, chain
bytes before and after), so the count can be compared between audits. Zero is stated as 0.

### Reader findings
Only when readers were delegated: findings the host did not verify, marked "from a
reader, not verified by the host", and findings the host refuted, listed as rejected
with the evidence.

### Findings outside the instruction files
Only when present: the same wrong fact found in a README, a config-file comment or
other material outside the edit scope, each with an explicit question for the user.

### Recommended target structure
The proposed file layout and what moves where - or a statement that the current
structure is already the target.

### Priorities and context-cost direction
Each recommendation: priority, its scope (repo only / copy in repo, global unchanged /
edits a global file), and whether it increases, keeps neutral, or decreases always-loaded
context cost. When a rule that other repositories need too is copied into the repository,
add an explicit line for the cost of two copies and who watches them for divergence. State
direction only - do not invent token percentages without an actual measurement.
```

## Repeated audit

An audit run again in the same session, or after an earlier report the user can show,
repeats the mechanical work in full (`instruction_refs.py`, `agents_chain_size.py`, the
size counts) and reports a delta instead of a second full report:

```
## Agent Context Audit (repeat of <earlier report or run>)

### Closed
Findings of the earlier report that no longer hold, each with the evidence now
(the line, the new size, the merged change).

### New
Findings the earlier report lacked, in the full finding shape (file, evidence, action).

### Unchanged
Findings that still hold, one line each with the evidence of this run.

### Carried over, not re-checked
Findings kept from the earlier report without a new check in this run, each naming what
was not re-read (for example "global files not re-read"). Never list one under Closed,
New or Unchanged.
```

The surface map, the chain sizes (before and after) and the coverage statement are given
in full for the files this run read. When the audit runs on a branch whose open PR
already carries instruction edits, say so in the surface map and compare the chain sizes
with the default branch.
