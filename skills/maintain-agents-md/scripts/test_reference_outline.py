"""Tests for reference_outline.py; run standalone with `python test_reference_outline.py`."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_outline as ro  # noqa: E402


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ro.main(argv)
    return code, out.getvalue(), err.getvalue()


class ReferenceOutlineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_prints_size_headings_and_first_lines(self):
        text = ("# Title\n\nFirst paragraph line\ncontinues here.\n\n## Rules\n\n"
                "1. Numbered rule\n   continuation\n   - nested item\n2. Second rule\n"
                "- Bullet rule\n\nTail paragraph.\n")
        path = self.write("a.md", text)
        code, out, err = run([path])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(out.splitlines(), [
            f"== {path} ({len(text.encode())} bytes)",
            "# Title",
            "  First paragraph line",
            "## Rules",
            "  1. Numbered rule",
            "  2. Second rule",
            "  - Bullet rule",
            "  Tail paragraph.",
        ])

    def test_paragraph_right_under_a_heading_is_listed(self):
        path = self.write("d.md", "# H\nDirect paragraph\ncontinues\n\n## S\n- item\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# H", "  Direct paragraph", "## S", "  - item"])

    def test_paragraph_after_a_closing_fence_and_longer_fences(self):
        path = self.write("e.md", "# H\n````\n```\n# inside\n````\nAfter fence\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# H", "  After fence"])

    def test_a_fence_line_with_text_does_not_close_the_fence(self):
        path = self.write("f.md", "# H\n```\n```text\n# inside\n```\n- after\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# H", "  - after"])

    def test_thematic_breaks_are_no_items_and_indented_headings_count(self):
        path = self.write("g.md", "# H\n\n* * *\n\n   ## Indented\n- item\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# H", "## Indented", "  - item"])

    def test_leading_rule_without_yaml_is_no_front_matter(self):
        path = self.write("h.md", "---\n# Real heading\n- real item\n---\n# Next\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# Real heading", "  - real item", "# Next"])

    def test_a_rule_followed_by_prose_with_a_colon_is_no_front_matter(self):
        path = self.write("i.md", "---\nNote: read this first.\n\nSome prose here.\n---\n# Next\n")
        _, out, _ = run([path])
        self.assertIn("  Note: read this first.", out.splitlines())

    def test_skips_fences_and_front_matter(self):
        path = self.write("b.md", "---\nname: x\n---\n# H\n\n```\n# not a heading\n- not an item\n```\n\n- real\n")
        _, out, _ = run([path])
        self.assertEqual(out.splitlines()[1:], ["# H", "  - real"])

    def test_long_line_is_cut(self):
        path = self.write("c.md", "- " + "word " * 60 + "\n")
        _, out, _ = run([path])
        line = out.splitlines()[1]
        self.assertTrue(line.endswith("..."))
        self.assertLessEqual(len(line), 2 + 2 + ro.LIMIT)

    def test_missing_path_and_directory_fail_without_reading(self):
        code, out, err = run([str(self.root / "none.md"), str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err.count("not a regular file"), 2)

    def test_no_arguments_is_usage_error(self):
        code, _, err = run([])
        self.assertEqual(code, 2)
        self.assertIn("usage", err)

    def test_reads_nothing_beyond_the_arguments(self):
        path = self.write("d.md", "# H\n\nSee other.md for more.\n")
        self.write("other.md", "# Other\n")
        _, out, _ = run([path])
        self.assertNotIn("Other", out)

    def test_script_has_no_network_or_write_calls(self):
        source = (Path(ro.__file__)).read_text(encoding="utf-8")
        for banned in ("import socket", "urllib", "requests", "subprocess", "write_text", "write_bytes",
                       "open("):
            self.assertNotIn(banned, source)


if __name__ == "__main__":
    unittest.main()
