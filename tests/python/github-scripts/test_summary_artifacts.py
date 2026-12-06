#!/usr/bin/env python3
"""Tests for .github/scripts/summary_artifacts.py — run directly:

    python3 tests/python/github-scripts/test_summary_artifacts.py

or via pytest (just test-python).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import glob
import json
import re
import tempfile
import unittest

from summary_artifacts import (
    DISCIPLINE_TABLE,
    LADDER_DISCIPLINES,
    SKILL_CLASSES,
    canonical,
    classify_discipline,
    iter_entries,
    load_alias_map,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__),
                                         '..', '..', '..'))
CLUB_STATS_JS = os.path.join(REPO_ROOT, 'public', 'js',
                            'club-stats-page.js')


class ClassifyDisciplineTest(unittest.TestCase):
    def test_classify_discipline(self):
        self.assertEqual(SKILL_CLASSES, ('A', 'B', 'C', 'D'))
        self.assertEqual(LADDER_DISCIPLINES,
                         ('Finfelt', 'Grovfelt', 'Militærfelt',
                          'Revolverfelt'))
        self.assertEqual(classify_discipline('Finfelt'), 'ladder')
        self.assertEqual(classify_discipline('25m finpistol'), 'pb')
        # T96 grov is 'pb' per DISCIPLINE_TABLE (every T96 øvelse is a
        # score-based program); the task's Step-1 sketch wrote 'open',
        # but the interface table is the contract later tasks import.
        self.assertEqual(classify_discipline('T96 grov'), 'pb')
        self.assertEqual(classify_discipline('Magnumfelt 1'), 'open')
        self.assertEqual(classify_discipline('25m NAIS fin'), 'pb')
        self.assertIsNone(classify_discipline(''))
        self.assertIsNone(classify_discipline('Ikke en øvelse'))

    def test_table_covers_every_discipline_in_the_year_files(self):
        # The maintained vocabulary must match the data exactly — a
        # name observed in a year file but missing from the table
        # classifies as None and would silently drop rows.
        observed = set()
        for branch in ('felt', 'bane'):
            for path in glob.glob(os.path.join(
                    REPO_ROOT, 'public', 'data', branch,
                    '[0-9][0-9][0-9][0-9].json')):
                with open(path, encoding='utf-8') as f:
                    data = json.load(f)
                for comp in data.get('competitions') or []:
                    for row in comp.get('results') or []:
                        observed.add(row.get('discipline'))
        self.assertEqual(
            observed - set(DISCIPLINE_TABLE), {''},
            'year files contain disciplines unknown to DISCIPLINE_TABLE')
        self.assertEqual(
            set(DISCIPLINE_TABLE) - observed, set(),
            'DISCIPLINE_TABLE names never observed in the year files')


class AlwaysOpenPinTest(unittest.TestCase):
    def test_always_open_pin(self):
        # club-stats-page.js's ALWAYS_OPEN_DISCIPLINES and the
        # generator's table must agree: a discipline the runtime
        # treats as always-open may never be ladder-classified here
        # (it is 'open' or 'pb' in DISCIPLINE_TABLE).
        with open(CLUB_STATS_JS, encoding='utf-8') as f:
            src = f.read()
        match = re.search(r'ALWAYS_OPEN_DISCIPLINES\s*=\s*\[(.*?)\]',
                          src, re.DOTALL)
        self.assertIsNotNone(
            match, 'ALWAYS_OPEN_DISCIPLINES list not found in source')
        listed = re.findall(r"'([^']*)'", match.group(1))
        self.assertTrue(listed, 'extracted an empty discipline list')
        for name in listed:
            self.assertIn(
                name, DISCIPLINE_TABLE,
                'runtime always-open name unknown to the table: %r' % name)
            self.assertIn(
                DISCIPLINE_TABLE[name], ('open', 'pb'),
                'runtime always-open discipline is ladder-classified: %r'
                % name)


class IterEntriesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        with open(os.path.join(felt, '2023.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2023, 'competitions': [{
                'id': 'c-felt', 'title': 'Feltstevne',
                'startDate': '2023-07-01T10:00:00',
                'applicableForClassification': True,
                'results': [{
                    'personId': 'old', 'name': 'Ola Nordmann',
                    'club': 'Klub A', 'discipline': 'Finfelt',
                    'class': 'B', 'position': 3, 'score': 92.0}],
            }]}, f)
        with open(os.path.join(bane, '2024.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2024, 'competitions': [{
                'id': 'c-bane', 'title': 'Banestevne',
                'startDate': '2024-08-02T00:00:00',
                'applicableForClassification': False,
                'results': [{
                    'personId': 'plain', 'name': 'Kari Nordmann',
                    'club': 'Klub B', 'discipline': 'T96 fin',
                    'class': 'A', 'position': 1, 'score': 211.0}],
            }]}, f)
        # Sidecar files the walk must never touch: mestere-*,
        # utfall-* and birthyears.json carry rows/ids of their own.
        junk_comp = {'id': 'c-junk', 'title': 'Junkstevne',
                     'startDate': '2023-06-01T00:00:00',
                     'applicableForClassification': True,
                     'results': [{'personId': 'junk', 'name': 'Junkersen',
                                  'club': '', 'discipline': 'Finfelt',
                                  'class': 'A', 'position': 1,
                                  'score': 1.0}]}
        for name, payload in (
                ('mestere-2023.json',
                 {'season': 2023, 'competitions': [junk_comp]}),
                ('utfall-2023.json',
                 {'season': 2023,
                  'competitions': [dict(junk_comp, id='c-junk2')]}),
                ('birthyears.json', {'old': 1980, 'plain': None})):
            with open(os.path.join(felt, name), 'w', encoding='utf-8') as f:
                json.dump(payload, f)
        alias_path = os.path.join(self.root, 'person-aliases.json')
        with open(alias_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {'old': 'new'},
                       'rejected': [['x', 'y']]}, f)
        self.alias_map = load_alias_map(alias_path)
        self.assertEqual(self.alias_map, {'old': 'new'})

    def test_iter_entries(self):
        entries = list(iter_entries(self.root, self.alias_map))
        # Exactly the two year-file rows — nothing from mestere-*,
        # utfall-* or birthyears.json.
        self.assertEqual(len(entries), 2)
        felt, bane = entries
        self.assertEqual(felt, {
            'personId': 'new',        # canonical through the alias map
            'name': 'Ola Nordmann',
            'club': 'Klub A',
            'discipline': 'Finfelt',
            'class': 'B',
            'position': 3,
            'score': 92.0,
            'date': '2023-07-01',     # startDate's first 10 chars
            'season': 2023,
            'branch': 'felt',
            'compId': 'c-felt',
            'compTitle': 'Feltstevne',
            'klassefoerende': True,
        })
        # Identity resolution when the id is absent from the map.
        self.assertEqual(canonical(self.alias_map, 'old'), 'new')
        self.assertEqual(canonical(self.alias_map, 'plain'), 'plain')
        self.assertEqual(bane['personId'], 'plain')
        self.assertEqual(bane['season'], 2024)
        self.assertEqual(bane['branch'], 'bane')
        self.assertEqual(bane['date'], '2024-08-02')
        self.assertFalse(bane['klassefoerende'])
        self.assertEqual(bane['compId'], 'c-bane')
        self.assertEqual(bane['compTitle'], 'Banestevne')


if __name__ == '__main__':
    unittest.main()
