import unittest

import session_events as events
import synthetic_contract as contract


class ContractTests(unittest.TestCase):
    def test_boundaries(self):
        value = contract.fmt("opaque")
        for i, template in enumerate((
                'PASSWORD=first,{V}', 'PASSWORD=&{V}', 'tool --password part;{V}',
                'credentials:\n  password: {V}', 'credentials: {password: {V}}',
                'API_KEY=\nDB_PASSWORD="{V}"', '{V}\n-----END PRIVATE KEY-----',
                '-----BEGIN PGP PRIVATE KEY BLOCK-----\n{V}', '{"Cookie": "session={V}"}',
                'redis://:{V}@host', 'curl -u me@example.com:{V}', 'curl -u "me:first {V}"',
                'Cookie: path={V}', 'glpat-{V}', 'Authorization: {V}')):
            self.assertFalse(contract.leaks(events._redact(template.replace('{V}', value)), value), i)
        for text in ('basic auth failed', 'http://localhost:3000/@vite/client',
                     'docker run -u 1000:1000', 'PWD=/path', 'a' * 50000):
            self.assertTrue(events._redact(text) == text)
        self.assertNotIn("ZZLEAKZZ", events._redact("glpat-ZZLEAKZZ"))

    def test_ambiguous_fragments_are_omitted(self):
        value = contract.gen("extra", contract.ALNUM, 32)
        for index, text in enumerate((
                'Authorization: Token {V}', 'Authorization: Digest user=a, response="{V}"',
                'https://user:a@{V}@host', 'amqp://u:a@h1,amqp://u:{V}@h2',
                'http://localhost:3000/?next=https://u:{V}@h', 'https://u:12/{V}@h',
                'API_KEY=a;DB_PASSWORD="{V}"', '{token:null,password:"{V}"}',
                'credentials:\n  "password": "{V}"', r'{\\\"password\\\": \\\"{V}\\\"}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), index)
        for text in ('docker run --user 1000:1000', 'OLDPWD=/path', 'API_KEY=""'):
            self.assertTrue(events._redact(text) == text)

    def test_unsupported_value_syntax(self):
        value = contract.gen("compound", contract.ALNUM, 32)
        for i, text in enumerate((
                "PASSWORD=aa'{V}", "PASSWORD='aa'\"{V}\"", "password: 'aa''{V}'",
                'password=f"{V}"', "PASSWORD=$'{V}'", "PASSWORD=aa\\ {V}",
                "PASSWORD=aa\\\n{V}", "password: |\n  {V}", 'password := "{V}"',
                "'password' => '{V}'", "https://me@example.com:{V}@host/x",
                "https://user:ab'{V}@host", 'password: >-\n  {V}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text in ('hotkey=true\nhotkey=true', 'PWD=/a OLDPWD=/b', 'API_KEY=\nHOST=x'):
            self.assertEqual(events._redact(text), text)
        for text, kept in [('{"key":"a", "key":"b"}', '"key"'),
                           ('curl -H "Authorization: Bearer {V}" https://h', 'https://h'),
                           ('user: Authorization: Bearer {V}', 'user: Authorization: Bearer')]:
            out = events._redact(text.replace('{V}', value))
            self.assertTrue(kept in out and not contract.leaks(out, value))

    def test_folded_and_plain_values(self):
        value = contract.gen("fold", contract.ALNUM, 32)
        for i, text in enumerate((
                'credentials:\n  - {V}', 'passphrase: aa bb {V}',
                'Authorization:\n  Basic {V}', 'Authorization: >-\n  Basic {V}',
                'Authorization: Digest username=a,\n  response="{V}"',
                'Cookie: a=1;\n  session={V}', 'Cookie: >-\n  session={V}',
                'passphrase: aa\n  bb\n  {V}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text, kept in [('Exit code 1\nAPI_KEY=abc\nError: HOST is missing', 'Error: HOST'),
                           ('TOKEN=abc123, use the other one', 'use the other one'),
                           (r'pattern \\"test', 'pattern')]:
            self.assertIn(kept, events._redact(text))

    def test_equivalent_forms_and_code_context(self):
        value = contract.gen("url", contract.ALNUM, 32)
        for i, text in enumerate((
                'https://{V}@host/org/repo.git', 'Authorization=Basic {V}',
                'Authorization=Token {V}', 'curl -uuser:{V} https://host',
                'https://example.test/?X-Goog-Signature={V}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text in ('if key == expected:', 'date -u +%Y-%m-%dT%H:%M:%SZ', 'ssh://git@host/path'):
            self.assertTrue(events._redact(text + '\nError') == text + '\nError')

    def test_command_and_comparison_context(self):
        value = contract.gen("comparison", contract.ALNUM, 32)
        for i, text in enumerate(('if password == "{V}":', 'assert token==="{V}"',
                                  'curl -sSu user:{V}', 'curl -su user:{V}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text in ('docker run -u $(id -u):$(id -g) image cmd', 'sort -u',
                     'ffuf -u https://host/x'):
            self.assertEqual(events._redact(text + '\nError: details'), text + '\nError: details')
        for text in ('sorted(items, key=len)', 'Client(api_key=key)', 'sorted(x, key=str.lower)', 'if key=="a":',
                     'token === expected', '(token: string) => void'):
            self.assertIn('Error: details', events._redact(text + '\nError: details'))

    def test_line_boundaries(self):
        value = contract.gen("break", contract.ALNUM, 32)
        for i, text in enumerate(("curl -H 'x: a; b' -u me:{V}", '--token\n{V}',
                                  'Authorization: Bearer\n{V}', 'Authorization: Basic\n{V}',
                                  'Bearer\n{V}', 'Authorization:\nBasic {V}')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text in ('token = get_token()', 'TOKEN=$(gh auth token) cmd',
                     'API_KEY=$API_KEY python x.py', 'token: string;',
                     'https://host/x?token=abc&lang=uk'):
            self.assertIn('Error: details', events._redact(text + '\nError: details'))

    def test_sibling_context(self):
        from contextlib import redirect_stdout
        from io import StringIO
        for text in ('keys.map(key => key.id)', 'token := f()', 'token = os.environ["API_TOKEN"]',
                     'API_KEY=$API_KEY cmd 2>&1 | tail', '  "key": "a",', '  "token": null,',
                     '  password: aa\n    bb'):
            out = events._redact('before\n' + text + '\n  error: boom')
            self.assertTrue('before' in out and 'boom' in out)
        out = StringIO()
        with redirect_stdout(out):
            events.print_around([{'type': 'user', 'message': {'content': [
                {'type': 'text', 'text': 'TOKEN=$X cmd'},
                {'type': 'text', 'text': 'other block'}]}}], 1, 0)
        self.assertIn('other block', out.getvalue())

    def test_ambiguous_multiline_values(self):
        value = contract.gen("literal", contract.ALNUM, 32)
        for i, text in enumerate(('credentials:\n- aa\n- {V}', '  credentials:\n  - aa\n  - {V}',
                                  'password: |\n  aa\n\n  {V}', 'password = <<EOF\n{V}\nEOF',
                                  'password = <<-EOT\n{V}\nEOT', 'password = \x60aa\n{V}\x60',
                                  'password = "aa" + "{V}"', 'password = "aa" +\n"{V}"')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)

    def test_value_continuations(self):
        value = contract.gen("continued", contract.ALNUM, 32)
        for i, text in enumerate((
                'token:\n\n{V}', 'token:\r\n \r\n{V}', 'API_KEY=\n{V}==',
                'API_KEY=\n{V}=', 'password = "aa"\n  + "{V}"',
                'token = process.env.TOKEN || "{V}"', 'token = args.token or "{V}"',
                'secret = x ??\n "{V}"', 'token = x\n  or "{V}"',
                'token = "a" || "{V}"', 'token = "a" "b{V}"')):
            with self.subTest(index=i):
                out = events._redact(text.replace('{V}', value))
                self.assertFalse(contract.leaks(out, value))

    def test_cookie_padding_and_conditionals(self):
        value = contract.fmt("opaque")
        for i, text in enumerate(('Cookie: {V}', 'cookie: {V}', 'Cookie: {V}==',
                                  'token = isProd ? "{V}" : "other"',
                                  'password = "aa" if dev else "{V}"')):
            with self.subTest(index=i):
                self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value))
        self.assertIn('npm publish', events._redact('export TOKEN=abc && npm publish'))
        self.assertIn('Error: HOST', events._redact('API_KEY=\nError: HOST is missing'))

    def test_expression_and_shell_boundaries(self):
        value = contract.gen("expr", contract.ALNUM, 32)
        for i, text in enumerate(('token = new Secret("{V}")', 'password = await login("{V}")',
                                  'token = x as string || "{V}"', 'password = "%s" % "{V}"',
                                  'token=x || "{V}"', 'token = "x"\n+ "{V}"')):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value), i)
        for text in ('TOKEN=$(gh auth token)\nif next', '+ TOKEN=abc\n+ next',
                     'tool --token abc && next', 'TOKEN=abc && next', 'TOKEN=abc || next'):
            self.assertIn('next', events._redact(text))

    def test_continued_commands_and_calls(self):
        value = contract.gen("call", contract.ALNUM, 32)
        for text, kept in [('curl -H "X-Api-Key: {V}" https://h/x', 'https://h/x'),
                           ("curl -H 'PRIVATE-TOKEN: {V}' https://h/x", 'https://h/x'),
                           ('tool --token {V} \\\n publish', 'publish')]:
            out = events._redact(text.replace('{V}', value))
            self.assertTrue(kept in out and not contract.leaks(out, value))
        for text in ('token = jwt\n  .sign(payload, "{V}")', 'password = config\n  % "{V}"',
                     r'https://h/?x=1\u0026X-Amz-Signature={V}'):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value))

    def test_diagnostic_after_delimited_credentials(self):
        value = contract.gen("diagnostic", contract.ALNUM, 32)
        for field in ('API_KEY={V}', '{"Authorization": "Bearer {V}"}',
                      "{'Authorization': 'Bearer {V}'}"):
            for error in ('/bin/sh: foo: not found', './run.sh: line 3: HOST is missing',
                          'Error: 401 from /v1/items'):
                out = events._redact(field.replace('{V}', value) + '\n' + error)
                self.assertTrue(error in out and not contract.leaks(out, value))

    def test_computed_bearer_is_not_a_complete_literal(self):
        value = contract.gen("header", contract.ALNUM, 32)
        for text in ('fmt.Sprintf("Bearer %s", "{V}")', 'format("Bearer {}", "{V}")',
                     'xhr.setRequestHeader("Authorization", "Bearer " + "{V}")',
                     'auth = "Bearer %s" % "{V}"', '"Bearer prefix" + "{V}"',
                     '"Bearer prefix"\n  + "{V}"', '"Bearer {}".format("{V}")'):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value))

    def test_excerpt_masks_before_each_cut(self):
        for width in (events.USER_WIDTH, events.FAIL_WIDTH, events.COMMAND_WIDTH,
                      events.AROUND_WIDTH, events.NEIGHBOR_WIDTH):
            with self.subTest(width=width):
                _, text, value = contract.cut_case(width)
                self.assertTrue(text.index(value) < width < len(text))
                excerpt = events._excerpt(text, width)
                self.assertNotIn(value[:8], excerpt)
                self.assertIn("<redacted", excerpt)

    def test_many_assignments(self):
        text = "API_KEY=x\n" * 10000
        self.assertTrue(events._redact(text) == "API_KEY=<redacted>\n" * 10000)

    def test_dense_fields(self):
        for item in ('"key":"a",', 'TOKEN=abc ', 'TOKEN=abc, '):
            out = events._redact(item * 10000)
            self.assertEqual(out.count("<redacted>"), 10000)

    def test_formatting_after_colon(self):
        value = contract.gen("formatted", contract.ALNUM, 32)
        for text in ('{"password": "%s" % "{V}"}', '{"Authorization": "Basic %s" % "{V}"}'):
            self.assertFalse(contract.leaks(events._redact(text.replace('{V}', value)), value))

    def test_output(self):
        contract.self_test()
        self.assertEqual(contract.run(events._redact, events.USER_WIDTH), [])


    def test_transcript_channels(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from test_session_events import user, call, result

        for case, text, _, value in list(contract.cases()) + [
                ("C34", *contract.cut_case(events.USER_WIDTH)[1:2], "", contract.cut_case(events.USER_WIDTH)[2])]:
            rows = [user("begin", "1"), user(text, "2"), call("c", text, "3"),
                    result("c", text, "4", is_error=True), user(text, "5")]
            for row, uid, parent in zip(rows, "abcde", [None, "a", "b", "c", "a"]):
                row.update(uuid=uid, parentUuid=parent)
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                events.print_events(events.collect(rows, 0), 100)
                events.print_around(rows, 4, 5)
                events.print_around(rows, 5, 5)
            self.assertTrue("(rewound, 1 tool call after it)" in out.getvalue(), case)
            self.assertFalse(contract.leaks(out.getvalue(), value), case)
            # Simulate file handoff. Agent-authored prose remains a manual check.
            from pathlib import Path
            from tempfile import TemporaryDirectory
            excerpt = events._excerpt(text, events.AROUND_WIDTH)
            self.assertFalse(contract.leaks(excerpt, value), case)
            with TemporaryDirectory() as directory:
                for name in ("draft.md", "evidence.md", "AGENTS.md"):
                    path = Path(directory) / name
                    path.write_text(excerpt, encoding="utf-8")
                    excerpt = path.read_text(encoding="utf-8")
                    self.assertFalse(contract.leaks(excerpt, value), case)


if __name__ == "__main__":
    unittest.main()
