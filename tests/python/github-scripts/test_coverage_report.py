"""Tests for coverage_report.py — the CI coverage compare/render core.

The parsers, the PR-delta markdown section, and the drop annotations
pinned by the tests-restructure plan: c8 json-summary and coverage.py
JSON inputs, repo-root-relative file keys in both, base=None rendering
the totals-only note, and annotation caps.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import unittest

from coverage_report import annotation_lines, parse_c8, parse_covpy, render_section

C8_DATA = {
    'total': {'lines': {'pct': 61.3}, 'branches': {'pct': 48.9}},
    'files': {
        'public/js/embed.js': {'lines': {'pct': 72.1},
                               'branches': {'pct': 60.0}},
        'public/js/site-chrome.js': {'lines': {'pct': 0.0},
                                     'branches': {'pct': 0.0}},
    },
}

COVPY_DATA = {
    'files': {
        '/repo/.github/scripts/foo.py': {'summary': {
            'covered_lines': 9, 'num_statements': 10,
            'covered_branches': 3, 'num_branches': 4}},
        '/repo/.github/scripts/bar.py': {'summary': {
            'covered_lines': 5, 'num_statements': 5}},
    },
    'totals': {'covered_lines': 12, 'num_statements': 15,
               'covered_branches': 3, 'num_branches': 4},
}


class ParseC8(unittest.TestCase):
    def test_totals_and_files_pass_through(self):
        cov = parse_c8(C8_DATA)
        self.assertEqual(cov['total'], {'lines': 61.3, 'branches': 48.9})
        self.assertEqual(cov['files']['public/js/embed.js'],
                         {'lines': 72.1, 'branches': 60.0})
        self.assertEqual(cov['files']['public/js/site-chrome.js'],
                         {'lines': 0.0, 'branches': 0.0})


class ParseC8UnknownPct(unittest.TestCase):
    def test_unknown_pct_strings_coerce_to_zero(self):
        # c8 emits the string "Unknown" for any metric whose
        # denominator is 0 (e.g. a statements-free module)
        data = {
            'total': {'lines': {'pct': 50.0},
                      'branches': {'pct': 'Unknown'}},
            'files': {'public/js/empty.js':
                      {'lines': {'pct': 'Unknown'},
                       'branches': {'pct': 'Unknown'}}},
        }
        cov = parse_c8(data)
        self.assertEqual(cov['total'], {'lines': 50.0, 'branches': 0.0})
        self.assertEqual(cov['files']['public/js/empty.js'],
                         {'lines': 0.0, 'branches': 0.0})


class ParseCovpy(unittest.TestCase):
    def test_absolute_paths_stripped_and_pcts_computed(self):
        cov = parse_covpy(COVPY_DATA, root='/repo')
        self.assertEqual(
            sorted(cov['files']),
            ['.github/scripts/bar.py', '.github/scripts/foo.py'])
        self.assertEqual(cov['files']['.github/scripts/foo.py'],
                         {'lines': 90.0, 'branches': 75.0})

    def test_file_without_branches_reports_zero(self):
        cov = parse_covpy(COVPY_DATA, root='/repo')
        self.assertEqual(cov['files']['.github/scripts/bar.py'],
                         {'lines': 100.0, 'branches': 0.0})

    def test_totals_computed_from_counts(self):
        cov = parse_covpy(COVPY_DATA, root='/repo')
        self.assertEqual(cov['total'], {'lines': 80.0, 'branches': 75.0})


class RenderSection(unittest.TestCase):
    def test_delta_table_has_columns_and_changed_rows(self):
        base = {'total': {'lines': 61.3, 'branches': 48.9},
                'files': {'public/js/embed.js': {'lines': 72.1,
                                                 'branches': 60.0},
                          'public/js/gone.js': {'lines': 50.0,
                                               'branches': 40.0}}}
        head = {'total': {'lines': 62.1, 'branches': 49.4},
                'files': {'public/js/embed.js': {'lines': 78.4,
                                                 'branches': 61.0},
                          'public/js/new.js': {'lines': 81.2,
                                              'branches': 70.0}}}
        out = render_section('JS', head, base,
                             ['public/js/embed.js', 'public/js/new.js'],
                             event_name='pull_request')
        for token in ('main', 'this PR', 'Δ', '61.3', '62.1', '+0.8',
                      'public/js/embed.js', '72.1', '78.4', '+6.3',
                      'public/js/new.js', 'new', '81.2'):
            self.assertIn(token, out)
        self.assertNotIn('gone.js', out)
        # the section must render as a real GFM table on the Summary
        # page, not space-aligned text (which GFM mangles)
        self.assertIn('| | main | this PR | Δ |', out)
        self.assertIn('|---|---|---|---|', out)

    def test_base_none_renders_totals_and_note(self):
        head = {'total': {'lines': 62.1, 'branches': 49.4}, 'files': {}}
        out = render_section('JS', head, None, [],
                              event_name='pull_request')
        self.assertIn('62.1', out)
        self.assertIn('| | this PR |', out)
        self.assertIn('delta starts on the next PR', out)
        self.assertNotIn('main', out)

    def test_note_appended_as_muted_line(self):
        head = {'total': {'lines': 62.1, 'branches': 49.4}, 'files': {}}
        out = render_section('JS', head, None, [],
                              note='untested modules count as 0%')
        self.assertIn('untested modules count as 0%', out)


class EventAwareLabels(unittest.TestCase):
    """The summary renders on push and schedule runs too (the daily
    badge refresh + test heartbeat), where base-side coverage —
    collected for PRs only — leaves base=None. The head-side column
    label and the no-base note must follow the run's event: 'this PR'
    only when GITHUB_EVENT_NAME is pull_request, 'this run' for
    anything else.
    """

    def HEAD(self):
        return {'total': {'lines': 62.1, 'branches': 49.4}, 'files': {}}

    def test_pull_request_keeps_this_pr(self):
        out = render_section('JS', self.HEAD(), None, [],
                             event_name='pull_request')
        self.assertIn('| | this PR |', out)
        self.assertIn('delta starts on the next PR', out)
        self.assertIn('no base coverage available for this PR', out)
        self.assertNotIn('this run', out)

    def test_push_says_this_run(self):
        out = render_section('JS', self.HEAD(), None, [],
                             event_name='push')
        self.assertIn('| | this run |', out)
        self.assertIn('delta starts on the next PR', out)
        self.assertIn('no base coverage available for this run', out)
        self.assertNotIn('this PR', out)

    def test_schedule_delta_table_headers_say_this_run(self):
        base = {'total': {'lines': 61.3, 'branches': 48.9},
                'files': {'public/js/embed.js': {'lines': 72.1,
                                                 'branches': 60.0}}}
        head = {'total': {'lines': 62.1, 'branches': 49.4},
                'files': {'public/js/embed.js': {'lines': 78.4,
                                                 'branches': 61.0}}}
        out = render_section('JS', head, base, ['public/js/embed.js'],
                             event_name='schedule')
        self.assertIn('| | main | this run | Δ |', out)
        self.assertIn('| file | main | this run | Δ |', out)
        self.assertNotIn('this PR', out)

    def test_absent_event_name_defaults_to_this_run(self):
        # main() passes os.environ.get('GITHUB_EVENT_NAME'), which is
        # None outside Actions — a run with no event context is not a
        # PR, so it must not wear the PR flavor.
        out = render_section('JS', self.HEAD(), None, [])
        self.assertIn('| | this run |', out)
        self.assertNotIn('this PR', out)


class AnnotationLines(unittest.TestCase):
    def HEAD(self):
        return {'total': {'lines': 60.0, 'branches': 50.0},
                'files': {'public/js/embed.js': {'lines': 54.0,
                                                 'branches': 50.0},
                          'public/js/stable.js': {'lines': 60.9,
                                                  'branches': 50.0},
                          'public/js/untouched.js': {'lines': 10.0,
                                                     'branches': 5.0}}}

    def test_one_pp_drop_on_changed_file_annotates(self):
        base = {'total': {'lines': 61.3, 'branches': 50.0},
                'files': {'public/js/embed.js': {'lines': 61.3,
                                                 'branches': 50.0},
                          'public/js/stable.js': {'lines': 61.3,
                                                  'branches': 50.0},
                          'public/js/untouched.js': {'lines': 80.0,
                                                     'branches': 50.0}}}
        lines = annotation_lines(self.HEAD(), base,
                                 ['public/js/embed.js',
                                  'public/js/stable.js'])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(
            '::warning file=public/js/embed.js'))
        self.assertIn('61.3', lines[0])
        self.assertIn('54.0', lines[0])

    def test_sub_pp_drop_and_unchanged_files_do_not_annotate(self):
        base = {'total': {'lines': 61.3, 'branches': 50.0},
                'files': {'public/js/embed.js': {'lines': 61.3,
                                                 'branches': 50.0},
                          'public/js/stable.js': {'lines': 61.3,
                                                  'branches': 50.0}}}
        # stable drops 0.4 (below 1pp); untouched is not in changed.
        lines = annotation_lines(self.HEAD(), base,
                                 ['public/js/stable.js'])
        self.assertEqual(lines, [])

    def test_cap_at_50(self):
        head = {'total': {'lines': 0.0, 'branches': 0.0},
                'files': {f'public/js/f{i:02}.js': {'lines': 0.0,
                                                     'branches': 0.0}
                          for i in range(60)}}
        base = {'total': {'lines': 0.0, 'branches': 0.0},
                'files': {f'public/js/f{i:02}.js': {'lines': 90.0,
                                                     'branches': 0.0}
                          for i in range(60)}}
        changed = sorted(head['files'])
        lines = annotation_lines(head, base, changed)
        self.assertEqual(len(lines), 50)

    def test_base_none_yields_no_annotations(self):
        self.assertEqual(annotation_lines(self.HEAD(), None, [
            'public/js/embed.js']), [])


if __name__ == '__main__':
    unittest.main()
