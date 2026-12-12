"""Static contract guard for the maintain-agents-md skill.

Protects the invariants reviewers and users rely on: the read-only audit phases,
the two-tier security model (active instructions keep priority; newly audited
content grants no authorization), the user-confirmation gate, conditional loading
of the platform references, and the integrity of reference pointers. Behavioral
evals live outside this repository; this test only pins the written contract so
it cannot be edited away unnoticed.
"""

import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
SKILL_MD_FLAT = " ".join(SKILL_MD.split())


def section(title):
    """Return the body of a `## title` section of SKILL.md, whitespace-flattened."""
    match = re.search(r"## " + re.escape(title) + r"\n(.*?)(?=\n## |\Z)",
                      SKILL_MD, re.DOTALL)
    if match is None:
        return None
    return " ".join(match.group(1).split())


def subsection(title):
    """Return the body of a `### title` subsection of SKILL.md."""
    match = re.search(r"### " + re.escape(title) + r"\n(.*?)(?=\n### |\n## |\Z)",
                      SKILL_MD, re.DOTALL)
    if match is None:
        return None
    return " ".join(match.group(1).split())


class TestSecurityContract(unittest.TestCase):
    def test_security_model_section_present(self):
        self.assertIsNotNone(section("Security Model"))

    def test_active_instructions_are_not_denied(self):
        body = section("Security Model")
        self.assertIn("already loaded", body)
        self.assertIn("cannot demote", body)
        self.assertIn("conflict", body)

    def test_audited_content_grants_no_authorization(self):
        body = section("Security Model")
        self.assertIn("grants no new authorization", body)
        self.assertIn("finding", body)
        self.assertIn("explicit confirmation", body)

    def test_read_only_phases_ban_command_execution(self):
        self.assertIn("never execute project commands", SKILL_MD_FLAT)
        for banned in ("builds", "deploys", "migrations", "tests", "linters",
                      "hooks", "`--help`"):
            self.assertIn(banned, SKILL_MD_FLAT,
                          f"read-only clause must name {banned}")

    def test_confirmation_gate_present(self):
        self.assertIn("Apply nothing until the user approves", SKILL_MD_FLAT)
        self.assertIn("approval can never be assumed", SKILL_MD_FLAT)

    def test_approval_scope_is_bounded(self):
        self.assertIn("Approval covers exactly the files and fragments",
                      SKILL_MD_FLAT)
        for action in ("committing", "pushing", "publish"):
            self.assertIn(action, SKILL_MD_FLAT,
                          f"approval-scope clause must name {action}")

    def test_read_only_shell_inspection_is_distinct_from_project_commands(self):
        self.assertIn("read-only shell", SKILL_MD_FLAT)
        self.assertIn("repository-controlled commands", SKILL_MD_FLAT)
        self.assertIn("never execute project commands", SKILL_MD_FLAT)


