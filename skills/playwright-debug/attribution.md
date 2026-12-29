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
  sections, console + pageerror capture in the main example.
4. Examples: portable `/tmp` output paths, `pageerror` handler, concrete-state
  waits instead of fixed timeouts.
5. Typo fix: "abslutely" → "absolutely".
