"""Contract v1 fixtures stay in memory; failures report case IDs only."""
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import contract_v1 as contract
import safe_diff


class SafeDiffTests(unittest.TestCase):
    def test_contract_and_controls(self):
        contract.self_test()
        for case, text, _, value in contract.cases():
            with self.subTest(case=case):
                lines, _ = safe_diff.clean_lines(text.encode())
                self.assertFalse(contract.leaks("\n".join(lines), value), case)
        for case, text in contract.CONTROLS:
            with self.subTest(case=case):
                lines, _ = safe_diff.clean_lines(text.encode())
                self.assertEqual("\n".join(lines), text, case)
        case, text, value = contract.cut_case(80)
        lines, _ = safe_diff.clean_lines(text.encode())
        self.assertFalse(contract.leaks("\n".join(lines)[:80], value), case)

    def test_mixed_diff_channels_and_binary(self):
        for case, secret, _, value in contract.cases():
            with self.subTest(case=case):
                before = ("return False\n" + secret + "\n").encode()
                after = ("return True\n" + secret + "\n").encode()
                # Include a secret on both sides as an actual change.
                before = before.replace(b"return False", b"return False\n" + secret.encode())
                after = after.replace(b"return True", b"return True\n" + secret.encode() + b" x")

                def fake_git(*args):
                    if args[:2] == ("rev-parse", "--show-prefix"):
                        return b"\n"
                    if args[:2] == ("rev-parse", "--verify"):
                        return (b"b" if args[-1].startswith("base") else b"a") * 40 + b"\n"
                    if args[:2] == ("ls-files", "--stage"):
                        return b"100644 " + (b"d" if args[-1] == "deleted.bin" else b"f" if args[-1] == "plain.txt" else b"c") * 40 + b" 0\tfile\0" if "--" in args else b"index"
                    if args[0] == "ls-tree":
                        kind = b"d" if args[-1] == "deleted.bin" else b"f" if args[-1] == "plain.txt" and args[2].startswith("a") else b"e" if args[-1] == "plain.txt" else b"a" if args[2].startswith("a") else b"b"
                        return b"100644 blob " + kind * 40 + b"\tfile\0"
                    if args[:2] == ("ls-files", "--others"):
                        return b"new.txt\0binary.dat\0"
                    if args[:2] == ("ls-files", "-v"):
                        return b""
                    if args[0] == "diff":
                        return b"M\0mixed.txt\0M\0plain.txt\0D\0deleted.txt\0D\0deleted.bin\0"
                    if args[0] == "check-attr":
                        return b"file\0" + args[-3].encode() + b"\0unspecified\0"
                    if args[0] == "cat-file":
                        if args[-1].startswith("d"):
                            blob = b"\0" + secret.encode()
                        elif args[-1].startswith("e"):
                            blob = b"return False\n"
                        elif args[-1].startswith("f"):
                            blob = b"return True\n"
                        else:
                            blob = after if args[-1].startswith(("a", "c")) else before
                        return str(len(blob)).encode() if args[1] == "-s" else blob
                    raise AssertionError("unexpected command")

                def fake_worktree(path):
                    if path == "plain.txt":
                        return b"return False\n"
                    return b"\0" + secret.encode() if path == "binary.dat" else before

                out = io.StringIO()
                with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "worktree_data", side_effect=fake_worktree), patch.object(sys, "argv", ["safe_diff", "--base", "base", "--untracked", "new.txt", "--untracked", "binary.dat"]), contextlib.redirect_stdout(out):
                    result = safe_diff.main()
                payload = out.getvalue()
                self.assertFalse(contract.leaks(payload, value), case)
                parsed = json.loads(payload)
                self.assertTrue(parsed["findings"])
                self.assertTrue(all("text" not in item for item in parsed["findings"]))
                self.assertEqual(result, 1)
                self.assertTrue(any(g["reason"] == "binary or unsupported encoding" for g in parsed["gaps"]))
                self.assertTrue(any(g["path"] == "deleted.bin" for g in parsed["gaps"]))
                self.assertTrue(any(r["path"] == "deleted.txt" and r["side"] == "-" and r["type"] in ("sensitive", "withheld") for r in parsed["diff"]))
                self.assertTrue(any(r["text"] == "return False" and r["side"] == "-" for r in parsed["diff"]))
                self.assertTrue(any(r["text"] == "return True" and r["side"] == "+" for r in parsed["diff"]))
                self.assertTrue({r["channel"] for r in parsed["diff"]} == {"base..HEAD", "staged", "unstaged", "untracked"}, case)

    def test_filter_failure_does_not_emit_partial_output(self):
        with patch.object(safe_diff, "git", side_effect=RuntimeError("private data")), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(RuntimeError):
                safe_diff.main()
            self.assertEqual(out.getvalue(), "")

    def test_ambiguous_multiline_credentials_are_withheld(self):
        value = contract.gen("ambiguous", contract.ALNUM, 43)
        for marker in ("password: |", "password: >-", "PASSWORD = (", 'password = """',
                       "export TOKEN=\\", 'API_PASS="partial', '"db_pass":'):
            with self.subTest(marker=marker):
                lines, gap = safe_diff.clean_lines((marker + "\n" + value).encode())
                self.assertTrue(gap)
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_git_line_numbers_use_newlines(self):
        lines, _ = safe_diff.clean_lines(b"first\x0ccontinued\nsecond\n")
        self.assertEqual(len(lines), 2)

    def test_input_limits_are_bounded(self):
        self.assertFalse(safe_diff.over_limit(b"short\n"))
        self.assertTrue(safe_diff.over_limit(b"x" * (safe_diff.MAX_BYTES + 1)))
        self.assertTrue(safe_diff.over_limit(b"x\n" * (safe_diff.MAX_LINES + 1)))

    def test_indented_assignment_can_be_a_credential_continuation(self):
        value = contract.gen("indent-continuation", contract.ALNUM, 43)
        for indent in ("    ", "\t", "\v"):
            with self.subTest(indent=repr(indent)):
                lines, gaps = safe_diff.clean_lines(("password=first\n" + indent + "data=" + value + "\n").encode())
                self.assertTrue(gaps)
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_indented_statement_after_assignment_is_ambiguous(self):
        lines, gaps = safe_diff.clean_lines(b"PASSWORD=null\n    return False\n")
        self.assertEqual(gaps, [(1, 2)])
        self.assertEqual(lines, ["<redacted>", "<redacted>"])

    def test_identity_guidance_keeps_sensitive_digests_out_of_reports(self):
        doc = Path(__file__).resolve().parent.parent / "evidence-provenance.md"
        text = doc.read_text()
        compact = " ".join(text.split())
        self.assertIn("Do not print or record a digest of raw sensitive or ambiguous content", compact)
        self.assertIn("a hidden fingerprint does not prove stability", compact)
        self.assertFalse(any("git diff" in line and ("shasum" in line or "sha256sum" in line)
                             for line in text.splitlines()))

    def test_ambiguous_blocks_are_quarantined_and_other_files_remain_visible(self):
        value = contract.gen("bounded", contract.ALNUM, 43)
        for opening, closing in (("token = `", "`"), ('password = b"""', '"""'),
                                 ("password = <<~EOS", "EOS"), ("password: |", "next: ok")):
            with self.subTest(opening=opening):
                text = opening + "\n  " + value + "\n" + closing + "\nreturn False\n"
                lines, gap = safe_diff.clean_lines(text.encode())
                self.assertTrue(gap)
                self.assertFalse(contract.leaks("\n".join(lines), value))
                self.assertTrue(all(line == "<redacted>" for line in lines))
                self.assertEqual(safe_diff.clean_lines(b"return False\n")[0], ["return False"])
        lines, gap = safe_diff.clean_lines(('"client_secret":\n  "' + value + '",\nreturn False\n').encode())
        self.assertTrue(gap)
        self.assertFalse(contract.leaks("\n".join(lines), value))
        self.assertTrue(all(line == "<redacted>" for line in lines))
        self.assertEqual(safe_diff.clean_lines(b"return False\n")[0], ["return False"])

    def test_unknown_multiline_form_is_withheld(self):
        value = contract.gen("unknown", contract.ALNUM, 43)
        lines, gap = safe_diff.clean_lines(("password = textwrap.dedent(\n" + value + "\n").encode())
        self.assertTrue(gap)
        self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_continuations_are_withheld(self):
        value = contract.gen("continuation", contract.ALNUM, 43)
        forms = [
            'password = "aa"\n  + "' + value + '"',
            '--token\n' + value,
            'client(password="aa"\n "' + value + '")',
            'password: first\n  ' + value,
        ]
        for index, text in enumerate(forms):
            with self.subTest(index=index):
                lines, gap = safe_diff.clean_lines(text.encode())
                self.assertTrue(gap)
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_simple_independent_lines_remain_visible(self):
        value = contract.gen("simple", contract.ALNUM, 43)
        lines, gaps = safe_diff.clean_lines(("API_TOKEN=" + value + "\nreturn False\n").encode())
        self.assertFalse(gaps)
        self.assertFalse(contract.leaks("\n".join(lines), value))
        self.assertTrue(lines[-1] == "return False", "simple-independent")

    def test_ordinary_prose_does_not_trigger_credential_format(self):
        text = "Tests pass, and all expected cases run.\nThe keyboard and tokenizer remain usable.\ngit push -u origin HEAD\nhttp://localhost:5173\nA bearer token identifies a caller.\nUse a bearer token.\nThis ordinary defect remains visible.\n"
        lines, gaps = safe_diff.clean_lines(text.encode())
        self.assertFalse(gaps)
        self.assertEqual("\n".join(lines), text.rstrip("\n"))

    def test_uri_hint_on_long_runs_and_punctuated_prefixes(self):
        for prefix in (b"a.", b"a-"):
            run = prefix * (safe_diff.MAX_LINE_BYTES // 2)
            hints = []
            safe_diff.clean_lines(run, hints_out=hints)
            self.assertEqual(hints, [False])
        for scheme in (b"https", b"git+ssh", b"-https", b"1.foo", b"1+ssh"):
            with self.subTest(scheme=scheme):
                hints = []
                safe_diff.clean_lines(scheme + b"://user:example", hints_out=hints)
                self.assertEqual(hints, [True])

    def test_broken_field_expressions_are_withheld(self):
        value = contract.gen("broken-field", contract.ALNUM, 43)
        forms = ["obj.password\n= \"" + value + "\"", "config[\"password\"]\n= \"" + value + "\"",
                 "password \\\n= \"" + value + "\"", "password // note\n= \"" + value + "\"",
                 "// password is\n// " + value]
        for index, source in enumerate(forms):
            with self.subTest(index=index):
                lines, gaps = safe_diff.clean_lines(source.encode())
                self.assertTrue(gaps)
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_recognized_redactor_forms_never_escape(self):
        value = contract.gen("redactor-forms", contract.ALNUM, 43)
        forms = ["APIKEY=" + value, "SECRETKEY=" + value, "AUTHTOKEN=" + value,
                 "dbpassword: " + value, '{"pass": "' + value + '"}',
                 '{"key": "' + value + '"}', 'config.key = "' + value + '"',
                 '- pwd: "' + value + '"', '--passwd ' + value,
                 'https://example.test/?x=1&amp;sig=' + value, 'Bearer token=' + value]
        for index, text in enumerate(forms):
            with self.subTest(index=index):
                lines, _ = safe_diff.clean_lines(text.encode())
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_simple_mask_preserves_context_and_omitted_line_is_a_gap(self):
        value = contract.gen("mask-context", contract.ALNUM, 43)
        lines, gaps = safe_diff.clean_lines(("API_TOKEN=" + value).encode())
        self.assertTrue(lines == ["API_TOKEN=<redacted>"], "mask-context")
        self.assertFalse(gaps)
        lines, gaps = safe_diff.clean_lines(("Authorization: Bearer " + value).encode())
        self.assertTrue(lines == ["<redacted>"], "mask-header")
        self.assertTrue(gaps == [(1, 1)], "mask-header-gap")
        self.assertFalse(contract.leaks("\n".join(lines), value))
        lines, gaps = safe_diff.clean_lines(("# password is\n# " + value + "\nreturn False\n").encode())
        self.assertTrue(gaps == [(1, 3)], "multiline-comment-gap")
        self.assertFalse(contract.leaks("\n".join(lines), value))
        lines, gaps = safe_diff.clean_lines(("# password " + value).encode())
        self.assertTrue(gaps == [(1, 1)], "comment-gap")
        self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_a_mask_regression_does_not_log_synthetic_value(self):
        value = contract.gen("mask-context", contract.ALNUM, 43)
        output = io.StringIO()
        case = SafeDiffTests("test_simple_mask_preserves_context_and_omitted_line_is_a_gap")
        with patch.object(safe_diff, "clean_lines", return_value=(["API_TOKEN=" + value], [])):
            result = unittest.TextTestRunner(stream=output).run(case)
        self.assertFalse(result.wasSuccessful())
        self.assertFalse(contract.leaks(output.getvalue(), value))

    def test_same_file_diff_preserves_independent_defect(self):
        old_value = contract.gen("old-simple", contract.ALNUM, 43)
        new_value = contract.gen("new-simple", contract.ALNUM, 43)
        before = ("API_TOKEN=" + old_value + "\nif password:\n    return False\n").encode()
        after = ("API_TOKEN=" + new_value + "\nif password:\n    return True\n").encode()
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if args == ("--cached",) else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", side_effect=lambda ref, path: after if ref == ":" else before), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        payload = out.getvalue()
        self.assertFalse(contract.leaks(payload, old_value))
        self.assertFalse(contract.leaks(payload, new_value))
        lines = json.loads(payload)["diff"]
        self.assertTrue(any(g["reason"] == "sensitive fingerprint withheld" for g in json.loads(payload)["gaps"]))
        self.assertIsNone(json.loads(payload)["index_sha256"])
        self.assertTrue(all(item[2:] == [None, None] for item in json.loads(payload)["fingerprints"]))
        self.assertTrue(any(row["text"] == "    return False" and row["side"] == "-" for row in lines))
        self.assertTrue(any(row["text"] == "    return True" and row["side"] == "+" for row in lines))

    def test_ambiguous_authorization_and_continuations_isolate_file(self):
        value = contract.gen("quoted-auth", contract.ALNUM, 43)
        encoded = base64.b64encode(("user:" + value).encode()).decode()
        forms = [
            '"Authorization":\n"Basic ' + encoded + '"\nreturn False',
            '"Authorization": (\n"Basic ' + encoded + '")\nreturn False',
            'client(password=\n"first"\n"' + value + '")\nreturn False',
            'token = `\nfirst\n`\n+ "' + value + '"\nreturn False',
            'password = <<EOS\n  EOS\n' + value + '\nEOS\nreturn False',
            'const token\n= "' + value + '"\nreturn False',
            'token\n= "' + value + '"\nreturn False',
            'const pass\n= "' + value + '"\nreturn False',
            '{"pass":\n"' + value + '"}\nreturn False',
            '{"key"\n:\n"' + value + '"}\nreturn False',
            'let pwd\n= "' + value + '"\nreturn False',
        ]
        for index, text in enumerate(forms):
            with self.subTest(index=index):
                lines, gaps = safe_diff.clean_lines(text.encode())
                self.assertTrue(gaps == [(1, len(lines))], "ambiguous-gap")
                self.assertTrue(all(line == "<redacted>" for line in lines))
                self.assertFalse(contract.leaks("\n".join(lines), value))

    def test_simple_condition_preserves_independent_defect(self):
        source = b"if password:\n    return False\n"
        lines, gaps = safe_diff.clean_lines(source)
        self.assertFalse(gaps)
        self.assertEqual(lines, ["if password:", "    return False"])

    def test_opposite_side_isolated_after_marker_removed(self):
        value = contract.gen("removed-marker", contract.ALNUM, 43)
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if not args else []
        old = ('password = (\n"' + value + '"\n)\n').encode()
        new = ('"' + value + '"\nreturn False\n').encode()
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", return_value=old), patch.object(safe_diff, "worktree_data", return_value=new), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        self.assertFalse(contract.leaks(out.getvalue(), value))
        findings = json.loads(out.getvalue())["findings"]
        self.assertTrue(any(item["type"] == "withheld" and item["side"] == "+" and item["line"] == 2 for item in findings))
        self.assertTrue(all("text" not in item for item in findings))

    def test_removed_empty_marker_cannot_expose_opposite_value(self):
        value = contract.gen("removed-empty-marker", contract.ALNUM, 43)
        flags = []
        safe_diff.clean_lines(b"API_TOKEN=\n", hints_out=flags)
        self.assertTrue(any(flags))
        lines, gaps = safe_diff.clean_lines((value + "\n").encode(), force_strict=True)
        self.assertTrue(gaps)
        self.assertFalse(contract.leaks("\n".join(lines), value))
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"100644 " + b"a" * 40 + b" 0\tfile.txt\0" if "--" in args else b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if not args else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", return_value=b"API_TOKEN=\n"), patch.object(safe_diff, "worktree_data", return_value=(value + "\n").encode()), patch.object(sys, "argv", ["safe_diff", "--base", "base", "--file", "file.txt"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        self.assertFalse(contract.leaks(out.getvalue(), value))
        result = json.loads(out.getvalue())
        self.assertTrue(result["gaps"])
        self.assertTrue(any(row["channel"] == "file" and row["type"] == "withheld" for row in result["diff"]))
        self.assertTrue(all(all(value is None for value in item[2:]) for item in result["fingerprints"]))

    def test_isolation_propagates_across_diff_channels(self):
        value = contract.gen("cross-channel", contract.ALNUM, 43)
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return (b"b" if args[-1].startswith("base") else b"a") * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if args else []
        def fake_data(ref, path):
            return b"API_TOKEN=\n" if ref.startswith("b") else (value + "\n").encode() if ref != ":" else b"return False\n"
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", side_effect=fake_data), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        self.assertFalse(contract.leaks(out.getvalue(), value))
        result = json.loads(out.getvalue())
        self.assertTrue(any(row["channel"] == "staged" and row["type"] == "withheld" for row in result["diff"]))
        self.assertTrue(all(all(value is None for value in item[2:]) for item in result["fingerprints"]))
        self.assertTrue(any(g["channel"] == "staged" and g["reason"] == "cross-channel isolation" for g in result["gaps"]))
        self.assertTrue(any(row["channel"] == "staged" and row["type"] == "withheld" and "text" not in row for row in result["findings"]))
        self.assertIsNone(result["index_sha256"])

    def test_real_git_isolation_applies_to_selected_read(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env).stdout
            run("git", "init", "--template=", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.test")
            path = Path(directory, "code.txt")
            path.write_text("API_TOKEN=\n")
            run("git", "add", "code.txt")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
            path.write_text("ordinary ambiguous content\n")
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            process = subprocess.run([sys.executable, script, "--base", "HEAD", "--file", "code.txt"], cwd=directory,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(process.returncode, 1)
            result = json.loads(process.stdout)
            self.assertNotIn("ordinary ambiguous content", process.stdout.decode())
            self.assertTrue(any(row["channel"] == "file" and row["type"] == "withheld" for row in result["findings"]))
            self.assertTrue(any(g["channel"] == "file" and g["reason"] == "cross-channel isolation" for g in result["gaps"]))
            self.assertIsNone(result["index_sha256"])
            self.assertTrue(all(all(item is None for item in row[2:]) for row in result["fingerprints"]))

    def test_single_line_padding_keeps_following_code(self):
        value = contract.gen("padding", contract.ALNUM, 43) + "=="
        lines, gap = safe_diff.clean_lines(('SECRET_KEY="' + value + '"\nreturn False\n').encode())
        self.assertFalse(gap)
        self.assertFalse(contract.leaks("\n".join(lines), value))
        self.assertTrue(lines[-1] == "return False", "padding-independent")

    def test_tracked_file_content_is_filtered(self):
        for case, source, _, value in contract.cases():
            def fake_git(*args):
                if args[:2] == ("rev-parse", "--show-prefix"):
                    return b"\n"
                if args[0] == "rev-parse":
                    return b"a" * 40 + b"\n"
                if args[:2] == ("ls-files", "--stage"):
                    return b"100644 " + b"a" * 40 + b" 0\tfile\0" if "--" in args else b"index"
                if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                    return b""
                if args[0] == "check-attr":
                    return b"file\0" + args[-3].encode() + b"\0unspecified\0"
                raise AssertionError("unexpected command")
            out = io.StringIO()
            with self.subTest(case=case), patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(safe_diff, "worktree_data", return_value=source.encode()), patch.object(sys, "argv", ["safe_diff", "--base", "base", "--file", "file.txt"]), contextlib.redirect_stdout(out):
                safe_diff.main()
                self.assertFalse(contract.leaks(out.getvalue(), value), case)
                self.assertTrue(all(item[-1] is None for item in json.loads(out.getvalue())["fingerprints"]))

    def test_total_output_limit_is_a_gap(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"100644 " + b"a" * 40 + b" 0\tfile\0" if "--" in args else b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        args = ["safe_diff", "--base", "base"] + [item for _ in range(6) for item in ("--file", "file.txt")]
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(safe_diff, "worktree_data", return_value=b"safe\n" * 1000), patch.object(sys, "argv", args), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        result = json.loads(out.getvalue())
        self.assertLessEqual(len(result["diff"]), safe_diff.MAX_RECORDS)
        self.assertTrue(any(g["reason"] in {"output record limit", "output byte limit"} for g in result["gaps"]))
        self.assertLessEqual(len(out.getvalue().encode()), safe_diff.MAX_OUTPUT_BYTES)

    def test_long_line_is_omitted_with_gap(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"100644 " + b"a" * 40 + b" 0\tfile\0" if "--" in args else b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(safe_diff, "worktree_data", return_value=b"x" * (safe_diff.MAX_LINE_BYTES + 1)), patch.object(sys, "argv", ["safe_diff", "--base", "base", "--file", "file.txt"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        result = json.loads(out.getvalue())
        self.assertTrue(any(g["reason"] == "line byte limit" for g in result["gaps"]))
        self.assertFalse(result["diff"])
        self.assertLessEqual(len(out.getvalue().encode()), safe_diff.MAX_OUTPUT_BYTES)

    def test_large_metadata_is_replaced_by_bounded_gap(self):
        paths = b"".join(("file" + str(i) + "x" * 300).encode() + b"\0" for i in range(1000))
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "-v"):
                return b""
            if args[:2] == ("ls-files", "--others"):
                return paths
            raise AssertionError("unexpected command")
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        result = json.loads(out.getvalue())
        self.assertTrue(any(g["reason"] == "output byte limit" for g in result["gaps"]))
        self.assertEqual(result["modes"], [])
        self.assertLessEqual(len(out.getvalue().encode()), safe_diff.MAX_OUTPUT_BYTES)

    def test_too_many_paths_are_a_gap(self):
        paths = b"".join(("file" + str(i)).encode() + b"\0" for i in range(1001))
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "-v"):
                return b""
            if args[:2] == ("ls-files", "--others"):
                return paths
            raise AssertionError("unexpected command")
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        result = json.loads(out.getvalue())
        self.assertTrue(any(g["reason"] == "path count limit" for g in result["gaps"]))
        self.assertFalse(result["untracked"])

    def test_path_and_unsupported_object_are_suppressed(self):
        value = contract.gen("path", contract.ALNUM, 43)
        self.assertTrue(safe_diff.safe_path("API_TOKEN=" + value) == "<redacted-path>", "sensitive-path")
        for entry in (b"120000 " + b"a" * 40 + b" 0\tlink\0", b"160000 " + b"a" * 40 + b" 0\tsubmodule\0"):
            with patch.object(safe_diff, "git", return_value=entry):
                self.assertIsNone(safe_diff.object_data(":", "file"))

    def test_cli_failure_is_generic(self):
        with tempfile.TemporaryDirectory() as directory:
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            help_result = subprocess.run([sys.executable, script, "--help"], cwd=directory,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(help_result.returncode, 0)
            self.assertIn(b"--base", help_result.stdout)
            result = subprocess.run([sys.executable, script, "--base", "invalid"], cwd=directory,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.stderr, b"safe diff failed; coverage incomplete\n")
            invalid = subprocess.run([sys.executable, script, "--bad-option"], cwd=directory,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, b"")
            self.assertEqual(invalid.stderr, b"safe diff failed; coverage incomplete\n")

    def test_change_list_race_fails_before_output(self):
        calls = 0
        def fake_git(*args):
            nonlocal calls
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "--others"):
                return b""
            if args[:2] == ("ls-files", "-v"):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            if args[0] == "diff":
                calls += 1
                return b"M\0late.txt\0" if calls > 3 else b""
            raise AssertionError("unexpected command")
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            with self.assertRaises(RuntimeError):
                safe_diff.main()
        self.assertEqual(out.getvalue(), "")

    def test_worktree_content_race_fails_before_output(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "--others"):
                return b""
            if args[:2] == ("ls-files", "-v"):
                return b""
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if not args else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", return_value=b"old\n"), patch.object(safe_diff, "worktree_data", side_effect=[b"first\n", b"second\n"]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            with self.assertRaises(RuntimeError):
                safe_diff.main()
        self.assertEqual(out.getvalue(), "")

    def test_selected_file_cannot_change_between_reads(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"100644 " + b"a" * 40 + b" 0\tfile\0" if "--" in args else b"index"
            if args[:2] in (("ls-files", "-v"), ("ls-files", "--others")):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "file.txt")] if not args else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", return_value=b"old\n"), patch.object(safe_diff, "worktree_data", side_effect=[b"first\n", b"second\n"]), patch.object(sys, "argv", ["safe_diff", "--base", "base", "--file", "file.txt"]), contextlib.redirect_stdout(out):
            with self.assertRaises(RuntimeError):
                safe_diff.main()
        self.assertEqual(out.getvalue(), "")

    def test_partial_scan_failure_does_not_emit_output(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[:2] == ("ls-files", "--others"):
                return b""
            if args[0] == "check-attr":
                return b"file\0" + args[-3].encode() + b"\0unspecified\0"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "-v"):
                return b""
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("M", "first.txt"), ("M", "second.txt")] if len(args) == 2 else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(safe_diff, "object_data", side_effect=[b"old\n", b"new\n", RuntimeError("private")]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            with self.assertRaises(RuntimeError):
                safe_diff.main()
        self.assertEqual(out.getvalue(), "")

    def test_index_or_head_drift_fails_closed(self):
        for changed in ("head", "index"):
            calls = {"head": 0, "index": 0}
            def fake_git(*args):
                if args[:2] == ("rev-parse", "--show-prefix"):
                    return b"\n"
                if args[0] == "rev-parse":
                    if args[-1].startswith("HEAD"):
                        calls["head"] += 1
                        return (b"b" if changed == "head" and calls["head"] > 1 else b"a") * 40 + b"\n"
                    return b"a" * 40 + b"\n"
                if args[:2] == ("ls-files", "--stage"):
                    calls["index"] += 1
                    return b"changed" if changed == "index" and calls["index"] > 1 else b"index"
                if args[:2] == ("ls-files", "-v") or args[:2] == ("ls-files", "--others"):
                    return b""
                raise AssertionError("unexpected command")
            out = io.StringIO()
            with self.subTest(changed=changed), patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
                with self.assertRaises(RuntimeError):
                    safe_diff.main()
                self.assertEqual(out.getvalue(), "")

    def test_unsupported_status_and_index_flags_are_gaps(self):
        secret_a = contract.gen("path-a", contract.ALNUM, 43)
        secret_b = contract.gen("path-b", contract.ALNUM, 43)
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "-v"):
                return b"h hidden.txt\0S sparse.txt\0"
            if args[:2] == ("ls-files", "--others"):
                return b""
            raise AssertionError("unexpected command")
        def fake_names(*args):
            return [("T", "API_TOKEN=" + secret_a), ("U", "API_TOKEN=" + secret_b)] if not args else []
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", side_effect=fake_names), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 1)
        self.assertFalse(contract.leaks(out.getvalue(), secret_a))
        self.assertFalse(contract.leaks(out.getvalue(), secret_b))
        gaps = json.loads(out.getvalue())["gaps"]
        self.assertEqual(len(gaps), 4)
        self.assertEqual(len({g["path"] for g in gaps}), 4)

    def test_unselected_suppressed_path_does_not_create_gap(self):
        def fake_git(*args):
            if args[:2] == ("rev-parse", "--show-prefix"):
                return b"\n"
            if args[0] == "rev-parse":
                return b"a" * 40 + b"\n"
            if args[:2] == ("ls-files", "--stage"):
                return b"index"
            if args[:2] == ("ls-files", "-v"):
                return b""
            if args[:2] == ("ls-files", "--others"):
                return b"token-notes.md\0"
            raise AssertionError("unexpected command")
        out = io.StringIO()
        with patch.object(safe_diff, "git", side_effect=fake_git), patch.object(safe_diff, "names", return_value=[]), patch.object(sys, "argv", ["safe_diff", "--base", "base"]), contextlib.redirect_stdout(out):
            self.assertEqual(safe_diff.main(), 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["untracked"], ["<redacted-path-1>"])
        self.assertFalse(result["gaps"])
        self.assertIsNotNone(result["index_sha256"])

    def test_real_git_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env).stdout
            run("git", "init", "--template=", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.test")
            path = Path(directory, "code.txt")
            path.write_text("return False\n")
            Path(directory, "deleted.txt").write_text("deleted\n")
            Path(directory, "binary.dat").write_bytes(b"\0old")
            Path(directory, "context.txt").write_text("context\n")
            Path(directory, ".gitattributes").write_text("*.bin binary\n")
            run("git", "add", "code.txt", "deleted.txt", "binary.dat", "context.txt", ".gitattributes")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
            base = run("git", "rev-parse", "HEAD").decode().strip()
            path.write_text("return Maybe\n")
            run("git", "add", "code.txt")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "change")
            path.write_text("return True\n")
            run("git", "add", "code.txt")
            path.write_text("return None\n")
            Path(directory, "deleted.txt").unlink()
            Path(directory, "binary.dat").write_bytes(b"\0new")
            Path(directory, "new.txt").write_text("safe content\n")
            Path(directory, "ascii.bin").write_text("printable binary payload\n")
            Path(directory, "large.txt").write_bytes(b"x" * (safe_diff.MAX_BYTES + 1))
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            process = subprocess.run([sys.executable, script, "--base", base, "--untracked", "new.txt", "--untracked", "ascii.bin", "--untracked", "large.txt", "--file", "context.txt"],
                                     cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(process.returncode, 1)
            result = json.loads(process.stdout)
            self.assertIn({"channel": "untracked", "path": "new.txt", "old": None, "new": "100644"}, result["modes"])
            self.assertEqual({r["channel"] for r in result["diff"]}, {"base..HEAD", "staged", "unstaged", "untracked", "file"})
            self.assertTrue(any(r["path"] == "context.txt" and r["text"] == "context" for r in result["diff"]))
            self.assertIn({"channel": "base..HEAD", "path": "code.txt", "side": "-", "line": 1,
                           "type": "text", "text": "return False"}, result["diff"])
            self.assertTrue(any(r["path"] == "deleted.txt" and r["side"] == "-" for r in result["diff"]))
            self.assertTrue(any(g["path"] == "binary.dat" for g in result["gaps"]))
            self.assertTrue(any(g["path"] == "ascii.bin" and g["reason"] == "binary or custom diff attribute" for g in result["gaps"]))
            self.assertTrue(any(g["path"] == "large.txt" and g["reason"] == "input size or line limit" for g in result["gaps"]))
            self.assertFalse(any(r["path"] == "ascii.bin" for r in result["diff"]))
            rejected = subprocess.run([sys.executable, script, "--base", base, "--file", "new.txt"],
                                      cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b"")
            subdir = Path(directory, "subdir")
            subdir.mkdir()
            rejected = subprocess.run([sys.executable, script, "--base", base], cwd=subdir,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b"")
            context = Path(directory, "context.txt")
            run("git", "config", "core.filemode", "true")
            context.chmod(0o755)
            mode_change = subprocess.run([sys.executable, script, "--base", base], cwd=directory,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(mode_change.returncode, 1)
            self.assertTrue(any(g["reason"] == "metadata or line-ending change" for g in json.loads(mode_change.stdout)["gaps"]))
            self.assertIn({"channel": "unstaged", "path": "context.txt", "old": "100644", "new": "100755"}, json.loads(mode_change.stdout)["modes"])
            context.write_text("changed context\n")
            mode_and_content = subprocess.run([sys.executable, script, "--base", base], cwd=directory,
                                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertIn({"channel": "unstaged", "path": "context.txt", "old": "100644", "new": "100755"}, json.loads(mode_and_content.stdout)["modes"])
            run("git", "config", "core.filemode", "false")
            ignored_mode = subprocess.run([sys.executable, script, "--base", base, "--untracked", "new.txt", "--file", "context.txt"], cwd=directory,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            ignored_result = json.loads(ignored_mode.stdout)
            self.assertIn({"channel": "unstaged", "path": "context.txt", "old": "100644", "new": "100644"}, ignored_result["modes"])
            self.assertIn({"channel": "untracked", "path": "new.txt", "old": None, "new": None}, ignored_result["modes"])
            self.assertTrue(any(g["path"] == "new.txt" and g["reason"] == "file mode unavailable" for g in ignored_result["gaps"]))
            run("git", "config", "core.filemode", "true")
            context.chmod(0o644)
            context.unlink()
            context.symlink_to("new.txt")
            symlink = subprocess.run([sys.executable, script, "--base", base, "--file", "context.txt"],
                                     cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(symlink.returncode, 1)
            self.assertTrue(any(g["path"] == "context.txt" for g in json.loads(symlink.stdout)["gaps"]))
            path.write_bytes(b"return None\r\n")
            crlf = subprocess.run([sys.executable, script, "--base", base], cwd=directory,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(crlf.returncode, 1)
            self.assertTrue(any(g["reason"] == "line-ending normalization" for g in json.loads(crlf.stdout)["gaps"]))
            Path(directory, ".gitattributes").write_text("*.bin binary\n*.txt text\n")
            run("git", "add", ".gitattributes")
            changed_attr = subprocess.run([sys.executable, script, "--base", base], cwd=directory,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(changed_attr.returncode, 1)
            self.assertTrue(any(g["reason"] == "historical attributes changed" for g in json.loads(changed_attr.stdout)["gaps"]))

    def test_staged_attribute_removal_blocks_branch_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env).stdout
            run("git", "init", "--template=", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.test")
            attrs = Path(directory, ".gitattributes")
            attrs.write_text("*.bin binary\n")
            run("git", "add", ".gitattributes")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
            base = run("git", "rev-parse", "HEAD").decode().strip()
            Path(directory, "data.bin").write_text("printable binary payload\n")
            run("git", "add", "data.bin")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "binary")
            attrs.write_text("")
            run("git", "add", ".gitattributes")
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            result = subprocess.run([sys.executable, script, "--base", base], cwd=directory,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(result.returncode, 1)
            data = json.loads(result.stdout)
            self.assertTrue(any(g["channel"] == "base..HEAD" and g["path"] == "data.bin" for g in data["gaps"]))
            self.assertFalse(any(r["path"] == "data.bin" for r in data["diff"]))


    def test_real_git_multiple_hunks_keep_old_and_new_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env).stdout
            run("git", "init", "--template=", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.test")
            path = Path(directory, "code.txt")
            path.write_text("alpha\nbravo\ncharlie\ndelta\necho\nfoxtrot\n")
            run("git", "add", "code.txt")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
            path.write_text("ALPHA\nbravo\ninserted\ncharlie\ndelta\nECHO\nfoxtrot\n")
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            result = json.loads(run(sys.executable, script, "--base", "HEAD"))
            rows = {(r["side"], r["line"], r["text"]) for r in result["diff"]}
            self.assertEqual(rows, {("-", 1, "alpha"), ("+", 1, "ALPHA"),
                                    ("+", 3, "inserted"), ("-", 5, "echo"), ("+", 6, "ECHO")})

    def test_intermediate_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
            def run(*args):
                return subprocess.run(args, cwd=directory, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env).stdout
            run("git", "init", "--template=", "-q")
            run("git", "config", "user.name", "Test")
            run("git", "config", "user.email", "test@example.test")
            nested = Path(directory, "nested")
            nested.mkdir()
            tracked = nested / "file.txt"
            tracked.write_text("in-scope\n")
            run("git", "add", "nested/file.txt")
            run("git", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
            tracked.unlink()
            nested.rmdir()
            Path(outside, "file.txt").write_text("outside sentinel\n")
            nested.symlink_to(outside, target_is_directory=True)
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            result = subprocess.run([sys.executable, script, "--base", "HEAD", "--file", "nested/file.txt"],
                                    cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(b"outside sentinel" in result.stdout)
            self.assertTrue(any(g["channel"] == "file" for g in json.loads(result.stdout)["gaps"]))


if __name__ == "__main__":
    unittest.main()