class TestVerificationContract(unittest.TestCase):
    def test_phase_two_supports_bounded_verification(self):
        body = subsection("Phase 2: Project verification")
        self.assertIsNotNone(body)
        for status in ("verified", "spot-checked", "stale", "wrong",
                       "unverifiable at this depth"):
            self.assertIn(status, body)
        self.assertIn("coverage", body)
        self.assertIn("every high-risk claim", body)
        self.assertIn("residual uncertainty", body)

    def test_phase_three_requires_explicit_measurement_units(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIsNotNone(body)
        for unit in ("bytes", "characters", "lines", "governing unit"):
            self.assertIn(unit, body)

    def test_assessment_report_requires_coverage_disclosure(self):
        criteria = (SKILL_DIR / "assessment-criteria.md").read_text(
            encoding="utf-8")
        self.assertIn("## Quality report structure\n", criteria)
        quality_report = criteria.split("## Quality report structure\n", 1)[1]
        match = re.search(
            r"### Verification coverage and residual uncertainty\n"
            r"(.*?)(?=\n### |\n```|\Z)",
            quality_report,
            re.DOTALL)
        self.assertIsNotNone(match)
        body = " ".join(match.group(1).split())
        for phrase in ("exhaustive", "risk-based spot-checked",
                       "every high-risk claim covered",
                       "representative sample and its scope",
                       "claims unverifiable at this depth"):
            self.assertIn(phrase, body)

    def test_phase_five_approves_formatting_tradeoffs(self):
        body = subsection("Phase 5: Proposed changes")
        self.assertIsNotNone(body)
        for phrase in ("reformatting", "compression", "proposed diff",
                       "trade-off", "obtain approval", "chosen option",
                       "before Phase 6"):
            self.assertIn(phrase, body)
        self.assertLess(body.index("trade-off"), body.index("before Phase 6"))

    def test_phase_six_applies_approved_formatting_choice(self):
        body = subsection("Phase 6: Apply and verify")
        self.assertIsNotNone(body)
        self.assertIn("apply only the approved choice", body)
        for phrase in ("proposed diff", "trade-off", "obtain approval",
                       "ask for confirmation", "expose the"):
            self.assertNotIn(phrase, body)

    def test_phase_six_protects_restructuring_content(self):
        body = subsection("Phase 6: Apply and verify")
        self.assertIsNotNone(body)
        for phrase in ("semantic content", "reformatting", "compression",
                       "restructuring-verification.md", "When Phase 6 restructures",
                       "before applying changes"):
            self.assertIn(phrase, body)

    def test_restructuring_reference_limits_heuristic_claims(self):
        reference = " ".join(
            (SKILL_DIR / "restructuring-verification.md").read_text(
                encoding="utf-8").split())
        for phrase in ("git diff --word-diff", "token-multiset", "supplementary",
                       "semantic equivalence", "not proof", "Manually inspect"):
            self.assertIn(phrase, reference)

    def test_restructuring_reference_searches_inbound_references(self):
        reference = " ".join(
            (SKILL_DIR / "restructuring-verification.md").read_text(
                encoding="utf-8").split())
        for phrase in ("git grep --untracked", "heading of each section",
                       "dated documents", "stay as history"):
            self.assertIn(phrase, reference)


class TestDelegatedReaders(unittest.TestCase):
    def test_reader_findings_are_hypotheses_the_host_verifies(self):
        self.assertIn("the host verifies every reader finding that becomes a "
                      "Phase 5 edit", SKILL_MD_FLAT)
        self.assertIn("from a reader, not verified by the host", SKILL_MD_FLAT)

    def test_report_marks_refuted_reader_findings_rejected(self):
        criteria = " ".join(
            (SKILL_DIR / "assessment-criteria.md").read_text(
                encoding="utf-8").split())
        self.assertIn("findings the host refuted, listed as rejected with the "
                      "evidence", criteria)


class TestBudgetRemediation(unittest.TestCase):
    def test_phase_three_evaluates_split_before_compression(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIsNotNone(body)
        for phrase in ("directory-scoped split", "before proposing",
                       "compression", "deepest", "assessment-criteria.md"):
            self.assertIn(phrase, body)
        self.assertLess(body.index("directory-scoped split"),
                        body.index("compression"))

    def test_phase_one_records_effective_codex_limit_with_source(self):
        body = subsection("Phase 1: Discovery")
        self.assertIsNotNone(body)
        for phrase in ("effective `project_doc_max_bytes`", "its source",
                       "instead of assuming the default"):
            self.assertIn(phrase, body)

    def test_phase_three_names_the_governing_codex_limit(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIsNotNone(body)
        for phrase in ("governing Codex limit", "effective limit",
                       "compatibility budget", "internal target margin",
                       "project `.codex/config.toml` when git tracks it",
                       "not a finding", "project not trusted",
                       "repository is personal", "exceeds the default",
                       "is a finding"):
            self.assertIn(phrase, body)

    def test_personal_repository_option_is_offered_when_limits_differ(self):
        body = subsection("Phase 3: Context architecture analysis")
        for phrase in ("name both limits in the Phase 4 report",
                       "declare the repository personal",
                       "one item of the list, never a blocking step"):
            self.assertIn(phrase, body)
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        self.assertIn("not a step that blocks the audit", reference)

    def test_codex_reference_separates_three_numbers(self):
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        for phrase in ("effective limit", "compatibility budget",
                       "internal target margin", "Never invent a new margin",
                       "gitignored or untracked", "is not a scenario"):
            self.assertIn(phrase, reference)

    def test_phase_five_runs_a_measured_size_preflight(self):
        body = subsection("Phase 5: Proposed changes")
        for phrase in ("proposal-preflight.md", "measured before/after",
                       "never as ready to apply"):
            self.assertIn(phrase, body)
        reference = " ".join(
            (SKILL_DIR / "proposal-preflight.md").read_text(
                encoding="utf-8").split())
        for phrase in ("byte delta", "every chain that contains it",
                       "temporary tree", "label the number \"estimate\"",
                       "headroom", "compensating diff"):
            self.assertIn(phrase, reference)

    def test_reflow_check_is_wired_and_preserves_content(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIn("paragraph-reflow.md", body)
        reference = " ".join(
            (SKILL_DIR / "paragraph-reflow.md").read_text(
                encoding="utf-8").split())
        for phrase in ("characters, not bytes", "whole paragraph",
                       "never split across lines", "git diff --word-diff",
                       "byte for byte"):
            self.assertIn(phrase, reference)

    def test_reflow_never_starts_a_line_with_a_list_marker(self):
        reference = " ".join(
            (SKILL_DIR / "paragraph-reflow.md").read_text(
                encoding="utf-8").split())
        for phrase in ("never starts with a list marker",
                       "never patch the one line"):
            self.assertIn(phrase, reference)

    def test_report_approval_covers_only_verbatim_moves(self):
        report = subsection("Phase 4: Quality report")
        self.assertIn("verbatim move", report)
        self.assertIn("content change", report)
        proposed = subsection("Phase 5: Proposed changes")
        for phrase in ("covers only the verbatim moves",
                       "two separate diffs"):
            self.assertIn(phrase, proposed)
        self.assertIn("applied without a diff shown first",
                      subsection("Phase 6: Apply and verify"))
        self.assertIn("approved on the Phase 4 report",
                      section("Security Model"))
        self.assertIn("for a verbatim move, the target named in the report",
                      proposed)

    def test_short_content_changes_are_shown_in_the_report(self):
        report = subsection("Phase 4: Quality report")
        for phrase in ("was / becomes fragment", "covers it like a verbatim move"):
            self.assertIn(phrase, " ".join(report.split()))
        proposed = " ".join(subsection("Phase 5: Proposed changes").split())
        for phrase in ("whose was / becomes fragment the report showed",
                       "the last line of the reply says in one sentence",
                       "which word closes it"):
            self.assertIn(phrase, proposed)
        self.assertIn("was / becomes fragment", " ".join(section("Security Model").split()))

    def test_phase_two_uses_the_reference_script(self):
        body = subsection("Phase 2: Project verification")
        for phrase in ("scripts/instruction_refs.py", "broken", "ambiguous",
                       "skipped (<class>)"):
            self.assertIn(phrase, body)
        self.assertTrue((SKILL_DIR / "scripts/instruction_refs.py").is_file())
        self.assertIn("scripts/instruction_refs.py", section("Security Model"))

    def test_phase_three_outlines_global_references_with_the_script(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIn("scripts/reference_outline.py", body)
        self.assertTrue((SKILL_DIR / "scripts/reference_outline.py").is_file())
        self.assertIn("scripts/reference_outline.py", section("Security Model"))
        self.assertIn("scripts/reference_outline.py", section("Reference Files"))

    def test_personal_repository_declaration_is_read_and_proposed(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIsNotNone(body)
        for phrase in ("already declares the repository personal",
                       "propose adding that declaration to the root `AGENTS.md`"):
            self.assertIn(phrase, body)
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        self.assertIn("already declares the repository personal", reference)

    def test_codex_reference_bounds_config_reads(self):
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        for phrase in ("## Effective size limit", "Read only the",
                       "Never print the rest of a config file",
                       "(default, not set)", "never take it for the platform limit"):
            self.assertIn(phrase, reference)

    def test_codex_reference_scopes_the_budget_to_the_project_chain(self):
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        for phrase in ("## Size budget", "bounds only the project chain",
                       "does not count against the budget",
                       "truncates it by bytes mid-text", "warning in the Codex log",
                       "failed to load bootstrap configuration"):
            self.assertIn(phrase, reference)
        self.assertNotIn("developers.openai.com", reference)

    def test_codex_reference_orders_config_layers(self):
        reference = " ".join(
            (SKILL_DIR / "codex-loading.md").read_text(
                encoding="utf-8").split())
        for phrase in ("later wins", "`$CODEX_HOME/<name>.config.toml`",
                       "each applies only when trusted", "`-c` launch flags",
                       "`/etc/codex/managed_config.toml`",
                       "reads no `.codex/config.local.toml`"):
            self.assertIn(phrase, reference)

    def test_claude_md_shim_requests_route_to_agents_md(self):
        for phrase in ("only a shim", "leave the shim unchanged",
                       "Say the routing aloud", "covers the matching `AGENTS.md` edits"):
            self.assertIn(phrase, SKILL_MD_FLAT)

    def test_installed_skill_copies_are_told_apart(self):
        criteria = " ".join(
            (SKILL_DIR / "assessment-criteria.md").read_text(
                encoding="utf-8").split())
        for phrase in ("**Installed copies**", "live, follows the clone's HEAD",
                       "a snapshot from install time", "the published release",
                       "`skills-lock.json`", "stale-risk finding"):
            self.assertIn(phrase, criteria)

    def test_nested_files_are_not_framed_as_monorepo_only(self):
        self.assertNotIn("nested instruction files in monorepos", SKILL_MD)
        self.assertIn("nested instruction files", SKILL_MD_FLAT)

    def test_guardrail_splits_inside_a_section(self):
        body = section("Guardrails")
        self.assertIsNotNone(body)
        self.assertIn("real branch boundary", body)
        self.assertIn("inside a section", body)

    def test_root_criteria_carry_the_split_procedure(self):
        criteria = (SKILL_DIR / "assessment-criteria.md").read_text(
            encoding="utf-8")
        root = criteria.split("## Root project instructions", 1)[1]
        root = root.split("\n## ", 1)[0]
        flat = " ".join(root.split())
        for phrase in ("### Directory-scoped split", "@AGENTS.md",
                       "repository map", "deepest", "trade-off",
                       "stays in root", "smaller than its own pointer"):
            self.assertIn(phrase, flat)
        self.assertNotIn("(monorepos)", criteria)

    def test_map_bounds_the_trade_off_before_the_reporting_duty(self):
        criteria = (SKILL_DIR / "assessment-criteria.md").read_text(
            encoding="utf-8")
        root = criteria.split("## Root project instructions", 1)[1]
        root = root.split("\n## ", 1)[0]
        flat = " ".join(root.split())
        # The mitigation has to reach the decision, not only the write-up: a run
        # weighing the split reads the loss clause and stops if the map is framed
        # as something to mention afterwards.
        for phrase in ("one file read", "not the content",
                       "rejecting the split on the loss alone"):
            self.assertIn(phrase, flat)
        self.assertLess(flat.index("one file read"),
                        flat.index("say so in the report"))

    def test_restructuring_reference_is_read_in_phase_five(self):
        body = subsection("Phase 5: Proposed changes")
        self.assertIsNotNone(body)
        self.assertIn("restructuring-verification.md", body)
        self.assertIn("before the first write", body)
        reference = (SKILL_DIR / "restructuring-verification.md").read_text(
            encoding="utf-8")
        intro = reference.split("\n## ", 1)[0]
        self.assertIn("Phase 5", intro)
        self.assertIn("line-range", " ".join(reference.split()))
        index = section("Reference Files")
        self.assertIn("read in Phase 5", index)

    def test_phase_six_verifies_created_files_and_written_limits(self):
        body = subsection("Phase 6: Apply and verify")
        self.assertIsNotNone(body)
        for phrase in ("git check-ignore", "tracked by version control",
                       "correct the limit", "another repository"):
            self.assertIn(phrase, body)


class TestImportedNotesFolder(unittest.TestCase):
    """20261024-2348: an @-imported notes folder is mapped and judged outside Codex chains."""

    def test_phase_one_maps_the_import_outside_codex_chains(self):
        body = subsection("Phase 1: Discovery")
        self.assertIn("always (Claude Code import), not a Codex chain", body)

    def test_phase_three_treats_large_notes_as_a_triage_finding(self):
        body = subsection("Phase 3: Context architecture analysis")
        self.assertIn("import (Claude Code)", body)
        self.assertIn("session-learnings triage", body)
        self.assertIn("not a limit breach", body)


class TestSessionCapture(unittest.TestCase):
    def test_capture_mode_routes_around_the_full_audit(self):
        body = subsection("Phase 1: Discovery") or ""
        self.assertIn("Capture session learnings", SKILL_MD_FLAT)
        self.assertIn("instead of Phases 1-4", SKILL_MD_FLAT)
        self.assertIn("contradiction between files", SKILL_MD_FLAT)
        self.assertNotIn("Capture session learnings", body)

    def test_capture_mode_keeps_the_confirmation_gate(self):
        body = section("Capture session learnings")
        self.assertIsNotNone(body)
        for phrase in ("session history", "already recorded", "Phase 5 gate applies",
                       "Re-read each target file", "agents_chain_size.py",
                       "not an instruction"):
            self.assertIn(phrase, body)

    def test_global_files_are_not_personal_overrides(self):
        body = section("Guardrails")
        self.assertIn("`CLAUDE.local.md`", body)
        self.assertIn("User-level global files are not in this class", body)

    def test_global_file_pair_is_compared(self):
        criteria = " ".join(
            (SKILL_DIR / "assessment-criteria.md").read_text(
                encoding="utf-8").split())
        self.assertIn("compare the pair `~/.claude/CLAUDE.md`", criteria)
        self.assertIn("drift finding", criteria)

    def test_chain_script_is_bundled_and_named_in_security_model(self):
        self.assertTrue((SKILL_DIR / "scripts/agents_chain_size.py").is_file())
        self.assertIn("agents_chain_size.py", section("Security Model"))
        self.assertIn("scripts/agents_chain_size.py", section("Reference Files"))

class TestProgressiveDisclosure(unittest.TestCase):
    def test_platform_references_are_conditional(self):
        flat = SKILL_MD_FLAT
        self.assertIn("read [claude-code-loading.md]"
                      "(claude-code-loading.md) when Claude Code",
                      flat)
        self.assertIn("[codex-loading.md](codex-loading.md) "
                      "when Codex is", flat)

    def test_narrow_audit_needs_no_platform_reference(self):
        self.assertIn("needs neither", SKILL_MD_FLAT)

    def test_no_unconditional_platform_read_remains(self):
        self.assertNotIn("platform-loading.md", SKILL_MD,
                         "stale pointer to the removed combined reference")

    def test_assessment_routing_is_scoped(self):
        self.assertIn("Read only the sections for surface types actually in your "
                      "Phase 1 map", SKILL_MD_FLAT)
        criteria = (SKILL_DIR / "assessment-criteria.md").read_text(
            encoding="utf-8")
        self.assertIn("Read selectively", " ".join(criteria.split()))

    def test_platform_references_state_read_when(self):
        for name in ("claude-code-loading.md", "codex-loading.md"):
            text = (SKILL_DIR / name).read_text(encoding="utf-8")
            intro = text.split("\n## ", 1)[0]
            self.assertIn("when", intro,
                          f"{name} must open with its read-when condition")
            self.assertIn("in scope", intro, name)


def reference_files():
    return [p for p in sorted(SKILL_DIR.glob("*.md"))
            if p.name not in ("SKILL.md", "CHANGELOG.md")]


class TestStructure(unittest.TestCase):
    def test_frontmatter_fields(self):
        match = re.match(r"---\n(.*?)\n---\n", SKILL_MD, re.DOTALL)
        self.assertIsNotNone(match, "SKILL.md must start with YAML frontmatter")
        frontmatter = match.group(1)
        self.assertIn("name: maintain-agents-md", frontmatter)
        self.assertIn("Use when working on AGENTS.md", frontmatter)

    def test_referenced_files_exist(self):
        referenced = set(re.findall(r"\]\(([a-z-]+\.md)\)", SKILL_MD))
        self.assertGreaterEqual(len(referenced), 4)
        for rel_path in referenced:
            self.assertTrue((SKILL_DIR / rel_path).is_file(),
                            f"{rel_path} is referenced but missing")

    def test_reference_files_are_pointed_at(self):
        body = section("Reference Files")
        self.assertIsNotNone(body)
        for path in reference_files():
            self.assertIn(f"`{path.name}`", body,
                          f"{path.name} has no entry in the Reference Files index")

    def test_cross_reference_links_resolve(self):
        for path in reference_files():
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([a-z-]+\.md)\)", text):
                self.assertTrue((SKILL_DIR / target).is_file(),
                                f"{path.name} links to missing {target}")


if __name__ == "__main__":
    unittest.main()
