# Attribution

playwright-debug is a fork of the webapp-testing skill by Anthropic
(https://github.com/anthropics/skills/tree/main/skills/webapp-testing),
licensed under Apache-2.0, © Anthropic, PBC.

Forked 2026-07-04 by Ihor Orlovskyi.

Modifications relative to upstream (notice per Apache-2.0 §4(b)):

1. `scripts/with_server.py`: server and automation output go to DEVNULL; process-group
  cleanup via `start_new_session` + `killpg` with SIGTERM → SIGKILL escalation; preflight
  check that ports are free; startup failure reports the exit code or timeout without
  log content; documented as POSIX-only.
2. Waiting strategy: `domcontentloaded` + short-timeout `wait_for_function`
  with a text-free-page fallback, replacing `networkidle` (which never settles
  with HMR websockets).
3. `SKILL.md`: SPDX license id, "Use when..." description, deduplicated
  sections, fixed labels for console and page-error events, and local sanitization
  or omission of sensitive captures.
4. Examples: fixed event labels and element counts instead of raw page data, screenshots
  omitted unless proven safe, manual sign-in in a fresh browser, and concrete-state waits.
5. Typo fix: "abslutely" → "absolutely".
6. Synthetic-secret fixtures and tests exercise output omission and checkpoint handling.
