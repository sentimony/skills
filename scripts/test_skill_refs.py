import contextlib
import io
import json
import socket
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import check_skill_refs as refs


def tree(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


SHA_A = 'a' * 40
SHA_B = 'b' * 40


def snapshot(repo, skills, extra=('cross-agent',)):
    tree(repo, {'scripts/foreign-skills.json': json.dumps({'generated': '2026-12-01', 'sources': [
        {'repo': 'sentimony/agentic-workflow', 'commit': SHA_A, 'skills': skills},
        {'repo': 'sentimony/cross-agent', 'commit': SHA_A, 'skills': list(extra)}]})})


def no_network():
    """Fail the test on any attempt to reach the network or run git."""
    stack = contextlib.ExitStack()
    for target in (urllib.request, 'urlopen'), (subprocess, 'run'), (socket, 'create_connection'):
        stack.enter_context(mock.patch.object(*target, side_effect=AssertionError('network used')))
    return stack


def run_main(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = refs.main(args)
    return code, out.getvalue()


class SkillRefs(unittest.TestCase):
    def run_check(self, files, isolated=(), allow=()):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tree(root / 'repo', {'skills/own/SKILL.md': '# own\n', 'skills/pair/SKILL.md': '# pair\n', **files})
            snapshot(root / 'repo', ['other-skill', 'debug'])
            args = ['--root', str(root / 'repo')]
            for name in isolated:
                args += ['--isolated', name]
            for pair in allow:
                args += ['--allow', pair]
            with no_network():
                return run_main(args)

    def test_rule_a_violation_fails(self):
        for text in ('Run `other-skill` next.', 'Run `/other-skill <plan>`.', 'Use $other-skill.',
                     'See ../other-skill/README.md.', 'Path skills/other-skill/x.',
                     'Set skill=/other-skill.', '```text\nrun other-skill --auto\n```',
                     'Call **/other-skill** now.', 'See [other-skill](https://example.com/repo).', 'Run `/some-plugin:other-skill <plan>`.',
                     'Run /some-plugin:other-skill now.', 'Use $some-plugin:other-skill.', '1. Step:\n\n  ```text\n  run other-skill --auto\n  ```'):
            with self.subTest(text=text):
                code, out = self.run_check({'skills/own/notes.md': text + '\n'})
                self.assertEqual(code, 1)
                self.assertIn('rule A: names `other-skill`', out)

    def test_rule_a_script_string_fails(self):
        code, out = self.run_check({'skills/own/scripts/x.py': "NAME = 'other-skill'\n"})
        self.assertEqual(code, 1)
        self.assertIn('skills/own/scripts/x.py:1: rule A', out)

    def test_rule_a_clean_passes(self):
        files = {'skills/own/SKILL.md': '# own\n\nDebug the failure, then verify it. See `pair`.\n',
                 'skills/own/CHANGELOG.md': 'Moved `other-skill` away.\n',
                 'skills/own/state.md': 'State lives in `~/.sentimony/other-skill/`.\n',
                 'skills/own/deprecated.md': 'Formerly `old-skill`.\n',
                 'skills/own/git.md': 'Run `git rev-parse --other-skill`.\n',
                 'skills/own/fence.md': '```text\ndebug it, then ~/.sentimony/other-skill/ and --other-skill\n```\n',
                 'skills/own/prose.md': 'An other-skill style note outside any fence.\n'}
        self.assertEqual(self.run_check(files)[0], 0)

    def test_rule_b_violation_fails(self):
        code, out = self.run_check({'skills/own/SKILL.md': '# own\n\nThen run `pair`.\n'}, isolated=['own'])
        self.assertEqual(code, 1)
        self.assertIn('rule B: names `pair`', out)

    def test_rule_b_namespaced_violation_fails(self):
        for text in ('Run `/skills:pair`.', 'Then /skills:pair now.'):
            with self.subTest(text=text):
                code, out = self.run_check({'skills/own/SKILL.md': '# own\n\n' + text + '\n'}, isolated=['own'])
                self.assertEqual(code, 1)
                self.assertIn('rule B: names `pair`', out)

    def test_rule_b_link_label_fails(self):
        code, out = self.run_check({'skills/own/SKILL.md': '# own\n\nSee [pair](https://example.com/x).\n'}, isolated=['own'])
        self.assertEqual(code, 1)
        self.assertIn('rule B: names `pair`', out)

    def test_empty_or_malformed_catalog_is_an_error(self):
        for skills in ([], None, [''], [1]):
            with self.subTest(skills=skills):
                with self.assertRaises(ValueError):
                    refs.skills_group({'groupings': [{'title': 'Skills', 'skills': skills}]}, 'bad.json')

    def test_rule_b_clean_passes(self):
        files = {'skills/own/SKILL.md': '# own\n\nThis is `own`; pair the results.\n'}
        self.assertEqual(self.run_check(files, isolated=['own'])[0], 0)

    def test_rule_b_does_not_apply_to_other_skills(self):
        files = {'skills/pair/SKILL.md': '# pair\n\nThen run `own`.\n'}
        self.assertEqual(self.run_check(files, isolated=['own'])[0], 0)

    def test_allow_waives_one_named_pair(self):
        files = {'skills/own/SKILL.md': '# own\n\nRun `other-skill`.\n',
                 'skills/pair/SKILL.md': '# pair\n\nRun `other-skill`.\n'}
        code, out = self.run_check(files, allow=['own:other-skill'])
        self.assertEqual(code, 1)
        self.assertNotIn('skills/own/', out)
        self.assertIn('skills/pair/SKILL.md:3: rule A', out)

    def test_allow_does_not_waive_another_name(self):
        files = {'skills/own/SKILL.md': '# own\n\nRun `debug` and `other-skill`.\n'}
        code, out = self.run_check(files, allow=['own:other-skill'])
        self.assertEqual(code, 1)
        self.assertIn('names `debug`', out)
        self.assertNotIn('names `other-skill`', out)

    def test_malformed_or_unknown_allow_is_an_error(self):
        for pair in ('own', 'own:', ':other-skill', 'missing:other-skill'):
            with self.subTest(pair=pair), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.run_check({}, allow=[pair])[0], 2)

    def test_unknown_isolated_skill_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_check({}, isolated=['missing'])[0], 2)


