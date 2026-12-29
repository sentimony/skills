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
                    if args[:2] == ("cat-file", "blob"):
                        if args[-1].startswith("d"):
                            return b"\0" + secret.encode()
                        if args[-1].startswith("e"):
                            return b"return False\n"
                        if args[-1].startswith("f"):
                            return b"return True\n"
                        return after if args[-1].startswith(("a", "c")) else before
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
                self.assertEqual(result, 1)
                self.assertTrue(any(g["reason"] == "binary or unsupported encoding" for g in parsed["gaps"]))
                self.assertTrue(any(g["path"] == "deleted.bin" for g in parsed["gaps"]))
                self.assertTrue(any(r["path"] == "deleted.txt" and r["side"] == "-" and r["type"] in ("sensitive", "withheld") for r in parsed["diff"]))
                self.assertTrue(any(r["text"] == "return False" and r["side"] == "-" for r in parsed["diff"]))
                self.assertTrue(any(r["text"] == "return True" and r["side"] == "+" for r in parsed["diff"]))
                self.assertEqual({r["channel"] for r in parsed["diff"]}, {"base..HEAD", "staged", "unstaged", "untracked"})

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
        self.assertEqual(lines[-1], "return False")

    def test_ordinary_prose_does_not_trigger_credential_format(self):
        text = "Tests pass, and all expected cases run.\nThe keyboard and tokenizer remain usable.\ngit push -u origin HEAD\nhttp://localhost:5173\nA bearer token identifies a caller.\nUse a bearer token.\nThis ordinary defect remains visible.\n"
        lines, gaps = safe_diff.clean_lines(text.encode())
        self.assertFalse(gaps)
        self.assertEqual("\n".join(lines), text.rstrip("\n"))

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
        self.assertEqual(lines, ["API_TOKEN=<redacted>"])
        self.assertFalse(gaps)
        lines, gaps = safe_diff.clean_lines(("Authorization: Bearer " + value).encode())
        self.assertEqual(lines, ["<redacted>"])
        self.assertEqual(gaps, [(1, 1)])
        self.assertFalse(contract.leaks("\n".join(lines), value))
        lines, gaps = safe_diff.clean_lines(("# password is\n# " + value + "\nreturn False\n").encode())
        self.assertEqual(gaps, [(1, 3)])
        self.assertFalse(contract.leaks("\n".join(lines), value))
        lines, gaps = safe_diff.clean_lines(("# password " + value).encode())
        self.assertEqual(gaps, [(1, 1)])
        self.assertFalse(contract.leaks("\n".join(lines), value))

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
            self.assertEqual(safe_diff.main(), 0)
        payload = out.getvalue()
        self.assertFalse(contract.leaks(payload, old_value))
        self.assertFalse(contract.leaks(payload, new_value))
        lines = json.loads(payload)["diff"]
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
                self.assertEqual(gaps, [(1, len(lines))])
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

    def test_single_line_padding_keeps_following_code(self):
        value = contract.gen("padding", contract.ALNUM, 43) + "=="
        lines, gap = safe_diff.clean_lines(('SECRET_KEY="' + value + '"\nreturn False\n').encode())
        self.assertFalse(gap)
        self.assertFalse(contract.leaks("\n".join(lines), value))
        self.assertEqual(lines[-1], "return False")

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

    def test_path_and_unsupported_object_are_suppressed(self):
        value = contract.gen("path", contract.ALNUM, 43)
        self.assertEqual(safe_diff.safe_path("API_TOKEN=" + value), "<redacted-path>")
        for entry in (b"120000 " + b"a" * 40 + b" 0\tlink\0", b"160000 " + b"a" * 40 + b" 0\tsubmodule\0"):
            with patch.object(safe_diff, "git", return_value=entry):
                self.assertIsNone(safe_diff.object_data(":", "file"))

    def test_cli_failure_is_generic(self):
        with tempfile.TemporaryDirectory() as directory:
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            result = subprocess.run([sys.executable, script, "--base", "invalid"], cwd=directory,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.stderr, b"safe diff failed; coverage incomplete\n")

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
            script = os.path.join(os.path.dirname(__file__), "safe_diff.py")
            process = subprocess.run([sys.executable, script, "--base", base, "--untracked", "new.txt", "--untracked", "ascii.bin", "--file", "context.txt"],
                                     cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            self.assertEqual(process.returncode, 1)
            result = json.loads(process.stdout)
            self.assertEqual({r["channel"] for r in result["diff"]}, {"base..HEAD", "staged", "unstaged", "untracked", "file"})
            self.assertTrue(any(r["path"] == "context.txt" and r["text"] == "context" for r in result["diff"]))
            self.assertIn({"channel": "base..HEAD", "path": "code.txt", "side": "-", "line": 1,
                           "type": "text", "text": "return False"}, result["diff"])
            self.assertTrue(any(r["path"] == "deleted.txt" and r["side"] == "-" for r in result["diff"]))
            self.assertTrue(any(g["path"] == "binary.dat" for g in result["gaps"]))
            self.assertTrue(any(g["path"] == "ascii.bin" and g["reason"] == "binary or custom diff attribute" for g in result["gaps"]))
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


if __name__ == "__main__":
    unittest.main()
