# Agent Skills

[![skills.sh](https://skills.sh/b/sentimony/skills)](https://skills.sh/sentimony/skills)

A collection of agent skills for Claude Code, Codex and other AI coding agents.

## Install

```bash
# All at once
npx skills add sentimony/skills -a codex claude-code -y
# Or each separately
npx skills add sentimony/skills -s scope-triage -a codex claude-code -y
```

```bash
claude plugin marketplace add sentimony/marketplace
claude plugin install skills@sentimony
```

```bash
codex plugin marketplace add sentimony/marketplace
codex plugin add skills@sentimony
```

For Antigravity, this command pins the latest published tag. The skill table below
shows the versions in this checkout, which may include changes awaiting release.

```bash
agy plugin install https://github.com/sentimony/skills/tree/v0.0.126
```

## Skills

| # | Skill | Description |
| --- | --- | --- |
| 1 | `scope-triage` <sup>[0.0.23](skills/scope-triage/SKILL.md)</sup> | Classify a request and settle design before code. |
| 2 | `doc-preview` <sup>[0.0.14](skills/doc-preview/SKILL.md)</sup> | Preview saved Markdown, JSON, YAML, TOML, CSV or text files as HTML. |
| 3 | `plan-crafting` <sup>[0.0.38](skills/plan-crafting/SKILL.md)</sup> | Turn settled requirements into an implementation plan. |
| 4 | `inline-plan-dev` <sup>[0.0.29](skills/inline-plan-dev/SKILL.md)</sup> | Execute a plan task by task in the current session. |
| 5 | `subagents-implement` <sup>[0.0.31](skills/subagents-implement/SKILL.md)</sup> | Execute a plan through coordinated subagents. |
| 6 | `worktree-isolation` <sup>[0.0.19](skills/worktree-isolation/SKILL.md)</sup> | Pick the safest workspace: in place or a Git worktree. |
| 7 | `parallel-agents` <sup>[0.0.22](skills/parallel-agents/SKILL.md)</sup> | Run independent units of work concurrently through agents. |
| 8 | `tdd` <sup>[0.0.23](skills/tdd/SKILL.md)</sup> | Red-green-refactor development with meaningful failing tests first. |
| 9 | `cross-review` <sup>[0.0.32](skills/cross-review/SKILL.md)</sup> | Second-opinion review by another agent CLI. |
| 10 | `reverse-cross-review` <sup>[0.0.1](skills/reverse-cross-review/SKILL.md)</sup> | Compare independent Codex and Claude Code patches with a third CLI review. |
| 11 | `request-review` <sup>[0.0.23](skills/request-review/SKILL.md)</sup> | Independent review of a change against its requirements and diff. |
| 12 | `received-review` <sup>[0.0.25](skills/received-review/SKILL.md)</sup> | Verify review findings before any fix. |
| 13 | `debug` <sup>[0.0.27](skills/debug/SKILL.md)</sup> | Root-cause-first investigation of unexpected behavior. |
| 14 | `verify-gate` <sup>[0.0.20](skills/verify-gate/SKILL.md)</sup> | Evidence-backed pass or fail verdict on a completion claim. |
| 15 | `branch-finish` <sup>[0.0.28](skills/branch-finish/SKILL.md)</sup> | Merge, push, open a PR or clean up verified work. |
| 16 | `prose-craft` <sup>[0.0.13](skills/prose-craft/SKILL.md)</sup> | Edit prose to fit its reader. |
| 17 | `dashfix` <sup>[0.0.23](skills/dashfix/SKILL.md)</sup> | Replace typographic dashes with the plain hyphen. |
| 18 | `negafix` <sup>[0.0.18](skills/negafix/SKILL.md)</sup> | Ban "it's not just X, it's Y" constructions. |
| 19 | `skill-crafting` <sup>[0.0.16](skills/skill-crafting/SKILL.md)</sup> | Create, evaluate and retire agent skills. |
| 20 | `echarts` <sup>[0.0.22](skills/echarts/SKILL.md)</sup> | Build and debug Apache ECharts charts. |
| 21 | `playwright-debug` <sup>[0.0.25](skills/playwright-debug/SKILL.md)</sup> | Test and debug local web apps with Playwright. |
| 22 | `agent-browser-debug` <sup>[0.0.16](skills/agent-browser-debug/SKILL.md)</sup> | Slash-only: debug local web apps with agent-browser. |
| 23 | `commit-all` <sup>[0.0.31](skills/commit-all/SKILL.md)</sup> | Commit all current changes without a message, on the user's request. |
| 24 | `gh-switch` <sup>[0.0.20](skills/gh-switch/SKILL.md)</sup> | Keep the active GitHub account matching the project. |
| 25 | `frontend-craft` <sup>[0.0.18](skills/frontend-craft/SKILL.md)</sup> | Design and build user-facing interfaces. |
| 26 | `vitest` <sup>[0.0.20](skills/vitest/SKILL.md)</sup> | Configure, write and debug Vitest tests. |
| 27 | `typescript` <sup>[0.0.24](skills/typescript/SKILL.md)</sup> | Fix compiler errors, tsconfig and typing problems. |
| 28 | `maintain-agents-md` <sup>[0.0.33](skills/maintain-agents-md/SKILL.md)</sup> | Create and audit AGENTS.md, CLAUDE.md and agent instructions. |
| 29 | `secret-hygiene` <sup>[0.0.12](skills/secret-hygiene/SKILL.md)</sup> | Keep credential values out of agent output. |
| 30 | `session-learnings` <sup>[0.0.29](skills/session-learnings/SKILL.md)</sup> | Record session learnings for future agents. |
| 31 | `transfer-context` <sup>[0.0.19](skills/transfer-context/SKILL.md)</sup> | Save and resume work across agent sessions. |
| 32 | `skills-workflow` <sup>[0.0.2](skills/skills-workflow/SKILL.md)</sup> | Index of the skills plugin workflow: which skill follows which. |

## Skills Workflow

```text
scope-triage -> plan-crafting -> inline-plan-dev | subagents-implement -> request-review -> received-review -> verify-gate -> branch-finish
```

`skills-workflow` indexes this order and maps each result to the next skill.

Use `reverse-cross-review` explicitly when you want two independent patches and a
third CLI to compare them. A completed comparison goes to review intake before the
host decides whether to apply changes. If the required writer or reviewer profiles are
unavailable, the workflow stops before launching the writers. [Reverse review workflow](skills/reverse-cross-review/SKILL.md)

Have fun ;)
