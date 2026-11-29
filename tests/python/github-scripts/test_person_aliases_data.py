#!/usr/bin/env python3
"""Structural checks for the committed public/data/person-aliases.json.

Run directly:

    python3 tests/python/github-scripts/test_person_aliases_data.py

or via pytest (just test-python).
"""

import json
import os
import re
import unittest

ALIAS_FILE = os.path.join(os.path.dirname(__file__),
                          '..', '..', '..',
                          'public', 'data', 'person-aliases.json')
UUIDISH = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-'
                    r'[0-9a-f]{4}-[0-9a-f]{12}$')


class PersonAliasesDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(ALIAS_FILE, encoding='utf-8') as f:
            cls.data = json.load(f)

    def test_top_level_shape(self):
        self.assertEqual(sorted(self.data), ['aliases', 'rejected'])
        self.assertIsInstance(self.data['aliases'], dict)
        self.assertIsInstance(self.data['rejected'], list)

    def test_alias_values_differ_from_keys(self):
        for old, new in self.data['aliases'].items():
            self.assertNotEqual(
                old, new,
                'alias entry maps %r to itself' % old)

    def test_file_is_transitively_closed(self):
        # The runtime's single-hop guarantee (person-aliases.js) rests
        # on this: no alias target may itself be an alias key. A chain
        # like {a: b, b: c} would split the person into disagreeing ID
        # sets at runtime. The generator maintains the invariant on
        # every write; this pin catches hand edits before they merge.
        aliases = self.data['aliases']
        self.assertTrue(
            set(aliases.values()).isdisjoint(aliases),
            'alias file contains a chain: some target is itself a key')

    def test_ids_are_uuid_shaped(self):
        for old, new in self.data['aliases'].items():
            for pid in (old, new):
                self.assertRegex(
                    pid, UUIDISH, 'not a UUID-shaped person id: %r' % pid)
        for pair in self.data['rejected']:
            self.assertEqual(len(pair), 2)
            for pid in pair:
                self.assertRegex(
                    pid, UUIDISH, 'not a UUID-shaped person id: %r' % pid)

    def test_keys_sorted_for_stable_diffs(self):
        self.assertEqual(list(self.data['aliases']),
                         sorted(self.data['aliases']))


if __name__ == '__main__':
    unittest.main()
