#!/usr/bin/env python3
"""Exercise the example's crawl and resume wiring without a browser or network."""
import ast
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from synthetic_contract import ALNUM, gen, leaks

EXAMPLE = Path(__file__).resolve().parent.parent / 'examples' / 'console_audit.py'
BASE = 'http://127.0.0.1:5173'


class Frame:
    def __init__(self):
        self.url = ''


class Page:
    def __init__(self, secret):
        self.url = ''
        self.main_frame = Frame()
        self.handlers = {}
        self.secret = secret
        self.excursion = False

    def on(self, name, handler):
        self.handlers[name] = handler

    def navigate(self, url):
        request = types.SimpleNamespace(is_navigation_request=lambda: True,
                                        frame=self.main_frame, url=url)
        if 'request' in self.handlers:
            self.handlers['request'](request)
        self.url = self.main_frame.url = url
        if 'framenavigated' in self.handlers:
            self.handlers['framenavigated'](self.main_frame)

    def goto(self, url, **kwargs):
        self.excursion = url.endswith('/excursion')
        self.navigate(url)
        self.handlers['console'](types.SimpleNamespace(type='error', text=self.secret))

    def wait_for_function(self, *args, **kwargs):
        pass

    def wait_for_timeout(self, timeout):
        if timeout == 2500 and self.excursion:
            self.navigate('http://other.example/away')
            self.navigate(BASE + '/returned')

    def close(self):
        pass


class Context:
    def __init__(self, secret):
        self.secret = secret

    def new_page(self):
        return Page(self.secret)

    def close(self):
        pass


class Browser:
    def __init__(self, secret):
        self.secret = secret

    def new_context(self, **kwargs):
        return Context(self.secret)

    def close(self):
        pass


def run_example(output, secret):
    tree = ast.parse(EXAMPLE.read_text(encoding='utf-8'))
    replacements = {'BASE': BASE, 'ROUTES': ['/ok', '/excursion'],
                    'LOGIN': None, 'OUTPUT': str(output)}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in replacements:
                value = ast.parse(repr(replacements[name]), mode='eval').body
                node.value = (ast.Call(func=ast.Name(id='Path', ctx=ast.Load()), args=[value],
                                       keywords=[]) if name == 'OUTPUT' else value)
    ast.fix_missing_locations(tree)

    sync_api = types.ModuleType('playwright.sync_api')
    sync_api.Error = type('Error', (Exception,), {})
    sync_api.TimeoutError = type('TimeoutError', (Exception,), {})
    class Session:
        def __enter__(self):
            return types.SimpleNamespace(chromium=types.SimpleNamespace(
                launch=lambda **kwargs: Browser(secret)))
        def __exit__(self, *args):
            pass
    sync_api.sync_playwright = lambda: Session()
    playwright = types.ModuleType('playwright')
    playwright.sync_api = sync_api
    stdout, stderr = io.StringIO(), io.StringIO()
    old_hook = sys.excepthook
    try:
        with patch.dict(sys.modules, {'playwright': playwright, 'playwright.sync_api': sync_api}), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exec(compile(tree, str(EXAMPLE), 'exec'), {'__name__': '__main__'})
    finally:
        sys.excepthook = old_hook
    return stdout.getvalue(), stderr.getvalue()


class CrawlFlowTests(unittest.TestCase):
    def test_crawl_and_resume_preserve_origin_failure_and_unique_labels(self):
        secret = gen('crawl-flow', ALNUM, 43)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'checkpoint.json'
            first_out, first_err = run_example(output, secret)
            checkpoint = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(checkpoint['results']['/ok']['status'], 'ok')
            self.assertEqual(checkpoint['results']['/excursion']['status'], 'navigation-error')
            checkpoint['results']['/excursion'] = {
                'status': 'incomplete', 'error_code': None,
                'messages': {'[console.error] observation 7': 1},
            }
            output.write_text(json.dumps(checkpoint), encoding='utf-8')
            second_out, second_err = run_example(output, secret)
            persisted = output.read_text(encoding='utf-8')
            resumed = json.loads(persisted)['results']
            self.assertEqual(resumed['/ok']['status'], 'ok')
            self.assertEqual(resumed['/excursion']['status'], 'navigation-error')
            self.assertIn('[console.error] observation 8', resumed['/excursion']['messages'])
            for text in (first_out, first_err, second_out, second_err, persisted):
                self.assertFalse(leaks(text, secret), 'crawl-flow')


if __name__ == '__main__':
    unittest.main()
