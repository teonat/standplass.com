"""README badge JSONs for the shields.io endpoint badges.

Renders the small shields endpoint payloads published to the `badges`
branch by the tests workflow's publish-badges job: coverage
percentages (parsed with coverage_report's c8 / coverage.py parsers),
the Cloudflare deploy state read from the GitHub check-runs the
Workers & Pages app posts, and the results-data freshness date.
Pure functions; I/O only in main(). Tested in
tests/python/github-scripts/test_badges.py.
"""
import argparse
import json
import os

from coverage_report import parse_c8, parse_covpy

CF_APP_SLUG = 'cloudflare-workers-and-pages'


def shields_json(label, message, color):
    """The shields.io endpoint badge schema."""
    return {'schemaVersion': 1, 'label': label, 'message': message,
            'color': color}


def coverage_message(total):
    """{'lines': 51.09} -> '51.1%'"""
    return f"{total.get('lines', 0.0):.1f}%"


def deploy_state(check_runs):
    """(message, color) for the Cloudflare check run in a GitHub
    check-runs response; unknown when there is none."""
    run = None
    for candidate in check_runs.get('check_runs', []):
        if candidate.get('app', {}).get('slug') == CF_APP_SLUG:
            run = candidate
            break
    if run is None:
        return ('unknown', 'lightgrey')
    if run.get('status') != 'completed':
        return ('deploying', 'blue')
    conclusion = run.get('conclusion')
    if conclusion == 'success':
        return ('passing', 'green')
    if conclusion in ('failure', 'cancelled', 'timed_out',
                      'action_required'):
        return ('failing', 'red')
    return ('unknown', 'lightgrey')


def freshness_message(date):
    """'2026-11-28' -> 'updated 28 Nov 2026'

    Month names, not ISO digits: a badge is read at a glance, and
    '28 Nov' cannot be misread the way '11-28' can.
    """
    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
              'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    year, month, day = date.split('-')
    return f'updated {int(day)} {months[int(month) - 1]} {year}'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    write = sub.add_parser(
        'write', help='write badge JSONs to a directory')
    write.add_argument('--out-dir', required=True)
    write.add_argument('--js', default=None,
                       help='c8 json-summary for the js coverage badge')
    write.add_argument('--py', default=None,
                       help='coverage.py JSON for the python coverage badge')
    write.add_argument('--deploy', default=None,
                       help='GitHub check-runs JSON for the deploy badge')
    write.add_argument('--freshness', default=None,
                       help='date of the last data commit (YYYY-MM-DD)')
    args = ap.parse_args(argv)

    os.makedirs(args.out_dir, exist_ok=True)

    def write_badge(filename, payload):
        path = os.path.join(args.out_dir, filename)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f)
            f.write('\n')

    if args.js:
        with open(args.js, encoding='utf-8') as f:
            total = parse_c8(json.load(f))['total']
        write_badge('coverage-js.json',
                    shields_json('js coverage',
                                 coverage_message(total), 'blue'))
    if args.py:
        with open(args.py, encoding='utf-8') as f:
            total = parse_covpy(json.load(f))['total']
        write_badge('coverage-py.json',
                    shields_json('python coverage',
                                 coverage_message(total), 'blue'))
    if args.deploy:
        with open(args.deploy, encoding='utf-8') as f:
            message, color = deploy_state(json.load(f))
        write_badge('deploy.json',
                    shields_json('deploy', message, color))
    if args.freshness:
        write_badge('data-fresh.json',
                    shields_json('results data',
                                 freshness_message(args.freshness),
                                 'blue'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
