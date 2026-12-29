"""Checkpoint writing and validation tests."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import transfer_context as ct
from ct_fixtures import git, make_repo, make_draft


class WriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = make_repo(self.tmp.name)
        self.store = Path(self.tmp.name) / 'store'
        self.args = SimpleNamespace(repo=str(self.repo), store=str(self.store), budget=12000,
                                    statusline=False, transcript=None, rollout=None,
                                    prepare=None, refresh=None, rotate=None)
        self.draft = make_draft(self.repo)

    FIELDS = ('session_id', 'task', 'family', 'model', 'effort',
              'cli_session_id', 'state', 'alive')

    def run_cli(self, *args, check=True):
        return subprocess.run([sys.executable, ct.__file__, *args], capture_output=True,
                              text=True, check=check)

    def sessions_file(self, content, name='delegated.json'):
        path = Path(self.tmp.name) / name
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    def base(self, command):
        return [command, '--repo', str(self.repo), '--store', str(self.store), '--json']

    def test_delegated_sessions_file_is_read_and_checkpointed(self):
        sessions = [dict(zip(self.FIELDS, ('id1', 'task1', 'claude', 'model1', 'medium',
                                           'cli1', 'running', True))),
                    dict(zip(self.FIELDS, ('id2', 'task2', 'codex', 'model2', 'high',
                                           'cli2', 'done', False)))]
        # Extra keys in a session are ignored.
        listed = [dict(sessions[0], extra='ignored'), sessions[1]]
        path = self.sessions_file({'sessions': listed})
        facts = json.loads(self.run_cli(*self.base('facts'), '--delegated-sessions', str(path)).stdout)
        self.assertEqual(facts['delegated_sessions'], sessions)
        written = json.loads(self.run_cli(*self.base('write'), '--delegated-sessions', str(path),
                                          str(self.draft)).stdout)
        meta = ct.parse_checkpoint(Path(written['path']).read_text())[0]
        self.assertEqual(meta['delegated_sessions'], sessions)
        checked = json.loads(self.run_cli('validate', '--json', written['path']).stdout)
        self.assertEqual(checked['errors'], [])
        empty = self.sessions_file({'sessions': []})
        facts = json.loads(self.run_cli(*self.base('facts'), '--delegated-sessions', str(empty)).stdout)
        self.assertEqual(facts['delegated_sessions'], [])

    def test_without_the_flag_delegated_sessions_are_not_captured(self):
        facts = json.loads(self.run_cli(*self.base('facts')).stdout)
        self.assertEqual(facts['delegated_sessions'],
                         {'not_captured': 'no --delegated-sessions file'})
        written = json.loads(self.run_cli(*self.base('write'), str(self.draft)).stdout)
        meta = ct.parse_checkpoint(Path(written['path']).read_text())[0]
        self.assertEqual(meta['delegated_sessions'],
                         {'not_captured': 'no --delegated-sessions file'})

    def test_bad_sessions_file_is_a_clear_error_without_traceback(self):
        missing = Path(self.tmp.name) / 'absent.json'
        cases = {
            'missing': (str(missing), 'file not found'),
            'empty path': ('', 'path is empty'),
            'directory': (self.tmp.name, 'cannot read'),
            'not json': (str(self.sessions_file('{not json', 'a.json')), 'invalid status JSON'),
            'no sessions key': (str(self.sessions_file({'other': []}, 'b.json')), 'invalid status JSON'),
            'sessions not a list': (str(self.sessions_file({'sessions': 'x'}, 'c.json')), 'invalid status JSON'),
            'missing field': (str(self.sessions_file({'sessions': [{'session_id': 'a'}]}, 'd.json')),
                              'invalid status JSON'),
            'top level list': (str(self.sessions_file([], 'e.json')), 'invalid status JSON'),
            'top level null': (str(self.sessions_file('null', 'f.json')), 'invalid status JSON'),
            'NaN value': (str(self.sessions_file('{"sessions": [{"session_id": "a", "task": "t", "family": "f", "model": "m", "effort": "e", "cli_session_id": "c", "state": "s", "alive": NaN}]}', 'g.json')), 'invalid status JSON'),
            'deep nesting': (str(self.sessions_file('[' * 100000, 'h.json')), 'invalid status JSON'),
        }
        for name, (path, message) in cases.items():
            for command in ('facts', 'write'):
                with self.subTest(case=name, command=command):
                    extra = [str(self.draft)] if command == 'write' else []
                    result = self.run_cli(*self.base(command), '--delegated-sessions', path,
                                          *extra, check=False)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertNotIn('Traceback', result.stdout + result.stderr)
                    error = json.loads(result.stdout)['errors'][0]
                    self.assertIn('--delegated-sessions', error)
                    self.assertIn(message, error)
        self.assertFalse(self.store.exists() and any(self.store.glob('*.md')))

    def test_no_launcher_is_looked_up_next_to_the_skill(self):
        scripts = Path(self.tmp.name) / 'skills/transfer-context/scripts'
        # The sibling launcher directory the skill used to look in (built from parts on purpose).
        launcher = Path(self.tmp.name) / 'skills' / ('cross' + '-agent') / 'scripts'
        scripts.mkdir(parents=True)
        launcher.mkdir(parents=True)
        module = scripts / 'transfer_context.py'
        shutil.copy(ct.__file__, module)
        marker = Path(self.tmp.name) / 'launcher-ran'
        (launcher / 'cross_agent.py').write_text(
            'import pathlib; pathlib.Path(%r).write_text("ran"); print("{\\"sessions\\": []}")' % str(marker))
        host = self.sessions_file({'sessions': []})
        result = subprocess.run([sys.executable, str(module), *self.base('facts'),
                                 '--delegated-sessions', str(host)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)['delegated_sessions'], [])
        result = subprocess.run([sys.executable, str(module), *self.base('facts')],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)['delegated_sessions'],
                         {'not_captured': 'no --delegated-sessions file'})
        self.assertFalse(marker.exists())

    def test_old_checkpoints_still_validate_and_resume(self):
        # Checkpoints written before this change recorded a launcher reason or a session list.
        listed = [dict(zip(self.FIELDS, ('id1', 'task1', 'claude', 'model1', 'medium', 'cli1', 'running', True)))]
        for reason in ('cross-agent launcher not installed next to this skill', 'no --host-context',
                       'status timeout', listed):
            with self.subTest(reason=reason):
                store = Path(self.tmp.name) / ('old-' + str(abs(hash(json.dumps(reason)))))
                args = SimpleNamespace(**dict(vars(self.args), store=str(store)))
                if isinstance(reason, list):
                    args.delegated_sessions = str(self.sessions_file({'sessions': reason}, 'old.json'))
                path = ct.write_checkpoint(self.draft, args)
                if isinstance(reason, str):
                    text = path.read_text()
                    old = text.replace('no --delegated-sessions file', reason)
                    self.assertNotEqual(old, text)
                    path.write_text(old)
                meta = ct.parse_checkpoint(path.read_text())[0]
                self.assertEqual(meta['delegated_sessions'],
                                 reason if isinstance(reason, list) else {'not_captured': reason})
                checked = json.loads(self.run_cli('validate', '--json', str(path)).stdout)
                self.assertEqual(checked['errors'], [])
                resumed = json.loads(self.run_cli('resume-check', '--json', '--repo', str(self.repo),
                                                  '--store', str(store), str(path)).stdout)
                self.assertIn(resumed['verdict'], ('fresh', 'drifted'))

    def test_write_idempotent_and_previous(self):
        first = ct.write_checkpoint(self.draft, self.args)
        self.assertEqual(first, ct.write_checkpoint(self.draft, self.args))
        meta, body = ct.parse_checkpoint(first.read_text())
        self.assertIsNone(meta['previous_transfer_id'])
        self.assertEqual(first.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o700)
        self.assertIn(str(first), body)
        text = self.draft.read_text().replace('next step', 'different step')
        self.draft.write_text(text)
        second = ct.write_checkpoint(self.draft, self.args)
        self.assertEqual(ct.parse_checkpoint(second.read_text())[0]['previous_transfer_id'], first.stem)

    def test_write_refreshes_when_dirty_file_content_changes(self):
        for name in ('tracked', 'untracked'):
            with self.subTest(name=name):
                first = ct.write_checkpoint(self.draft, self.args)
                (self.repo / name).write_text('updated content')
                second = ct.write_checkpoint(self.draft, self.args)
                self.assertNotEqual(first, second)
                meta, _ = ct.parse_checkpoint(second.read_text())
                self.assertEqual(meta['previous_transfer_id'], first.stem)
                self.assertEqual(second, ct.write_checkpoint(self.draft, self.args))

    def test_failure_preserves_latest_and_removes_new_file(self):
        first = ct.write_checkpoint(self.draft, self.args)
        before = {p.name: p.read_bytes() for p in self.store.iterdir()}
        self.draft.write_text(self.draft.read_text().replace('next step', 'different step'))
        real = ct.os.replace
        def replace(src, dst):
            if Path(dst).name.startswith('latest-'):
                raise OSError('simulated failure')
            return real(src, dst)
        with mock.patch.object(ct.os, 'replace', side_effect=replace):
            with self.assertRaises(OSError):
                ct.write_checkpoint(self.draft, self.args)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.store.iterdir()})
        self.assertTrue(first.exists())

    def test_missing_and_secret_rejected(self):
        meta, body = ct.parse_checkpoint(self.draft.read_text())
        meta['artifacts'] = ['missing']
        errors, _ = ct.validate_checkpoint(meta, body, self.repo, 'draft')
        self.assertTrue(any('missing' in e for e in errors))
        errors, _ = ct.validate_checkpoint(meta, body + '\nghp_exampleSecret', self.repo, 'draft')
        self.assertTrue(any('ghp_' in e and 'exampleSecret' not in e for e in errors))


    def test_artifact_object_names_index_and_type(self):
        meta, body = ct.parse_checkpoint(self.draft.read_text())
        meta['artifacts'] = ['ok', {'path': 'x', 'role': 'plan'}]
        errors, _ = ct.validate_checkpoint(meta, body, self.repo, 'draft')
        self.assertIn('artifacts[1]: expected a relative path string, got dict', errors)

    def write_from(self, cwd, home, **env):
        # A home of its own: the real one may hold an installed copy of the skill.
        environ = dict(os.environ, HOME=str(home), **env)
        for name in ('CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'CLAUDE_CODE_SESSION_ID', 'CODEX_THREAD_ID'):
            if name not in env:
                environ.pop(name, None)
        write = subprocess.run([sys.executable, ct.__file__, *self.base('write'), str(self.draft)],
                               capture_output=True, text=True, cwd=str(cwd), env=environ)
        self.assertEqual(write.returncode, 0, write.stderr)
        return json.loads(write.stdout), write.stderr

    def install(self, folder):
        skill = Path(folder) / 'skills/transfer-context'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').write_text('skill')

    def test_missing_skill_gives_a_terminal_command_with_the_checkpoint_path(self):
        home = Path(self.tmp.name) / 'home dir'
        home.mkdir()
        data, warnings = self.write_from(self.repo, home)
        path = str(Path(data['path']).resolve())
        for key, name in (('resume_command_terminal', 'claude'), ('resume_command_terminal_codex', 'codex')):
            words = shlex.split(data[key])
            self.assertEqual(words[:4], ['cd', str(self.repo.resolve()), '&&', name])
            self.assertEqual(len(words), 5)
            self.assertIn(path + ' as data', words[4])
            for check in ('git branch --show-current', 'git rev-parse HEAD',
                          'git status --porcelain --untracked-files=all'):
                self.assertIn(check, words[4])
            self.assertNotIn('transfer-context resume', words[4])
            self.assertIn('not installed for ' + name, warnings)
        self.assertEqual(data['skill_missing_for'], ['claude', 'codex'])
        prefix = 'git -C ' + shlex.quote(str(self.repo.resolve()))
        self.assertIn('\n' + prefix + ' status --porcelain --untracked-files=all\n', Path(path).read_text())

    def test_subdirectory_outside_git_needs_the_repo_option(self):
        plain = Path(self.tmp.name) / 'plain'
        (plain / 'sub').mkdir(parents=True)
        home = Path(self.tmp.name) / 'home'
        self.install(home / '.claude')
        self.repo = plain
        self.draft = make_draft(plain)
        self.assertNotIn('--repo', self.write_from(plain, home)[0]['resume_command'])
        data, _ = self.write_from(plain / 'sub', home)
        self.assertIn('--repo', data['resume_command'])
        env = dict(os.environ, HOME=str(home))
        env.pop('CONTEXT_TRANSFER_DIR', None)

        def cli(cwd, *args):
            return json.loads(subprocess.run([sys.executable, ct.__file__, *args, '--json'], cwd=str(cwd),
                                             env=env, capture_output=True, text=True).stdout)
        transfer_id = Path(cli(plain, 'write', str(self.draft))['path']).stem
        self.assertEqual(cli(plain / 'sub', 'resume-check', transfer_id)['verdict'], 'not-found')
        self.assertEqual(cli(plain / 'sub', 'resume-check', transfer_id, '--repo', str(plain))['verdict'], 'fresh')

    def test_warning_names_only_the_host_that_saves(self):
        home = Path(self.tmp.name) / 'home'
        for name, own, other in (('CLAUDE_CODE_SESSION_ID', 'claude', 'codex'),
                                 ('CODEX_THREAD_ID', 'codex', 'claude')):
            with self.subTest(host=own):
                # The second host gets the checkpoint the first one wrote: nothing changed since.
                data, warnings = self.write_from(self.repo, home, **{name: 'session'})
                self.assertIn('not installed for ' + own, warnings)
                self.assertNotIn('not installed for ' + other, warnings)
                self.assertEqual(data['skill_missing_for'], ['claude', 'codex'])

    def test_each_installed_location_keeps_the_resume_command(self):
        home = Path(self.tmp.name) / 'home'
        custom = Path(self.tmp.name) / 'custom'
        for host, folder, env in (('claude', self.repo / '.claude', {}), ('claude', home / '.claude', {}),
                                  ('claude', custom, {'CLAUDE_CONFIG_DIR': str(custom)}),
                                  ('codex', self.repo / '.agents', {}), ('codex', home / '.agents', {}),
                                  ('codex', home / '.codex', {}), ('codex', custom, {'CODEX_HOME': str(custom)})):
            with self.subTest(host=host, folder=str(folder)):
                self.install(folder)
                data, _ = self.write_from(self.repo, home, **env)
                key = 'resume_command_terminal' + ('' if host == 'claude' else '_codex')
                self.assertIn('transfer-context resume ' + Path(data['path']).stem, data[key])
                self.assertEqual(data['skill_missing_for'], ['codex' if host == 'claude' else 'claude'])
                shutil.rmtree(folder)

    def test_plugin_copy_counts_as_installed_for_its_host(self):
        home = Path(self.tmp.name) / 'home'
        for config, missing in (('.claude', ['codex']), ('.codex', ['claude'])):
            with self.subTest(config=config):
                module = home / config / 'plugins/cache/skills/transfer-context/scripts/transfer_context.py'
                module.parent.mkdir(parents=True)
                shutil.copy(ct.__file__, module)
                with mock.patch.object(ct, '__file__', str(module)):
                    data, _ = self.write_from(self.repo, home)
                self.assertEqual(data['skill_missing_for'], missing)

    def test_write_for_another_repository_names_it_in_the_session_command(self):
        home = Path(self.tmp.name) / 'home'
        self.install(home / '.claude')
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        git(other, 'init')
        data, _ = self.write_from(other, home)
        transfer_id = Path(data['path']).stem
        root = str(self.repo.resolve())
        self.assertEqual(shlex.split(data['resume_command']),
                         ['/transfer-context', 'resume', transfer_id, '--repo', root])
        self.assertEqual(shlex.split(data['resume_command_codex']),
                         ['$transfer-context', 'resume', transfer_id, '--repo', root])
        # The terminal command changes to the checkout first, so it needs no --repo.
        self.assertEqual(shlex.split(data['resume_command_terminal'])[4], '/transfer-context resume ' + transfer_id)
        # Another worktree of the same repository shares the store.
        tree = Path(self.tmp.name) / 'tree'
        git(self.repo, 'worktree', 'add', '--detach', str(tree))
        self.assertNotIn('--repo', self.write_from(tree, home)[0]['resume_command'])

    def test_write_reports_resume_commands_and_argument_hint(self):
        home = Path(self.tmp.name) / 'home'
        self.install(home / '.claude')
        self.install(home / '.agents')
        data, warnings = self.write_from(self.repo, home)
        self.assertNotIn('not installed', warnings)
        transfer_id = Path(data['path']).stem
        self.assertEqual(data['resume_command'], '/transfer-context resume ' + transfer_id)
        self.assertEqual(data['resume_command_codex'], '$transfer-context resume ' + transfer_id)
        root = ct.parse_checkpoint(Path(data['path']).read_text())[0]['project']['root']
        bin_dir = Path(self.tmp.name) / 'bin'
        bin_dir.mkdir()
        for name in ('claude', 'codex'):
            (bin_dir / name).write_text('#!/bin/sh\nprintf "%s" "$1"\n')
            (bin_dir / name).chmod(0o755)
        env = {'PATH': '%s:/usr/bin:/bin' % bin_dir}
        for key, name, argument in (
                ('resume_command_terminal', 'claude', '/transfer-context resume ' + transfer_id),
                ('resume_command_terminal_codex', 'codex', '$transfer-context resume ' + transfer_id)):
            shell = subprocess.run(['sh', '-c', data[key]], capture_output=True, text=True, env=env)
            self.assertEqual(shell.stdout, argument, data[key])
        skill = (Path(ct.__file__).parent.parent / 'SKILL.md').read_text()
        self.assertIn('argument-hint: "[s|save | r|resume [<path|id>] | c|check] [--repo <checkout>]"', skill)

    def short_draft(self):
        import re
        text = self.draft.read_text()
        head = text.split('\n## ', 1)[0]
        body = ''.join('\n## %s\n\nSomething.\n' % name for name in
                       ('Objective', 'Decisions', 'Failed approaches', 'Pending user decisions'))
        path = self.draft.with_name('short.md')
        path.write_text(head + '\n' + body)
        return path

    def auto_write(self, body):
        head = self.draft.read_text().split('\n## ', 1)[0]
        path = self.draft.with_name('auto.md')
        path.write_text(head + '\n' + body)
        return subprocess.run([sys.executable, ct.__file__, 'write', '--repo', str(self.repo),
                               '--store', str(self.store), '--auto', '--json', str(path)],
                              capture_output=True, text=True)

    def test_auto_keeps_heading_lines_inside_fenced_blocks(self):
        for fence in ('```', '~~~'):
            with self.subTest(fence=fence):
                body = ''.join('\n## %s\n\nText.\n' % name for name in
                               ('Objective', 'Failed approaches', 'Pending user decisions'))
                body += '\n## Decisions\n\n%ssh\n## Not a section\n%s\nAfter.\n' % (fence, fence)
                result = self.auto_write(body)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                text = Path(json.loads(result.stdout)['path']).read_text()
                decisions = text.split('\n## Decisions\n', 1)[1].split('\n## Pending user decisions', 1)[0]
                self.assertIn('## Not a section', decisions)
                self.assertIn('After.', decisions)
                self.assertEqual(len([l for l in text.splitlines() if l.startswith('## ')]), 12)

    def test_info_string_fence_line_does_not_close_a_fence(self):
        body = ''.join('\n## %s\n\nText.\n' % name for name in
                       ('Objective', 'Failed approaches', 'Pending user decisions'))
        body += '\n## Decisions\n\n```\nfirst\n```python\n## Hidden\nstill code\n```\nAfter.\n'
        result = self.auto_write(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = Path(json.loads(result.stdout)['path']).read_text()
        decisions = text.split('\n## Decisions\n', 1)[1].split('\n## Pending user decisions', 1)[0]
        self.assertIn('## Hidden', decisions)
        self.assertIn('After.', decisions)
        self.assertNotIn('\n## Hidden', text.replace(decisions, ''))

    def test_fenced_section_heading_passes_auto_and_validate(self):
        body = ''.join('\n## %s\n\nText.\n' % name for name in
                       ('Decisions', 'Failed approaches', 'Pending user decisions'))
        body = '\n## Objective\n\n```\n## State\nexample\n```\n' + body
        result = self.auto_write(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        path = json.loads(result.stdout)['path']
        check = subprocess.run([sys.executable, ct.__file__, 'validate', '--repo', str(self.repo),
                                '--store', str(self.store), path], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertNotIn('out of order', check.stdout + check.stderr)

    def test_auto_rejects_duplicate_section_titles(self):
        base = ''.join('\n## %s\n\nText.\n' % name for name in
                       ('Objective', 'Decisions', 'Failed approaches', 'Pending user decisions'))
        for extra, title in (('\n## Decisions\n\nAgain.\n', 'Decisions'),
                             ('\n## Objective and acceptance\n\nAgain.\n', 'Objective and acceptance')):
            with self.subTest(title=title):
                result = self.auto_write(base + extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(title, result.stdout + result.stderr)
                self.assertIn('duplicate', (result.stdout + result.stderr).lower())

    def test_auto_fills_missing_sections_from_the_short_draft(self):
        command = [sys.executable, ct.__file__]
        args = ['--repo', str(self.repo), '--store', str(self.store)]
        short = self.short_draft()
        plain = subprocess.run(command + ['write', *args, '--json', str(short)], capture_output=True, text=True)
        self.assertNotEqual(plain.returncode, 0)
        auto = subprocess.run(command + ['write', *args, '--auto', '--json', str(short)],
                              capture_output=True, text=True)
        self.assertEqual(auto.returncode, 0, auto.stdout + auto.stderr)
        path = json.loads(auto.stdout)['path']
        check = subprocess.run(command + ['validate', *args, path], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        body = Path(path).read_text()
        self.assertEqual(len([line for line in body.splitlines() if line.startswith('## ')]), 11)
        self.assertIn('None recorded.', body)
        self.assertIn('Something.', body)

    def test_secret_artifact_diagnostics_do_not_echo(self):
        secret = 'ghp_EXAMPLEVALUE'
        draft = make_draft(self.repo, artifacts=[secret])
        command = [sys.executable, ct.__file__]
        args = ['--repo', str(self.repo), '--store', str(self.store)]
        write = subprocess.run(command + ['write', *args, str(draft)], capture_output=True, text=True)
        self.assertEqual(write.returncode, 1)
        self.assertNotIn('EXAMPLEVALUE', write.stdout + write.stderr)
        valid = ct.write_checkpoint(make_draft(self.repo), self.args)
        meta, body = ct.parse_checkpoint(valid.read_text())
        meta['artifacts'] = [secret]
        valid.write_text('---\n' + json.dumps(meta) + '\n---\n' + body)
        validate = subprocess.run(command + ['validate', str(valid)], capture_output=True, text=True)
        self.assertEqual(validate.returncode, 1)
        self.assertNotIn('EXAMPLEVALUE', validate.stdout + validate.stderr)

    def test_each_secret_and_ordinary_words(self):
        values = ['ghp_', 'github_pat_', 'glpat-', 'sk-', 'AKIA', 'xoxa-', 'xoxb-',
                  'xoxp-', 'xoxr-', 'xoxs-']
        for prefix in values:
            with self.subTest(prefix=prefix):
                self.assertTrue(ct._secret_errors('line one\n' + prefix + 'EXAMPLE'))
        for value in ('-----BEGIN PRIVATE KEY-----', 'password=example', 'token=example',
                      '"token": "example"'):
            self.assertTrue(ct._secret_errors(value))
        self.assertFalse(ct._secret_errors('task-1 risk-2'))

    def test_validation_and_budget(self):
        meta, body = ct.parse_checkpoint(self.draft.read_text())
        for key in ('task', 'verification', 'continuation', 'artifacts'):
            broken = dict(meta)
            del broken[key]
            self.assertTrue(ct.validate_checkpoint(broken, body, self.repo, 'draft')[0])
        for section in ct.SECTIONS:
            broken = body.replace('## ' + section, '## Removed', 1)
            self.assertTrue(any(section in e for e in ct.validate_checkpoint(meta, broken, self.repo, 'draft')[0]))
        meta['project'] = {}
        self.assertTrue(ct.validate_checkpoint(meta, body, self.repo, 'draft')[0])
        self.args.budget = 1
        path = ct.write_checkpoint(self.draft, self.args)
        saved, saved_body = ct.parse_checkpoint(path.read_text())
        saved['schema_version'] = 2
        self.assertTrue(any('update' in e for e in ct.validate_checkpoint(saved, saved_body, self.repo, 'checkpoint')[0]))
        saved['schema_version'] = 1
        saved['artifacts'] = ['missing']
        errors, warnings = ct.validate_checkpoint(saved, saved_body, self.repo, 'checkpoint')
        self.assertFalse(errors)
        self.assertTrue(warnings)

    def test_first_replace_failure_and_existing_resume_block(self):
        first = ct.write_checkpoint(self.draft, self.args)
        before = {p.name: p.read_bytes() for p in self.store.iterdir()}
        self.draft.write_text(self.draft.read_text().replace('next step', 'other step'))
        with mock.patch.object(ct.os, 'replace', side_effect=OSError('failed')):
            with self.assertRaises(OSError):
                ct.write_checkpoint(self.draft, self.args)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.store.iterdir()})
        meta, body = ct.parse_checkpoint(first.read_text())
        model = {k: meta[k] for k in ('task', 'verification', 'continuation', 'artifacts')}
        model['source'] = {'model': meta['source']['model']}
        self.draft.write_text('---\n' + json.dumps(model) + '\n---\n' + body)
        self.assertEqual(first, ct.write_checkpoint(self.draft, self.args))
        self.assertEqual(body.count(ct.RESUME_MARKER), 2)

    def _write_json(self, text):
        self.draft.write_text(text)
        command = [sys.executable, ct.__file__, 'write', '--repo', str(self.repo),
                   '--store', str(self.store), '--json', str(self.draft)]
        run = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads(run.stdout)
        return data, ct.parse_checkpoint(Path(data['path']).read_text())[1]

    def test_fenced_resume_heading_before_real_section_is_content(self):
        fenced = '\n```\n## Resume prompt\nFAKE\n```\n'
        text = self.draft.read_text().replace('\n## Resume prompt', fenced + '\n## Resume prompt', 1)
        data, body = self._write_json(text)
        self.assertTrue(data['resume_prompt'].startswith('None.\n\n' + ct.RESUME_MARKER))
        self.assertNotIn('FAKE', data['resume_prompt'])
        self.assertIn(fenced, body)
        self.assertEqual(body.count(ct.RESUME_MARKER), 2)
        self.assertLess(body.index('FAKE'), body.index(ct.RESUME_MARKER))
        real = body.index('\n## Resume prompt\n\nNone.')
        self.assertLess(real, body.index(ct.RESUME_MARKER))
        self.assertLess(body.index(ct.RESUME_MARKER), body.index('\n## Objective and acceptance'))

    def test_fenced_heading_inside_resume_section_does_not_end_it(self):
        text = self.draft.read_text().replace(
            '## Resume prompt\n\nNone.\n', '## Resume prompt\n\nGo.\n```\n## X\n```\nDone.\n', 1)
        data, body = self._write_json(text)
        self.assertTrue(data['resume_prompt'].startswith('Go.\n```\n## X\n```\nDone.\n\n' + ct.RESUME_MARKER))
        self.assertLess(body.index('Done.'), body.index(ct.RESUME_MARKER))

    def test_nbsp_after_closing_fence_does_not_close_block(self):
        text = '```\n## Hidden\n```\u00a0\n## Hidden\n```\n## Real\n'
        self.assertEqual([title for title, _, _ in ct._headings(text)], ['Real'])

    def test_symlink_store_is_rejected(self):
        target = Path(self.tmp.name) / 'target'
        target.mkdir()
        self.store.symlink_to(target, target_is_directory=True)
        with self.assertRaises(OSError):
            ct.write_checkpoint(self.draft, self.args)
        self.assertEqual(list(target.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
