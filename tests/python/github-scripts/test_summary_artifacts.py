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

import contextlib
import glob
import io
import json
import re
import tempfile
import unittest
from datetime import date

from summary_artifacts import (
    DISCIPLINE_TABLE,
    LADDER_DISCIPLINES,
    BANE_LADDER_KRAV,
    LADDER_KRAV,
    SKILL_CLASSES,
    attach_pct,
    build_clubs_artifact,
    build_persons_artifact,
    canonical,
    classify_discipline,
    comp_is_valid,
    compute_arrangert,
    count_utfall,
    dedupe_entries,
    derive_plausibility_bands,
    empty_medals,
    group_by_comp,
    infer_current_class,
    iter_entries,
    iter_mestere,
    load_alias_map,
    main,
    medal_counts,
    normalize_club,
    window_bounds,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__),
                                         '..', '..', '..'))
CLUB_STATS_JS = os.path.join(REPO_ROOT, 'public', 'js',
                            'club-stats-page.js')
STEVNER_PAGE_JS = os.path.join(REPO_ROOT, 'public', 'js',
                               'stevner-page.js')


def make_entry(comp_id, discipline, score, *, season=2024, branch='felt',
               klassefoerende=True, personId='p1'):
    """One flat entry shaped exactly like iter_entries yields it."""
    return {
        'personId': personId,
        'name': 'Skytter',
        'club': 'Klub A',
        'discipline': discipline,
        'class': 'B',
        'position': 1,
        'score': score,
        'date': '2024-07-01',
        'season': season,
        'branch': branch,
        'compId': comp_id,
        'compTitle': 'Stevne',
        'klassefoerende': klassefoerende,
    }


def one_row_comp(comp_id, discipline, score, **kwargs):
    """A single-row comp (best = the row's score) via group_by_comp,
    so the validity/pct tests exercise the real grouping path."""
    return group_by_comp(
        [make_entry(comp_id, discipline, score, **kwargs)])[0]


def sim_entry(season, cls, pct):
    """One shooter's row in one ladder øvelse from a valid comp — the
    exact {season, date, class, pct} projection infer_current_class
    consumes (pct as attached by attach_pct; class may be a
    non-ladder class like Åpen)."""
    return {'season': season, 'date': '%d-07-01' % season,
            'class': cls, 'pct': pct}


def sim_registration(season, cls):
    """A placeholder-row registration in one ladder øvelse — the
    {season, class} projection build_persons_artifact feeds
    infer_current_class for a DNS/DNF row's submitted class (owner
    ruling 2026-12-06, round 3): the register does not accept an
    entry below the shooter's held class, so the registration's
    class is a report — but with no result behind it, never
    participation."""
    return {'season': season, 'class': cls, 'registration': True}


def sim_score_entry(season, cls, score, pct):
    """sim_entry plus the score a bane ladder row carries — bane krav
    are absolute points (tabell 5), so the score basis is what the
    inference reads there; pct is present (attach_pct sets it for
    every comp) and deliberately misleading in the tests that use
    this helper, proving the basis switch."""
    return {'season': season, 'date': '%d-07-01' % season,
            'class': cls, 'pct': pct, 'score': score}


def artifact_entry(personId, date_, season, branch, *, club='Klub A',
                   name='Skytter', discipline='Finfelt', klass='B',
                   position=None, score=None, compId='c1',
                   compTitle='Stevne', klassefoerende=True):
    """One flat entry shaped exactly like iter_entries yields it, with
    every field the artifact builders read under the test's control."""
    return {
        'personId': personId,
        'name': name,
        'club': club,
        'discipline': discipline,
        'class': klass,
        'position': position,
        'score': score,
        'date': date_,
        'season': season,
        'branch': branch,
        'compId': compId,
        'compTitle': compTitle,
        'klassefoerende': klassefoerende,
    }


def medal_row(scope, lag, medal, personId, club, year, name='Skytter',
              teamId=None, podiumId=None):
    """One row shaped exactly like iter_mestere yields it (teamId is
    None on individual rows; team rows carry the podium identity,
    podiumId — the dedupe identity — equals it on team rows)."""
    return {'scope': scope, 'lag': lag, 'medal': medal,
            'personId': personId, 'name': name, 'club': club,
            'year': year, 'teamId': teamId, 'podiumId': podiumId}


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


class NormalizeClubParityTest(unittest.TestCase):
    def test_normalize_club_pinned_to_the_js_source(self):
        # normalize_club must mirror StandplassStevnerPage.normalizeClub
        # EXACTLY (the drilldown's Arrangerte stevner match runs it on
        # both sides, and compute_arrangert ported it for the artifact
        # side). The reference here is built FROM the JS source: the
        # replace chain is regex-extracted from stevner-page.js and
        # replayed step by step, so any drift on either side fails.
        with open(STEVNER_PAGE_JS, encoding='utf-8') as f:
            src = f.read()
        chain = re.search(
            r"function normalizeClub\(s\) \{\s*"
            r"return String\(s == null \? '' : s\)\.toLowerCase\(\)"
            r"(.*?)\}",
            src, re.DOTALL)
        self.assertIsNotNone(
            chain, 'normalizeClub chain not found in stevner-page.js')
        steps = re.findall(r"\.replace\(/([^/]+)/g, '([^']*)'\)",
                           chain.group(1))
        self.assertEqual(
            len(steps), 4,
            'expected the æ/ø/å + strip replace chain, got %r' % (steps,))

        def js_normalize(value):
            text = '' if value is None else str(value)
            text = text.lower()
            for pattern, repl in steps:
                text = re.sub(pattern, repl, text)
            return text

        # æ/ø/å (upper and lower), punctuation, mixed case,
        # None/empty, digits.
        names = [
            None, '', 'Sola Pistolklubb', 'SOLA PISTOLKLUBB',
            'Ærlig Øks Ås', 'æØå Skytterlag', 'Frøya Skytterlag',
            'Ålesund PK', 'St. Olav Skytterlag', 'Klub & Sønner',
            'Nordre-Follo_PK 42!', 'Skytterlag 2021', 12345, 42,
        ]
        for name in names:
            self.assertEqual(
                normalize_club(name), js_normalize(name),
                'normalize_club drifted from the JS chain on %r' % (name,))

    def test_pinned_values(self):
        # A few hand-computed values pinning the chain's behaviour
        # independently of the source-extraction machinery.
        self.assertEqual(normalize_club(None), '')
        self.assertEqual(normalize_club(''), '')
        self.assertEqual(normalize_club('Ærlig Øks Ås'), 'aerligoksas')
        self.assertEqual(normalize_club('Frøya Skytterlag'),
                         'froyaskytterlag')
        self.assertEqual(normalize_club('Nordre-Follo_PK 42!'),
                         'nordrefollopk42')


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
            }, {
                # The result system's placeholder row for a DNS: a
                # real comp, a real person, position 1 (alone in the
                # øvelse), score 0 — never a result, never activity.
                'id': 'c-dns', 'title': 'Grovpistolstevne',
                'startDate': '2024-09-14T00:00:00',
                'applicableForClassification': True,
                'results': [
                    {'personId': 'plain', 'name': 'Kari Nordmann',
                     'club': 'Klub B', 'discipline': '25m grovpistol',
                     'class': 'A', 'position': 1, 'score': 0.0},
                    {'personId': 'plain', 'name': 'Kari Nordmann',
                     'club': 'Klub B', 'discipline': '25m grovpistol',
                     'class': 'A', 'position': 2, 'score': 521.0},
                    {'personId': 'old', 'name': 'Ola Nordmann',
                     'club': 'Klub A', 'discipline': '25m grovpistol',
                     'class': 'C', 'position': 1, 'score': -5.0}],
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
        # Exactly the three result rows — nothing from mestere-*,
        # utfall-* or birthyears.json, and none of the placeholder
        # rows (score 0 and score -5 are non-results, not activity).
        self.assertEqual(len(entries), 3)
        felt, bane, grov = entries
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
        # The placeholder rows never surface: Kari's DNS row (score
        # 0.0, position 1) and Ola's negative junk are skipped while
        # her real 521.0 row in the same øvelse survives.
        self.assertEqual(grov['personId'], 'plain')
        self.assertEqual(grov['discipline'], '25m grovpistol')
        self.assertEqual(grov['score'], 521.0)
        self.assertEqual(grov['position'], 2)
        self.assertEqual(grov['date'], '2024-09-14')
        self.assertTrue(grov['klassefoerende'])
        self.assertFalse(any(e['score'] is not None and e['score'] <= 0
                             for e in entries),
                         'no non-positive score survives the walk')

    def test_placeholders_included_on_demand(self):
        # include_placeholders=True (owner ruling 2026-12-06, round
        # 3: the submitted class on a placeholder row feeds the
        # startkort) surfaces the non-result rows marked
        # 'placeholder': True — the default walk keeps dropping them,
        # and real rows never carry the flag.
        included = list(iter_entries(self.root, self.alias_map,
                                     include_placeholders=True))
        self.assertEqual(len(included), 5)
        marked = [e for e in included if e.get('placeholder')]
        self.assertEqual(
            sorted((e['personId'], e['score']) for e in marked),
            [('new', -5.0), ('plain', 0.0)])
        for entry in marked:
            self.assertEqual(entry['discipline'], '25m grovpistol')
            self.assertTrue(entry['klassefoerende'])
        for entry in included:
            if not entry.get('placeholder'):
                self.assertNotIn('placeholder', entry)


class DedupeEntriesTest(unittest.TestCase):
    def setUp(self):
        # One comp cross-listed in the felt and the bane year file
        # (7 real comps are), one row duplicated inside the felt file
        # itself, and one person's genuine double registration in a
        # single comp/øvelse — the three shapes dedupe_entries must
        # tell apart.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        comp = {'id': 'c-shared', 'title': 'Delt stevne',
                'startDate': '2025-07-01T00:00:00',
                'applicableForClassification': True,
                'results': [
                    # Cross-listed: verbatim in the bane year file
                    # too (personId through the alias map).
                    {'personId': 'old', 'name': 'Anne', 'club': 'Klub A',
                     'discipline': 'Finfelt', 'class': 'B',
                     'position': 1, 'score': 100.0},
                    # Duplicated inside this one file: identical row
                    # twice.
                    {'personId': 'p2', 'name': 'Britt', 'club': 'Klub A',
                     'discipline': 'Finfelt', 'class': 'B',
                     'position': 2, 'score': 90.0},
                    {'personId': 'p2', 'name': 'Britt', 'club': 'Klub A',
                     'discipline': 'Finfelt', 'class': 'B',
                     'position': 2, 'score': 90.0},
                    # A genuine double registration: same person,
                    # same comp and øvelse, different scores.
                    {'personId': 'p3', 'name': 'Cecilie',
                     'club': 'Klub B', 'discipline': 'Finfelt',
                     'class': 'C', 'position': 5, 'score': 80.0},
                    {'personId': 'p3', 'name': 'Cecilie',
                     'club': 'Klub B', 'discipline': 'Finfelt',
                     'class': 'C', 'position': 4, 'score': 85.0},
                ]}
        with open(os.path.join(felt, '2025.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2025, 'competitions': [comp]}, f)
        with open(os.path.join(bane, '2025.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2025,
                       'competitions': [dict(
                           comp, results=comp['results'][:1])]}, f)
        alias_path = os.path.join(self.root, 'person-aliases.json')
        with open(alias_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {'old': 'new'}, 'rejected': []}, f)
        self.alias_map = load_alias_map(alias_path)

    def _deduped(self):
        return list(dedupe_entries(
            iter_entries(self.root, self.alias_map)))

    def test_cross_listed_comp_yields_each_row_once(self):
        # The same comp listed in both a felt and a bane year file
        # with identical rows: each row yields exactly once, and the
        # survivor is the walk's first occurrence (felt before bane,
        # years ascending) — deterministic.
        raw = list(iter_entries(self.root, self.alias_map))
        self.assertEqual(len(raw), 6)
        rows = [e for e in self._deduped() if e['personId'] == 'new']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['branch'], 'felt')

    def test_row_duplicated_inside_one_file_yields_once(self):
        rows = [e for e in self._deduped() if e['personId'] == 'p2']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['score'], 90.0)

    def test_double_registration_with_different_scores_stays(self):
        # Two rows for the same person in the same comp/øvelse with
        # different scores are genuinely distinct results — they stay
        # two rows.
        rows = [e for e in self._deduped() if e['personId'] == 'p3']
        self.assertEqual(sorted(r['score'] for r in rows), [80.0, 85.0])

    def test_dedupe_leaves_four_distinct_rows(self):
        # 6 raw rows, 4 distinct identities: the cross-listed p1,
        # the in-file-duplicated p2 and the two double-registration
        # p3 rows, in walk order.
        self.assertEqual([e['personId'] for e in self._deduped()],
                         ['new', 'p2', 'p3', 'p3'])


