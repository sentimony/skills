# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.16] - 2026-12-29 - [0.0.127]

### Changed

1. Protect credentials, origin-scoped headers, and captured browser evidence.
2. **Breaking:** Replace shell-sourced credentials and CLI `fill` with owner sign-in in an
   approved fresh headed session, or a separate local browser API process with verified origin
   enforcement.
3. **Breaking:** Do not pass gateway secrets through `--headers` or `set headers`; stop when a
   safe origin-scoped mechanism is unavailable.
4. **Breaking:** Sanitize CLI output locally or omit the capture; screenshots require a page
   proven free of sensitive content. This applies to navigation, snapshots, console, errors and
   responses.

## [0.0.15] - 2026-12-19 - [0.0.125]

### Changed

1. Step 6 reads `document.elementFromPoint` first, treats a foreign top element as a finding, dispatches the synthetic event on that element and marks the row "not confirmed by a real mouse"; "Hidden page" says not to run a synthetic wheel as a series and to leave scrolling to the user after the first hang; "Reading the evidence" sends a stable broken state in a hidden tab to a local iframe reproduction in `playwright-debug` (ihororlovskyi/skills-aiassist#331).
2. "User's browser over CDP" waits for Chrome's prompt with `session info` or `get url`, takes tab ids from before/after snapshots filtered to ids, closes only `tab close <id>`, and reads `visibilityState` before each series (ihororlovskyi/skills-aiassist#328).
3. "Visual comparison" points to `getComputedStyle` through `eval` for colours (ihororlovskyi/skills-aiassist#125).

## [0.0.14] - 2026-12-11 - [0.0.124]

### Added

1. New section "Automation profile": a dedicated `--profile` directory keeps the user's sign-in between runs, so pages behind a sign-in are checked in the own headless browser without Chrome's `Allow remote debugging?` prompt. The user signs in by hand in a headed window; the section covers consent, an expired sign-in, and the pause that 0.39.0 needs between `close` and the next launch on the same profile (ihororlovskyi/skills-aiassist#345).
2. Workflow step 6 gains a fallback of synthetic pointer events when `mouse move` brings no reaction, and "Reading the evidence" says how to measure a cross-origin iframe from outside (ihororlovskyi/skills-aiassist#331).
3. "Timing pitfalls" warns against reading module state through `import()` under HMR, and step 6 gains a clipboard capture recipe (ihororlovskyi/skills-aiassist#326).
4. "User's browser over CDP" checks the own tab with `get url` and limits `tab list`, whose output holds all the user's tabs; a sign-in page in the own browser stops the run and offers the automation profile or CDP (ihororlovskyi/skills-aiassist#328).
5. New section "Visual comparison": same window, zoom through `set viewport`, measurements in CSS px, a comparison table in the report (ihororlovskyi/skills-aiassist#71).

### Fixed

1. The heading is `Agent Browser Debug` instead of the old skill name. A session that was interrupted under the old `webapp-debugger` prefix stays separate until it is closed; no migration is needed (ihororlovskyi/skills-aiassist#317).

## [0.0.13] - 2026-12-10 - [0.0.124]

### Fixed

1. Workflow step 2 derives the session id with the prefix `agent-browser-debug` instead of the old skill name `webapp-debugger`, and tells the agent to reuse the printed id in later shell calls and never make up a session name by hand.

## [0.0.12] - 2026-12-01 - [0.0.117]

### Changed

1. Workflow examples put URLs and route patterns in single quotes, with a note that unquoted `?`, `*` and `&` break in zsh (ihororlovskyi/skills-aiassist#201).
2. Workflow step 6 gains a login recipe that loads credentials from an env file in one silenced shell call and checks the URL after submit (ihororlovskyi/skills-aiassist#204).
3. Workflow step 6 covers elements without a ref (`getBoundingClientRect()` plus `mouse move`) and "Timing pitfalls" gains a `MutationObserver` recipe for render delay (ihororlovskyi/skills-aiassist#212).

## [0.0.11] - 2026-11-16 - [0.0.114]

### Changed

- Renamed from `webapp-debugger` (directory rename); the skill name and the mentions of renamed skills changed, no other content change. State, marker and data names recorded under the old name keep working.

## [0.0.10] - 2026-11-15 - [0.0.113]

### Changed

1. Screenshots are written only to an absolute path outside the repository, and the report lists those paths.

## [0.0.9] - 2026-11-13 - [0.0.109]

### Added

- "User's browser over CDP": `--cdp` or `--auto-connect` with `--pin-tab`, own tabs only, `tab list` after a timed-out first `tab new`, consent for long observations, `visibilityState` and a screenshot loop for background tabs, close own tabs and detach instead of `close`.
- "Deployed app behind an access gateway": `--headers` on every `open`, refresh by a repeated `open` instead of `location.reload()`, `location` check after each navigation, read-only. Header behavior on 0.39.0 checked against a local origin.
- Long `eval` expressions through `--stdin` or `-b`, with a dry run before polling loops; cold-versus-warm timing note (measure a repeated load by clicking a router link).
- Connection mode: inherited config and `AGENT_BROWSER_*` variables named as a source of the mode; a persistent automation profile as an opt-in with separate consent.

### Changed

- Description and opening sentence no longer limit the skill to local apps; Security Model and the close step distinguish the own browser from the user's.

## [0.0.8] - 2026-11-13 - [0.0.108]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.7] - 2026-11-07 - [0.0.101]

### Changed

- Workflow step 2 checks the connection mode with `agent-browser session info` before the
  first navigation: the run must use the own headless browser, an auto-connect or CDP
  connection stops it, the `Allow remote debugging?` prompt is never clicked, and the report
  names the mode (`20261101-0117`).

## [0.0.6] - 2026-11-04 - [0.0.99]

### Changed

- Step 1 checks the listeners on the port (`lsof -nP -iTCP:<port> -sTCP:LISTEN`, `lsof -p <pid> -a -d cwd -Fn`) and opens the explicit `127.0.0.1` or `[::1]` address of the current project's process when several listen (`20261028-1223`).

## [0.0.5] - 2026-10-27 - [0.0.95]

### Added

- `20261022-0041`: Timing pitfalls has a "Hidden page" item. Before checking timers,
  animations, polling, or `visibilitychange` logic, read `document.visibilityState`; on
  `hidden` the timing conclusions are coarse and the report says so. agent-browser 0.39
  has no flag that makes the page visible, so an exact-time check goes to `web-debug`
  and its `page.clock`. Reading the evidence adds that timer-driven text lags on a
  hidden page and is no defect until the page reads `visible`.
- `20261022-0353`: Workflow step 3 mocks the network before `open` when the project
  requires it or an action may write to a real backend: `--body` routes first, the
  catch-all `--abort` last, because in agent-browser 0.39 the first matching route
  wins, the reverse of Playwright. `--body` reads a fixture with `$(cat ...)`; a
  response that cannot be mocked (binary media, HLS, stateful pairs) stops the run with
  a pointer to `web-debug` instead of an unmocked page. Security Model names the routes.

## [0.0.4] - 2026-10-21 - [0.0.89]

### Changed

- The skill no longer hands the request to `debugging`. `/webapp-debugger` now drives a local
  web app through the agent-browser CLI: a private session, waits on concrete conditions,
  actions by accessibility refs, and console, page errors, network requests, and screenshots
  collected as evidence, with a Security Model. Requires `agent-browser` in PATH; it is
  installed, pinned to 0.39.0, only once the user authorizes setup.

## [0.0.3] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (MIT), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.2] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.1] - 2026-10-01 - [0.0.61]

### Added

- Experimental user-invoked entry point: `/webapp-debugger` hands the current request to the
  `debugging` skill.
