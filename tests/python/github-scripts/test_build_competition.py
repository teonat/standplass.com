"""Tests for the comp-record builders in both scrapers.

The builders are pure functions of (comp, all_results, mappings) —
these tests pin the regionOrganizationId passthrough that the
mestere index layer depends on for region resolution.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))
import unittest

import scrape_bane
import scrape_stevneresultater

COMP = {
    'id': 'c1',
    'title': 'Teststevne',
    'startDate': '2025-01-01T00:00:00',
    'organizationName': 'Klubben',
    'regionOrganizationId': 'rid-1',
}


class BuildCompetitionRegion(unittest.TestCase):
    def test_felt_passes_region_through(self):
        rec = scrape_stevneresultater.build_competition(COMP, [], {}, {})
        self.assertEqual(rec['regionOrganizationId'], 'rid-1')

    def test_bane_passes_region_through(self):
        rec = scrape_bane.build_competition(COMP, [], {}, {})
        self.assertEqual(rec['regionOrganizationId'], 'rid-1')

    def test_missing_region_is_none(self):
        rec = scrape_bane.build_competition({'id': 'c2'}, [], {}, {})
        self.assertIsNone(rec['regionOrganizationId'])


class BuildCompetitionHasResult(unittest.TestCase):
    """build_competition must persist hasResult: the listing-diff
    requeue compares it against the stored copy, and a field that is
    compared but never stored flags every processed competition as
    materially changed on every run (the felt re-queue-everything bug,
    found 2026-12-20 — the stored fixture below matching what
    build_competition actually writes is the pin that was missing).
    """

    def test_felt_stores_has_result(self):
        rec = scrape_stevneresultater.build_competition(
            dict(COMP, hasResult=True), [], {}, {})
        self.assertIs(rec.get('hasResult'), True)

    def test_bane_stores_has_result(self):
        rec = scrape_bane.build_competition(
            dict(COMP, hasResult=True), [], {}, {})
        self.assertIs(rec.get('hasResult'), True)

    def test_felt_stored_copy_not_requeued_against_its_own_listing(self):
        # A stored comp straight from build_competition, re-listed with
        # identical material fields, must NOT be re-queued.
        rec = scrape_stevneresultater.build_competition(
            dict(COMP, hasResult=True), [], {}, {})
        listed = {'id': 'c1', 'title': 'Teststevne',
                  'hasResult': True, 'resultFileUrl': None}
        self.assertEqual(
            scrape_stevneresultater.changed_comp_ids([listed], {'c1': rec}),
            set())


class BuildCompetitionResultOrder(unittest.TestCase):
    """The API returns resultlists with unstable row order — the same
    untouched competition re-fetched later can come back reordered,
    which made daily data commits rewrite unchanged competitions
    (measured 2026-12-20: 38 felt / 25 bane comps churned in one day,
    all order-only, zero value changes). build_competition must store
    rows in a canonical order so an unchanged comp re-fetches to
    byte-identical data.
    """

    ROWS = [
        {'personId': 'p2', 'fullName': 'Skytter B', 'organizationName': 'K2',
         'disciplineId': 'd1', 'classId': 'k1', 'position': 2, 'score': 50,
         'rankingScore': 55},
        {'personId': 'p1', 'fullName': 'Skytter A', 'organizationName': 'K1',
         'disciplineId': 'd1', 'classId': 'k1', 'position': 1, 'score': 60,
         'rankingScore': 66},
        {'personId': 'p3', 'fullName': 'Skytter C', 'organizationName': 'K1',
         'disciplineId': 'd2', 'classId': None, 'position': None,
         'score': None, 'rankingScore': None},
    ]

    MAPPINGS = ({'d1': 'Felt', 'd2': 'Grov'}, {'k1': 'A'})

    def test_felt_result_order_is_canonical(self):
        a = scrape_stevneresultater.build_competition(
            COMP, list(self.ROWS), *self.MAPPINGS)
        b = scrape_stevneresultater.build_competition(
            COMP, list(reversed(self.ROWS)), *self.MAPPINGS)
        self.assertEqual(a, b)

    def test_bane_result_order_is_canonical(self):
        a = scrape_bane.build_competition(
            COMP, list(self.ROWS), *self.MAPPINGS)
        b = scrape_bane.build_competition(
            COMP, list(reversed(self.ROWS)), *self.MAPPINGS)
        self.assertEqual(a, b)


class ChangedCompIds(unittest.TestCase):
    """The listing-diff requeue: a processed competition is re-fetched
    when its live listing entry changed materially — results attached
    late (resultFileUrl), renames, results added or removed. Immaterial
    changes (a moved date) do not re-fetch. The listing is fetched on
    every run anyway, so the diff itself is free.
    """

    STORED = {'id': 'c1', 'title': 'Teststevne', 'hasResult': True,
              'resultFileUrl': None, 'startDate': '2025-01-01'}

    def _changed(self, listed):
        return scrape_stevneresultater.changed_comp_ids(
            [listed], {self.STORED['id']: self.STORED})

    def test_result_file_url_appearing_requeues(self):
        listed = dict(self.STORED, resultFileUrl='https://example.com/r.pdf')
        self.assertEqual(self._changed(listed), {'c1'})

    def test_title_change_requeues(self):
        listed = dict(self.STORED, title='Teststevne 2025')
        self.assertEqual(self._changed(listed), {'c1'})

    def test_has_result_flip_requeues(self):
        listed = dict(self.STORED, hasResult=False)
        self.assertEqual(self._changed(listed), {'c1'})

    def test_identical_entry_does_not_requeue(self):
        self.assertEqual(self._changed(dict(self.STORED)), set())

    def test_start_date_only_change_does_not_requeue(self):
        listed = dict(self.STORED, startDate='2025-02-01')
        self.assertEqual(self._changed(listed), set())

    def test_stored_missing_comp_is_not_reported(self):
        # brand-new comps are the normal not-yet-processed path, not a
        # material change
        listed = {'id': 'c9', 'title': 'Nytt stevne', 'hasResult': True}
        self.assertEqual(scrape_stevneresultater.changed_comp_ids(
            [listed], {}), set())


class BaneChangedCompIds(unittest.TestCase):
    """The listing-diff requeue, ported to bane — same semantics as the
    felt class above.
    """

    STORED = {'id': 'c1', 'title': 'Teststevne', 'hasResult': True,
              'resultFileUrl': None, 'startDate': '2025-01-01'}

    def _changed(self, listed):
        return scrape_bane.changed_comp_ids(
            [listed], {self.STORED['id']: self.STORED})

    def test_result_file_url_appearing_requeues(self):
        listed = dict(self.STORED, resultFileUrl='https://example.com/r.pdf')
        self.assertEqual(self._changed(listed), {'c1'})

    def test_title_change_requeues(self):
        listed = dict(self.STORED, title='Teststevne 2025')
        self.assertEqual(self._changed(listed), {'c1'})

    def test_has_result_flip_requeues(self):
        listed = dict(self.STORED, hasResult=False)
        self.assertEqual(self._changed(listed), {'c1'})

    def test_identical_entry_does_not_requeue(self):
        self.assertEqual(self._changed(dict(self.STORED)), set())

    def test_start_date_only_change_does_not_requeue(self):
        listed = dict(self.STORED, startDate='2025-02-01')
        self.assertEqual(self._changed(listed), set())

    def test_stored_copy_from_build_competition_is_not_requeued(self):
        rec = scrape_bane.build_competition(
            dict(COMP, hasResult=True), [], {}, {})
        listed = {'id': 'c1', 'title': 'Teststevne',
                  'hasResult': True, 'resultFileUrl': None}
        self.assertEqual(
            scrape_bane.changed_comp_ids([listed], {'c1': rec}), set())


if __name__ == '__main__':
    unittest.main()