class GroupByCompTest(unittest.TestCase):
    def test_one_dict_per_comp_and_discipline(self):
        entries = [
            make_entry('c1', 'Finfelt', 92.0, personId='a'),
            make_entry('c1', 'Finfelt', 105.0, personId='b'),
            make_entry('c1', 'Grovfelt', 88.0, personId='a'),
            make_entry('c2', 'Finfelt', 300.0, personId='a', season=2023,
                       branch='bane', klassefoerende=False),
        ]
        comps = group_by_comp(entries)
        self.assertEqual(len(comps), 3)
        by_key = {(c['compId'], c['discipline']): c for c in comps}
        fin1 = by_key[('c1', 'Finfelt')]
        self.assertEqual(fin1['season'], 2024)
        self.assertEqual(fin1['branch'], 'felt')
        self.assertTrue(fin1['klassefoerende'])
        self.assertEqual([r['personId'] for r in fin1['rows']], ['a', 'b'])
        self.assertEqual(fin1['best'], 105.0)
        # Same comp, other discipline: its own group, own rows.
        grov = by_key[('c1', 'Grovfelt')]
        self.assertEqual([r['personId'] for r in grov['rows']], ['a'])
        self.assertEqual(grov['best'], 88.0)
        # Same discipline in another comp: a separate group.
        fin2 = by_key[('c2', 'Finfelt')]
        self.assertEqual(fin2['season'], 2023)
        self.assertEqual(fin2['branch'], 'bane')
        self.assertFalse(fin2['klassefoerende'])
        self.assertEqual(fin2['best'], 300.0)

    def test_best_is_max_ignoring_null_scores(self):
        entries = [
            make_entry('c1', 'Finfelt', None, personId='a'),
            make_entry('c1', 'Finfelt', 70.0, personId='b'),
            make_entry('c1', 'Finfelt', 90.0, personId='c'),
            make_entry('c1', 'Finfelt', None, personId='d'),
        ]
        comps = group_by_comp(entries)
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]['best'], 90.0)

    def test_best_is_none_when_every_score_is_null(self):
        entries = [make_entry('c1', 'Finfelt', None, personId='a'),
                   make_entry('c1', 'Finfelt', None, personId='b')]
        comps = group_by_comp(entries)   # must raise no exception
        self.assertEqual(len(comps), 1)
        self.assertIsNone(comps[0]['best'])
        self.assertEqual(len(comps[0]['rows']), 2)

    def test_accepts_a_generator_of_entries(self):
        entries = iter([make_entry('c1', 'Finfelt', 92.0)])
        comps = group_by_comp(entries)
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]['best'], 92.0)


class DerivePlausibilityBandsTest(unittest.TestCase):
    def test_bands_match_hand_computed_p5_and_median(self):
        # Finfelt: 21 True-flagged bests, sorted [90, 100, 101, ...,
        # 119]. Nearest-rank p5: rank ceil(21*5/100) = 2 -> the 2nd
        # smallest = 100. Median = 11th value = 109 -> hi = 1.5*109.
        finfelt = [one_row_comp('ff-%d' % i, 'Finfelt', best)
                   for i, best in enumerate([90] + list(range(100, 120)))]
        # Grovfelt: 2 bests [200, 300]. p5 rank ceil(2*5/100) = 1 ->
        # the smallest = 200. Median 250 -> hi = 375.
        grovfelt = [one_row_comp('gf-%d' % i, 'Grovfelt', best)
                    for i, best in enumerate([200.0, 300.0])]
        # False-flagged ladder comps, non-tracked comps and
        # True-flagged comps without a best never shape the bands.
        false_flagged = [one_row_comp('ff-false', 'Finfelt', 99999.0,
                                      klassefoerende=False)]
        non_tracked = [one_row_comp('pb-1', 'T96 fin', 570.0)]
        no_best = [one_row_comp('rv-none', 'Revolverfelt', None)]
        bands = derive_plausibility_bands(
            finfelt + grovfelt + false_flagged + non_tracked + no_best)
        self.assertEqual(bands['Finfelt'], {'lo': 100, 'hi': 163.5})
        self.assertEqual(bands['Grovfelt'], {'lo': 200.0, 'hi': 375.0})
        # Only class-tracked disciplines of True-flagged comps get
        # bands.
        self.assertEqual(set(bands), {'Finfelt', 'Grovfelt'})

    def test_no_bands_without_true_flagged_ladder_bests(self):
        false_flagged = [one_row_comp('mf-false', 'Militærfelt', 250.0,
                                      klassefoerende=False)]
        self.assertEqual(derive_plausibility_bands(false_flagged), {})
        self.assertEqual(derive_plausibility_bands([]), {})

    def test_zero_best_true_flagged_comp_never_lowers_lo(self):
        # A True-flagged comp with best 0.0 is junk data that
        # comp_is_valid already rejects — it must not shape the band
        # either: including the zero moves Grovfelt's lo down and
        # lets other low-best comps validate (4 real True-flagged
        # Grovfelt comps have best 0.0).
        comps = [one_row_comp('gf-zero', 'Grovfelt', 0.0),
                 one_row_comp('gf-a', 'Grovfelt', 200.0),
                 one_row_comp('gf-b', 'Grovfelt', 300.0)]
        bands = derive_plausibility_bands(comps)
        self.assertEqual(bands['Grovfelt'], {'lo': 200.0, 'hi': 375.0})


class CompIsValidTest(unittest.TestCase):
    def setUp(self):
        self.bands = {'Finfelt': {'lo': 100.0, 'hi': 163.5}}

    def test_false_flag_is_invalid_regardless_of_scores(self):
        # In-band score, non-ladder, and no bands at all: still invalid.
        ladder = one_row_comp('c1', 'Finfelt', 150.0,
                              klassefoerende=False)
        non_ladder = one_row_comp('c2', '25m finpistol', 570.0,
                                  klassefoerende=False)
        self.assertFalse(comp_is_valid(ladder, self.bands))
        self.assertFalse(comp_is_valid(non_ladder, self.bands))
        self.assertFalse(comp_is_valid(ladder, {}))

    def test_true_ladder_best_must_be_within_the_closed_band(self):
        self.assertTrue(comp_is_valid(
            one_row_comp('c-ok', 'Finfelt', 150.0), self.bands))
        self.assertTrue(comp_is_valid(
            one_row_comp('c-lo', 'Finfelt', 100.0), self.bands))
        self.assertTrue(comp_is_valid(
            one_row_comp('c-hi', 'Finfelt', 163.5), self.bands))
        # Junk-low best (below lo) and best above hi are invalid.
        self.assertFalse(comp_is_valid(
            one_row_comp('c-low', 'Finfelt', 40.0), self.bands))
        self.assertFalse(comp_is_valid(
            one_row_comp('c-high', 'Finfelt', 300.0), self.bands))

    def test_true_non_tracked_is_valid_without_any_band(self):
        # Bands apply to class-tracked øvelser only (felt and bane
        # ladders alike); a True-flagged pb/open comp is valid on
        # flag and best alone.
        pb = one_row_comp('c-pb', 'T96 fin', 570.0)
        open_d = one_row_comp('c-open', 'Magnumfelt 1', 44.0)
        self.assertTrue(comp_is_valid(pb, self.bands))
        self.assertTrue(comp_is_valid(open_d, self.bands))
        self.assertTrue(comp_is_valid(pb, {}))
        # A bane ladder øvelse is tracked now: without a band its
        # comps cannot be validated (the same rule the felt ladders
        # follow).
        bane = one_row_comp('c-bane', '25m finpistol', 570.0)
        self.assertFalse(comp_is_valid(bane, self.bands))
        self.assertTrue(comp_is_valid(
            bane, {'25m finpistol': {'lo': 1.0, 'hi': 10000.0}}))

    def test_all_null_scores_comp_stays_invalid(self):
        # True-flagged ladder comp whose rows are all score-None: best
        # is None, and the band comparison must not raise.
        comp = one_row_comp('c-none', 'Finfelt', None)
        self.assertFalse(comp_is_valid(comp, self.bands))
        self.assertFalse(comp_is_valid(comp, {}))

    def test_nonpositive_best_is_invalid(self):
        # "Comps with best None or <= 0 get no pcts and are invalid"
        # — for ladder and non-ladder comps alike.
        ladder_zero = one_row_comp('c-z1', 'Finfelt', 0.0)
        non_ladder_zero = one_row_comp('c-z2', '25m finpistol', 0.0)
        self.assertFalse(comp_is_valid(ladder_zero, self.bands))
        self.assertFalse(comp_is_valid(non_ladder_zero, self.bands))

    def test_true_ladder_without_a_band_is_invalid(self):
        comp = one_row_comp('c-nb', 'Militærfelt', 150.0)
        self.assertFalse(comp_is_valid(comp, self.bands))


class AttachPctTest(unittest.TestCase):
    def test_pct_is_exactly_100_score_over_best(self):
        entries = [make_entry('c1', 'Finfelt', 150.0, personId='a'),
                   make_entry('c1', 'Finfelt', 200.0, personId='b'),
                   make_entry('c1', 'Finfelt', 100.0, personId='c')]
        comps = group_by_comp(entries)   # best = 200.0
        self.assertEqual(comps[0]['best'], 200.0)
        attach_pct(comps)
        pcts = {r['personId']: r['pct'] for r in comps[0]['rows']}
        self.assertEqual(pcts, {'a': 75.0, 'b': 100.0, 'c': 50.0})

    def test_pct_is_an_unrounded_float(self):
        entries = [make_entry('c1', 'Grovfelt', 90.0, personId='a'),
                   make_entry('c1', 'Grovfelt', 33.0, personId='b')]
        comps = group_by_comp(entries)   # best = 90.0
        attach_pct(comps)
        by_person = {r['personId']: r for r in comps[0]['rows']}
        self.assertIsInstance(by_person['b']['pct'], float)
        self.assertEqual(by_person['b']['pct'], 100 * 33 / 90)
        self.assertNotEqual(by_person['b']['pct'],
                            round(100 * 33 / 90, 2))

    def test_comps_without_a_positive_best_get_no_pcts(self):
        # best None and best 0: no pcts anywhere, no exception.
        entries = [make_entry('c1', 'Finfelt', None),
                   make_entry('c2', 'Grovfelt', 0.0)]
        comps = group_by_comp(entries)
        attach_pct(comps)
        for comp in comps:
            for row in comp['rows']:
                self.assertNotIn('pct', row)

    def test_null_scored_row_gets_no_pct(self):
        # A numeric-best comp with a null-scored row: pct only where a
        # score exists (100 * None / best would raise).
        entries = [make_entry('c1', 'Finfelt', 90.0, personId='a'),
                   make_entry('c1', 'Finfelt', None, personId='b')]
        comps = group_by_comp(entries)
        attach_pct(comps)
        by_person = {r['personId']: r for r in comps[0]['rows']}
        self.assertEqual(by_person['a']['pct'], 100.0)
        self.assertNotIn('pct', by_person['b'])


