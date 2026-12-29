#!/usr/bin/env python3
"""Exercise the copied console example with a fake browser and synthetic input."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

from synthetic_contract import ALNUM, gen, leaks

EXAMPLE = Path(__file__).resolve().parent.parent / 'examples' / 'console_logging.py'


class ConsoleLoggingTests(unittest.TestCase):
    def test_stdout_stderr_and_saved_log_omit_page_content(self):
        value = gen('console-example', ALNUM, 43)
        code = '''import builtins, io, os, runpy, sys, types
from unittest.mock import patch
secret = os.environ['SYNTHETIC_TEST_VALUE']
saved = io.StringIO()
class Sink:
    def __enter__(self): return saved
    def __exit__(self, *args): return False
class Page:
    def __init__(self): self.handlers = {}
    def on(self, event, callback): self.handlers[event] = callback
    def goto(self, *args, **kwargs):
        self.handlers['console'](types.SimpleNamespace(type='error', text=secret))
        self.handlers['pageerror'](Exception(secret))
    def wait_for_function(self, *args, **kwargs): pass
    def click(self, *args): pass
    def wait_for_selector(self, *args): pass
class Browser:
    def new_page(self, **kwargs): return Page()
    def close(self): pass
class Context:
    def __enter__(self): return types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **kwargs: Browser()))
    def __exit__(self, *args): pass
sync = types.ModuleType('playwright.sync_api')
sync.sync_playwright = lambda: Context()
sync.TimeoutError = type('TimeoutError', (Exception,), {})
playwright = types.ModuleType('playwright')
playwright.sync_api = sync
sys.modules['playwright'] = playwright
sys.modules['playwright.sync_api'] = sync
with patch.object(builtins, 'open', lambda *args, **kwargs: Sink()):
    runpy.run_path(sys.argv[1])
print(saved.getvalue())
'''
        result = subprocess.run([sys.executable, '-c', code, str(EXAMPLE)],
                                env=dict(os.environ, SYNTHETIC_TEST_VALUE=value),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(leaks(result.stdout + result.stderr, value), 'console-example')
        self.assertIn('content omitted', result.stdout)

    def test_examples_hide_exception_details(self):
        value = gen('example-error', ALNUM, 43)
        code = '''import os, runpy, sys, types
from pathlib import Path
from unittest.mock import patch
def fail(**kwargs): raise RuntimeError(os.environ['SYNTHETIC_TEST_VALUE'])
class Context:
    def __enter__(self): return types.SimpleNamespace(chromium=types.SimpleNamespace(launch=fail))
    def __exit__(self, *args): pass
sync = types.ModuleType('playwright.sync_api')
sync.sync_playwright = lambda: Context()
sync.TimeoutError = type('TimeoutError', (Exception,), {})
sync.Error = type('Error', (Exception,), {})
playwright = types.ModuleType('playwright')
playwright.sync_api = sync
sys.modules['playwright'] = playwright
sys.modules['playwright.sync_api'] = sync
original_exists = Path.exists
def exists(path):
    return False if str(path) == '/tmp/console-audit.json' else original_exists(path)
with patch.object(Path, 'exists', exists), patch.object(Path, 'write_text'), patch.object(Path, 'replace'):
    runpy.run_path(sys.argv[1])
'''
        for name in ('element_discovery.py', 'static_html_automation.py',
                     'console_logging.py', 'console_audit.py'):
            target = EXAMPLE.parent / name
            result = subprocess.run([sys.executable, '-c', code, str(target)],
                                    env=dict(os.environ, SYNTHETIC_TEST_VALUE=value),
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0, name)
            self.assertFalse(leaks(result.stdout + result.stderr, value), name)
            self.assertIn('details omitted', result.stderr)


if __name__ == '__main__':
    unittest.main()
