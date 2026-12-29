#!/usr/bin/env python3
"""Behavior tests for the checkpoint validation in examples/console_audit.py.

The functions under test decide whether a file on disk is treated as this crawl's own
prior observations. A route entry that passes is skipped rather than re-crawled and is
then printed as evidence, so the validator is the whole of what stands between a planted
`/tmp/console-audit.json` and a report that says a route is clean.

The example is a copy-and-edit template: it reads top to bottom and runs as a script, so
its crawl is at module level and importing it would open a browser. Rather than reshape
teaching material to suit a test harness, or restate the functions here where the two
copies could drift, this executes the real file's constants and function definitions and
nothing else.
"""

import ast
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
import subprocess
from pathlib import Path
import synthetic_contract as contract


EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "console_audit.py"


def install_playwright_stub():
    """The example imports Playwright at module level; these tests drive no browser."""
    if "playwright.sync_api" in sys.modules:
        return
    playwright = types.ModuleType("playwright")
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.Error = type("Error", (Exception,), {})
    sync_api.TimeoutError = type("TimeoutError", (Exception,), {})
    sync_api.sync_playwright = lambda: None
    playwright.sync_api = sync_api
    sys.modules["playwright"] = playwright
    sys.modules["playwright.sync_api"] = sync_api


def load_example():
    """Return a namespace holding the example's constants and functions.

    Kept: imports, module constants (an ALL_CAPS assignment), and function definitions.
    Dropped: everything else at module level, which is the crawl itself: the resume
    print, the browser block, and the report loop.
    """
    install_playwright_stub()
    tree = ast.parse(EXAMPLE.read_text(encoding="utf-8"), filename=str(EXAMPLE))
    kept = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef)):
            kept.append(node)
        elif isinstance(node, ast.Assign) and all(
            isinstance(target, ast.Name) and target.id.isupper() for target in node.targets
        ):
            kept.append(node)
    namespace = {"__name__": "console_audit"}
    exec(compile(ast.Module(body=kept, type_ignores=[]), str(EXAMPLE), "exec"), namespace)
    return namespace


EXAMPLE_NAMESPACE = load_example()

usable_result = EXAMPLE_NAMESPACE["usable_result"]
load_checkpoint = EXAMPLE_NAMESPACE["load_checkpoint"]
add_message = EXAMPLE_NAMESPACE["add_message"]
counted = EXAMPLE_NAMESPACE["counted"]
check_origin = EXAMPLE_NAMESPACE["check_origin"]
login = EXAMPLE_NAMESPACE["login"]
MAX_LEN = EXAMPLE_NAMESPACE["MAX_LEN"]
MAX_MESSAGES = EXAMPLE_NAMESPACE["MAX_MESSAGES"]

TERMINAL_MARKER = "CONSOLE_AUDIT_PAYLOAD_5D2F"


def writer_shaped(status="ok", error_code=None, messages=None):
    """An entry of the shape the example itself writes."""
    return {
        "status": status,
        "error_code": error_code,
        "messages": {"[console.error] observation 1": 3} if messages is None else messages,
    }