class InferCurrentClassTest(unittest.TestCase):
    def test_opprykk_then_missed_krav(self):
        # 2024: seed B, pct 97.5 meets the A krav -> A at the
        # 2024->2025 boundary. 2025: participated below 97 -> nedrykk
        # one step only (A->B) at the 2025->2026 boundary. 2026 has no
        # entries and is the current season — inert either way.
        entries = [sim_entry(2024, 'B', 97.5),
                   sim_entry(2025, 'A', 90.0)]
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'B', 'sesong': 2025})

    def test_seed_lowest_started(self):
        # First observed season with starts in both A and B: the
        # lowest started class is the strongest seed (an opt-up reads
        # high; you cannot start below your held class) -> B, even
        # though the A start's pct meets the A krav — the in-progress
        # season applies no transition.
        entries = [sim_entry(2026, 'A', 97.5),
                   sim_entry(2026, 'B', 90.0)]
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'B', 'sesong': 2026})

    def test_data_correction(self):
        # Held A after 2023; a later valid entry starts B — data
        # beats simulation, held resets to B (a start below held is
        # impossible under the reglement, so the simulation read
        # high). The current season applies no transition after the
        # correction.
        entries = [sim_entry(2023, 'A', 98.0),
                   sim_entry(2026, 'B', 50.0)]
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'B', 'sesong': 2026})

    def test_opprykk_highest_krav(self):
        # C shooter, 2023 pct 97.5: the highest class whose krav was
        # met is A, so the class jumps C->A in one boundary (no
        # intermediate B season).
        entries = [sim_entry(2023, 'C', 97.5)]
        self.assertEqual(infer_current_class(entries, 2024),
                         {'klasse': 'A', 'sesong': 2023})

    def test_nedrykk_floor_at_c(self):
        # C shooter participates below the B krav: nedrykk floors at
        # C — never below.
        entries = [sim_entry(2024, 'C', 60.0)]
        self.assertEqual(infer_current_class(entries, 2025),
                         {'klasse': 'C', 'sesong': 2024})

    def test_d_expiry(self):
        # D is a beginner class: after a season with participation and
        # no higher krav met, D becomes C for 2023...
        self.assertEqual(
            infer_current_class([sim_entry(2022, 'D', 60.0)], 2023),
            {'klasse': 'C', 'sesong': 2022})
        # ...unless a higher krav was met — then the opprykk result.
        self.assertEqual(
            infer_current_class([sim_entry(2022, 'D', 97.0)], 2023),
            {'klasse': 'A', 'sesong': 2022})

    def test_inactivity_stays(self):
        # Held B after 2023; 2024 has no entries in the øvelse —
        # inactivity never demotes.
        entries = [sim_entry(2023, 'B', 90.0)]
        self.assertEqual(infer_current_class(entries, 2025),
                         {'klasse': 'B', 'sesong': 2023})

    def test_in_progress_inert(self):
        # B shooter meets the A krav pct in the current, incomplete
        # season — no transition applies until the season completes.
        entries = [sim_entry(2024, 'B', 90.0),
                   sim_entry(2026, 'B', 97.5)]
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'B', 'sesong': 2026})

    def test_non_ladder_entries_count_as_participation(self):
        # Entries only in a non-ladder class (Åpen) never seed or
        # correct the held class: no ladder-class entry ever, nothing
        # to display.
        only_open = [sim_entry(2023, 'Åpen', 90.0),
                     sim_entry(2024, 'Åpen', 95.0)]
        self.assertIsNone(infer_current_class(only_open, 2025))
        # But they count as participation: a B shooter whose only
        # 2024 entry is Åpen, below the B krav, is demoted one step.
        demoted = [sim_entry(2023, 'B', 90.0),
                   sim_entry(2024, 'Åpen', 70.0)]
        self.assertEqual(infer_current_class(demoted, 2025),
                         {'klasse': 'C', 'sesong': 2024})
        # And as krav basis: a C shooter is promoted on an Åpen pct.
        promoted = [sim_entry(2023, 'C', 60.0),
                    sim_entry(2024, 'Åpen', 90.0)]
        self.assertEqual(infer_current_class(promoted, 2025),
                         {'klasse': 'B', 'sesong': 2024})

    def test_floor_boundary(self):
        self.assertEqual(LADDER_KRAV, {'A': 97.0, 'B': 85.0})
        # 96.99 does not meet the 97.0 A krav — only the B krav was
        # met, so the C shooter is promoted to B, not A.
        self.assertEqual(
            infer_current_class([sim_entry(2024, 'C', 96.99)], 2025),
            {'klasse': 'B', 'sesong': 2024})
        # 97.0 exactly does meet it.
        self.assertEqual(
            infer_current_class([sim_entry(2024, 'C', 97.0)], 2025),
            {'klasse': 'A', 'sesong': 2024})

    def test_stray_d_start_never_corrects_below_c(self):
        # Owner ruling 2026-12-06 (the Militærfelt case): held C
        # through 2025, then a single 2026 (in-progress) start
        # entered as D keeps C. D is only open to shooters who have
        # never started above it (Fellesreglementet §2.4.2.1: D
        # expires with participation), so a D start after other
        # classes is bad submitted data, never a correction.
        entries = [sim_entry(season, 'C', 80.0)
                   for season in range(2021, 2026)]
        entries.append(sim_entry(2026, 'D', 70.0))
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'C', 'sesong': 2026})

    def test_stray_d_dropped_from_a_mixed_season(self):
        # A season mixing C and D starts reads C: the C start proves
        # the shooter is past D, so the D is the same bad data even
        # within the season it appears in.
        self.assertEqual(
            infer_current_class([sim_entry(2024, 'C', 80.0),
                                 sim_entry(2024, 'D', 70.0)], 2025),
            {'klasse': 'C', 'sesong': 2024})
        # And as the seed: a mixed first observed season seeds C,
        # never D.
        self.assertEqual(
            infer_current_class([sim_entry(2024, 'D', 70.0),
                                 sim_entry(2024, 'C', 80.0)], 2025),
            {'klasse': 'C', 'sesong': 2024})

    def test_d_only_season_still_expires_after_ladder(self):
        # A D held legitimately (seeded D) expires to C at its first
        # completed season's end; a later D-only season then leaves
        # held C untouched (nothing left to set — the stray-D floor).
        self.assertEqual(
            infer_current_class([sim_entry(2022, 'D', 60.0),
                                 sim_entry(2024, 'D', 60.0)], 2025),
            {'klasse': 'C', 'sesong': 2024})

    def test_starts_carry_the_truth_upward(self):
        # Owner ruling 2026-12-06: the lowest class reported for a
        # season is the shooter's class — a season started above held
        # raises held (an official promotion visible through the
        # starts, e.g. from results outside this dataset), not only
        # the krav machinery. In-progress season: no transition
        # applies after the start.
        self.assertEqual(
            infer_current_class([sim_entry(2023, 'C', 60.0),
                                 sim_entry(2026, 'B', 80.0)], 2026),
            {'klasse': 'B', 'sesong': 2026})

    def test_registration_only_seeds_the_class(self):
        # Owner ruling 2026-12-06, round 3: the class submitted on a
        # placeholder row (a DNS/DNF that never fired) is a real
        # indication — the register does not accept entries below
        # the held class. An øvelse with nothing but one
        # registration reports that class; with no result behind it
        # there is no nedrykk and no D expiry (inactivity never
        # demotes).
        self.assertEqual(
            infer_current_class([sim_registration(2025, 'A')], 2026),
            {'klasse': 'A', 'sesong': 2025})

    def test_registration_only_season_never_demotes(self):
        # Held A; a later season carries only a stray D registration
        # — the D floor drops the report, and with no results that
        # season there is nothing to demote on.
        entries = [sim_entry(2023, 'A', 98.0),
                   sim_registration(2024, 'D')]
        self.assertEqual(infer_current_class(entries, 2026),
                         {'klasse': 'A', 'sesong': 2024})

    def test_registration_moves_held_like_any_report(self):
        # A later registration is the season's report like a start
        # would be (lowest reported class, up or down): an official
        # promotion or demotion from results outside this dataset
        # surfaces through the next registration too.
        up = [sim_entry(2023, 'C', 60.0),
              sim_registration(2025, 'A')]
        self.assertEqual(infer_current_class(up, 2026),
                         {'klasse': 'A', 'sesong': 2025})
        down = [sim_entry(2023, 'A', 98.0),
                sim_registration(2025, 'B')]
        self.assertEqual(infer_current_class(down, 2026),
                         {'klasse': 'B', 'sesong': 2025})

    def test_registration_joins_the_season_lowest(self):
        # Same-season starts and registrations pool into one report
        # set and the lowest class wins (a higher registration is
        # an opt-up reading high; a lower one cannot exist below
        # held and is therefore the truth). In-progress season: no
        # transition either way.
        lower = [sim_entry(2025, 'B', 90.0),
                 sim_registration(2025, 'C')]
        self.assertEqual(infer_current_class(lower, 2025),
                         {'klasse': 'C', 'sesong': 2025})
        higher = [sim_entry(2025, 'B', 90.0),
                  sim_registration(2025, 'A')]
        self.assertEqual(infer_current_class(higher, 2025),
                         {'klasse': 'B', 'sesong': 2025})

    def test_registration_does_not_expire_d(self):
        # D expires with participation; a registration-only season
        # is not participation, so a lone D registration stays D.
        self.assertEqual(
            infer_current_class([sim_registration(2024, 'D')], 2026),
            {'klasse': 'D', 'sesong': 2024})

    def test_bane_krav_in_points(self):
        # Tabell 5 2026, 25m finpistol: A 570 / B 540 in absolute
        # points (§2.3.1.3 — every øvelse except feltpistol has krav
        # in poeng). pct is deliberately far from any threshold:
        # only the score basis moves the class.
        krav = {'A': 570, 'B': 540}
        self.assertEqual(
            infer_current_class(
                [sim_score_entry(2024, 'C', 500.0, 50.0)], 2025,
                krav=krav, basis='score'),
            {'klasse': 'C', 'sesong': 2024})      # below B: floor C
        self.assertEqual(
            infer_current_class(
                [sim_score_entry(2024, 'C', 540.0, 50.0)], 2025,
                krav=krav, basis='score'),
            {'klasse': 'B', 'sesong': 2024})      # B krav exactly
        self.assertEqual(
            infer_current_class(
                [sim_score_entry(2024, 'C', 570.0, 50.0)], 2025,
                krav=krav, basis='score'),
            {'klasse': 'A', 'sesong': 2024})      # A krav exactly
        # The same rows on the felt basis (pct) never leave C — the
        # basis switch is what carries the krav, not the row shape.
        self.assertEqual(
            infer_current_class(
                [sim_score_entry(2024, 'C', 570.0, 50.0)], 2025),
            {'klasse': 'C', 'sesong': 2024})

    def test_bane_ladder_krav_table_pinned(self):
        # Tabell 5 2026 (pdf, verified against the published table):
        # the bane øvelser with A–D ladders and their points krav.
        # Øvelser marked "Kun klasse A" (T96, NAIS, spesialfelt) and
        # the felt øvelser (percentage basis) carry no entry here.
        self.assertEqual(BANE_LADDER_KRAV, {
            '25m finpistol': {'A': 570, 'B': 540},
            '25m grovpistol': {'A': 570, 'B': 540},
            '25m hurtigpistol fin': {'A': 575, 'B': 540},
            '25m hurtigpistol grov': {'A': 575, 'B': 540},
            '25m hurtig militær': {'A': 555, 'B': 520},
            '25m hurtig revolver': {'A': 565, 'B': 530},
            '25m hurtig spesialpistol': {'A': 565, 'B': 530},
            '25m hurtig spesialrevolver': {'A': 555, 'B': 520},
            '25m silhuettpistol': {'A': 550, 'B': 520},
            '25m standardpistol': {'A': 550, 'B': 520},
        })


class WindowBoundsTest(unittest.TestCase):
    def test_rolling_twelve_months_to_the_day(self):
        # 12 months back to the same day, both ends inclusive: an
        # entry dated on fra or on til itself is inside the window.
        self.assertEqual(window_bounds(date(2026, 12, 6)),
                         ('2025-12-06', '2026-12-06'))
        self.assertEqual(window_bounds(date(2025, 1, 31)),
                         ('2024-01-31', '2025-01-31'))

    def test_feb_29_clamps_to_feb_28(self):
        # The month never changes, so every day maps to the same day
        # 12 months back — except Feb 29 landing on a non-leap year,
        # which clamps to Feb 28.
        self.assertEqual(window_bounds(date(2024, 2, 29)),
                         ('2023-02-28', '2024-02-29'))


