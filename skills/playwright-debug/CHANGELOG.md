# Changelog

All notable changes to this skill will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Each heading ends with the repository release that shipped the version.

## [0.0.25] - 2026-12-29 - [0.0.127]

### Changed

1. **Breaking:** `console_audit.py` uses manual sign-in in a fresh headed browser and an
   interactive terminal. `LOGIN` now uses only a path; embedded username and password fields are
   no longer used. Main-frame navigation outside the approved origin marks the route as a
   navigation error. Checkpoints and reports retain fixed observation labels rather than raw
   page content.
2. **Breaking:** Discard server and automation output in `with_server.py`; read separately
   sanitized artifacts for evidence. Server log files and their printed paths are no longer
   created.
3. Omit raw element data and screenshots from discovery examples unless proven safe.
4. **Breaking:** The SKILL.md automation example requires `BROWSER_EVIDENCE_DIR` for its
   sanitized artifact.

### Added

1. Synthetic secret fixtures and tests for console output and exception handling.

## [0.0.24] - 2026-12-19 - [0.0.125]

### Added

1. Best Practices: single-quote a URL or path with `?`, `*` or `&` in a shell argument; Interpreting Failures: a recipe for a render error that is gone from the final DOM (`msg.location`, a `MutationObserver` through `add_init_script`, animations off) (ihororlovskyi/skills-aiassist#368).
2. "Visual comparison and colors": compare `getComputedStyle` of fill, font-family and stroke-dasharray first, size an element screenshot from `bounding_box()`, and compare animations with `page.clock` and `getAnimations()`; "Network mocking": serve a host page and its `iframe` through `page.route` (ihororlovskyi/skills-aiassist#341).

### Changed

1. `examples/console_audit.py` stores an observation profile (locale, viewport, auth role label) in the checkpoint and does not resume a checkpoint written under another profile; `scripts/test_console_audit.py` covers it (ihororlovskyi/skills-aiassist#100).

## [0.0.23] - 2026-12-11 - [0.0.124]

### Added

1. A "Visual comparison and colors" section: a canvas pixel-diff recipe for two screenshots (count, row bands, PNG map, zoomed crop), the rule to cover at least two window widths and every theme (set through `add_init_script`), and the advice to compare `getBoundingClientRect` numbers (ihororlovskyi/skills-aiassist#341).
2. `examples/png_colors.py`, a dependency-free PNG color reader on `zlib` and `struct` (all color types, palette and tRNS, 1-16 bits): grouped most frequent colors, `--at`, `--box`, hex, `rgb()` and alpha, with tests on PNG fixtures built in a temp directory (`scripts/test_png_colors.py`); the section also tells to prefer `getComputedStyle` when the page can be opened and to state the chosen hex to the owner; the docstring warns that a full-size screenshot is slow in pure Python and advises cropping, the pixel-diff recipe returns both image sizes and says to report a size difference first, and the CLI reports a missing file, a damaged header or `--top 0` as an error (ihororlovskyi/skills-aiassist#125).

## [0.0.22] - 2026-12-08 - [0.0.122]

### Changed

1. The intro and the Security Model's capabilities state that a deployed app is in scope only when the user names its URL (ihororlovskyi/skills-aiassist#121).
2. `examples/console_audit.py` writes a checkout identity (`git rev-parse HEAD` plus a hash of `git status --porcelain`, null outside git) into the checkpoint header, taken once at the start of the crawl, starts a fresh crawl when it differs, and stops the crawl before the next write when the checkout changes during it, with no later write in that run, even when the checkout looks restored; tests cover both (ihororlovskyi/skills-aiassist#100).

## [0.0.21] - 2026-12-01 - [0.0.117]

### Changed

1. Recon on a page behind a login prints texts only inside the target container and treats the output as personal data; the wait after login targets a visible element in that container (ihororlovskyi/skills-aiassist#121).
2. Best Practices asks to note the server's checkout identity (unverified servers serve read-only recon only) and to keep mocked, real, DOM and visual evidence apart; the second clean run classifies reproducibility and no longer hides a single observed anomaly (ihororlovskyi/skills-aiassist#100).

## [0.0.20] - 2026-11-16 - [0.0.114]

### Changed

- Renamed from `web-debug` (directory rename); the skill name and the mentions of renamed skills changed, no other content change. State, marker and data names recorded under the old name keep working.

## [0.0.19] - 2026-11-13 - [0.0.111]

### Changed

- Flat layout: reference files moved next to SKILL.md; no content change.

## [0.0.18] - 2026-11-13 - [0.0.109]

### Added

- "Network mocking" section: route order (catch-all abort first), handler factory with the two-argument `(route, request)` signature, stateful PUT/GET mocks, fixtures, held routes instead of `time.sleep`, control checks for negative assertions, and a silent local HLS for media checks.
- Best Practices note that modal overlays and menus hide the background from role queries.

### Changed

- The port check no longer requires the server log: `curl -sI` and `lsof` are the alternative when the log must not be printed. Security Model capabilities updated.

## [0.0.17] - 2026-11-13 - [0.0.108]

### Changed

- Description rewritten as a thesis plus "Use when ..." without "You MUST", at a lower token cost; triggers unchanged.

## [0.0.16] - 2026-11-07 - [0.0.101]

### Changed

- Reference Files now lists `references/attribution.md` and says to open it only when auditing licensing or
  provenance.

## [0.0.15] - 2026-11-04 - [0.0.99]

### Changed

- Waiting Strategy and the three examples pass `wait_for_function` a function predicate (`"() => ..."`) instead of a bare expression string, and say that an `EvalError` under a strict CSP means the predicate has the wrong shape, not that the app is broken (`20261101-0925`).

## [0.0.14] - 2026-10-12 - [0.0.82]

### Added

- `LICENSE` (Apache-2.0), this `CHANGELOG.md`, and `metadata.version` and `license` in the
  frontmatter, all removed in 0.0.73. The skill instructions are unchanged.

## [0.0.13] - 2026-10-09 - [0.0.73]

### Removed

- `license` from the frontmatter; the license lives in the skill's `LICENSE` file.
  The skill instructions are unchanged.
- `metadata.author` and `metadata.version` from the frontmatter: skills are no longer
  versioned individually, only repository releases are.

## [0.0.12] - 2026-10-01 - [0.0.61]

### Added

- `agents/openai.yaml` with the Codex display name and short description.
- `metadata.internal: false` in the frontmatter.

## [0.0.11] - 2026-09-30 - [0.0.59]

### Changed

- The Security Model is restructured into four labeled parts: user-controlled inputs,
  untrusted inputs (now naming screenshots and the server log tail that `with_server.py`
  prints), collected content as data, and capabilities (every network channel of the
  existing workflow, and an explicit statement that none of it is a sandbox). The
  workflow, scripts, and examples are unchanged.

## [0.0.10] - 2026-09-15 - [0.0.52]

### Changed

- The document heading is `Web Debug`, matching the skill name. It still read
  `Web Application Testing` from the upstream fork.
- Playwright is presented as a prerequisite: prefer the project's managed environment, and
  install only once setup is authorized, instead of running `pip install` unprompted.

## [0.0.9] - 2026-09-11 - [0.0.35]

### Changed

- Added a reciprocal boundary with the canonical `debugging` skill: `web-debug` owns
  browser and runtime observation while `debugging` owns root-cause methodology.

## [0.0.8] - 2026-08-09 - [0.0.17]

### Changed

- Replaced every typographic dash (em and en) in SKILL.md, including the frontmatter
  description, and in the `test_console_audit.py` docstring with plain-hyphen phrasing
  per the repository dashfix style; no workflow change

## [0.0.7] - 2026-08-02 - [0.0.15]

### Changed

- `examples/console_audit.py`: renamed `HYDRATED_SELECTOR` to `CLIENT_ONLY_SELECTOR` and
  added a `wait_until_hydrated()` gate used in both the login block and the routes loop,
  replacing the fixed sleeps that the example previously used as a stand-in for a real
  hydration check. The remaining fixed waits are now named for the distinct hazard each
  one covers: a console-output collection window after render, and a
  `settle_dev_server_reload()` step before the login form, since the cold dev-server
  HMR reload can wipe typed values after handlers are already attached.
- `examples/console_audit.py`: the checkpoint write is now atomic (write to a temp file,
  then rename over the output), and a matching prior checkpoint (same base URL and route
  list) is resumed, skipping routes already recorded as `ok`; a route is written as
  `incomplete` (a new fourth status alongside `ok`, `hydration-error` and
  `navigation-error`) until it has finished and its messages have been counted, so an
  interrupted route is re-crawled instead of trusted. The checkpoint file's on-disk shape
  changed with resume: per-route results now sit under a `results` key alongside `base`
  and `routes`, where 0.0.6 wrote them at the top level. A resumed run says so on stdout
  and points at the file to delete for a fresh crawl.
- `examples/console_audit.py`: a resumed checkpoint is now validated against the bounds
  the example itself writes, and restricted to the routes of the current crawl. Message
  counts must be one or more, must not sum past `MAX_MESSAGES`, and their keys must not
  exceed `MAX_LEN` nor carry a character the report would act on; an `error_code` must be
  a bounded identifier, which is what `type(error).__name__` produces; a file claiming
  otherwise is not one this script produced. Since a route entry marked `ok` is skipped
  rather than re-crawled and then printed as an observation, accepting such a file would
  let a hand-edited or planted checkpoint suppress a route and put text of its own in the
  report.
- `examples/console_audit.py`: console output, page errors and failed-request details are
  escaped with a new `printable()` in `add_message()`, the one collector every page event
  passes through, before they are truncated, stored, or printed. That collector is now a
  top-level function taking the route's message list, so the boundary itself is testable
  rather than only the escape it applies; the page handlers bind that list as a default
  argument, which also keeps a late-firing handler from filing its observation under the
  next route. That text comes from the page under audit and lands in a terminal
  that acts on some of it: an escape sequence repaints or clears the screen, a bell rings
  it, a newline forges a report line of its own, and a bidi override changes how a URL
  reads without changing what it says. Characters are escaped as `\uXXXX` rather than
  dropped, so nothing disappears from the evidence. `scripts/test_console_audit.py` is a
  new maintainer test covering `usable_result()`, `load_checkpoint()`, `printable()`,
  `add_message()` and `counted()` directly, against the example's own source.
- `with_server.py` prints the server log path (not its content) on the success path and
  again during shutdown, so a successful run doesn't leave the log location undiscoverable;
  the CLI surface is unchanged.
- SKILL.md Best Practices: readiness/hydration controls must be scoped to their landmark
  or container, since shells often duplicate the same control in a banner and a sidebar.

## [0.0.6] - 2026-07-31 - [0.0.14]

### Changed

- Made server readiness probe the automation host, fail immediately for exited child processes,
  and display bounded sanitized server-log evidence.
- Normalized malformed server commands and launcher failures to fixed path-free
  diagnostics without tracebacks or raw command text.
- Added hydration-aware, checkpointed multi-route console-audit guidance and examples.
- Improved accessibility discovery for composite names, nested-scroll coverage, and SSR evidence.
- The console-audit example closes each route's page before counting its messages, so
  events emitted during teardown are still attributed to that route.
- The untrusted server-log banner states how many lines it shows out of the cap, and
  argument validation errors go to stderr like every other error path.

## [0.0.5] - 2026-07-20 - [0.0.12]

Driven by real-world audit feedback from a Nuxt dashboard (agilecharts) behind
an auth middleware.

### Added
- Waiting Strategy: cold dev-server starts can reset freshly typed form values
  (Vite re-optimization/HMR reload ~500ms after load); settle or pre-warm
  before filling forms
- Best Practices: login-then-audit pattern (fill -> submit -> `wait_for_url`
  leaving `/login`; never assert `input_value()` after the redirect)
- `examples/console_audit.py`: optional login step over a shared browser
  context; Reference Files now state the example is a copy-and-edit template,
  not a CLI

## [0.0.4] - 2026-07-19 - [0.0.11]

### Changed
- `with_server.py` runs `--server` commands without a shell (`shlex.split` +
  `shell=False`); shell chains now need an explicit `bash -c '…'` wrapper
- Pinned the Playwright install instruction to an exact release
- Security Model: documented the no-shell contract and added untrusted-output
  boundary rules for collected page content
- Description rewritten in "You MUST use this when…" style

## [0.0.3] - 2026-07-12 - [0.0.9]

Hardening in response to the skills.sh Gen Agent Trust Hub audit (Warn / Medium).
No behavior change. PR #TBD.

### Added
- **Security Model** section: documents that `--server` is user-controlled shell
  configuration (never build it from untrusted app output) and that page content
  (DOM, console, network) is untrusted data, not instructions.

### Changed
- Reworded the "run `--help` first" guidance so it no longer reads as "do not
  inspect the script"; auditing/customizing the source is explicitly encouraged.
- Expanded the `shell=True` comment in `with_server.py` to state that the command
  is user-supplied configuration, not agent- or network-controlled input.

## [0.0.2] - 2026-07-05 - [0.0.1]

First field feedback incorporated (four real debugging sessions on Vite/Nuxt SPAs). PR #4.

### Added
- `requestfailed` and `response >= 400` listeners, `page.screenshot()`, console msg
  types, playwright install fallback, and scratchpad note in the canonical template
- **Interpreting Failures** section: `ERR_ABORTED` false positives (HEAD/204,
  navigation-cancelled requests, Vite dependency re-optimization), cross-checking
  before reporting network errors, second-run confirmation, headless/dev noise reference
- `examples/console_audit.py`: multi-page console audit with dedup, noise filtering,
  truncation, and the late-binding lambda trap (`m=msgs`)
- Decision tree step: confirm the actual port from server startup logs
- Best practices: click by accessible name (never by index), i18n locale caveat,
  real-backend side effects and test-data cleanup

### Changed
- Waiting Strategy: fixed pause legitimized for log collection; documented `goto`
  (hard navigation) vs router-link click (soft) for SPAs
- Helper script paths use skill-root-relative style (`python <skill>/scripts/...`)
- `req.failure` guarded with `or "unknown"` (it is `Optional[str]` in Playwright Python)
- Author metadata normalized to human-readable form
- `LICENSE.txt` renamed to `LICENSE` (content unchanged)

## [0.0.1] - 2026-07-04 - [0.0.1]

Initial import as `web-debug`, forked from `anthropics/skills` `webapp-testing` (1.0.0).

### Changed
- Renamed skill to `web-debug`; adapted frontmatter and attribution
  (see `references/attribution.md`)
