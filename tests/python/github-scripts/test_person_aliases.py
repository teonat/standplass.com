#!/usr/bin/env python3
"""Tests for .github/scripts/person_aliases.py — run directly:

    python3 tests/python/github-scripts/test_person_aliases.py

or via pytest (just test-python).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from person_aliases import (
    canonical_of,
    cluster_persons,
    cluster_rejected,
    flatten_cluster,
    is_tier1,
    load_registry,
    main,
    merge_aliases,
    rejected_touched_clusters,
    review_clusters,
    score_candidate,
    suggest_tier2,
)


def reg_entry(names, club_years, rows, branches=('felt',), regions=('r1',),
              comps=()):
    """Build one registry entry; club_years maps club -> [years]."""
    years = set()
    for ys in club_years.values():
        years.update(ys)
    return {
        'names': set(names),
        'clubs': set(club_years),
        'years': years,
        'rows': rows,
        'branches': set(branches),
        'regions': set(regions),
        'club_years': {c: set(ys) for c, ys in club_years.items()},
        'comps': set(comps),
    }


class LoadRegistryTest(unittest.TestCase):
    def test_aggregates_branches_years_and_club_years(self):
        branch_years = {
            'felt': {2021: [{'regionOrganizationId': 'r1', 'results': [
                {'personId': 'a', 'name': 'Ola Nordmann', 'club': 'Klub A'},
                {'personId': 'b', 'name': 'Kari Nordmann', 'club': ''},
            ]}]},
            'bane': {2022: [{'regionOrganizationId': 'r2', 'results': [
                {'personId': 'a', 'name': 'Ola Nordmann', 'club': 'Klub B'},
            ]}]},
        }
        reg = load_registry(branch_years)
        self.assertEqual(reg['a']['names'], {'Ola Nordmann'})
        self.assertEqual(reg['a']['clubs'], {'Klub A', 'Klub B'})
        self.assertEqual(reg['a']['years'], {2021, 2022})
        self.assertEqual(reg['a']['rows'], 2)
        self.assertEqual(reg['a']['branches'], {'felt', 'bane'})
        self.assertEqual(reg['a']['regions'], {'r1', 'r2'})
        self.assertEqual(reg['a']['club_years'],
                         {'Klub A': {2021}, 'Klub B': {2022}})
        # Empty club is not recorded as a club.
        self.assertEqual(reg['b']['clubs'], set())
        self.assertEqual(reg['b']['club_years'], {})

    def test_skips_rows_without_person_id(self):
        branch_years = {
            'felt': {2021: [{'regionOrganizationId': 'r1', 'results': [
                {'name': 'Ola Nordmann', 'club': 'Klub A'},
                {'personId': '', 'name': 'Kari Nordmann', 'club': 'Klub A'},
            ]}]},
        }
        self.assertEqual(load_registry(branch_years), {})


class ClusterPersonsTest(unittest.TestCase):
    def test_joins_on_normalized_name_and_birth_year(self):
        reg = {
            'a': reg_entry(['Ola  Nordmann'], {'K': [2021]}, 1),
            'b': reg_entry(['ola nordmann'], {'K': [2022]}, 1),
            'c': reg_entry(['Ola Nordmann'], {'K': [2021]}, 1),
            'd': reg_entry(['Ola Nordmann'], {'K': [2021]}, 1),
            'e': reg_entry(['Ola Nordmann'], {'K': [2021]}, 1),
        }
        birthyears = {'a': 1980, 'b': 1980, 'c': 1981, 'd': None}
        clusters = {frozenset(c) for c in cluster_persons(reg, birthyears)}
        self.assertIn(frozenset(['a', 'b']), clusters)
        self.assertIn(frozenset(['c']), clusters)   # birth year differs
        self.assertIn(frozenset(['d']), clusters)   # null birth year
        self.assertIn(frozenset(['e']), clusters)   # absent birth year

    def test_empty_names_never_join(self):
        # Rows without a name must not union nameless strangers who
        # happen to share a birth year — an empty name is not a name.
        reg = {
            'a': reg_entry([''], {'K': [2021]}, 1),
            'b': reg_entry([''], {'K': [2022]}, 1),
        }
        clusters = {frozenset(c) for c in cluster_persons(reg, {'a': 1980, 'b': 1980})}
        self.assertIn(frozenset(['a']), clusters)
        self.assertIn(frozenset(['b']), clusters)


class Tier1Test(unittest.TestCase):
    def test_clean_handoff_same_club(self):
        reg = {
            'old': reg_entry(['Ola'], {'Klub A': [2021, 2022]}, 3),
            'new': reg_entry(['Ola'], {'Klub A': [2023], 'Klub B': [2023]}, 2),
        }
        self.assertTrue(is_tier1(['old', 'new'], reg))

    def test_overlapping_years_not_tier1(self):
        reg = {
            'old': reg_entry(['Ola'], {'Klub A': [2021, 2022]}, 3),
            'new': reg_entry(['Ola'], {'Klub A': [2022, 2023]}, 3),
        }
        self.assertFalse(is_tier1(['old', 'new'], reg))

    def test_different_seam_clubs_not_tier1(self):
        reg = {
            'old': reg_entry(['Ola'], {'Klub A': [2021, 2022]}, 3),
            'new': reg_entry(['Ola'], {'Klub B': [2023]}, 3),
        }
        self.assertFalse(is_tier1(['old', 'new'], reg))

    def test_inactivity_gap_is_tolerated(self):
        reg = {
            'old': reg_entry(['Ola'], {'Klub A': [2021, 2022]}, 3),
            'new': reg_entry(['Ola'], {'Klub A': [2025]}, 1),
        }
        self.assertTrue(is_tier1(['old', 'new'], reg))

    def test_three_id_clean_chain(self):
        reg = {
            'a': reg_entry(['Ola'], {'K': [2021]}, 1),
            'b': reg_entry(['Ola'], {'K': [2022]}, 1),
            'c': reg_entry(['Ola'], {'K': [2023]}, 1),
        }
        self.assertTrue(is_tier1(['a', 'b', 'c'], reg))

    def test_three_id_one_overlapping_pair_not_tier1(self):
        reg = {
            'a': reg_entry(['Ola'], {'K': [2021]}, 1),
            'b': reg_entry(['Ola'], {'K': [2021, 2022]}, 2),
            'c': reg_entry(['Ola'], {'K': [2023]}, 1),
        }
        self.assertFalse(is_tier1(['a', 'b', 'c'], reg))

    def test_singleton_never_tier1(self):
        reg = {'a': reg_entry(['Ola'], {'K': [2021]}, 1)}
        self.assertFalse(is_tier1(['a'], reg))


class CanonicalTest(unittest.TestCase):
    def test_latest_active_year_wins(self):
        reg = {
            'a': reg_entry(['Ola'], {'K': [2021, 2022]}, 50),
            'b': reg_entry(['Ola'], {'K': [2023]}, 2),
        }
        self.assertEqual(canonical_of(['a', 'b'], reg), 'b')

    def test_latest_year_tie_broken_by_rows(self):
        reg = {
            'a': reg_entry(['Ola'], {'K': [2023]}, 3),
            'b': reg_entry(['Ola'], {'K': [2023]}, 7),
        }
        self.assertEqual(canonical_of(['a', 'b'], reg), 'b')


class FlattenTest(unittest.TestCase):
    def test_emits_every_non_head_directly_to_head(self):
        reg = {
            'old1': reg_entry(['Ola'], {'K': [2021]}, 1),
            'old2': reg_entry(['Ola'], {'K': [2022]}, 1),
            'head': reg_entry(['Ola'], {'K': [2023]}, 1),
        }
        self.assertEqual(flatten_cluster(['old1', 'old2', 'head'], reg),
                         [('old1', 'head'), ('old2', 'head')])


class MergeAliasesTest(unittest.TestCase):
    def test_adds_new_pairs_and_preserves_existing(self):
        existing = {'aliases': {'x': 'y'}, 'rejected': []}
        result = merge_aliases(existing, [('a', 'b')])
        self.assertEqual(result['aliases'], {'x': 'y', 'a': 'b'})
        self.assertEqual(result['rejected'], [])
        # Input dict is not mutated.
        self.assertEqual(existing['aliases'], {'x': 'y'})

    def test_never_overwrites_existing_key(self):
        existing = {'aliases': {'a': 'first'}, 'rejected': []}
        result = merge_aliases(existing, [('a', 'second')])
        self.assertEqual(result['aliases']['a'], 'first')

    def test_skips_rejected_pair_either_order(self):
        result = merge_aliases(
            {'aliases': {}, 'rejected': [['a', 'b']]}, [('a', 'b')])
        self.assertEqual(result['aliases'], {})
        result = merge_aliases(
            {'aliases': {}, 'rejected': [['b', 'a']]}, [('a', 'b')])
        self.assertEqual(result['aliases'], {})

    def test_resolves_chains_to_head(self):
        # a -> b exists; adding b -> c must re-point a directly at c.
        existing = {'aliases': {'a': 'b'}, 'rejected': []}
        result = merge_aliases(existing, [('b', 'c')])
        self.assertEqual(result['aliases'], {'a': 'c', 'b': 'c'})

    def test_cycle_raises(self):
        existing = {'aliases': {'a': 'b'}, 'rejected': []}
        with self.assertRaises(ValueError):
            merge_aliases(existing, [('b', 'a')])


class ScoreTest(unittest.TestCase):
    def test_all_signals_score_five(self):
        reg = {
            'old': reg_entry(['A B'], {'K': [2021, 2022]}, 2),
            'new': reg_entry(['A C'], {'K': [2022, 2023]}, 2),
        }
        self.assertEqual(score_candidate('old', 'new', reg), 5)

    def test_no_shared_club_scores_three(self):
        reg = {
            'old': reg_entry(['A B'], {'K1': [2021, 2022]}, 2),
            'new': reg_entry(['A C'], {'K2': [2022, 2023]}, 2),
        }
        # shared club 0 + same-year seam 1 + region 1 + branch 1
        self.assertEqual(score_candidate('old', 'new', reg), 3)

    def test_gap_seam_shared_club_only_scores_two(self):
        reg = {
            'old': reg_entry(['A B'], {'K': [2021]}, 1, regions=('r1',)),
            'new': reg_entry(['A C'], {'K': [2023]}, 1,
                            branches=('bane',), regions=('r2',)),
        }
        # shared club 2 + seam 0 + region 0 + branch 0
        self.assertEqual(score_candidate('old', 'new', reg), 2)

    def test_no_signals_score_zero(self):
        reg = {
            'old': reg_entry(['A B'], {'K1': [2021]}, 1, regions=('r1',)),
            'new': reg_entry(['A C'], {'K2': [2023]}, 1,
                            branches=('bane',), regions=('r2',)),
        }
        self.assertEqual(score_candidate('old', 'new', reg), 0)


class ClusterRejectedTest(unittest.TestCase):
    def test_rejected_pair_touching_cluster(self):
        existing = {'aliases': {}, 'rejected': [['a', 'b']]}
        self.assertTrue(cluster_rejected(['a', 'b', 'c'], existing))
        self.assertTrue(cluster_rejected(['b', 'a'], existing))
        self.assertFalse(cluster_rejected(['c', 'd'], existing))


class SuggestTier2Test(unittest.TestCase):
    def test_finds_name_change_candidate(self):
        reg = {
            'a': reg_entry(['Rita Lysengen'], {'Lena': [2022, 2023]}, 1),
            'b': reg_entry(['Rita Lyshaugen'], {'Lena': [2023, 2024]}, 2),
            'unrelated': reg_entry(['Per Hansen'], {'Anna': [2023]}, 1),
        }
        by = {'a': 1980, 'b': 1980, 'unrelated': 1980}
        existing = {'aliases': {}, 'rejected': []}
        cands = suggest_tier2(reg, by, existing)
        self.assertEqual([(c['old'], c['new']) for c in cands],
                         [('a', 'b')])
        self.assertEqual(cands[0]['score'], 5)
        self.assertEqual(cands[0]['birth_year'], 1980)

    def test_excludes_same_cluster_pairs(self):
        reg = {
            'a': reg_entry(['Ola Nordmann'], {'K': [2021]}, 1),
            'b': reg_entry(['Ola Nordmann'], {'K': [2022]}, 1),
        }
        existing = {'aliases': {}, 'rejected': []}
        self.assertEqual(suggest_tier2(reg, {'a': 1980, 'b': 1980},
                                        existing), [])

    def test_rejected_pair_excluded_new_pairing_surfaces(self):
        reg = {
            'a': reg_entry(['Rita En'], {'Lena': [2021]}, 1),
            'b': reg_entry(['Rita To'], {'Anna': [2022]}, 1),
            'c': reg_entry(['Rita Tre'], {'Lena': [2023]}, 1),
        }
        by = {'a': 1980, 'b': 1980, 'c': 1980}
        existing = {'aliases': {}, 'rejected': [['a', 'b']]}
        cands = suggest_tier2(reg, by, existing)
        pairs = [(c['old'], c['new']) for c in cands]
        self.assertNotIn(('a', 'b'), pairs)
        self.assertNotIn(('b', 'a'), pairs)
        # Fresh pairings of the same people still surface, best first.
        self.assertEqual(pairs, [('a', 'c'), ('b', 'c')])

    def test_excludes_already_aliased_old_ids(self):
        reg = {
            'a': reg_entry(['Rita En'], {'Lena': [2022]}, 1),
            'b': reg_entry(['Rita To'], {'Lena': [2023, 2024]}, 2),
            'c': reg_entry(['Rita Tre'], {'Lena': [2025]}, 1),
        }
        by = {'a': 1980, 'b': 1980, 'c': 1980}
        existing = {'aliases': {'a': 'b'}, 'rejected': []}
        cands = suggest_tier2(reg, by, existing)
        pairs = [(c['old'], c['new']) for c in cands]
        # 'a' is already an aliased old id: its pairs are subsumed.
        self.assertNotIn(('a', 'b'), pairs)
        self.assertNotIn(('a', 'c'), pairs)
        # 'b' is a canonical head: it still pairs with the newer 'c'.
        self.assertEqual(pairs, [('b', 'c')])


class ReviewClustersTest(unittest.TestCase):
    def setUp(self):
        self.reg = {
            't1old': reg_entry(['Ola'], {'K': [2021]}, 1),
            't1new': reg_entry(['Ola'], {'K': [2022]}, 1),
            'ov1': reg_entry(['Kari'], {'K': [2021, 2022]}, 2),
            'ov2': reg_entry(['Kari'], {'K': [2022, 2023]}, 2),
            'single': reg_entry(['Per'], {'K': [2021]}, 1),
        }
        self.clusters = [['t1old', 't1new'], ['ov1', 'ov2'], ['single']]

    def test_lists_non_tier1_multi_id_clusters(self):
        out = review_clusters(self.clusters, self.reg,
                              {'aliases': {}, 'rejected': []})
        self.assertEqual([c['pids'] for c in out], [['ov1', 'ov2']])

    def test_excludes_rejected_touched_clusters(self):
        existing = {'aliases': {}, 'rejected': [['ov1', 'ov2']]}
        out = review_clusters(self.clusters, self.reg, existing)
        self.assertEqual(out, [])

    def test_excludes_already_aliased_clusters(self):
        existing = {'aliases': {'ov1': 'ov2'}, 'rejected': []}
        out = review_clusters(self.clusters, self.reg, existing)
        self.assertEqual(out, [])


class RejectedTouchedClustersTest(unittest.TestCase):
    def reg(self):
        return {
            'a': reg_entry(['Kari Nordmann'], {'K': [2021]}, 1),
            'b': reg_entry(['Kari Nordmann'], {'K': [2022]}, 1),
            'c': reg_entry(['Kari Nordmann'], {'K': [2023]}, 1),
            'plain1': reg_entry(['Ola'], {'K': [2021]}, 1),
            'plain2': reg_entry(['Ola'], {'K': [2021, 2022]}, 1),
        }

    def test_new_pairing_in_rejected_touched_cluster_surfaces(self):
        # (a, b) rejected; a NEW id c later joins the same-name cluster.
        # The un-rejected pairings (a, c) / (b, c) must be visible for
        # a hand check — nothing else lists them.
        existing = {'aliases': {}, 'rejected': [['a', 'b']]}
        out = rejected_touched_clusters([['a', 'b', 'c']], self.reg(),
                                        existing)
        self.assertEqual([item['pids'] for item in out], [['a', 'b', 'c']])

    def test_fully_rejected_pair_not_relisted(self):
        # A 2-id cluster whose only pairing is the rejected one has no
        # open pairing — the rejection stands, no nagging.
        existing = {'aliases': {}, 'rejected': [['a', 'b']]}
        out = rejected_touched_clusters([['a', 'b']], self.reg(), existing)
        self.assertEqual(out, [])

    def test_alias_resolved_cluster_not_relisted(self):
        # Hand-confirmed despite the rejection: every pairing is either
        # rejected or aliased to the same head — nothing open.
        existing = {'aliases': {'a': 'c', 'b': 'c'},
                    'rejected': [['a', 'b']]}
        out = rejected_touched_clusters([['a', 'b', 'c']], self.reg(),
                                        existing)
        self.assertEqual(out, [])

    def test_non_rejected_clusters_excluded(self):
        existing = {'aliases': {}, 'rejected': [['a', 'b']]}
        out = rejected_touched_clusters([['a', 'b', 'c'], ['plain1', 'plain2']],
                                        self.reg(), existing)
        self.assertEqual([item['pids'] for item in out], [['a', 'b', 'c']])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.file_path = os.path.join(self.tmp, 'person-aliases.json')
        felt = os.path.join(self.tmp, 'felt')
        os.makedirs(felt)
        with open(os.path.join(felt, '2021.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2021, 'competitions': [
                {'regionOrganizationId': 'r1', 'results': [
                    {'personId': 'old1', 'name': 'Ola Nordmann',
                     'club': 'Klub A'},
                ]}]}, f)
        with open(os.path.join(felt, '2022.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2022, 'competitions': [
                {'regionOrganizationId': 'r1', 'results': [
                    {'personId': 'new1', 'name': 'Ola Nordmann',
                     'club': 'Klub A'},
                ]}]}, f)
        with open(os.path.join(felt, 'birthyears.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'old1': 1980, 'new1': 1980}, f)

    def read_file(self):
        with open(self.file_path, encoding='utf-8') as f:
            return json.load(f)

    def run_main(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(argv, data_root=self.tmp, file_path=self.file_path)
        return rc, buf.getvalue()

    def test_write_adds_tier1_and_preserves_hand_entries(self):
        with open(self.file_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {'hand': 'written'}, 'rejected': []}, f)
        rc, out = self.run_main(['--write'])
        self.assertEqual(rc, 0)
        self.assertEqual(self.read_file(),
                         {'aliases': {'hand': 'written', 'old1': 'new1'},
                          'rejected': []})
        self.assertIn('COMMIT: chore(data): person aliases: '
                      '1 new merge', out)
        # Person names never appear in commit messages (owner ruling
        # 2026-11-29) — the audit trail carries counts only.
        self.assertNotIn('Ola Nordmann', out)

    def test_write_is_idempotent(self):
        self.run_main(['--write'])
        first = self.read_file()
        rc, out = self.run_main(['--write'])
        self.assertEqual(rc, 0)
        self.assertEqual(self.read_file(), first)
        self.assertNotIn('COMMIT:', out)

    def test_report_only_does_not_write(self):
        rc, out = self.run_main([])
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(self.file_path))
        self.assertIn('1 tier-1 merge', out)

    def test_rejected_pair_blocks_suggestion_and_auto_add(self):
        # A tier-1-shaped cluster whose pair is rejected, plus a
        # name-change candidate whose pair is rejected.
        felt = os.path.join(self.tmp, 'felt')
        with open(os.path.join(felt, '2021.json'), encoding='utf-8') as f:
            year1 = json.load(f)
        year1['competitions'][0]['results'].extend([
            {'personId': 'rej-old', 'name': 'Kari Nordmann', 'club': 'Klub A'},
            {'personId': 'rej2-old', 'name': 'Per En', 'club': 'Klub C'},
        ])
        with open(os.path.join(felt, '2021.json'), 'w', encoding='utf-8') as f:
            json.dump(year1, f)
        with open(os.path.join(felt, '2022.json'), encoding='utf-8') as f:
            year2 = json.load(f)
        year2['competitions'][0]['results'].extend([
            {'personId': 'rej-new', 'name': 'Kari Nordmann', 'club': 'Klub A'},
            {'personId': 'rej2-new', 'name': 'Per To', 'club': 'Klub C'},
        ])
        with open(os.path.join(felt, '2022.json'), 'w', encoding='utf-8') as f:
            json.dump(year2, f)
        with open(os.path.join(felt, 'birthyears.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'old1': 1980, 'new1': 1980, 'rej-old': 1981,
                       'rej-new': 1981, 'rej2-old': 1982,
                       'rej2-new': 1982}, f)
        with open(self.file_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {},
                       'rejected': [['rej-old', 'rej-new'],
                                    ['rej2-old', 'rej2-new']]}, f)
        rc, out = self.run_main(['--write'])
        self.assertEqual(rc, 0)
        # Only the untouched tier-1 pair is added.
        self.assertEqual(self.read_file()['aliases'], {'old1': 'new1'})
        self.assertNotIn('Kari', out)
        self.assertNotIn('Per En', out)

    def test_null_birthyear_persons_skipped_and_counted(self):
        felt = os.path.join(self.tmp, 'felt')
        with open(os.path.join(felt, '2021.json'), encoding='utf-8') as f:
            year1 = json.load(f)
        year1['competitions'][0]['results'].append(
            {'personId': 'noby', 'name': 'Sven Svensen', 'club': 'Klub B'})
        with open(os.path.join(felt, '2021.json'), 'w', encoding='utf-8') as f:
            json.dump(year1, f)
        with open(os.path.join(felt, '2022.json'), encoding='utf-8') as f:
            year2 = json.load(f)
        year2['competitions'][0]['results'].append(
            {'personId': 'noby2', 'name': 'Sven Svensen', 'club': 'Klub B'})
        with open(os.path.join(felt, '2022.json'), 'w', encoding='utf-8') as f:
            json.dump(year2, f)
        with open(os.path.join(felt, 'birthyears.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'old1': 1980, 'new1': 1980, 'noby': None,
                       'noby2': 1985}, f)
        rc, out = self.run_main(['--write'])
        self.assertEqual(rc, 0)
        # No Sven cluster (null birth year never joins) and it is reported.
        self.assertNotIn('noby', self.read_file()['aliases'])
        self.assertIn('no birth year: 1', out)

    def test_corrupt_file_refuses_write_but_reports(self):
        corrupt = '{not json at all'
        with open(self.file_path, 'w', encoding='utf-8') as f:
            f.write(corrupt)
        rc, out = self.run_main(['--write'])
        # Nonzero exit, and the hand-maintained file is not overwritten.
        self.assertNotEqual(rc, 0)
        with open(self.file_path, encoding='utf-8') as f:
            self.assertEqual(f.read(), corrupt)
        # Report-only still works (census against an empty state).
        rc, out = self.run_main([])
        self.assertEqual(rc, 0)
        self.assertIn('tier-1 merge', out)

    def test_write_and_review_in_one_invocation_keeps_write(self):
        # The natural full-maintenance run: tier-1 lands first, then the
        # review walk must start from the POST-write state — not revert
        # the file to the pre-write state when the list is empty.
        rc, out = self.run_main(['--write', '--review'])
        self.assertEqual(rc, 0)
        self.assertEqual(self.read_file()['aliases'], {'old1': 'new1'})

    def test_rejected_touched_cluster_reported_for_hand_check(self):
        felt = os.path.join(self.tmp, 'felt')
        with open(os.path.join(felt, '2023.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'year': 2023, 'competitions': [
                {'regionOrganizationId': 'r1', 'results': [
                    {'personId': 'third', 'name': 'Kari Nordmann',
                     'club': 'Klub A'},
                ]}]}, f)
        with open(os.path.join(felt, 'birthyears.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'old1': 1980, 'new1': 1980, 'rej-a': 1981,
                       'rej-b': 1981, 'third': 1981}, f)
        with open(os.path.join(felt, '2021.json'), encoding='utf-8') as f:
            year1 = json.load(f)
        year1['competitions'][0]['results'].append(
            {'personId': 'rej-a', 'name': 'Kari Nordmann', 'club': 'Klub A'})
        with open(os.path.join(felt, '2021.json'), 'w', encoding='utf-8') as f:
            json.dump(year1, f)
        with open(os.path.join(felt, '2022.json'), encoding='utf-8') as f:
            year2 = json.load(f)
        year2['competitions'][0]['results'].append(
            {'personId': 'rej-b', 'name': 'Kari Nordmann', 'club': 'Klub A'})
        with open(os.path.join(felt, '2022.json'), 'w', encoding='utf-8') as f:
            json.dump(year2, f)
        with open(self.file_path, 'w', encoding='utf-8') as f:
            json.dump({'aliases': {}, 'rejected': [['rej-a', 'rej-b']]}, f)
        rc, out = self.run_main(['--write'])
        self.assertEqual(rc, 0)
        # The new pairing (rej-b <-> third) is visible for a hand check
        # even though the cluster is rejected-touched — and nothing
        # from it is auto-applied.
        self.assertIn('rejected-touched', out)
        self.assertIn('Kari Nordmann', out)
        self.assertNotIn('rej-a', self.read_file()['aliases'])
        self.assertNotIn('rej-b', self.read_file()['aliases'])
        self.assertNotIn('third', self.read_file()['aliases'])

    def test_review_evidence_carries_decision_facts(self):
        # The y/n walk must be self-sufficient: full id, birth year,
        # explicit years, row count, clubs — and shared comps, the
        # strongest namesake signal (both ids in one stevne).
        felt = os.path.join(self.tmp, 'felt')
        with open(os.path.join(felt, '2021.json'), encoding='utf-8') as f:
            year1 = json.load(f)
        year1['competitions'][0]['results'].append(
            {'personId': 'change-old', 'name': 'Per En', 'club': 'Klub A'})
        with open(os.path.join(felt, '2021.json'), 'w', encoding='utf-8') as f:
            json.dump(year1, f)
        with open(os.path.join(felt, '2022.json'), encoding='utf-8') as f:
            year2 = json.load(f)
        year2['competitions'][0]['results'].append(
            {'personId': 'change-new', 'name': 'Per To', 'club': 'Klub A'})
        with open(os.path.join(felt, '2022.json'), 'w', encoding='utf-8') as f:
            json.dump(year2, f)
        with open(os.path.join(felt, 'birthyears.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'old1': 1980, 'new1': 1980, 'change-old': 1975,
                       'change-new': 1975}, f)
        rc, out = self.run_main([])
        self.assertEqual(rc, 0)
        self.assertIn('change-old', out)          # full id, copy-pasteable
        self.assertIn('f. 1975', out)            # birth year
        self.assertIn('rader:', out)              # row count
        self.assertIn('felles stevner: 0', out)  # no shared comps here


if __name__ == '__main__':
    unittest.main()