class UsableResultTests(unittest.TestCase):
    def test_the_shapes_the_example_writes_are_accepted(self):
        """Mutation target: a validator so strict the example cannot resume its own file."""
        for entry in (
            writer_shaped(),
            writer_shaped(status="incomplete", messages={}),
            writer_shaped(status="hydration-error", error_code="TimeoutError"),
            writer_shaped(status="navigation-error", error_code="Error"),
            writer_shaped(messages=counted(["[pageerror] observation 1", "[pageerror] observation 1", "[pageerror] observation 2"])),
            writer_shaped(messages={"[pageerror] observation 1": MAX_MESSAGES}),
        ):
            with self.subTest(entry=entry):
                self.assertTrue(usable_result(entry))

    def test_counts_outside_the_writer_s_bounds_are_rejected(self):
        """Mutation target: a count check that admits totals the crawl could not produce."""
        for messages in (
            {"[pageerror] observation 1": 0},
            {"[pageerror] observation 1": -1},
            {"[pageerror] observation 1": True},
            {"[pageerror] observation 1": 1.0},
            {"[pageerror] observation 1": "3"},
            {"[pageerror] observation 1": MAX_MESSAGES + 1},
            {"[pageerror] observation 1": MAX_MESSAGES, "[pageerror] observation 2": 1},
        ):
            with self.subTest(messages=messages):
                self.assertFalse(usable_result(writer_shaped(messages=messages)))

    def test_message_keys_outside_the_writer_s_bounds_are_rejected(self):
        """Reject keys that are not fixed-format observation labels."""
        for key in (
            "x" * (MAX_LEN + 1),
            f"clean\x1b[2J{TERMINAL_MARKER}",
            f"line one\n=== /admin: ok, 0 messages ===\n{TERMINAL_MARKER}",
            "spoof\u202eot.tset/gifnoc",
            "\u200bhidden",
        ):
            with self.subTest(key=key[:40]):
                self.assertFalse(usable_result(writer_shaped(messages={key: 1})))
        self.assertFalse(usable_result(writer_shaped(messages={7: 1})))

    def test_error_codes_outside_the_allowlist_are_rejected(self):
        """Reject even valid identifiers when they are outside the fixed allowlist."""
        for error_code in (
            "",
            "A" * 65,
            "X" * 10000,
            f"TimeoutError\n=== /admin: ok, 0 messages ==={TERMINAL_MARKER}",
            f"\x1b[2J{TERMINAL_MARKER}",
            "Timeout Error",
            "9TimeoutError",
            "Timeout-Error",
            "ValueError",
            None,
            123,
        ):
            with self.subTest(error_code=str(error_code)[:40]):
                self.assertFalse(
                    usable_result(writer_shaped(status="navigation-error", error_code=error_code))
                )

    def test_the_error_code_key_must_agree_with_the_status(self):
        """Mutation target: an entry the crawl loop skips and the report then fails to read."""
        self.assertFalse(usable_result({"status": "ok", "messages": {}}))
        self.assertFalse(usable_result(writer_shaped(error_code="TimeoutError")))
        self.assertFalse(usable_result(writer_shaped(status="incomplete", error_code="Error")))
        self.assertFalse(usable_result(writer_shaped(status="hydration-error", error_code=None)))

    def test_shapes_that_are_not_entries_at_all_are_rejected(self):
        """Mutation target: a validator that indexes before it checks."""
        for value in (None, [], "ok", 7, {}, {"status": "done", "error_code": None, "messages": {}}):
            with self.subTest(value=value):
                self.assertFalse(usable_result(value))
        self.assertFalse(usable_result({"status": "ok", "error_code": None, "messages": []}))


class LoadCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / "console-audit.json"
        EXAMPLE_NAMESPACE["OUTPUT"] = self.output
        EXAMPLE_NAMESPACE["BASE"] = "http://127.0.0.1:5173"
        EXAMPLE_NAMESPACE["ROUTES"] = ["/", "/about"]
        EXAMPLE_NAMESPACE["TREE"] = {"head": "a" * 40, "status": "clean"}

    def write(self, checkpoint):
        self.output.write_text(json.dumps(checkpoint), encoding="utf-8")

    def test_a_matching_checkpoint_is_resumed(self):
        """Mutation target: a header check so strict the example never resumes its own file."""
        self.write(
            {
                "base": "http://127.0.0.1:5173",
                "routes": ["/", "/about"],
                "tree": {"head": "a" * 40, "status": "clean"},
                "profile": EXAMPLE_NAMESPACE["PROFILE"],
                "results": {"/": writer_shaped()},
            }
        )

        self.assertEqual(load_checkpoint(), {"/": writer_shaped()})

    def test_resumed_checkpoint_continues_after_highest_observation(self):
        self.write({
            'base': EXAMPLE_NAMESPACE['BASE'], 'routes': EXAMPLE_NAMESPACE['ROUTES'],
            'tree': EXAMPLE_NAMESPACE['TREE'], 'profile': EXAMPLE_NAMESPACE['PROFILE'],
            'results': {'/': writer_shaped(messages={'[pageerror] observation 17': 1})},
        })
        previous = EXAMPLE_NAMESPACE['NEXT_OBSERVATION']
        try:
            EXAMPLE_NAMESPACE['restore_observation_counter'](load_checkpoint())
            self.assertEqual(EXAMPLE_NAMESPACE['NEXT_OBSERVATION'], 18)
        finally:
            EXAMPLE_NAMESPACE['NEXT_OBSERVATION'] = previous

    def test_a_checkpoint_from_another_profile_is_not_resumed(self):
        """Mutation target: resuming routes observed under another locale, viewport or role."""
        profile = EXAMPLE_NAMESPACE["PROFILE"]
        header = {"base": "http://127.0.0.1:5173", "routes": ["/", "/about"],
                  "tree": EXAMPLE_NAMESPACE["TREE"]}
        for other in (
            {**profile, "locale": "uk-UA"},
            {**profile, "viewport": {"width": 390, "height": 844}},
            {**profile, "auth_role": "admin"},
            None,
        ):
            with self.subTest(profile=other):
                self.write({**header, "profile": other, "results": {"/": writer_shaped()}})
                self.assertEqual(load_checkpoint(), {})
        self.write({**header, "results": {"/": writer_shaped()}})
        self.assertEqual(load_checkpoint(), {})

    def test_a_checkpoint_from_another_tree_is_not_resumed(self):
        """Mutation target: resuming finished routes after the code under test changed."""
        header = {"base": "http://127.0.0.1:5173", "routes": ["/", "/about"],
                  "profile": EXAMPLE_NAMESPACE["PROFILE"]}
        for tree in (
            {"head": "b" * 40, "status": "clean"},
            {"head": "a" * 40, "status": "dirty"},
            None,
        ):
            with self.subTest(tree=tree):
                self.write({**header, "tree": tree, "results": {"/": writer_shaped()}})
                self.assertEqual(load_checkpoint(), {})
        self.write({**header, "results": {"/": writer_shaped()}})
        self.assertEqual(load_checkpoint(), {})

    def test_the_written_checkpoint_carries_the_tree_identity(self):
        """Mutation target: a writer that drops the identity the loader compares."""
        EXAMPLE_NAMESPACE["results"] = {"/": writer_shaped()}
        EXAMPLE_NAMESPACE["tree_identity"] = lambda: EXAMPLE_NAMESPACE["TREE"]
        EXAMPLE_NAMESPACE["write_checkpoint"]()
        written = json.loads(self.output.read_text())
        self.assertEqual(written["tree"], EXAMPLE_NAMESPACE["TREE"])
        self.assertEqual(written["profile"], EXAMPLE_NAMESPACE["PROFILE"])
        self.assertEqual(load_checkpoint(), {"/": writer_shaped()})

    def test_a_tree_change_during_the_crawl_stops_before_the_write(self):
        """Mutation target: a writer that saves new-tree observations under the old tree."""
        EXAMPLE_NAMESPACE["results"] = {"/": writer_shaped()}
        real = EXAMPLE_NAMESPACE["tree_identity"]
        EXAMPLE_NAMESPACE["tree_identity"] = lambda: {"head": "b" * 40, "status": "clean"}
        try:
            with self.assertRaises(SystemExit):
                EXAMPLE_NAMESPACE["write_checkpoint"]()
        finally:
            EXAMPLE_NAMESPACE["tree_identity"] = real
        self.assertFalse(self.output.exists())
        # The tree came back: the stop still holds for the rest of the run.
        EXAMPLE_NAMESPACE["tree_identity"] = lambda: EXAMPLE_NAMESPACE["TREE"]
        try:
            EXAMPLE_NAMESPACE["write_checkpoint"]()
        finally:
            EXAMPLE_NAMESPACE["tree_identity"] = real
            EXAMPLE_NAMESPACE["STOPPED"] = False
        self.assertFalse(self.output.exists())

    def test_a_missing_or_unreadable_file_starts_clean(self):
        """Mutation target: treating a parse failure as an empty crawl rather than no crawl."""
        self.assertEqual(load_checkpoint(), {})
        self.output.write_text("{not json", encoding="utf-8")
        self.assertEqual(load_checkpoint(), {})
        self.output.write_text("[]", encoding="utf-8")
        self.assertEqual(load_checkpoint(), {})

    def test_a_checkpoint_describing_another_crawl_is_not_resumed(self):
        """Mutation target: resuming a file whose routes were never crawled under this configuration."""
        for header in (
            {"base": "http://127.0.0.1:4000", "routes": ["/", "/about"]},
            {"base": "http://127.0.0.1:5173", "routes": ["/", "/about", "/settings"]},
            {"base": "http://127.0.0.1:5173"},
        ):
            with self.subTest(header=header):
                self.write({**header, "tree": EXAMPLE_NAMESPACE["TREE"],
                            "profile": EXAMPLE_NAMESPACE["PROFILE"], "results": {"/": writer_shaped()}})
                self.assertEqual(load_checkpoint(), {})

    def test_entries_for_routes_outside_this_crawl_are_dropped(self):
        """Mutation target: reporting a route this run never crawled as an observation."""
        self.write(
            {
                "base": "http://127.0.0.1:5173",
                "routes": ["/", "/about"],
                "tree": {"head": "a" * 40, "status": "clean"},
                "profile": EXAMPLE_NAMESPACE["PROFILE"],
                "results": {"/": writer_shaped(), "/admin": writer_shaped()},
            }
        )

        self.assertEqual(set(load_checkpoint()), {"/"})

    def test_a_forged_entry_is_dropped_without_dropping_its_neighbours(self):
        """Mutation target: a planted `ok` that suppresses a route and prints its own text."""
        forged = writer_shaped(messages={f"\x1b[2J{TERMINAL_MARKER}": 1})
        self.write(
            {
                "base": "http://127.0.0.1:5173",
                "routes": ["/", "/about"],
                "tree": {"head": "a" * 40, "status": "clean"},
                "profile": EXAMPLE_NAMESPACE["PROFILE"],
                "results": {"/": writer_shaped(), "/about": forged},
            }
        )
        resumed = load_checkpoint()

        self.assertEqual(set(resumed), {"/"})
        self.assertNotIn(TERMINAL_MARKER, json.dumps(resumed))

    def test_a_non_dict_results_block_starts_clean(self):
        """Mutation target: iterating a results value that is not a mapping."""
        self.write({"base": "http://127.0.0.1:5173", "routes": ["/", "/about"], "results": []})

        self.assertEqual(load_checkpoint(), {})


