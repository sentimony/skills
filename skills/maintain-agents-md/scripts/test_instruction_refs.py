"""Tests for instruction_refs.py; run standalone with `python test_instruction_refs.py`."""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import instruction_refs as ir  # noqa: E402


def write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = ir.main(argv)
    return code, out.getvalue()


class InstructionRefsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def agents(self, text, where="AGENTS.md"):
        write(self.root / where, text)
        return run([str(self.root)])

    def test_existing_path_is_ok_and_missing_is_broken(self):
        write(self.root / "docs" / "a.md")
        code, out = self.agents("See `docs/a.md` and `docs/missing.md`.\n")
        self.assertEqual(code, 1)
        self.assertIn("broken AGENTS.md:1  `docs/missing.md`", out)
        self.assertNotIn("docs/a.md`  -", out)
        self.assertIn("ok 1", out)

    def test_path_resolves_relative_to_instruction_folder(self):
        write(self.root / "pkg" / "notes.md")
        write(self.root / "pkg" / "AGENTS.md", "Read `notes.md`.\n")
        code, out = run([str(self.root)])
        self.assertEqual(code, 0, out)

    def test_bare_name_found_deeper_is_ok_by_suffix(self):
        write(self.root / "src" / "deep" / "teamModes.ts")
        code, out = self.agents("Edit `teamModes.ts`.\n")
        self.assertEqual(code, 0, out)

    def test_several_suffix_matches_are_ambiguous_not_broken(self):
        write(self.root / "a" / "setup.sh")
        write(self.root / "b" / "setup.sh")
        code, out = self.agents("Run `setup.sh`.\n")
        self.assertEqual(code, 0)
        self.assertIn("ambiguous AGENTS.md:1", out)

    def test_route_is_skipped_not_broken(self):
        code, out = self.agents("Open `/login` and `/exports/issues`.\n")
        self.assertEqual(code, 0)
        self.assertIn("skipped (route) 2", out)

    def test_external_repo_url_home_and_pattern_are_skipped(self):
        code, out = self.agents(
            "`io/exports` `https://x.dev/a.md` `~/.codex/AGENTS.md` "
            "`data/*.json` `docs/<name>.md` `git@host:o/r.git`\n")
        self.assertEqual(code, 0, out)
        for kind in ("repo slug", "url", "home", "pattern"):
            self.assertIn("skipped (%s)" % kind, out)

    def test_repo_slug_and_action_are_skipped_but_real_paths_are_checked(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents(
            "`ihororlovskyi/claude-statusline` `codecov/codecov-action@v5` "
            "`owner/action@feature/test` "
            "`docs/x.md` `docs/gone.md`\n")
        self.assertEqual(code, 1, out)
        self.assertIn("skipped (repo slug) 1", out)
        self.assertIn("skipped (action) 2", out)
        self.assertIn("broken AGENTS.md:1  `docs/gone.md`", out)
        self.assertNotIn("`docs/x.md`  -", out)

    def test_a_dotted_slug_without_a_local_dir_is_ambiguous_not_broken(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents("`vercel/next.js` `docs/gone.md`\n")
        self.assertEqual(code, 1, out)
        self.assertIn("ambiguous AGENTS.md:1  `vercel/next.js`  - repo slug or missing file", out)
        self.assertIn("broken AGENTS.md:1  `docs/gone.md`", out)
        code, out = self.agents("`vercel/next.js`\n")
        self.assertEqual(code, 0, out)
        (self.root / "notes").mkdir()
        code, out = self.agents("`notes/gone.md`\n")
        self.assertEqual(code, 1, out)
        self.assertIn("broken AGENTS.md:1  `notes/gone.md`", out)

    def test_gitignored_and_generated_dirs_are_skipped(self):
        write(self.root / ".gitignore", ".auth/\n")
        code, out = self.agents("Uses `.auth/state.json` and `coverage/index.html`.\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (gitignored) 1", out)
        self.assertIn("skipped (generated) 1", out)

    def test_package_script_checked_against_nearest_package_json(self):
        write(self.root / "package.json", json.dumps({"scripts": {"build": "x"}}))
        code, out = self.agents("Run `pnpm run build`, then `npm run lint`.\n")
        self.assertEqual(code, 1)
        self.assertIn("no script 'lint'", out)
        self.assertNotIn("'build'", out)

    def test_nested_instruction_uses_nested_package_json(self):
        write(self.root / "package.json", json.dumps({"scripts": {"root": "x"}}))
        write(self.root / "app" / "package.json", json.dumps({"scripts": {"dev": "x"}}))
        write(self.root / "app" / "AGENTS.md", "`yarn run dev` and `yarn run gone`\n")
        code, out = run([str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("no script 'gone' in app/package.json", out)
        self.assertNotIn("'dev'", out)

    def test_script_defined_only_in_an_outer_package_json_is_ok(self):
        write(self.root / "package.json", json.dumps({"scripts": {"root": "x"}}))
        write(self.root / "app" / "package.json", json.dumps({"scripts": {"dev": "x"}}))
        write(self.root / "app" / "AGENTS.md", "`pnpm run root`\n")
        code, out = run([str(self.root)])
        self.assertEqual(code, 0, out)

    def test_workspace_filter_is_skipped(self):
        code, out = self.agents("`pnpm --filter web run dev`\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (workspace filter) 1", out)

    def test_make_target_checked_against_makefile(self):
        write(self.root / "Makefile", ".PHONY: test\ntest:\n\techo\n")
        code, out = self.agents("`make test` and `make deploy`\n")
        self.assertEqual(code, 1)
        self.assertIn("no target 'deploy'", out)
        self.assertNotIn("'test'", out)

    def test_make_target_with_include_is_skipped(self):
        write(self.root / "Makefile", "include rules.mk\ntest:\n\techo\n")
        code, out = self.agents("`make deploy`\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (included makefile) 1", out)

    def test_fenced_command_lines_are_checked_but_fenced_paths_are_not(self):
        write(self.root / "package.json", json.dumps({"scripts": {}}))
        code, out = self.agents("```bash\npnpm run nope\ncat docs/missing.md\n```\n")
        self.assertEqual(code, 1)
        self.assertIn("broken AGENTS.md:2", out)
        self.assertNotIn("missing.md", out)

    def test_exclude_prunes_tree_and_exit_codes(self):
        # `docs/` exists, so the missing file is `broken`, not a possible repo slug.
        write(self.root / "docs" / "x.md")
        write(self.root / "fixtures" / "AGENTS.md", "`docs/missing.md`\n")
        self.assertEqual(run([str(self.root)])[0], 1)
        self.assertEqual(run([str(self.root), "--exclude", "fixtures"])[0], 0)
        self.assertEqual(run([str(self.root / "absent")])[0], 2)

    def test_import_line_resolves(self):
        write(self.root / "AGENTS.md", "x\n")
        write(self.root / "CLAUDE.md", "`@AGENTS.md`\n")
        code, out = run([str(self.root)])
        self.assertEqual(code, 0, out)

    def clone(self, owner="o", repo="r", files=()):
        write(self.root / ".gitignore", "repositories/\n")
        base = self.root / "repositories" / owner / repo
        for name in files:
            write(base / name)
        return "repositories/%s/%s" % (owner, repo)

    def test_path_inside_clone_named_in_same_item_is_ok(self):
        clone = self.clone(files=["CONTRIBUTING.md", ".codex-plugin/plugin.json"])
        code, out = self.agents(
            "- `%s` - the clone. Read its `CONTRIBUTING.md`\n  and `.codex-plugin/plugin.json`.\n"
            "- Other item.\n" % clone)
        self.assertEqual(code, 0, out)
        self.assertNotIn("broken", out)

    def test_missing_path_in_named_clone_is_broken_in_clone(self):
        clone = self.clone(files=["CONTRIBUTING.md"])
        code, out = self.agents("- `%s`: see `nope.md`.\n" % clone)
        self.assertEqual(code, 1)
        self.assertIn("broken AGENTS.md:1  `nope.md`", out)
        self.assertIn("in %s" % clone, out)

    def test_clone_named_in_other_item_does_not_apply(self):
        clone = self.clone(files=["CONTRIBUTING.md"])
        code, out = self.agents("- `%s` is a clone.\n- Read `CONTRIBUTING.md`.\n" % clone)
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (external repo: %s)" % clone, out)

    def test_path_found_in_exactly_one_unnamed_clone_is_skipped(self):
        clone = self.clone(files=["data/teammates.json"])
        self.clone(owner="o", repo="other", files=["x.md"])
        code, out = self.agents("Uses `data/teammates.json`.\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (external repo: %s) 1" % clone, out)

    def test_path_found_in_two_unnamed_clones_stays_broken(self):
        self.clone(files=["docs/same.md"])
        self.clone(repo="two", files=["docs/same.md"])
        code, out = self.agents("Uses `docs/same.md`.\n")
        self.assertEqual(code, 1)

    def test_script_found_in_named_clone_is_ok_and_says_where(self):
        clone = self.clone(files=["x.md"])
        write(self.root / clone / "package.json", json.dumps({"scripts": {"dev": "x"}}))
        write(self.root / clone / "Makefile", "build:\n\techo\n")
        code, out = self.agents("- `%s`: run `npm run dev`, `make build` and `npm run gone`.\n" % clone)
        self.assertEqual(code, 1, out)
        self.assertIn("ok AGENTS.md:1  `npm run dev`  - found in %s" % clone, out)
        self.assertIn("ok AGENTS.md:1  `make build`  - found in %s" % clone, out)
        self.assertIn("broken AGENTS.md:1  `npm run gone`", out)
        code, out = self.agents("- Run `npm run dev`.\n")
        self.assertEqual(code, 1, out)

    def test_symlinked_sibling_clone_resolves_paths_of_the_clone(self):
        real = Path(self.tmp.name + "-clone")
        write(real / "CONTRIBUTING.md")
        subprocess.run(["git", "-C", str(real), "init", "-q"], check=True)
        try:
            write(self.root / "repositories" / "o" / "r" / "AGENTS.md", "Read `CONTRIBUTING.md`.\n")
            (self.root / "repositories" / "o" / "r" / "repo").symlink_to(real)
            write(self.root / ".gitignore", "repositories/*/*/repo\n")
            code, out = run([str(self.root)])
            self.assertEqual(code, 0, out)
            self.assertNotIn("broken", out)
        finally:
            import shutil
            shutil.rmtree(real, ignore_errors=True)

    def test_subdirectory_named_after_its_parent_in_the_same_item(self):
        (self.root / "repositories" / "io-upstars").mkdir(parents=True)
        write(self.root / ".gitignore", "repositories/\n")
        code, out = self.agents(
            "- `repositories/` groups clones: `io-upstars/` and `gone-dir/`.\n- `io-upstars/`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("broken AGENTS.md:1  `gone-dir/`", out)
        self.assertIn("broken AGENTS.md:2  `io-upstars/`", out)
        self.assertNotIn("AGENTS.md:1  `io-upstars/`", out)

    def test_negated_mention_is_skipped_not_broken(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents(
            "Release without tags and `skills.sh.json`.\nThe `plugin.json` does not exist.\n"
            "Тек `gone/` немає.\nRead `docs/real-gone.md`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("skipped (negated) 3", out)
        self.assertIn("broken AGENTS.md:4  `docs/real-gone.md`", out)

    def test_a_prohibition_is_not_a_denied_mention(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents("Never edit `docs/gen.ts`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("broken AGENTS.md:1  `docs/gen.ts`", out)

    def test_absolute_directory_span_is_no_earlier_directory(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents("Under `/etc` read `passwd` and `docs/gone.md`.\n")
        self.assertNotIn("ok AGENTS.md:1  `passwd`", out)

    def test_package_json_that_is_no_object_is_a_parse_failure(self):
        write(self.root / "package.json", "[]")
        code, out = self.agents("Run `pnpm run build`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("cannot parse package.json", out)

    def test_tracked_but_deleted_linked_file_does_not_crash(self):
        write(self.root / "docs" / "gone.md", "Read `docs/other.md`.\n")
        subprocess.run(["git", "-C", str(self.root), "add", "docs/gone.md"], check=True)
        (self.root / "docs" / "gone.md").unlink()
        code, out = self.agents("Read `docs/gone.md`.\n")
        self.assertIn(code, (0, 1))
        self.assertNotIn("Traceback", out)

    def test_make_with_another_directory_or_file_is_not_checked(self):
        write(self.root / "Makefile", "build:\n\ttrue\n")
        code, out = self.agents("Run `make -C web deploy` and `make -f other.mk x`.\n")
        self.assertEqual(code, 0, out)
        self.assertNotIn("broken", out)

    def test_template_hit_on_a_deleted_tracked_file_does_not_crash(self):
        write(self.root / "docs" / "a" / "x.md", "text\n")
        write(self.root / "docs" / "b" / "x.md", "text\n")
        subprocess.run(["git", "-C", str(self.root), "add", "docs"], check=True)
        (self.root / "docs" / "b" / "x.md").unlink()
        code, out = self.agents("Read `docs/<name>/x.md`.\n")
        self.assertNotIn("Traceback", out)

    def test_host_slash_commands_are_no_missing_skills(self):
        write(self.root / ".claude" / "skills" / "real" / "SKILL.md", "---\nname: real\n---\n")
        code, out = self.agents("Use the `/compact` slash command and the `/ghost` slash command.\n")
        self.assertNotIn("missing skill AGENTS.md:1  `/compact`", out)
        self.assertIn("/ghost", out)

    def test_make_option_values_that_are_numbers_are_no_targets(self):
        write(self.root / "Makefile", "test:\n\ttrue\n")
        code, out = self.agents("Run `make -j 4 test`.\n")
        self.assertEqual(code, 0, out)

    def test_ukrainian_absent_word_before_the_span_is_negated(self):
        write(self.root / "docs" / "x.md")
        code, out = self.agents("Файл відсутній `docs/gone.md`.\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped (negated) 1", out)

    def test_linked_markdown_is_scanned_and_marked(self):
        write(self.root / "docs" / "guide.md", "Run `pnpm run gone` and read `docs/nope.md`.\n")
        write(self.root / "docs" / "a" / "x.md", "See `docs/a/missing.md`.\n")
        write(self.root / "docs" / "deep.md", "`docs/deeper.md`\n")
        write(self.root / "docs" / "deeper.md", "`docs/never.md`\n")
        write(self.root / "package.json", json.dumps({"scripts": {}}))
        code, out = self.agents(
            "Read `docs/guide.md`, `docs/<name>/x.md` and `docs/deep.md`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("broken docs/guide.md:1  `docs/nope.md`  - no such path  [linked]", out)
        self.assertIn("broken docs/a/x.md:1  `docs/a/missing.md`", out)
        self.assertIn("linked: docs/guide.md (from AGENTS.md)", out)
        self.assertIn("linked: 3 file(s)", out)
        self.assertNotIn("never.md", out)
        code, out = run([str(self.root), "--no-linked"])
        self.assertEqual(code, 0, out)
        self.assertNotIn("linked", out)

    def test_exclude_also_removes_suffix_matches(self):
        write(self.root / "a" / "setup.sh")
        write(self.root / "docs" / "evals" / "fx" / "setup.sh")
        code, out = self.agents("Run `setup.sh`.\n")
        self.assertIn("ambiguous AGENTS.md:1", out)
        write(self.root / "AGENTS.md", "Run `setup.sh`.\n")
        code, out = run([str(self.root), "--exclude", "docs/evals"])
        self.assertEqual(code, 0, out)
        self.assertNotIn("ambiguous", out)

    def test_doc_under_repositories_owner_repo_searches_that_clone(self):
        write(self.root / ".gitignore", "/repositories/\n")
        write(self.root / "repositories" / "o" / "r" / "scripts" / "check.py")
        write(self.root / "docs" / "repositories" / "o" / "r" / "README.md",
              "Uses `scripts/check.py` and `scripts/gone.py`.\n")
        code, out = self.agents("Read `docs/repositories/o/r/README.md`.\n")
        self.assertEqual(code, 1, out)
        self.assertIn("no such path in repositories/o/r", out)
        self.assertIn("docs/repositories/o/r/README.md:1  `scripts/gone.py`", out)
        self.assertNotIn("scripts/check.py", out)

    def test_gitignored_instruction_files_are_skipped_unless_asked(self):
        write(self.root / ".gitignore", "notes/\n")
        write(self.root / "gone" / "y.md")
        write(self.root / "notes" / "archive" / "AGENTS.md", "See `gone/x.md`.\n")
        code, out = self.agents("Plain text.\n")
        self.assertEqual(code, 0, out)
        self.assertIn("skipped: ignored 1 file(s)", out)
        code, out = run([str(self.root), "--include-ignored"])
        self.assertEqual(code, 1, out)
        self.assertNotIn("skipped: ignored", out)

    def test_linked_doc_in_exclude_is_not_scanned(self):
        write(self.root / "docs" / "history.md", "Old `docs/gone.md`.\n")
        write(self.root / "AGENTS.md", "History in `docs/history.md`.\n")
        code, out = run([str(self.root), "--exclude", "docs/history.md"])
        self.assertEqual(code, 0, out)
        self.assertNotIn("gone.md", out)

    def test_missing_skill_name_is_reported_and_installed_one_is_ok(self):
        (self.root / ".claude" / "skills" / "tdd").mkdir(parents=True)
        code, out = self.agents(
            "Use the skill `tdd` and the skill `ghost`.\nСкіл `ghost-ua` потрібен.\n"
            "Slash `/ghost-two` is a skill.\nOpen `/login`.\n"
            "Without the skill `ghost-three`.\nRun `pnpm` for `ghost-four`.\n")
        self.assertEqual(code, 0, out)
        self.assertIn("missing skill AGENTS.md:1  `ghost`", out)
        self.assertIn("missing skill AGENTS.md:2  `ghost-ua`", out)
        self.assertIn("missing skill AGENTS.md:3  `/ghost-two`", out)
        self.assertIn("missing skill 3", out)
        self.assertNotIn("`tdd`", out)
        self.assertIn("skipped (negated) AGENTS.md:5  `ghost-three`", out)
        self.assertNotIn("ghost-four", out)
        self.assertIn("skipped (route) 1", out)

    def test_skill_check_needs_skill_dirs_or_skill_sources(self):
        code, out = self.agents("Use the skill `ghost`.\n")
        self.assertNotIn("missing skill", out)
        write(self.root / "skills" / "foo" / "SKILL.md")
        code, out = self.agents("Use the skill `foo` and the skill `bar`.\n")
        self.assertIn("missing skill AGENTS.md:1  `bar`", out)
        self.assertNotIn("`foo`", out)

    def test_reads_only(self):
        write(self.root / "AGENTS.md", "`a/b.md`\n")
        before = sorted(p.as_posix() for p in self.root.rglob("*") if ".git/" not in p.as_posix())
        run([str(self.root)])
        after = sorted(p.as_posix() for p in self.root.rglob("*") if ".git/" not in p.as_posix())
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