class Snapshot(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        tree(self.repo, {'skills/own/SKILL.md': '# own\n'})
        snapshot(self.repo, ['other-skill', 'gone-skill'])

    def live(self, sources):
        return mock.patch.object(refs, 'live_source', side_effect=lambda repo: sources[repo])

    def test_check_works_without_network(self):
        with no_network():
            self.assertEqual(run_main(['--root', str(self.repo)])[0], 0)
            tree(self.repo, {'skills/own/SKILL.md': '# own\n\nRun `gone-skill`.\n'})
            code, out = run_main(['--root', str(self.repo)])
        self.assertEqual(code, 1)
        self.assertIn('rule A: names `gone-skill`', out)

    def test_missing_or_empty_snapshot_is_an_error(self):
        shapes = ('[]', '{}', '{"sources": [null]}', '{"sources": ["x"]}',
                  json.dumps({'sources': [{'repo': 'x', 'commit': SHA_A, 'skills': []}]}),
                  json.dumps({'sources': [{'skills': ['a']}]}))
        for content in (None,) + shapes:
            with self.subTest(content=content), contextlib.redirect_stderr(io.StringIO()):
                path = self.repo / 'scripts/foreign-skills.json'
                if content is None:
                    path.unlink()
                else:
                    path.write_text(content, encoding='utf-8')
                self.assertEqual(run_main(['--root', str(self.repo)])[0], 2)
                snapshot(self.repo, ['other-skill', 'gone-skill'])

    def test_compare_drift_warns_and_succeeds(self):
        sources = {'sentimony/agentic-workflow': (SHA_B, ['other-skill', 'new-skill']),
                   'sentimony/cross-agent': (SHA_A, ['cross-agent'])}
        with self.live(sources):
            code, out = run_main(['--root', str(self.repo), '--compare-snapshot'])
        self.assertEqual(code, 0)
        self.assertIn('::warning', out)
        self.assertIn('new: new-skill', out)
        self.assertIn('gone: gone-skill', out)
        self.assertIn('sentimony/cross-agent: snapshot names match', out)

    def test_compare_unavailable_source_warns_and_succeeds(self):
        def down(repo):
            raise OSError('network down')
        with mock.patch.object(refs, 'live_source', side_effect=down):
            code, out = run_main(['--root', str(self.repo), '--compare-snapshot'])
        self.assertEqual(code, 0)
        self.assertIn('::warning', out)
        self.assertIn('unavailable', out)

    def test_compare_with_unreadable_snapshot_still_succeeds(self):
        for content in ('{broken', '[]', '{"sources": [null]}'):
            with self.subTest(content=content):
                (self.repo / 'scripts/foreign-skills.json').write_text(content, encoding='utf-8')
                code, out = run_main(['--root', str(self.repo), '--compare-snapshot'])
                self.assertEqual(code, 0)
                self.assertIn('::warning', out)

    def test_update_writes_names_commits_and_date(self):
        sources = {'sentimony/agentic-workflow': (SHA_B, ['new-skill', 'other-skill']),
                   'sentimony/cross-agent': (SHA_B, ['cross-agent'])}
        with self.live(sources):
            self.assertEqual(run_main(['--root', str(self.repo), '--update-snapshot'])[0], 0)
        data = json.loads((self.repo / 'scripts/foreign-skills.json').read_text('utf-8'))
        self.assertRegex(data['generated'], r'^\d{4}-\d{2}-\d{2}\Z')
        self.assertEqual([(s['repo'], s['commit'], s['skills']) for s in data['sources']],
                         [('sentimony/agentic-workflow', SHA_B, ['new-skill', 'other-skill']),
                          ('sentimony/cross-agent', SHA_B, ['cross-agent'])])

    def test_committed_snapshot_is_complete(self):
        data = json.loads((Path(__file__).resolve().parent / 'foreign-skills.json').read_text('utf-8'))
        self.assertRegex(data['generated'], r'^\d{4}-\d{2}-\d{2}\Z')
        self.assertEqual([s['repo'] for s in data['sources']], list(refs.SOURCES))
        for source in data['sources']:
            self.assertRegex(source['commit'], r'^[0-9a-f]{40}\Z')
            self.assertTrue(source['skills'])


if __name__ == '__main__':
    unittest.main()
