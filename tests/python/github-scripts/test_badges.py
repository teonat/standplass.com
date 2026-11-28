"""Tests for badges.py — README badge JSON rendering.

The shields.io endpoint schema, the coverage-percentage message, the
Cloudflare check-run state mapping, and the data-freshness message,
as pinned by the readme-badges design: pure functions, literal
fixtures, no network.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import unittest

from badges import (coverage_message, deploy_state, freshness_message,
                    shields_json)

CF = 'cloudflare-workers-and-pages'

CHECK_RUNS_SUCCESS = {'total_count': 1, 'check_runs': [
    {'name': 'build', 'status': 'completed', 'conclusion': 'success',
     'app': {'slug': CF}}]}
CHECK_RUNS_PENDING = {'total_count': 1, 'check_runs': [
    {'name': 'build', 'status': 'in_progress', 'conclusion': None,
     'app': {'slug': CF}}]}
CHECK_RUNS_FAILURE = {'total_count': 1, 'check_runs': [
    {'name': 'build', 'status': 'completed', 'conclusion': 'failure',
     'app': {'slug': CF}}]}
CHECK_RUNS_CANCELLED = {'total_count': 1, 'check_runs': [
    {'name': 'build', 'status': 'completed', 'conclusion': 'cancelled',
     'app': {'slug': CF}}]}
CHECK_RUNS_NEUTRAL = {'total_count': 1, 'check_runs': [
    {'name': 'build', 'status': 'completed', 'conclusion': 'neutral',
     'app': {'slug': CF}}]}
CHECK_RUNS_MIXED = {'total_count': 2, 'check_runs': [
    {'name': 'Tests', 'status': 'completed', 'conclusion': 'success',
     'app': {'slug': 'github-actions'}},
    {'name': 'build', 'status': 'completed', 'conclusion': 'failure',
     'app': {'slug': CF}}]}
CHECK_RUNS_EMPTY = {'total_count': 0, 'check_runs': []}


class ShieldsJson(unittest.TestCase):
    def test_endpoint_schema(self):
        self.assertEqual(
            shields_json('js coverage', '51.1%', 'blue'),
            {'schemaVersion': 1, 'label': 'js coverage',
             'message': '51.1%', 'color': 'blue'})


class CoverageMessage(unittest.TestCase):
    def test_one_decimal_percent(self):
        self.assertEqual(coverage_message({'lines': 51.09}), '51.1%')

    def test_zero(self):
        self.assertEqual(coverage_message({'lines': 0.0}), '0.0%')


class DeployState(unittest.TestCase):
    def test_success_passing_green(self):
        self.assertEqual(deploy_state(CHECK_RUNS_SUCCESS),
                         ('passing', 'green'))

    def test_in_progress_deploying_blue(self):
        self.assertEqual(deploy_state(CHECK_RUNS_PENDING),
                         ('deploying', 'blue'))

    def test_failure_failing_red(self):
        self.assertEqual(deploy_state(CHECK_RUNS_FAILURE),
                         ('failing', 'red'))

    def test_cancelled_failing_red(self):
        self.assertEqual(deploy_state(CHECK_RUNS_CANCELLED),
                         ('failing', 'red'))

    def test_timed_out_failing_red(self):
        runs = {'total_count': 1, 'check_runs': [
            {'name': 'build', 'status': 'completed',
             'conclusion': 'timed_out', 'app': {'slug': CF}}]}
        self.assertEqual(deploy_state(runs), ('failing', 'red'))

    def test_neutral_unknown_grey(self):
        self.assertEqual(deploy_state(CHECK_RUNS_NEUTRAL),
                         ('unknown', 'lightgrey'))

    def test_picks_cloudflare_run_among_others(self):
        self.assertEqual(deploy_state(CHECK_RUNS_MIXED),
                         ('failing', 'red'))

    def test_no_cloudflare_run_unknown_grey(self):
        self.assertEqual(deploy_state(CHECK_RUNS_EMPTY),
                         ('unknown', 'lightgrey'))


class FreshnessMessage(unittest.TestCase):
    def test_updated_with_unambiguous_date(self):
        self.assertEqual(freshness_message('2026-11-28'),
                         'updated 28 Nov 2026')

    def test_single_digit_day_and_january(self):
        self.assertEqual(freshness_message('2027-01-05'),
                         'updated 5 Jan 2027')


if __name__ == '__main__':
    unittest.main()