class AddMessageTests(unittest.TestCase):
    """The ingest point every console, pageerror and requestfailed event passes through.

    Drive the collector itself so raw page content cannot reach the checkpoint.
    """

    def test_raw_page_text_never_reaches_the_observation_label(self):
        """Raw page content must be replaced by a fixed-format label."""
        messages = []

        add_message(messages, f"[pageerror] \x1b[2J{TERMINAL_MARKER}\nforged line")

        self.assertEqual(len(messages), 1)
        self.assertNotIn("\x1b", messages[0])
        self.assertNotIn("\n", messages[0])
        self.assertNotIn(TERMINAL_MARKER, messages[0])
        self.assertRegex(messages[0], r'^\[pageerror\] observation [1-9][0-9]{0,6}$')
        self.assertTrue(usable_result(writer_shaped(messages=counted(messages))))

    def test_long_page_content_cannot_enter_the_label(self):
        """Even long input is replaced instead of truncated into evidence."""
        messages = []

        add_message(messages, '[pageerror] ' + TERMINAL_MARKER * MAX_LEN)

        self.assertNotIn(TERMINAL_MARKER, messages[0])
        self.assertRegex(messages[0], r'^\[pageerror\] observation [1-9][0-9]{0,6}$')
        self.assertTrue(usable_result(writer_shaped(messages=counted(messages))))

    def test_collection_stops_at_the_checkpoint_bound(self):
        """Mutation target: an unbounded list, which the validator would then reject on resume."""
        messages = []
        for index in range(MAX_MESSAGES + 10):
            add_message(messages, f"[console.error] {index}")

        self.assertEqual(len(messages), MAX_MESSAGES)
        self.assertTrue(usable_result(writer_shaped(messages=counted(messages))))

    def test_other_console_types_are_not_navigation_errors(self):
        messages = []
        add_message(messages, '[console.assert] synthetic observation')
        self.assertTrue(messages[0].startswith('[console.other]'))
        self.assertTrue(usable_result(writer_shaped(messages=counted(messages))))


