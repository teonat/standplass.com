"""Coverage compare/render for the CI test workflow (pure logic).

Reads two coverage payloads — head and PR base — and renders the
per-job markdown section for $GITHUB_STEP_SUMMARY plus the
::warning drop annotations for files changed in the PR.

Inputs: c8's --reporter=json-summary shape (JS) and coverage.py's
`coverage json` shape (Python). File keys are normalized to
repo-root-relative in both. No I/O beyond argv-file reads in main();
parse_* and render_* are pure and unit-tested
(tests/python/github-scripts/test_coverage_report.py).
"""
import argparse
import json
import os
import sys


def _pct(num, den):
    return round(100.0 * num / den, 1) if den else 0.0


def parse_c8(data):
    """c8 json-summary -> Coverage (keys already repo-root-relative)."""
    def file_cov(entry):
        def pct(metric):
            # c8 emits the string "Unknown" when a metric's
            # denominator is 0 — coerce to 0.0, never crash _fmt
            value = entry.get(metric, {}).get('pct', 0.0)
            return value if isinstance(value, (int, float)) else 0.0
        return {'lines': pct('lines'), 'branches': pct('branches')}
    return {
        'total': file_cov(data.get('total', {})),
        'files': {path: file_cov(entry)
                  for path, entry in data.get('files', {}).items()},
    }


def parse_covpy(data, root=''):
    """coverage.py JSON -> Coverage, computing pcts and stripping root."""
    def rel(path):
        if root and path.startswith(root.rstrip('/') + '/'):
            return path[len(root.rstrip('/') + '/'):]
        return path

    def summary_cov(summary):
        branches = _pct(summary.get('covered_branches', 0),
                        summary.get('num_branches', 0))
        return {'lines': _pct(summary.get('covered_lines', 0),
                              summary.get('num_statements', 0)),
                'branches': branches}
    return {
        'total': summary_cov(data.get('totals', {})),
        'files': {rel(path): summary_cov(entry.get('summary', {}))
                  for path, entry in data.get('files', {}).items()},
    }


def _fmt(pct):
    return f'{pct:.1f}%'


def _delta(head_pct, base_pct):
    return f'{head_pct - base_pct:+.1f}'


def _run_label(event_name):
    """The head-side column label: 'this PR' on pull_request runs,
    'this run' on anything else. The summary renders on push and
    schedule runs too (the daily badge refresh + test heartbeat),
    where base-side coverage — PR-only — makes the PR flavor read
    wrong for a run that is not a PR."""
    return 'this PR' if event_name == 'pull_request' else 'this run'


def render_section(label, head, base, changed, note='', event_name=None):
    """The markdown table for one job's Summary section.

    GFM (what $GITHUB_STEP_SUMMARY renders) mangles space-aligned
    text — indent becomes a code block, single newlines collapse —
    so this emits real pipe tables. `event_name` is the Actions
    GITHUB_EVENT_NAME (read by main()): the head-side column label
    and the no-base note follow it via _run_label().
    """
    out = [f'{label} coverage', '']
    run = _run_label(event_name)
    if base is None:
        out.append(f'| | {run} |')
        out.append('|---|---|')
        for key in ('lines', 'branches'):
            pct = _fmt(head['total'][key])
            out.append(f'| {key} | {pct} |')
        out.append('')
        out.append(f'(delta starts on the next PR — no base coverage '
                   f'available for {run})')
    else:
        out.append(f'| | main | {run} | Δ |')
        out.append('|---|---|---|---|')
        for key in ('lines', 'branches'):
            b = _fmt(base['total'][key])
            h = _fmt(head['total'][key])
            d = _delta(head['total'][key], base['total'][key])
            out.append(f'| {key} | {b} | {h} | {d} |')
        out.append('')
        rows = []
        for path in changed:
            if path not in head['files']:
                continue
            if path not in base['files']:
                h = _fmt(head['files'][path]['lines'])
                rows.append(f'| {path} | new | {h} | — |')
                continue
            b = _fmt(base['files'][path]['lines'])
            h = _fmt(head['files'][path]['lines'])
            d = _delta(head['files'][path]['lines'],
                       base['files'][path]['lines'])
            rows.append(f'| {path} | {b} | {h} | {d} |')
        if rows:
            out.append('Changed files (line coverage):')
            out.append('')
            out.append(f'| file | main | {run} | Δ |')
            out.append('|---|---|---|---|')
            out.extend(rows)
    if note:
        out.append('')
        out.append(f'_{note}_')
    return '\n'.join(out) + '\n'


def annotation_lines(head, base, changed, min_drop=1.0, cap=50):
    """:warning workflow commands for changed files whose line
    coverage dropped at least min_drop percentage points."""
    if base is None:
        return []
    out = []
    for path in changed:
        if len(out) >= cap:
            break
        if path not in head['files'] or path not in base['files']:
            continue
        drop = base['files'][path]['lines'] - head['files'][path]['lines']
        if drop >= min_drop:
            out.append(f'::warning file={path}::coverage fell '
                       f'{_fmt(base["files"][path]["lines"])} → '
                       f'{_fmt(head["files"][path]["lines"])} (lines)')
    return out


JS_NOTE = ('JS coverage counts every public/js module — DOM-wiring '
           'code is verified by manual QA, so untested modules read 0% '
           'by convention.')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode', choices=('c8', 'covpy'))
    ap.add_argument('head', help='head-side coverage JSON path')
    ap.add_argument('base', nargs='?', default=None,
                    help='base-side coverage JSON path (omit: totals only)')
    ap.add_argument('--changed', default=None,
                    help='file with the PR\'s changed paths, one per line')
    ap.add_argument('--root', default='',
                    help='repo root stripped from absolute paths (covpy)')
    args = ap.parse_args(argv)

    def load(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)

    parse = parse_c8 if args.mode == 'c8' else parse_covpy
    head = parse(load(args.head), args.root) if args.mode == 'covpy' \
        else parse(load(args.head))
    base = None
    if args.base:
        base = parse(load(args.base), args.root) if args.mode == 'covpy' \
            else parse(load(args.base))
    changed = []
    if args.changed and os.path.exists(args.changed):
        with open(args.changed, encoding='utf-8') as f:
            changed = [line.strip() for line in f if line.strip()]

    label = 'JS' if args.mode == 'c8' else 'Python'
    note = JS_NOTE if args.mode == 'c8' else ''
    # Same pattern as GITHUB_STEP_SUMMARY below: Actions env is read
    # here in main() only, keeping render_section pure. pull_request
    # keeps the PR-flavored labels; push/schedule/dispatch runs say
    # "this run" — see _run_label().
    event_name = os.environ.get('GITHUB_EVENT_NAME')
    section = render_section(label, head, base, changed, note=note,
                             event_name=event_name)
    for line in annotation_lines(head, base, changed):
        print(line)

    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_path:
        with open(summary_path, 'a', encoding='utf-8') as f:
            f.write(section + '\n')
    else:
        sys.stdout.write(section)
    return 0


if __name__ == '__main__':
    sys.exit(main())