class ComputeArrangertTest(unittest.TestCase):
    def setUp(self):
        # Window: 2025-12-06 .. 2026-12-06 (both ends inclusive).
        self.today = date(2026, 12, 6)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        # Klub A organizes two comps in the felt year file: one inside
        # the w12 window, one well outside (tot only).
        with open(os.path.join(felt, '2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2026, 'competitions': [
                {'id': 'c-org', 'title': 'Klub A stevne',
                 'startDate': '2026-06-01T10:00:00',
                 'organizationName': 'Klub A',
                 'applicableForClassification': True,
                 'results': []},
                {'id': 'c-old', 'title': 'Klub A stevne 2024',
                 'startDate': '2024-07-01T10:00:00',
                 'organizationName': 'Klub A',
                 'applicableForClassification': True,
                 'results': []},
                # Unorganized — nobody's, even though Klub B members
                # shot it (comps without an organizationName never
                # count, and the walk is over competitions, not rows).
                {'id': 'c-none', 'title': 'UKM stevne',
                 'startDate': '2026-07-01T10:00:00',
                 'organizationName': None,
                 'applicableForClassification': True,
                 'results': [{'personId': 'p1', 'name': 'Skytter',
                              'club': 'Klub B', 'discipline': 'Finfelt',
                              'class': 'B', 'position': 1,
                              'score': 90.0}]},
                # Empty organizationName — never counts either.
                {'id': 'c-empty', 'title': 'Stevne uten arrangør',
                 'startDate': '2026-07-02T10:00:00',
                 'organizationName': '',
                 'applicableForClassification': True,
                 'results': []},
            ]}, f)
        # The same comp id cross-listed in the bane year file (comps
        # cross-listed in felt and bane count once — dedupe by id),
        # plus a bane comp organized by a differently-spelled
        # Klub A (the same normalized name — same bucket, distinct id).
        with open(os.path.join(bane, '2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2026, 'competitions': [
                {'id': 'c-org', 'title': 'Klub A stevne',
                 'startDate': '2026-06-01T10:00:00',
                 'organizationName': 'Klub A',
                 'applicableForClassification': True,
                 'results': []},
                {'id': 'c-bane', 'title': 'Klub A banestevne',
                 'startDate': '2026-08-01T10:00:00',
                 'organizationName': 'KLUB A!',
                 'applicableForClassification': True,
                 'results': []},
                # Klub C organizes one bane comp — its own key.
                {'id': 'c-c', 'title': 'Klub C stevne',
                 'startDate': '2026-09-01T10:00:00',
                 'organizationName': 'Klub C',
                 'applicableForClassification': True,
                 'results': []},
            ]}, f)
        # Sidecars the walk must never touch: a mestere file whose
        # comps carry organizationNames of their own.
        with open(os.path.join(felt, 'mestere-2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2026, 'comps': [{
                'compId': 'c-mestere', 'date': '2026-10-01',
                'title': 'KM felt', 'organizer': 'Klub M',
                'km': []}]}, f)

    def test_compute_arrangert(self):
        # Keys are normalized club names. Klub A: three distinct ids
        # (c-org — cross-listed in felt and bane, counted once —
        # c-old and c-bane), two inside the window.
        self.assertEqual(compute_arrangert(self.root, self.today), {
            'kluba': {'w12': 2, 'tot': 3},
            'klubc': {'w12': 1, 'tot': 1},
        })

    def test_cross_listed_comp_counts_once_not_twice(self):
        counts = compute_arrangert(self.root, self.today)
        # c-org appears in both the felt and the bane year file —
        # the felt listing alone would give w12 2; with the bane
        # duplicate it must still be 2, not 3.
        self.assertEqual(counts['kluba'], {'w12': 2, 'tot': 3})

    def test_comp_outside_the_window_counts_tot_only(self):
        counts = compute_arrangert(self.root, self.today)
        # c-old (2024-07-01) is outside 2025-12-06..2026-12-06: tot
        # counts it, w12 does not.
        self.assertEqual(counts['kluba']['tot'], 3)
        self.assertEqual(counts['kluba']['w12'], 2)

    def test_unorganized_comp_is_nobodys(self):
        counts = compute_arrangert(self.root, self.today)
        # c-none (organizationName null) and c-empty ('') never count,
        # and the mestere sidecar's organizer never leaks in: no
        # 'klubb' key, no 'klubm' key.
        self.assertNotIn('klubb', counts)
        self.assertNotIn('klubm', counts)
        # Nobody claims the unorganized comps — the total across all
        # clubs is 4 distinct ids, all organized ones.
        self.assertEqual(sum(c['tot'] for c in counts.values()), 4)

    def test_missing_branch_dir_yields_nothing(self):
        self.assertEqual(
            compute_arrangert(os.path.join(self.root, 'nope'),
                              self.today),
            {})


class IterMestereTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        with open(os.path.join(felt, 'mestere-2024.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2024, 'comps': [{
                'compId': 'km-felt-2024', 'date': '2024-09-01',
                'title': 'KM felt', 'organizer': 'NSF',
                'region': 'r', 'distrikt': 'd',
                'km': [{'ovelse': 'Grovfelt', 'klasse': 'M',
                        'podium': [
                            {'medal': 'Gull', 'personId': 'old',
                             'name': 'Gullskytter', 'club': 'Klub A',
                             'sum': 320},
                            {'medal': 'Sølv', 'personId': 'p2',
                             'name': 'Sølvskytter', 'club': 'Klub B',
                             'sum': 310}]}],
                'kmLag': [{'ovelse': 'Grovfelt', 'klasse': 'Lag',
                           'podium': [{
                               'medal': 'Bronse', 'team': 'Klub A 1',
                               'sum': 900,
                               'members': [
                                   {'name': 'Lagskytter 1',
                                    'personId': 'old',
                                    'club': 'Klub A', 'sum': 310},
                                   {'name': 'Lagskytter 2',
                                    'personId': 'p3',
                                    'club': 'Klub C', 'sum': 300}],
                               'club': 'Klub A'}]}],
                'nm': [{'ovelse': 'Finfelt', 'klasse': 'Åpen',
                        'podium': [{'medal': 'Gull', 'personId': 'p2',
                                    'name': 'Sølvskytter',
                                    'club': 'Klub B', 'sum': 340}]}],
            }]}, f)
        with open(os.path.join(bane, 'mestere-2023.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2023, 'comps': [{
                'compId': 'dm-bane-2023', 'date': '2023-11-01',
                'title': 'DM bane', 'organizer': 'NSF',
                'region': 'r', 'distrikt': 'd',
                'dmLag': [{'ovelse': '25m finpistol', 'klasse': 'Lag',
                           'podium': [{
                               'medal': 'Sølv', 'team': 'Klub D 1',
                               'sum': 1600,
                               'members': [
                                   {'name': 'Deltaker', 'personId': 'p4',
                                    'club': 'Klub D', 'sum': 540}],
                               'club': 'Klub D'}]}],
            }]}, f)
        # Decoys the walk must never touch: a results year file, an
        # utfall sidecar and a non-JSON mestere note.
        with open(os.path.join(felt, '2024.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2024, 'competitions': [{
                'id': 'c-year', 'title': 'Årsmesterskap',
                'startDate': '2024-07-01T00:00:00',
                'applicableForClassification': True,
                'results': [{'personId': 'year-only', 'name': 'Årskytter',
                             'club': 'Klub Å', 'discipline': 'Finfelt',
                             'class': 'B', 'position': 1, 'score': 90.0}],
            }]}, f)
        with open(os.path.join(felt, 'utfall-2024.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2024, 'competitions': []}, f)
        with open(os.path.join(felt, 'mestere-README.txt'), 'w',
                  encoding='utf-8') as f:
            f.write('not json')
        alias_path = os.path.join(self.root, 'person-aliases.json')
        with open(alias_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {'old': 'new'}, 'rejected': []}, f)
        self.alias_map = load_alias_map(alias_path)

    def test_iter_mestere(self):
        rows = list(iter_mestere(self.root, self.alias_map))
        self.assertEqual(rows, [
            # km individuals — one row each, personId canonicalized
            # (also inside podiumId), no team identity. podiumId adds
            # the personId so two shooters sharing a tied individual
            # medal still count as two. branch is the file's branch
            # the row was walked from.
            {'scope': 'km', 'lag': False, 'medal': 'Gull',
             'personId': 'new', 'name': 'Gullskytter',
             'club': 'Klub A', 'year': 2024, 'teamId': None,
             'podiumId': 'km-felt-2024/km/Grovfelt/M/Gull/new'},
            {'scope': 'km', 'lag': False, 'medal': 'Sølv',
             'personId': 'p2', 'name': 'Sølvskytter',
             'club': 'Klub B', 'year': 2024, 'teamId': None,
             'podiumId': 'km-felt-2024/km/Grovfelt/M/Sølv/p2'},
            # kmLag — one row per member with the member's personId
            # and club (never the team row's own), lag=True, and the
            # podium's team identity shared by every member row
            # (podiumId equals teamId on team rows).
            {'scope': 'km', 'lag': True, 'medal': 'Bronse',
             'personId': 'new', 'name': 'Lagskytter 1',
             'club': 'Klub A', 'year': 2024,
             'teamId': 'km-felt-2024/kmLag/Grovfelt/Lag/Bronse/Klub A 1',
             'podiumId': 'km-felt-2024/kmLag/Grovfelt/Lag/Bronse/Klub A 1'},
            {'scope': 'km', 'lag': True, 'medal': 'Bronse',
             'personId': 'p3', 'name': 'Lagskytter 2',
             'club': 'Klub C', 'year': 2024,
             'teamId': 'km-felt-2024/kmLag/Grovfelt/Lag/Bronse/Klub A 1',
             'podiumId': 'km-felt-2024/kmLag/Grovfelt/Lag/Bronse/Klub A 1'},
            # nm individual.
            {'scope': 'nm', 'lag': False, 'medal': 'Gull',
             'personId': 'p2', 'name': 'Sølvskytter',
             'club': 'Klub B', 'year': 2024, 'teamId': None,
             'podiumId': 'km-felt-2024/nm/Finfelt/Åpen/Gull/p2'},
            # bane dmLag member.
            {'scope': 'dm', 'lag': True, 'medal': 'Sølv',
             'personId': 'p4', 'name': 'Deltaker',
             'club': 'Klub D', 'year': 2023,
             'teamId': 'dm-bane-2023/dmLag/25m finpistol/Lag/Sølv/Klub D 1',
             'podiumId': 'dm-bane-2023/dmLag/25m finpistol/Lag/Sølv/Klub D 1'},
        ])

    def _write_shared_comp(self):
        """One championship listed in both the felt and the bane
        mestere file (a real 2022 comp is), with one team podium and
        one individual podium — both duplicated by the listing."""
        comp = {'compId': 'shared-comp', 'date': '2022-04-24',
                'title': 'Hurtig Rev/Mill', 'organizer': 'NSF',
                'region': 'r', 'distrikt': 'd',
                'km': [{'ovelse': '25m hurtig militær', 'klasse': 'V55',
                        'podium': [{'medal': 'Gull', 'personId': 'pi',
                                    'name': 'Individuell',
                                    'club': 'Klub S', 'sum': 280}]}],
                'kmLag': [{'ovelse': '25m hurtig revolver',
                           'klasse': 'Å',
                           'podium': [{'medal': 'Gull', 'team': 'Laget 1',
                                       'sum': 900,
                                       'members': [
                                           {'name': 'Lagskytter',
                                            'personId': 'p9',
                                            'club': 'Klub S',
                                            'sum': 300}],
                                       'club': 'Klub S'}]}]}
        for branch in ('felt', 'bane'):
            with open(os.path.join(self.root, branch,
                                   'mestere-2022.json'), 'w',
                  encoding='utf-8') as f:
                json.dump({'year': 2022, 'comps': [comp]}, f)

    def test_team_id_is_stable_across_branch_files(self):
        # One real championship is listed in both the felt and the
        # bane mestere file — still one team podium, so teamId must
        # not include the branch or the year. The team name is part
        # of the identity and is the same in both listings of every
        # real cross-branch duplicate (data-checked), so the dedupe
        # still collapses them.
        self._write_shared_comp()
        rows = [row for row in iter_mestere(self.root, self.alias_map)
                if row['personId'] == 'p9']
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['teamId'], rows[1]['teamId'])
        self.assertEqual(rows[0]['teamId'],
                         'shared-comp/kmLag/25m hurtig revolver/Å/Gull/'
                         'Laget 1')

    def test_same_club_same_medal_teams_stay_two_medals(self):
        # Two distinct teams from the same club tied on the same
        # medal in one class: the team name is part of teamId, so
        # they stay two medals at club level instead of collapsing
        # into one podium. No current data hits this (0 Lag groups
        # have a duplicated medal) — latent.
        comp = {'compId': 'tie-comp', 'date': '2025-09-01',
                'title': 'KM felt', 'organizer': 'NSF',
                'region': 'r', 'distrikt': 'd',
                'kmLag': [{'ovelse': 'Grovfelt', 'klasse': 'Lag',
                           'podium': [
                               {'medal': 'Gull', 'team': 'Klub A 1',
                                'sum': 900,
                                'members': [
                                    {'name': 'Lagskytter 1',
                                     'personId': 't1', 'club': 'Klub A',
                                     'sum': 300}],
                                'club': 'Klub A'},
                               {'medal': 'Gull', 'team': 'Klub A 2',
                                'sum': 890,
                                'members': [
                                    {'name': 'Lagskytter 2',
                                     'personId': 't2', 'club': 'Klub A',
                                     'sum': 295}],
                                'club': 'Klub A'}]}]}
        with open(os.path.join(self.root, 'felt', 'mestere-2025.json'),
                  'w', encoding='utf-8') as f:
            json.dump({'year': 2025, 'comps': [comp]}, f)
        rows = [row for row in iter_mestere(self.root, self.alias_map)
                if row['teamId'] is not None
                and row['teamId'].startswith('tie-comp/')]
        self.assertEqual(sorted(row['teamId'] for row in rows),
                         ['tie-comp/kmLag/Grovfelt/Lag/Gull/Klub A 1',
                          'tie-comp/kmLag/Grovfelt/Lag/Gull/Klub A 2'])
        clubs = build_clubs_artifact([], [], {}, rows, date(2026, 12, 6))
        self.assertEqual(clubs['klubber']['Klub A']['medaljer'], {
            'gull': {'nm': 0, 'km': 2, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })

    def test_cross_branch_duplicate_podiums_count_once(self):
        # The duplicated listing must not double-count the medals at
        # any level: the team member's person entry counts the podium
        # once, the individual's person entry counts the placing once,
        # and the club sees one team medal and one individual medal.
        self._write_shared_comp()
        rows = list(iter_mestere(self.root, self.alias_map))
        today = date(2026, 12, 6)
        persons = build_persons_artifact([], [], {}, rows, today)
        self.assertEqual(persons['personer']['p9']['medaljer'], {
            'gull': {'nm': 0, 'km': 1, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })
        self.assertEqual(persons['personer']['pi']['medaljer'], {
            'gull': {'nm': 0, 'km': 1, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })
        clubs = build_clubs_artifact([], [], {}, rows, today)
        self.assertEqual(clubs['klubber']['Klub S']['medaljer'], {
            'gull': {'nm': 0, 'km': 2, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })

    def test_missing_branch_dir_yields_nothing(self):
        self.assertEqual(
            list(iter_mestere(os.path.join(self.root, 'nope'),
                              self.alias_map)),
            [])


class MedalCountsTest(unittest.TestCase):
    def test_empty_medals_is_the_pinned_shape_and_fresh(self):
        # The medaljer shape: per medal colour, the count per scope
        # (nm/km/dm) — individuelt/lag is folded into the scope count,
        # and every total the card shows derives from these.
        shape = {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                 'solv': {'nm': 0, 'km': 0, 'dm': 0},
                 'bronse': {'nm': 0, 'km': 0, 'dm': 0}}
        first = empty_medals()
        self.assertEqual(first, shape)
        # A fresh dict per call — mutating one never leaks into the
        # next (the inner scope dicts are fresh too).
        first['gull']['nm'] += 1
        first['solv']['km'] += 1
        self.assertEqual(empty_medals(), shape)

    def test_medal_counts_rows(self):
        # Each row counts once towards its medal colour's scope
        # count; individuelt and lag both fold into the scope count
        # (the card does not differentiate them).
        rows = [
            medal_row('nm', False, 'Gull', 'p1', 'Klub A', 2025),
            medal_row('nm', False, 'Sølv', 'p2', 'Klub A', 2025),
            medal_row('dm', False, 'Bronse', 'p3', 'Klub B', 2024),
            medal_row('km', True, 'Gull', 'p4', 'Klub C', 2026),
            medal_row('km', False, 'Gull', 'p5', 'Klub C', 2026),
        ]
        self.assertEqual(medal_counts(rows), {
            'gull': {'nm': 1, 'km': 2, 'dm': 0},
            'solv': {'nm': 1, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 1},
        })
        self.assertEqual(medal_counts([]), empty_medals())

    def test_kmlag_member_rows_each_count_once(self):
        # A kmLag podium row with 3 members expands to 3 iter_mestere
        # rows (one per member, sharing the podium's teamId).
        # medal_counts itself stays a plain row counter — the person
        # entries consume it per member row (each member's row counts
        # the medal); the club-level per-podium dedupe lives in
        # build_clubs_artifact (see its tests).
        rows = [medal_row('km', True, 'Sølv', 'm%d' % i, 'Klub A', 2026)
                for i in range(3)]
        for row in rows:
            row['teamId'] = 'comp-1/kmLag/Grovfelt/Lag/Sølv'
        self.assertEqual(medal_counts(rows), {
            'gull': {'nm': 0, 'km': 0, 'dm': 0},
            'solv': {'nm': 0, 'km': 3, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })

    def test_unknown_medal_names_count_nowhere(self):
        # A row whose medal name is not Gull/Sølv/Bronse counts
        # nowhere — no current data has such medals; latent guard.
        rows = [medal_row('km', False, 'Pokal', 'p1', 'Klub A', 2026)]
        self.assertEqual(medal_counts(rows), empty_medals())

class BuildClubsArtifactTest(unittest.TestCase):
    def setUp(self):
        # Window: 2025-12-06 .. 2026-12-06 (both ends inclusive).
        self.today = date(2026, 12, 6)
        self.entries = [
            artifact_entry('p1', '2026-06-01', 2026, 'felt', name='Anne',
                          position=1, score=100.0, compId='c1'),
            artifact_entry('p1', '2024-06-01', 2024, 'bane',
                          discipline='T96 fin', position=2, score=200.0,
                          compId='c2'),
            # On til itself — inside the window.
            artifact_entry('p2', '2026-12-06', 2026, 'felt', name='Britt',
                          discipline='Grovfelt', position=3, score=90.0,
                          compId='c3'),
            # On fra itself — inside the window.
            artifact_entry('p2', '2025-12-06', 2025, 'felt',
                          discipline='Grovfelt', position=4, score=88.0,
                          compId='c4'),
            artifact_entry('p2', '2025-06-01', 2025, 'bane',
                          discipline='T96 fin', position=2, score=180.0,
                          compId='c5'),
            # One day before fra — outside the window.
            artifact_entry('p3', '2025-12-05', 2025, 'felt',
                          name='Cecilie', position=1, score=95.0,
                          compId='c6'),
            artifact_entry('p5', '2026-09-01', 2026, 'felt', name='Beate',
                          position=7, score=70.0, compId='c7'),
            artifact_entry('p1', '2026-07-01', 2026, 'bane', name='Anne',
                          discipline='T96 fin', position=1, score=210.0,
                          compId='c8', club='Klub B'),
            # No club on the row — never counted for any club.
            artifact_entry('p4', '2026-07-01', 2026, 'felt',
                          name='Navnløs', position=1, score=99.0,
                          compId='c9', club=''),
        ]
        # One 3-member kmLag sølv podium for Klub A, one km individual
        # gull for Klub B, one nm individual bronse for a club that
        # has no entries at all.
        self.mestere_rows = [
            medal_row('km', False, 'Gull', 'pm1', 'Klub B', 2024,
                      name='Gullvinner'),
            medal_row('km', True, 'Sølv', 'pa1', 'Klub A', 2026,
                      name='Lagskytter 1',
                      teamId='km-2026/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='km-2026/kmLag/Grovfelt/Lag/Sølv'),
            medal_row('km', True, 'Sølv', 'pa2', 'Klub A', 2026,
                      name='Lagskytter 2',
                      teamId='km-2026/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='km-2026/kmLag/Grovfelt/Lag/Sølv'),
            medal_row('km', True, 'Sølv', 'pa3', 'Klub A', 2026,
                      name='Lagskytter 3',
                      teamId='km-2026/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='km-2026/kmLag/Grovfelt/Lag/Sølv'),
            medal_row('nm', False, 'Bronse', 'pmed', 'Klub M', 2025,
                      name='Medaljemester'),
        ]

    def test_build_clubs_artifact(self):
        artifact = build_clubs_artifact(
            self.entries, [], {}, self.mestere_rows, self.today)
        # Top-level metadata matches today.
        self.assertEqual(artifact['generatedAt'], '2026-12-06')
        self.assertEqual(artifact['vindu'],
                         {'fra': '2025-12-06', 'til': '2026-12-06'})
        self.assertEqual(set(artifact['klubber']),
                        {'Klub A', 'Klub B', 'Klub M'})
        # w12 (2025-12-06..2026-12-06) vs tot: the window splits the
        # starter/topp3 counts (Klub A w12: c1, c3, c4, c7; tot: all
        # 7 entries; c4 and c6 sit either side of the fra boundary).
        self.assertEqual(artifact['klubber']['Klub A'], {
            'w12': {'aktive': 3, 'starter': 4, 'topp3': 2},
            'tot': {'aktive': 4, 'starter': 7, 'topp3': 5},
            'aar': {'2024': {'felt': 0, 'bane': 1},
                    '2025': {'felt': 2, 'bane': 1},
                    '2026': {'felt': 3, 'bane': 0}},
            # The same years as aar, unique persons per branch:
            # 2024 bane p1; 2025 felt p2+p3 and bane p2; 2026 felt
            # p1+p2+p5, bane none.
            'aarUnike': {'2024': {'felt': 0, 'bane': 1},
                         '2025': {'felt': 2, 'bane': 1},
                         '2026': {'felt': 3, 'bane': 0}},
            # One team podium — the club counts it once, not once
            # per member row.
            'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                         'solv': {'nm': 0, 'km': 1, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 0, 'dm': 0}},
            # No arrangert data passed — zeros, uniform shape.
            'arrangert': {'w12': 0, 'tot': 0},
            # p2 leads w12 with 2; p1 and p5 tie on 1 — alphabetical.
            'topp3aktive': [{'navn': 'Britt', 'starter': 2},
                            {'navn': 'Anne', 'starter': 1},
                            {'navn': 'Beate', 'starter': 1}],
            # The same ranking over tot.starter: p2 3, p1 2, then
            # p5 and p3 tie on 1 — alphabetical (Beate before
            # Cecilie), so Cecilie is cut at 3 entries.
            'topp3aktiveTot': [{'navn': 'Britt', 'starter': 3},
                               {'navn': 'Anne', 'starter': 2},
                               {'navn': 'Beate', 'starter': 1}],
        })
        self.assertEqual(artifact['klubber']['Klub B'], {
            'w12': {'aktive': 1, 'starter': 1, 'topp3': 1},
            'tot': {'aktive': 1, 'starter': 1, 'topp3': 1},
            'aar': {'2026': {'felt': 0, 'bane': 1}},
            'aarUnike': {'2026': {'felt': 0, 'bane': 1}},
            'medaljer': {'gull': {'nm': 0, 'km': 1, 'dm': 0},
                         'solv': {'nm': 0, 'km': 0, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 0, 'dm': 0}},
            'arrangert': {'w12': 0, 'tot': 0},
            'topp3aktive': [{'navn': 'Anne', 'starter': 1}],
            'topp3aktiveTot': [{'navn': 'Anne', 'starter': 1}],
        })
        # A medal-only club still gets its card, with zeroed counts.
        self.assertEqual(artifact['klubber']['Klub M'], {
            'w12': {'aktive': 0, 'starter': 0, 'topp3': 0},
            'tot': {'aktive': 0, 'starter': 0, 'topp3': 0},
            'aar': {},
            'aarUnike': {},
            'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                         'solv': {'nm': 0, 'km': 0, 'dm': 0},
                         'bronse': {'nm': 1, 'km': 0, 'dm': 0}},
            'arrangert': {'w12': 0, 'tot': 0},
            'topp3aktive': [],
            'topp3aktiveTot': [],
        })

    def test_arrangert_counts_landed_on_the_club_entries(self):
        # The wiring: every club entry gains arrangert — counts looked
        # up by normalized club name, zeros when the club organized
        # nothing. Two club keys sharing a normalized name each claim
        # the same counts (the documented M3 territory: both display
        # keys match a comp organized under the normalized name).
        entries = [
            artifact_entry('p1', '2026-06-01', 2026, 'felt', name='Anne',
                           club='Klub A', position=1, score=100.0,
                           compId='c1'),
            artifact_entry('p2', '2026-06-02', 2026, 'felt', name='Britt',
                           club='Klub A!', position=2, score=90.0,
                           compId='c1'),
            artifact_entry('p3', '2026-06-03', 2026, 'felt',
                           name='Cecilie', club='Klub B', position=3,
                           score=80.0, compId='c1'),
        ]
        arrangert = {'kluba': {'w12': 2, 'tot': 5},
                     'klubc': {'w12': 0, 'tot': 1}}
        artifact = build_clubs_artifact(entries, [], {}, [], self.today,
                                        arrangert)
        self.assertEqual(artifact['klubber']['Klub A']['arrangert'],
                         {'w12': 2, 'tot': 5})
        self.assertEqual(artifact['klubber']['Klub A!']['arrangert'],
                        {'w12': 2, 'tot': 5})
        # A club key with no arranged comps: zeros, uniform shape.
        self.assertEqual(artifact['klubber']['Klub B']['arrangert'],
                         {'w12': 0, 'tot': 0})

    def test_topp3aktive_tot_is_independent_of_the_w12_ranking(self):
        # topp3aktiveTot ranks by tot.starter: five 2022 starts lead
        # the tot list while never touching the w12 list (the w12
        # list holds the only in-window shooter); ties break
        # alphabetically (codepoint order); at most 3 entries; the
        # name is the latest occurrence's (conflicting names: the
        # newest row wins, matching the w12 variant's behavior).
        entries = [
            # Five starts, all 2022 — tot 5, w12 0. The first four
            # rows carry an old name, the latest row a new one.
            artifact_entry('p1', '2022-06-01', 2022, 'felt',
                           name='Gammelt Navn', position=1, score=90.0,
                           compId='o1'),
            artifact_entry('p1', '2022-06-02', 2022, 'felt',
                           name='Gammelt Navn', position=2, score=91.0,
                           compId='o2'),
            artifact_entry('p1', '2022-06-03', 2022, 'felt',
                           name='Gammelt Navn', position=3, score=92.0,
                           compId='o3'),
            artifact_entry('p1', '2022-06-04', 2022, 'felt',
                           name='Gammelt Navn', position=4, score=93.0,
                           compId='o4'),
            artifact_entry('p1', '2022-06-05', 2022, 'felt',
                           name='Nytt Navn', position=5, score=94.0,
                           compId='o5'),
            # Three starts in 2023 and three in 2024 — both outside
            # the window, tied on tot 3: alphabetical.
            artifact_entry('p2', '2023-06-01', 2023, 'felt', name='Bente',
                           position=6, score=80.0, compId='o6'),
            artifact_entry('p2', '2023-06-02', 2023, 'felt', name='Bente',
                           position=7, score=81.0, compId='o7'),
            artifact_entry('p2', '2023-06-03', 2023, 'felt', name='Bente',
                           position=8, score=82.0, compId='o8'),
            artifact_entry('p3', '2024-06-01', 2024, 'felt', name='Anna',
                           position=9, score=70.0, compId='o9'),
            artifact_entry('p3', '2024-06-02', 2024, 'felt', name='Anna',
                           position=10, score=71.0, compId='o10'),
            artifact_entry('p3', '2024-06-03', 2024, 'felt', name='Anna',
                           position=11, score=72.0, compId='o11'),
            # The only in-window shooter: 2 starts in 2026 — tops the
            # w12 list, last of the tot list.
            artifact_entry('p4', '2026-06-01', 2026, 'felt', name='Yara',
                           position=12, score=60.0, compId='o12'),
            artifact_entry('p4', '2026-06-02', 2026, 'felt', name='Yara',
                           position=13, score=61.0, compId='o13'),
        ]
        artifact = build_clubs_artifact(entries, [], {}, [], self.today)
        club = artifact['klubber']['Klub A']
        # tot ranking: Nytt Navn 5, then Bente and Anna tied on 3 —
        # alphabetical (Anna first), Yara's 2 cut at 3 entries.
        self.assertEqual(club['topp3aktiveTot'], [
            {'navn': 'Nytt Navn', 'starter': 5},
            {'navn': 'Anna', 'starter': 3},
            {'navn': 'Bente', 'starter': 3},
        ])
        # w12 ranking: only Yara shot inside the window.
        self.assertEqual(club['topp3aktive'],
                         [{'navn': 'Yara', 'starter': 2}])
        # Both lists agree on the counts behind them.
        self.assertEqual(club['w12']['starter'], 2)
        self.assertEqual(club['tot']['starter'], 13)
        # A club with no medals still carries the uniform zeroed
        # medaljer shape.
        self.assertEqual(club['medaljer'], empty_medals())

    def test_aar_unike_counts_unique_persons_per_year_and_branch(self):
        # aarUnike mirrors aar's shape but counts UNIQUE persons per
        # year per branch (the drilldown chart's per-branch uniques
        # semantics): two felt starts are one felt shooter, a person
        # active in both branches counts in both series, and a row
        # without a personId counts starter but never a unique.
        entries = [
            # p1: two felt starts 2024 — one unique felt shooter.
            artifact_entry('p1', '2024-05-01', 2024, 'felt',
                           name='A', position=1, score=90.0, compId='c1'),
            artifact_entry('p1', '2024-06-01', 2024, 'felt',
                           name='A', position=2, score=91.0, compId='c2'),
            # The same person in bane 2024 — counted in BOTH branches
            # for that year (not unioned across them).
            artifact_entry('p1', '2024-07-01', 2024, 'bane',
                           name='A', discipline='T96 fin',
                           position=3, score=180.0, compId='c3'),
            # No personId: starter and aar grow, aarUnike does not.
            artifact_entry(None, '2024-08-01', 2024, 'felt',
                           name='U', position=4, score=70.0, compId='c4'),
            # A second shooter, felt 2025 only — bane stays 0 that
            # year (the key pair is always present for a lived year).
            artifact_entry('p2', '2025-05-01', 2025, 'felt',
                           name='B', position=5, score=80.0, compId='c5'),
        ]
        artifact = build_clubs_artifact(entries, [], [], [], self.today)
        club = artifact['klubber']['Klub A']
        self.assertEqual(club['aarUnike'], {
            '2024': {'felt': 1, 'bane': 1},
            '2025': {'felt': 1, 'bane': 0},
        })
        # The starter counts behind the same rows: three felt starts
        # (two for p1, one personless) and one bane start in 2024.
        self.assertEqual(club['aar']['2024'], {'felt': 3, 'bane': 1})

    def test_team_medals_count_once_per_podium_per_club(self):
        # Three distinct kmLag gull podiums for Klub T in 2026 — two
        # in the same comp with different øvelser, one in another
        # comp with the same øvelse — the club counts 3 team gulls
        # (each member's own person entry would still count per row).
        rows = [
            medal_row('km', True, 'Gull', 't1', 'Klub T', 2026,
                      teamId='comp-1/kmLag/Grovfelt/Lag/Gull',
                      podiumId='comp-1/kmLag/Grovfelt/Lag/Gull'),
            medal_row('km', True, 'Gull', 't2', 'Klub T', 2026,
                      teamId='comp-1/kmLag/Finfelt/Lag/Gull',
                      podiumId='comp-1/kmLag/Finfelt/Lag/Gull'),
            medal_row('km', True, 'Gull', 't3', 'Klub T', 2026,
                      teamId='comp-2/kmLag/Grovfelt/Lag/Gull',
                      podiumId='comp-2/kmLag/Grovfelt/Lag/Gull'),
        ]
        artifact = build_clubs_artifact([], [], {}, rows, self.today)
        self.assertEqual(artifact['klubber']['Klub T']['medaljer'], {
            'gull': {'nm': 0, 'km': 3, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })

    def test_mixed_club_team_counts_once_per_club(self):
        # One podium with members from two clubs (2 real teams in
        # the data are mixed): each club counts the team medal once.
        rows = [
            medal_row('km', True, 'Sølv', 't1', 'Klub F', 2026,
                      teamId='comp/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='comp/kmLag/Grovfelt/Lag/Sølv'),
            medal_row('km', True, 'Sølv', 't2', 'Klub G', 2026,
                      teamId='comp/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='comp/kmLag/Grovfelt/Lag/Sølv'),
        ]
        artifact = build_clubs_artifact([], [], {}, rows, self.today)
        for club in ('Klub F', 'Klub G'):
            self.assertEqual(artifact['klubber'][club]['medaljer'], {
                'gull': {'nm': 0, 'km': 0, 'dm': 0},
                'solv': {'nm': 0, 'km': 1, 'dm': 0},
                'bronse': {'nm': 0, 'km': 0, 'dm': 0},
            })

    def test_tied_individual_medal_counts_per_shooter(self):
        # Two shooters from the same club genuinely sharing a tied
        # individual gull: podiumId carries the personId, so both
        # count — twice at club level, once on each person entry.
        rows = [
            medal_row('km', False, 'Gull', 'q1', 'Klub Q', 2025,
                      podiumId='comp/km/Finfelt/M/Gull/q1'),
            medal_row('km', False, 'Gull', 'q2', 'Klub Q', 2025,
                      podiumId='comp/km/Finfelt/M/Gull/q2'),
        ]
        clubs = build_clubs_artifact([], [], {}, rows, self.today)
        self.assertEqual(clubs['klubber']['Klub Q']['medaljer'], {
            'gull': {'nm': 0, 'km': 2, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })
        persons = build_persons_artifact([], [], {}, rows, self.today)
        for person in ('q1', 'q2'):
            self.assertEqual(persons['personer'][person]['medaljer'], {
                'gull': {'nm': 0, 'km': 1, 'dm': 0},
                'solv': {'nm': 0, 'km': 0, 'dm': 0},
                'bronse': {'nm': 0, 'km': 0, 'dm': 0},
            })

    def test_medal_rows_without_club_are_skipped(self):
        rows = [medal_row('km', False, 'Gull', 'pm1', '', 2024),
                medal_row('km', False, 'Gull', 'pm1', None, 2025),
                medal_row('km', True, 'Gull', 'pm1', '', 2026,
                          teamId='c/kmLag/Grovfelt/Lag/Gull')]
        artifact = build_clubs_artifact([], [], {}, rows, self.today)
        self.assertEqual(artifact['klubber'], {})

    def test_null_person_never_counts_as_club_active(self):
        # A row without a personId still counts as a starter and a
        # topp3 for the club, but never as an active person — None
        # must not land in the aktive sets (build_persons_artifact
        # skips falsy ids the same way). No current data has nulls —
        # latent guard.
        entries = [
            artifact_entry('p1', '2026-06-01', 2026, 'felt', name='Anne',
                           position=1, score=100.0, compId='c1'),
            artifact_entry(None, '2026-07-01', 2026, 'felt',
                           name='Navnløs', position=2, score=90.0,
                           compId='c1'),
            # Outside the w12 window (2025-12-06..2026-12-06) — the
            # guard must hold for tot and w12 alike.
            artifact_entry(None, '2025-06-01', 2025, 'bane',
                           name='Navnløs', position=3, score=80.0,
                           compId='c2'),
        ]
        artifact = build_clubs_artifact(entries, [], {}, [], self.today)
        self.assertEqual(artifact['klubber']['Klub A']['tot'],
                         {'aktive': 1, 'starter': 3, 'topp3': 3})
        self.assertEqual(artifact['klubber']['Klub A']['w12'],
                         {'aktive': 1, 'starter': 2, 'topp3': 2})


class BuildPersonsArtifactTest(unittest.TestCase):
    def setUp(self):
        # Window: 2025-12-06 .. 2026-12-06; current season 2026.
        self.today = date(2026, 12, 6)
        # 'pa' walks Finfelt across three valid comps (px's 100-score
        # rows set each comp best, so pa's pcts are 60 / 97.5 / 90),
        # plus one False-flagged comp whose class-B row must never
        # reach infer_current_class (it would reset held to B).
        self.entries = [
            artifact_entry('pa', '2024-07-01', 2024, 'felt', name='Per',
                          klass='C', position=5, score=60.0,
                          compId='kf24', club='Klub X'),
            artifact_entry('px', '2024-07-01', 2024, 'felt', name='Xenia',
                           klass='Åpen', position=1, score=100.0,
                           compId='kf24', club='Klub X'),
            artifact_entry('pa', '2025-07-01', 2025, 'felt', name='Per',
                          klass='C', position=3, score=97.5,
                          compId='kf25', club='Klub X'),
            artifact_entry('px', '2025-07-01', 2025, 'felt', name='Xenia',
                           klass='Åpen', position=1, score=100.0,
                           compId='kf25', club='Klub X'),
            artifact_entry('pa', '2026-07-01', 2026, 'felt', name='Per',
                          klass='A', position=2, score=90.0,
                          compId='kf26', club='Klub X'),
            artifact_entry('px', '2026-07-01', 2026, 'felt', name='Xenia',
                           klass='Åpen', position=1, score=100.0,
                           compId='kf26', club='Klub X'),
            # Invalid (False-flagged) Finfelt comp.
            artifact_entry('pa', '2026-08-01', 2026, 'felt', name='Per',
                          klass='B', position=4, score=50.0,
                          compId='kfbad', club='Klub Z',
                          klassefoerende=False),
            artifact_entry('px', '2026-08-01', 2026, 'felt', name='Xenia',
                           klass='Åpen', position=1, score=100.0,
                           compId='kfbad', club='Klub Z',
                           klassefoerende=False),
            # pb disciplines (bane): finpistol max 570 shot in 2025;
            # grovpistol ties 570 across 2024 and 2026 — the later
            # year is the one reported.
            artifact_entry('pa', '2024-05-01', 2024, 'bane', name='Per',
                          discipline='25m finpistol', position=1,
                          score=550.0, compId='pb-f1', club='Klub Y'),
            artifact_entry('pa', '2025-05-01', 2025, 'bane', name='Per',
                          discipline='25m finpistol', position=1,
                          score=570.0, compId='pb-f2', club='Klub Y'),
            artifact_entry('pa', '2026-05-01', 2026, 'bane', name='Per',
                          discipline='25m finpistol', position=2,
                          score=560.0, compId='pb-f3', club='Klub Y'),
            artifact_entry('pa', '2024-06-01', 2024, 'bane', name='Per',
                          discipline='25m grovpistol', position=1,
                          score=570.0, compId='pb-g1', club='Klub Y'),
            artifact_entry('pa', '2026-11-01', 2026, 'bane', name='Per',
                          discipline='25m grovpistol', position=1,
                          score=570.0, compId='pb-g2', club='Klub Y'),
            # An open discipline under a second club whose last
            # appearance ties Klub Y's — klubber tie-breaks
            # alphabetically.
            artifact_entry('pa', '2026-11-01', 2026, 'felt', name='Per',
                          discipline='Magnumfelt 1', position=6,
                          score=40.0, compId='of1', club='Klub W'),
        ]
        self.mestere_rows = [
            medal_row('nm', False, 'Gull', 'pa', 'Klub X', 2025),
            medal_row('km', True, 'Sølv', 'pa', 'Klub X', 2026,
                      teamId='km-2026/kmLag/Grovfelt/Lag/Sølv',
                      podiumId='km-2026/kmLag/Grovfelt/Lag/Sølv'),
            # A 3-member kmLag bronse team from Klub X — every member
            # is a medal-only person whose own entry still counts the
            # medal per row (person-level counting is per member
            # row, only the club level dedupes by podium).
            medal_row('km', True, 'Bronse', 'pt1', 'Klub X', 2026,
                      name='Lagskytter 1',
                      teamId='km-2026/kmLag/Finfelt/Lag/Bronse',
                      podiumId='km-2026/kmLag/Finfelt/Lag/Bronse'),
            medal_row('km', True, 'Bronse', 'pt2', 'Klub X', 2026,
                      name='Lagskytter 2',
                      teamId='km-2026/kmLag/Finfelt/Lag/Bronse',
                      podiumId='km-2026/kmLag/Finfelt/Lag/Bronse'),
            medal_row('km', True, 'Bronse', 'pt3', 'Klub X', 2026,
                      name='Lagskytter 3',
                      teamId='km-2026/kmLag/Finfelt/Lag/Bronse',
                      podiumId='km-2026/kmLag/Finfelt/Lag/Bronse'),
            # A medal-only person with no entries at all.
            medal_row('dm', False, 'Gull', 'pm', 'Klub D', 2023,
                      name='Bare medalje'),
        ]
        self.comps = group_by_comp(self.entries)
        attach_pct(self.comps)
        # Every Finfelt comp with the True flag is valid.
        self.bands = {'Finfelt': {'lo': 1.0, 'hi': 10000.0}}

    def test_build_persons_artifact(self):
        artifact = build_persons_artifact(
            self.entries, self.comps, self.bands, self.mestere_rows,
            self.today)
        self.assertEqual(artifact['generatedAt'], '2026-12-06')
        self.assertEqual(artifact['vindu'],
                         {'fra': '2025-12-06', 'til': '2026-12-06'})
        self.assertEqual(set(artifact['personer']),
                         {'pa', 'px', 'pm', 'pt1', 'pt2', 'pt3'})
        self.assertEqual(artifact['personer']['pa'], {
            # w12 (2025-12-06..): kf26, kfbad, pb-f3, pb-g2, of1.
            'w12': {'starter': 5, 'seiere': 1},
            'tot': {'starter': 10, 'seiere': 4},
            'pb': {'25m finpistol': {'score': 570.0, 'aar': 2025},
                   '25m grovpistol': {'score': 570.0, 'aar': 2026}},
            # Seed C 2024, opprykk to A at the 2025 boundary (pct
            # 97.5); 2026 in progress — and the False-flagged comp's
            # B row never reached the simulation.
            'kf': {'Finfelt': {'klasse': 'A', 'sesong': 2026}},
            # Klub W and Klub Y tie on last appearance 2026-11-01 —
            # alphabetical; then Z (2026-08-01), X (2026-07-01).
            'klubber': ['Klub W', 'Klub Y', 'Klub Z', 'Klub X'],
            'medaljer': {'gull': {'nm': 1, 'km': 0, 'dm': 0},
                         'solv': {'nm': 0, 'km': 1, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 0, 'dm': 0}},
        })
        # px only ever started Åpen in valid Finfelt comps — no
        # ladder-class entry, so no kf rows at all.
        self.assertEqual(artifact['personer']['px']['kf'], {})
        # Every member of the 3-strong kmLag bronse team counts the
        # medal on their own person entry — one row each.
        self.assertEqual(artifact['personer']['pt1'], {
            'w12': {'starter': 0, 'seiere': 0},
            'tot': {'starter': 0, 'seiere': 0},
            'pb': {},
            'kf': {},
            'klubber': [],
            'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                         'solv': {'nm': 0, 'km': 0, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 1, 'dm': 0}},
        })
        # A medal-only person still appears, zeroed, with the medal.
        self.assertEqual(artifact['personer']['pm'], {
            'w12': {'starter': 0, 'seiere': 0},
            'tot': {'starter': 0, 'seiere': 0},
            'pb': {},
            'kf': {},
            'klubber': [],
            'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 1},
                         'solv': {'nm': 0, 'km': 0, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 0, 'dm': 0}},
        })

    def test_kf_current_season_comes_from_today(self):
        # Same data, one year later: season 2026 is now completed, and
        # its 90 pct (B krav, not A) demotes the held A one step at
        # the 2026 boundary. current_season is today.year — the data's
        # latest season is 2026 either way, so only today moved.
        artifact = build_persons_artifact(
            self.entries, self.comps, self.bands, self.mestere_rows,
            date(2027, 6, 1))
        self.assertEqual(artifact['personer']['pa']['kf'],
                         {'Finfelt': {'klasse': 'B', 'sesong': 2026}})

    def test_bane_ladder_ovelser_get_kf(self):
        # Bane øvelser with tabell-5 ladders infer through the same
        # machine with krav in points. pb1: C starts 2024 (score 500,
        # below the 540 B krav — no opprykk, floor C) and again 2026
        # (in progress) — pure starts-tracking, C throughout. pb2:
        # 25m hurtig militær C 2024, score 530 meets the 520 B krav
        # (not the 555 A krav) → B at the 2024 boundary.
        entries = [
            artifact_entry('pb1', '2024-05-01', 2024, 'bane',
                           discipline='25m finpistol', klass='C',
                           score=500.0, compId='pb1a', club='Klub Y'),
            artifact_entry('pb1', '2026-05-01', 2026, 'bane',
                           discipline='25m finpistol', klass='C',
                           score=510.0, compId='pb1b', club='Klub Y'),
            artifact_entry('pb2', '2024-06-01', 2024, 'bane',
                           discipline='25m hurtig militær', klass='C',
                           score=530.0, compId='pb2a', club='Klub Y'),
            # Not a ladder øvelse (Kun klasse A): never infers.
            artifact_entry('pb3', '2024-06-01', 2024, 'bane',
                           discipline='T96 fin', klass='A',
                           score=109.0, compId='pb3a', club='Klub Y'),
        ]
        comps = group_by_comp(entries)
        attach_pct(comps)
        bands = {'25m finpistol': {'lo': 1.0, 'hi': 10000.0},
                 '25m hurtig militær': {'lo': 1.0, 'hi': 10000.0}}
        artifact = build_persons_artifact(
            entries, comps, bands, [], self.today)
        self.assertEqual(artifact['personer']['pb1']['kf'],
                         {'25m finpistol': {'klasse': 'C',
                                            'sesong': 2026}})
        self.assertEqual(artifact['personer']['pb2']['kf'],
                         {'25m hurtig militær': {'klasse': 'B',
                                                 'sesong': 2024}})
        self.assertEqual(artifact['personer']['pb3']['kf'], {})

    def test_registrations_feed_kf_only(self):
        # Placeholder-row registrations (owner ruling 2026-12-06,
        # round 3) feed the startkort through the same
        # comp-validity gate as starts — and nothing else: no
        # starter, no win, no PB, no club appearance, no person
        # entry unless the kf itself creates one.
        registrations = [
            # pz registered Finfelt B in a valid comp (kf26, 2026)
            # but never fired — the øvelse still lands on the
            # startkort, seeded by the registration.
            {'personId': 'pz', 'discipline': 'Finfelt', 'class': 'B',
             'season': 2026, 'compId': 'kf26'},
            # An invalid comp's registration (kfbad is
            # False-flagged) never reaches the simulation.
            {'personId': 'pz2', 'discipline': 'Finfelt', 'class': 'A',
             'season': 2026, 'compId': 'kfbad'},
            # A non-ladder class on a placeholder row (an age class
            # like V55) is not a class report.
            {'personId': 'pv', 'discipline': 'Finfelt',
             'class': 'V55', 'season': 2026, 'compId': 'kf26'},
            # A registration in an untracked øvelse (no ladder)
            # never lands anywhere.
            {'personId': 'pu', 'discipline': 'Magnumfelt 1',
             'class': 'B', 'season': 2026, 'compId': 'of1'},
        ]
        artifact = build_persons_artifact(
            self.entries, self.comps, self.bands, self.mestere_rows,
            self.today, registrations=registrations)
        self.assertEqual(artifact['personer']['pz'], {
            'w12': {'starter': 0, 'seiere': 0},
            'tot': {'starter': 0, 'seiere': 0},
            'pb': {},
            'kf': {'Finfelt': {'klasse': 'B', 'sesong': 2026}},
            'klubber': [],
            'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                         'solv': {'nm': 0, 'km': 0, 'dm': 0},
                         'bronse': {'nm': 0, 'km': 0, 'dm': 0}},
        })
        for absent in ('pz2', 'pv', 'pu'):
            self.assertNotIn(absent, artifact['personer'])
        # pa's activity and kf are untouched by the registrations.
        self.assertEqual(artifact['personer']['pa']['tot']['starter'],
                         10)
        self.assertEqual(artifact['personer']['pa']['kf'],
                         {'Finfelt': {'klasse': 'A', 'sesong': 2026}})

    def test_utfall_counts_land_on_person_entries(self):
        # Individual DNS/DNF/DSQ counts since 2021 (owner ruling
        # 2026-12-06: individual only — a lag status is somebody
        # else's story on the person summary). Counts land only on
        # persons that have them; everyone else omits the key.
        utfall = {'pa': {'dns': 3, 'dnf': 1, 'dsq': 0}}
        artifact = build_persons_artifact(
            self.entries, self.comps, self.bands, self.mestere_rows,
            self.today, utfall)
        self.assertEqual(artifact['personer']['pa']['utfall'],
                         {'dns': 3, 'dnf': 1, 'dsq': 0})
        self.assertNotIn('utfall', artifact['personer']['px'])
        self.assertNotIn('utfall', artifact['personer']['pm'])


class CountUtfallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        # Individual statuses count; a lag status never does (owner
        # ruling 2026-12-06 — "just individual"); unknown statuses
        # stay uncounted (the Skammekroken tab's STATUS_ORDER rule);
        # old pre-merge person ids canonicalize through the alias map.
        with open(os.path.join(felt, 'utfall-2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2026,
                       'comps': {'c1': {'title': 'Stevne',
                                        'date': '2026-07-01'}},
                       'persons': {
                           'old': [
                               {'compId': 'c1', 'ovelse': 'Finfelt',
                                'status': 'DNS', 'klasse': 'B'},
                               {'compId': 'c1', 'ovelse': 'Grovfelt',
                                'status': 'DNF', 'klasse': 'C'}],
                           'p2': [
                               {'compId': 'c1', 'ovelse': 'Lag',
                                'status': 'DSQ', 'lag': True},
                               {'compId': 'c1', 'ovelse': 'Finfelt',
                                'status': 'DSQ'}],
                           'p3': [
                               {'compId': 'c1', 'ovelse': 'Finfelt',
                                'status': 'DNS', 'lag': True}],
                           'p4': [
                               {'compId': 'c1', 'ovelse': 'Finfelt',
                                'status': 'Ukjent'}]}}, f)
        with open(os.path.join(bane, 'utfall-2025.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2025, 'comps': {}, 'persons': {
                'p2': [{'compId': 'c9', 'ovelse':
                        '25m finpistol', 'status': 'DNS'}]}}, f)

    def test_counts_individual_statuses_canonicalized(self):
        # dns/dnf/dsq per canonical personId, both branches summed;
        # the uniform three-key shape lands only on persons with at
        # least one counted row (p3 lag-only and p4 unknown-only
        # collect nothing).
        self.assertEqual(
            count_utfall(self.root, {'old': 'new'}),
            {'new': {'dns': 1, 'dnf': 1, 'dsq': 0},
             'p2': {'dns': 1, 'dnf': 0, 'dsq': 1}})

    def test_missing_utfall_files_yield_nothing(self):
        # A data dir without utfall sidecars (or with none matching
        # the utfall-*.json pattern) simply counts nobody — main()
        # runs the same pipeline on felt-only/bane-only data dirs.
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        os.makedirs(os.path.join(empty.name, 'felt'))
        self.assertEqual(count_utfall(empty.name, {}), {})


class MainTest(unittest.TestCase):
    def setUp(self):
        # A tiny data dir shaped like the real one: felt/bane year
        # files, mestere sidecars, person-aliases.json.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.out_dir = os.path.join(self.root, 'out')
        felt = os.path.join(self.root, 'felt')
        bane = os.path.join(self.root, 'bane')
        os.makedirs(felt)
        os.makedirs(bane)
        # One ladder row (the aliased 'old' id) plus one
        # unknown-discipline row ('' classifies as None — the warning
        # list must name it).
        with open(os.path.join(felt, '2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2026, 'competitions': [{
                'id': 'c-felt', 'title': 'Feltstevne',
                'startDate': '2026-07-01T10:00:00',
                'organizationName': 'Klub A',
                'applicableForClassification': True,
                'results': [
                    {'personId': 'old', 'name': 'Ola Nordmann',
                     'club': 'Klub A', 'discipline': 'Finfelt',
                     'class': 'B', 'position': 3, 'score': 92.0},
                    {'personId': 'p2', 'name': 'Kari Nordmann',
                     'club': 'Klub B', 'discipline': '',
                     'class': 'A', 'position': 1, 'score': 10.0},
                    # A score-0 placeholder row (a DNS): never
                    # activity, but its submitted class feeds the
                    # startkort end to end (owner ruling 2026-12-06,
                    # round 3).
                    {'personId': 'p3', 'name': 'Pia Nordmann',
                     'club': 'Klub C', 'discipline': 'Finfelt',
                     'class': 'C', 'position': 1, 'score': 0.0},
                ],
            }]}, f)
        # Non-ASCII names prove ensure_ascii=False round-trips raw.
        # Klub Æ organized this one (2025-08-02 — outside the w12
        # window of any today from late 2026 on, tot only).
        with open(os.path.join(bane, '2025.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2025, 'competitions': [{
                'id': 'c-bane', 'title': 'Banestevne',
                'startDate': '2025-08-02T00:00:00',
                'organizationName': 'Klub Æ',
                'applicableForClassification': False,
                'results': [{
                    'personId': 'p2', 'name': 'Åse Nordmann',
                    'club': 'Klub Æ', 'discipline': 'T96 fin',
                    'class': 'A', 'position': 1, 'score': 211.0}],
            }]}, f)
        with open(os.path.join(felt, 'mestere-2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2026, 'comps': [{
                'compId': 'km-felt-2026', 'date': '2026-09-01',
                'title': 'KM felt', 'organizer': 'NSF',
                'region': 'r', 'distrikt': 'd',
                'km': [{'ovelse': 'Grovfelt', 'klasse': 'M',
                        'podium': [{'medal': 'Gull', 'personId': 'old',
                                    'name': 'Gullskytter',
                                    'club': 'Klub A', 'sum': 320}]}],
            }]}, f)
        with open(os.path.join(self.root, 'person-aliases.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'aliases': {'old': 'new'}, 'rejected': []}, f)
        # Utfall sidecars: one individual DNS for the aliased 'old'
        # id (canonicalizes to 'new'), one lag DSQ for p2 (excluded —
        # individual only), landing end to end on the persons
        # artifact.
        with open(os.path.join(felt, 'utfall-2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2026, 'comps': {}, 'persons': {
                'old': [{'compId': 'c-felt', 'ovelse': 'Finfelt',
                         'status': 'DNS', 'klasse': 'B'}]}}, f)
        with open(os.path.join(bane, 'utfall-2025.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2025, 'comps': {}, 'persons': {
                'p2': [{'compId': 'c-bane', 'ovelse': 'T96 fin',
                        'status': 'DSQ', 'lag': True}]}}, f)

    def test_main_writes_artifacts(self):
        with contextlib.redirect_stdout(io.StringIO()) as report:
            # Explicit --out-dir, then the default (<data-dir>/
            # sammendrag) — both must land the two files.
            main(['--data-dir', self.root, '--out-dir', self.out_dir])
            main(['--data-dir', self.root])
        artifacts = {}
        for name, map_key in (('klubber.json', 'klubber'),
                              ('personer.json', 'personer')):
            for path in (os.path.join(self.out_dir, name),
                         os.path.join(self.root, 'sammendrag', name)):
                self.assertTrue(os.path.isfile(path), path)
            with open(os.path.join(self.out_dir, name),
                      encoding='utf-8') as f:
                raw = f.read()
            artifact = json.loads(raw)
            artifacts[name] = artifact
            # Metadata keys: generatedAt (UTC today inside main()),
            # vindu as window_bounds of that same date.
            self.assertRegex(artifact['generatedAt'],
                             r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
            fra, til = window_bounds(
                date.fromisoformat(artifact['generatedAt']))
            self.assertEqual(artifact['vindu'],
                             {'fra': fra, 'til': til})
            # Canonical serialization: compact separators, raw UTF-8,
            # keys sorted — re-serializing the parsed artifact must
            # reproduce the file byte for byte.
            self.assertEqual(
                json.dumps(artifact, sort_keys=True,
                           separators=(',', ':'), ensure_ascii=False),
                raw)
            self.assertEqual(set(artifact),
                             {'generatedAt', 'vindu', map_key})
        # The pipeline ran over the fixture: clubs from every row, the
        # alias map resolving 'old' to 'new' end to end.
        self.assertEqual(set(artifacts['klubber.json']['klubber']),
                         {'Klub A', 'Klub B', 'Klub Æ'})
        self.assertEqual(set(artifacts['personer.json']['personer']),
                         {'new', 'p2', 'p3'})
        # Registrations end to end: p3's only row is a score-0 DNS
        # in klasse C — no start anywhere, no club, no PB, but the
        # startkort seeds Finfelt C from the registration, and the
        # øvelse's comp stays valid (p3's 0 never moves the best).
        self.assertEqual(
            artifacts['personer.json']['personer']['p3'],
            {'w12': {'starter': 0, 'seiere': 0},
             'tot': {'starter': 0, 'seiere': 0},
             'pb': {},
             'kf': {'Finfelt': {'klasse': 'C', 'sesong': 2026}},
             'klubber': [],
             'medaljer': {'gull': {'nm': 0, 'km': 0, 'dm': 0},
                          'solv': {'nm': 0, 'km': 0, 'dm': 0},
                          'bronse': {'nm': 0, 'km': 0, 'dm': 0}}})
        # Utfall end to end: the aliased id's individual DNS lands
        # under the canonical id; p2's lag-only DSQ never does.
        self.assertEqual(
            artifacts['personer.json']['personer']['new']['utfall'],
            {'dns': 1, 'dnf': 0, 'dsq': 0})
        self.assertNotIn(
            'utfall', artifacts['personer.json']['personer']['p2'])
        # arrangert end to end: every club key present with the
        # uniform shape — Klub A organized the in-fixture comp (w12
        # only while it sits inside the reported window), Klub Æ the
        # 2025 one, Klub B nothing.
        vindu = artifacts['klubber.json']['vindu']
        klubbene = artifacts['klubber.json']['klubber']
        self.assertEqual(klubbene['Klub A']['arrangert'],
                         {'w12': 1 if vindu['fra'] <= '2026-07-01'
                          <= vindu['til'] else 0, 'tot': 1})
        self.assertEqual(klubbene['Klub Æ']['arrangert'],
                         {'w12': 1 if vindu['fra'] <= '2025-08-02'
                          <= vindu['til'] else 0, 'tot': 1})
        self.assertEqual(klubbene['Klub B']['arrangert'],
                         {'w12': 0, 'tot': 0})
        # The v2 medaljer shape and topp3aktiveTot landed too: the
        # fixture's one km Gull, and each club's single shooter tops
        # the tot list.
        self.assertEqual(klubbene['Klub A']['medaljer'], {
            'gull': {'nm': 0, 'km': 1, 'dm': 0},
            'solv': {'nm': 0, 'km': 0, 'dm': 0},
            'bronse': {'nm': 0, 'km': 0, 'dm': 0},
        })
        self.assertEqual(klubbene['Klub A']['topp3aktiveTot'],
                         [{'navn': 'Ola Nordmann', 'starter': 1}])
        self.assertEqual(klubbene['Klub B']['topp3aktiveTot'],
                         [{'navn': 'Kari Nordmann', 'starter': 1}])
        # The size report and the unknown-discipline warning list.
        out = report.getvalue()
        self.assertIn('klubber.json', out)
        self.assertIn('personer.json', out)
        self.assertIn('bytes', out)
        self.assertIn('unknown discipline names', out)
        self.assertIn("{'': 1}", out)

    def test_main_dedupes_cross_listed_comps(self):
        # The same comp cross-listed in a felt and a bane year file
        # with verbatim rows (7 real comps are): main()'s pipeline
        # dedupes before any consumer sees the rows, so each row
        # counts once everywhere — the alias map resolves 'old' to
        # 'new' in both listings first, making the identities equal.
        # The comp's organizationName is cross-listed verbatim too:
        # arrangert counts the id once, not once per listing.
        with open(os.path.join(self.root, 'bane', '2026.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'season': 2026, 'competitions': [{
                'id': 'c-felt', 'title': 'Feltstevne',
                'startDate': '2026-07-01T10:00:00',
                'organizationName': 'Klub A',
                'applicableForClassification': True,
                'results': [
                    {'personId': 'old', 'name': 'Ola Nordmann',
                     'club': 'Klub A', 'discipline': 'Finfelt',
                     'class': 'B', 'position': 3, 'score': 92.0},
                    {'personId': 'p2', 'name': 'Kari Nordmann',
                     'club': 'Klub B', 'discipline': '',
                     'class': 'A', 'position': 1, 'score': 10.0},
                ]}]}, f)
        with contextlib.redirect_stdout(io.StringIO()):
            main(['--data-dir', self.root, '--out-dir', self.out_dir])
        with open(os.path.join(self.out_dir, 'klubber.json'),
                  encoding='utf-8') as f:
            clubs = json.load(f)['klubber']
        with open(os.path.join(self.out_dir, 'personer.json'),
                  encoding='utf-8') as f:
            persons = json.load(f)['personer']
        # Klub A and the 'new' person: the row once — not once per
        # listing.
        self.assertEqual(clubs['Klub A']['tot'],
                         {'aktive': 1, 'starter': 1, 'topp3': 1})
        self.assertEqual(persons['new']['tot'],
                         {'starter': 1, 'seiere': 0})
        # The arranged comp once — not once per listing.
        self.assertEqual(clubs['Klub A']['arrangert']['tot'], 1)


if __name__ == '__main__':
    unittest.main()