class CountedTests(unittest.TestCase):
    def test_repeated_messages_collapse_to_counts(self):
        """Mutation target: a dedup that loses either a message or its multiplicity."""
        self.assertEqual(counted(["a", "b", "a", "a"]), {"a": 3, "b": 1})
        self.assertEqual(counted([]), {})

    def test_its_output_is_what_the_validator_accepts(self):
        """Mutation target: a writer and a validator that drift apart on the same file."""
        messages = [f"[console.error] observation {index + 1}" for index in range(MAX_MESSAGES)]

        self.assertTrue(usable_result(writer_shaped(messages=counted(messages))))


class ResumeAndOriginTests(unittest.TestCase):
    def setUp(self):
        original = EXAMPLE_NAMESPACE.copy()
        original['OBSERVATIONS'] = dict(original['OBSERVATIONS'])
        def restore():
            EXAMPLE_NAMESPACE.clear()
            EXAMPLE_NAMESPACE.update(original)
        self.addCleanup(restore)

    def test_resume_continues_after_largest_stored_label(self):
        stored = {
            '/one': writer_shaped(messages={'[pageerror] observation 7': 1}),
            '/two': writer_shaped(messages={'[console.error] observation 42': 2}),
        }
        next_observation = EXAMPLE_NAMESPACE['next_observation']
        self.assertEqual(next_observation({}), 1)
        self.assertEqual(next_observation(stored), 43)
        EXAMPLE_NAMESPACE['restore_observation_counter'](stored)
        EXAMPLE_NAMESPACE['OBSERVATIONS'] = {}
        messages = []
        add_message(messages, '[pageerror] synthetic new observation')
        self.assertEqual(messages, ['[pageerror] observation 43'])

    def test_main_frame_excursion_remains_a_violation_after_return(self):
        EXAMPLE_NAMESPACE['BASE'] = 'https://app.example:8443'
        class Frame:
            def __init__(self, url): self.url = url
        frame = Frame('https://app.example:8443/start')
        page = types.SimpleNamespace(main_frame=frame)
        violation = [False]
        observe = EXAMPLE_NAMESPACE['track_main_frame']
        observe(page, frame, violation)
        self.assertEqual(violation, [False])
        observe(page, Frame(frame.url), violation)
        self.assertEqual(violation, [False])
        frame.url = 'https://outside.example/landing'
        observe(page, frame, violation)
        frame.url = 'https://app.example:8443/return'
        observe(page, frame, violation)
        self.assertEqual(violation, [True])
        result = writer_shaped(status='incomplete', messages={})
        EXAMPLE_NAMESPACE['finalize_result'](result, [], True, violation[0])
        self.assertEqual(result['status'], 'navigation-error')
        self.assertEqual(result['error_code'], 'Error')
        self.assertTrue(usable_result(result))

    def test_unreadable_navigation_frame_fails_closed(self):
        class Request:
            def is_navigation_request(self): return True
            @property
            def frame(self): raise EXAMPLE_NAMESPACE['PlaywrightError']('unavailable')
        page = types.SimpleNamespace(main_frame=object())
        violation = [False]
        EXAMPLE_NAMESPACE['track_navigation_request'](page, Request(), violation)
        self.assertEqual(violation, [True])

    def test_intermediate_redirect_request_marks_violation(self):
        EXAMPLE_NAMESPACE['BASE'] = 'https://app.example:8443'
        frame = types.SimpleNamespace(url='https://app.example:8443/start')
        page = types.SimpleNamespace(main_frame=frame)
        observe = EXAMPLE_NAMESPACE['track_navigation_request']
        violation = [False]
        request = types.SimpleNamespace(is_navigation_request=lambda: True, frame=frame,
                                        url='https://outside.example/redirect')
        observe(page, request, violation)
        request.url = 'https://app.example:8443/return'
        observe(page, request, violation)
        self.assertEqual(violation, [True])

    def test_same_origin_finished_route_stays_ok(self):
        result = writer_shaped(status='incomplete', messages={})
        EXAMPLE_NAMESPACE['finalize_result'](result, [], True, False)
        self.assertEqual(result['status'], 'ok')
        self.assertIsNone(result['error_code'])


