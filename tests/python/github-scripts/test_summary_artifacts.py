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
    LADDER_KRAV,
    SKILL_CLASSES,
    attach_pct,
    canonical,
    classify_discipline,
    comp_is_valid,
    derive_plausibility_bands,
    group_by_comp,
    infer_current_class,
    iter_entries,
    load_alias_map,
)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__),
                                         '..', '..', '..'))
CLUB_STATS_JS = os.path.join(REPO_ROOT, 'public', 'js',
                            'club-stats-page.js')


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
        # False-flagged ladder comps, non-ladder comps and True-flagged
        # comps without a best never shape the bands.
        false_flagged = [one_row_comp('ff-false', 'Finfelt', 99999.0,
                                      klassefoerende=False)]
        non_ladder = [one_row_comp('pb-1', '25m finpistol', 570.0)]
        no_best = [one_row_comp('rv-none', 'Revolverfelt', None)]
        bands = derive_plausibility_bands(
            finfelt + grovfelt + false_flagged + non_ladder + no_best)
        self.assertEqual(bands['Finfelt'], {'lo': 100, 'hi': 163.5})
        self.assertEqual(bands['Grovfelt'], {'lo': 200.0, 'hi': 375.0})
        # Only ladder disciplines of True-flagged comps get bands.
        self.assertEqual(set(bands), {'Finfelt', 'Grovfelt'})

    def test_no_bands_without_true_flagged_ladder_bests(self):
        false_flagged = [one_row_comp('mf-false', 'Militærfelt', 250.0,
                                      klassefoerende=False)]
        self.assertEqual(derive_plausibility_bands(false_flagged), {})
        self.assertEqual(derive_plausibility_bands([]), {})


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

    def test_true_non_ladder_is_valid_without_any_band(self):
        # Bands apply to ladder øvelser only; a True-flagged pb/open
        # comp is valid on flag and best alone.
        pb = one_row_comp('c-pb', '25m finpistol', 570.0)
        open_d = one_row_comp('c-open', 'Magnumfelt 1', 44.0)
        self.assertTrue(comp_is_valid(pb, self.bands))
        self.assertTrue(comp_is_valid(open_d, self.bands))
        self.assertTrue(comp_is_valid(pb, {}))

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


if __name__ == '__main__':
    unittest.main()
