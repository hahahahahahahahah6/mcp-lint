import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import mcp_lint as lint

SCRIPT = str(Path(__file__).resolve().parents[1] / 'mcp_lint.py')


def tool(name='read_item', description='Read an item from the store.', schema=None):
    return {'name': name, 'description': description, 'inputSchema': schema or {}}


def rules(t):
    return {f['rule'] for f in lint.lint_tool(t)['findings']}


class RobustnessTests(unittest.TestCase):
    def cli(self, *args, data=None):
        return subprocess.run([sys.executable, SCRIPT, 'audit', *args], input=data,
                              text=True, capture_output=True)

    def test_bom_and_stdin(self):
        data = json.dumps([tool()])
        with tempfile.NamedTemporaryFile() as f:
            f.write(b'\xef\xbb\xbf' + data.encode()); f.flush()
            self.assertEqual(len(lint.load_tools(f.name)), 1)
            self.assertEqual(self.cli(f.name).returncode, 0)
        self.assertEqual(self.cli('-', data=data).returncode, 0)

    def test_invalid_tools(self):
        for invalid in [7, {'name': 3}, {'description': None}]:
            with self.subTest(invalid=invalid):
                proc = self.cli('-', data=json.dumps([invalid]))
                self.assertEqual(proc.returncode, 2)
                self.assertIn('index 0', proc.stderr)
                self.assertNotIn('Traceback', proc.stderr)
                with self.assertRaises(ValueError):
                    lint.audit([invalid])
                with self.assertRaises(ValueError):
                    lint.lint_tool(invalid)

    def test_empty_and_threshold(self):
        for args in [(), ('--json',), ('--fail-under', '0')]:
            proc = self.cli('-', *args, data='[]')
            self.assertEqual(proc.returncode, 2)
            self.assertIn('no tools', proc.stderr)
        for n in ('-1', '101'):
            self.assertEqual(self.cli('-', '--fail-under', n, data='[]').returncode, 2)

    def test_json_rpc_error(self):
        proc = self.cli('-', data='{"error":{"message":"broken"}}')
        self.assertEqual(proc.returncode, 2)
        self.assertIn('JSON-RPC error: broken', proc.stderr)

    def test_tokens_and_destructive(self):
        self.assertIn('delete', lint._tokens('DBDelete'))
        self.assertEqual(lint._tokens('XMLParser'), ['xml', 'parser'])
        for verb in ('erase', 'wipe', 'truncate'):
            self.assertIn('destructive-no-confirm', rules(tool(verb + '_data')))

    def test_confirmation(self):
        for param in ('confirm', 'confirmation', 'approved', 'dry_run', 'dryRun'):
            self.assertNotIn('destructive-no-confirm', rules(tool('delete_item', schema={'properties': {param: {}}})))
        for desc in ('This is unconfirmed.', 'Proceed without confirmation.', 'No confirmation is required.', 'This is not confirmed.'):
            self.assertIn('destructive-no-confirm', rules(tool('delete_item', desc)))
        for desc in ('Ask for confirmation first.', 'Get approval before deletion.', 'Run a dry-run first.'):
            self.assertNotIn('destructive-no-confirm', rules(tool('delete_item', desc)))

    def test_pagination(self):
        for param in ('maxResults', 'perPage', 'pageToken', 'next_cursor', 'cursor_token', 'pageNumber', 'nextPageToken', 'startIndex', 'top_k'):
            self.assertNotIn('no-pagination', rules(tool('list_items', schema={'properties': {param: {}}})))
        self.assertIn('no-pagination', rules(tool('list_items', schema={'properties': {'count': {}}})))

    def test_schema_and_required(self):
        t = {'name': 'read_item', 'description': 'Read an item from the store.', 'input_schema': {'allOf': [{'properties': {'a': {'type': 'number'}}, 'required': ['a', 'missing']}, {'allOf': [{'properties': {'b': {}}}]}], 'properties': {'a': {'type': 'string'}}, 'required': ['a'] * 9 + [3]}}
        self.assertEqual(lint._properties(t)['a']['type'], 'string')
        self.assertIn('b', lint._properties(t))
        self.assertIn('undefined-required', rules(t))
        self.assertNotIn('schema-bloat', rules(t))
        self.assertNotIn('undefined-required', rules(tool(schema={'required': ['missing']})))
        self.assertNotIn('undefined-required', rules(tool(schema={'anyOf': [{'required': ['x']}]})))

    def test_description_and_duplicates(self):
        self.assertIn('short-description', rules(tool(description='   hi   ')))
        self.assertEqual(lint.find_near_duplicate_pairs([tool('---'), tool('___')]), [])
        a = tool('read_user', schema={'properties': {'user_id': {}}})
        b = tool('read_usre', schema={'properties': {'userId': {}}})
        self.assertTrue(lint.find_near_duplicate_pairs([a, b]))


if __name__ == '__main__':
    unittest.main()