class SecretBoundaryTests(unittest.TestCase):
    def setUp(self):
        original = EXAMPLE_NAMESPACE.copy()
        original['OBSERVATIONS'] = dict(original['OBSERVATIONS'])
        def restore():
            EXAMPLE_NAMESPACE.clear()
            EXAMPLE_NAMESPACE.update(original)
        self.addCleanup(restore)

    def test_contract_values_are_omitted_from_observations_and_reload(self):
        contract.self_test()
        with tempfile.TemporaryDirectory() as directory:
            EXAMPLE_NAMESPACE['OUTPUT'] = Path(directory) / 'checkpoint.json'
            EXAMPLE_NAMESPACE['BASE'] = 'http://127.0.0.1:5173'
            EXAMPLE_NAMESPACE['ROUTES'] = ['/']
            EXAMPLE_NAMESPACE['TREE'] = {'head': 'a' * 40, 'status': 'clean'}
            EXAMPLE_NAMESPACE['tree_identity'] = lambda: EXAMPLE_NAMESPACE['TREE']
            messages = []
            for case, payload, _, value in contract.cases():
                add_message(messages, '[console.error] ' + payload)
                self.assertFalse(contract.leaks(messages[-1], value), case)
            case, payload, cut_value = contract.cut_case(500)
            add_message(messages, '[console.error] ' + payload)
            self.assertFalse(contract.leaks(messages[-1], cut_value), case)
            add_message(messages, '[console.error] control response')
            add_message(messages, '[console.error] problematic response')
            self.assertNotEqual(messages[-2], messages[-1])
            EXAMPLE_NAMESPACE['results'] = {'/': writer_shaped(messages=counted(messages))}
            EXAMPLE_NAMESPACE['write_checkpoint']()
            saved = EXAMPLE_NAMESPACE['OUTPUT'].read_text()
            resumed = json.dumps(load_checkpoint())
            for case, _, _, value in contract.cases():
                self.assertFalse(contract.leaks(saved, value), case + ':checkpoint')
                self.assertFalse(contract.leaks(resumed, value), case + ':resume')
            self.assertFalse(contract.leaks(saved, cut_value), 'C34:checkpoint')
            self.assertFalse(contract.leaks(resumed, cut_value), 'C34:resume')

    def test_report_and_uncaught_exception_omit_synthetic_values(self):
        value = contract.gen('report', contract.ALNUM, 43)
        messages = []
        add_message(messages, '[pageerror] ' + value)
        EXAMPLE_NAMESPACE['results'] = {'/': writer_shaped(messages=counted(messages))}
        EXAMPLE_NAMESPACE['LOGIN'] = None
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            EXAMPLE_NAMESPACE['print_report']()
        self.assertFalse(contract.leaks(output.getvalue(), value), 'report')
        self.assertIn('Content omitted:', output.getvalue())
        code = '''import ast, os, pathlib, sys
tree = ast.parse(pathlib.Path(sys.argv[1]).read_text())
node = next(n for n in tree.body if isinstance(n, ast.Assign) and any(
    isinstance(t, ast.Attribute) and t.attr == 'excepthook' for t in n.targets))
exec(compile(ast.Module(body=[node], type_ignores=[]), sys.argv[1], 'exec'))
raise RuntimeError(os.environ['SYNTHETIC_TEST_VALUE'])
'''
        child_env = dict(__import__('os').environ, SYNTHETIC_TEST_VALUE=value)
        result = subprocess.run([sys.executable, '-c', code, str(EXAMPLE)],
                                capture_output=True, text=True, env=child_env)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(contract.leaks(result.stdout + result.stderr, value), 'stderr')
        self.assertIn('details omitted', result.stderr)

    def test_manual_login_checks_origin_before_and_after_owner_interaction(self):
        from unittest.mock import patch
        EXAMPLE_NAMESPACE['BASE'] = 'https://app.example:8443'
        EXAMPLE_NAMESPACE['LOGIN'] = {'path': '/login'}

        class Page:
            def __init__(self, target=None): self.url, self.target = '', target
            def goto(self, url, **kwargs): self.url = self.target or url
            def on(self, event, callback): pass
            def wait_for_timeout(self, timeout): pass

        page = Page()
        with patch('builtins.input', return_value='done') as prompt:
            login(page)
        self.assertEqual(prompt.call_count, 1)
        with patch('builtins.input', return_value='done') as prompt:
            with self.assertRaises(ValueError):
                login(Page('https://outside.example/login'))
        prompt.assert_not_called()

        page = Page()
        def redirect(_prompt):
            page.url = 'https://outside.example/after'
            return 'done'
        with patch('builtins.input', side_effect=redirect):
            with self.assertRaises(ValueError):
                login(page)
        with patch('builtins.input', return_value=''):
            with self.assertRaises(SystemExit):
                login(Page())

    def test_manual_login_rejects_transient_navigation_before_confirmation(self):
        from unittest.mock import patch
        EXAMPLE_NAMESPACE['BASE'] = 'https://app.example:8443'
        EXAMPLE_NAMESPACE['LOGIN'] = {'path': '/login'}
        class Page:
            def __init__(self):
                self.url = ''
                self.main_frame = types.SimpleNamespace(url='')
                self.handlers = {}
            def on(self, event, callback): self.handlers[event] = callback
            def goto(self, url, **kwargs): self.url = url
            def wait_for_timeout(self, timeout):
                self.main_frame.url = 'https://outside.example/redirect'
                self.handlers['framenavigated'](self.main_frame)
                self.main_frame.url = 'https://app.example:8443/return'
                self.handlers['framenavigated'](self.main_frame)
                self.url = self.main_frame.url
        with patch('builtins.input', return_value='done'):
            with self.assertRaises(ValueError):
                login(Page())

    def test_manual_login_requires_a_visible_terminal(self):
        from unittest.mock import patch
        EXAMPLE_NAMESPACE['LOGIN'] = {'path': '/login'}
        with patch.object(sys.stdin, 'isatty', return_value=False):
            with self.assertRaises(SystemExit) as caught:
                EXAMPLE_NAMESPACE['require_interactive']()
        self.assertIn('interactive terminal', str(caught.exception))

    def test_crawl_rejects_redirected_origin(self):
        EXAMPLE_NAMESPACE['BASE'] = 'https://app.example:8443'
        class Page:
            url = 'https://outside.example/landing'
            def goto(self, url, **kwargs): pass
        with self.assertRaises(ValueError):
            EXAMPLE_NAMESPACE['goto_approved'](Page(), 'https://app.example:8443/route')


if __name__ == "__main__":
    unittest.main(verbosity=1)
