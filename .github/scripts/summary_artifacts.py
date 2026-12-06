#!/usr/bin/env python3
"""Discipline classification and result-row iteration for the club-card
summary artifacts (klubbkort).

Everything the summary generator builds starts from two ideas:

- Discipline kind: every øvelse in the year files is one of
    'ladder' — felt øvelser with klasseføring ladders (ferdighetsklasser
              A–D),
    'open'   — single-class felt øvelser (no PB concept, no ladder),
    'pb'     — score-based programs (personal-best eligible).
  DISCIPLINE_TABLE is the maintained, complete vocabulary observed in
  public/data/{felt,bane} year files; a name not in it is unknown/junk
  (empty discipline strings exist in the data) and classifies as None —
  callers skip such rows and count them in a warning list.

- Flat entries: iter_entries() walks the felt/bane year files (year
  files only — mestere-*, utfall-* and birthyears.json are index
  sidecars, not results) and yields one dict per result row, with the
  person resolved to their canonical id via
  public/data/person-aliases.json (merged skyting.no accounts keep
  their old id on historical rows).

- Comp validity + entry percentages: group_by_comp() folds the flat
  entries into one dict per (compId, discipline) carrying the comp's
  best score; derive_plausibility_bands() computes, per ladder
  øvelse, a plausibility interval from True-flagged comps' bests
  (lo = 5th percentile by nearest rank, hi = 1.5 × median);
  comp_is_valid() keeps klassefoerende comps with a positive, plausible
  best (bands apply to ladder øvelser only); attach_pct() writes each
  row's percentage of the comp best.
"""

import json
import os
import re
import statistics

SKILL_CLASSES = ('A', 'B', 'C', 'D')

# Felt øvelser with klasseføring ladders (ferdighetsklasser A–D).
LADDER_DISCIPLINES = ('Finfelt', 'Grovfelt', 'Militærfelt', 'Revolverfelt')

# Single-class felt øvelser: no PB concept, no ladder.
OPEN_DISCIPLINES = (
    'Militærfelt-Rødpunkt', 'Revolverfelt-Rødpunkt',
    'Spesialpistol', 'Spesialrevolver',
    'Magnumfelt 1', 'Magnumfelt 2',
)

# Score-based programs (PB-eligible).
PB_DISCIPLINES = (
    '10m luftpistol 40 skudd',
    '10m luftpistol 60 skudd',
    '10m luftsprint, pistol',
    '25m NAIS fin',
    '25m NAIS grov',
    '25m finpistol',
    '25m fripistol B',
    '25m grovpistol',
    '25m hurtig militær',
    '25m hurtig revolver',
    '25m hurtig spesialpistol',
    '25m hurtig spesialrevolver',
    '25m hurtigpistol fin',
    '25m hurtigpistol grov',
    '25m silhuettpistol',
    '25m standardpistol',
    '50m fripistol',
    'P5 - Standard pistol 5´´',
    'T96 fin',
    'T96 grov',
    'T96 militær',
    'T96 revolver',
    'T96 spesial Magnum 1',
    'T96 spesial Magnum 2',
    'T96 spesialpistol',
    'T96 spesialrevolver',
)


def _build_table():
    table = {}
    for names, kind in ((LADDER_DISCIPLINES, 'ladder'),
                        (OPEN_DISCIPLINES, 'open'),
                        (PB_DISCIPLINES, 'pb')):
        for name in names:
            table[name] = kind
    return table


# Discipline name → 'pb' | 'ladder' | 'open'. The complete vocabulary
# observed in the year files; names not in it are unknown.
DISCIPLINE_TABLE = _build_table()

# A branch-dir entry is a results year file when it is exactly
# YYYY.json (mestere-*, utfall-* and birthyears.json never match).
_YEAR_FILE = re.compile(r'^[0-9]{4}\.json$')


def classify_discipline(name):
    """Return 'ladder' | 'pb' | 'open' for a discipline name, or None
    when the name is unknown/junk (empty strings exist in the data —
    such rows are skipped by callers and counted in a warning list)."""
    return DISCIPLINE_TABLE.get(name)


def load_alias_map(path):
    """Read public/data/person-aliases.json
    ({'aliases': {oldId: canonicalId}, 'rejected': [...]}) and return
    the aliases sub-dict."""
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    return data.get('aliases') or {}


def canonical(alias_map, pid):
    """Resolve a person id through the alias map; identity when the id
    is absent (the normal path)."""
    return alias_map.get(pid, pid)


def iter_entries(data_dir, alias_map):
    """Yield one flat entry per result row in
    {data_dir}/{felt,bane}/YYYY.json (year files only — mestere-*,
    utfall-* and birthyears.json are never walked).

    Each entry: {personId (canonical), name, club, discipline, class,
    position, score, date 'YYYY-MM-DD', season int, branch
    'felt'|'bane', compId, compTitle, klassefoerende bool} — date from
    the competition's startDate, klassefoerende from
    applicableForClassification, season from the file's top-level
    season field."""
    for branch in ('felt', 'bane'):
        branch_dir = os.path.join(data_dir, branch)
        if not os.path.isdir(branch_dir):
            continue
        for file_name in sorted(os.listdir(branch_dir)):
            if not _YEAR_FILE.match(file_name):
                continue
            with open(os.path.join(branch_dir, file_name),
                      encoding='utf-8') as f:
                data = json.load(f)
            season = data.get('season')
            for comp in data.get('competitions') or []:
                comp_id = comp.get('id')
                comp_title = comp.get('title')
                date = (comp.get('startDate') or '')[:10]
                klassefoerende = bool(
                    comp.get('applicableForClassification'))
                for row in comp.get('results') or []:
                    yield {
                        'personId': canonical(alias_map,
                                              row.get('personId')),
                        'name': row.get('name'),
                        'club': row.get('club'),
                        'discipline': row.get('discipline'),
                        'class': row.get('class'),
                        'position': row.get('position'),
                        'score': row.get('score'),
                        'date': date,
                        'season': season,
                        'branch': branch,
                        'compId': comp_id,
                        'compTitle': comp_title,
                        'klassefoerende': klassefoerende,
                    }


def _nearest_rank(sorted_values, pct):
    """Nearest-rank percentile of ascending-sorted values: the value
    at 1-based rank ceil(pct/100 × n) — the smallest value at or below
    which at least pct% of the data lies."""
    rank = -(-pct * len(sorted_values) // 100)
    return sorted_values[rank - 1]


def group_by_comp(entries):
    """Fold flat entries (iter_entries output) into one dict per
    (compId, discipline), in first-appearance order.

    Each comp: {compId, discipline, season, branch, klassefoerende,
    rows, best} — rows holds the entry dicts (by reference), best is
    the maximum non-null score among them, None when every score is
    null. Accepts any iterable of entries (single pass)."""
    comps = []
    by_key = {}
    for entry in entries:
        key = (entry['compId'], entry['discipline'])
        comp = by_key.get(key)
        if comp is None:
            comp = {
                'compId': entry['compId'],
                'discipline': entry['discipline'],
                'season': entry['season'],
                'branch': entry['branch'],
                'klassefoerende': entry['klassefoerende'],
                'rows': [],
                'best': None,
            }
            by_key[key] = comp
            comps.append(comp)
        comp['rows'].append(entry)
        score = entry['score']
        if score is not None and (comp['best'] is None
                                   or score > comp['best']):
            comp['best'] = score
    return comps


def derive_plausibility_bands(comps):
    """Per ladder øvelse, a plausibility interval from the bests of
    True-flagged comps: {discipline: {'lo': 5th percentile (nearest
    rank), 'hi': 1.5 × median}}.

    Non-ladder disciplines never get bands, False-flagged comps and
    comps without a best never contribute, and a ladder discipline
    left with no values gets no band."""
    bests = {}
    for comp in comps:
        if not comp['klassefoerende']:
            continue
        discipline = comp['discipline']
        if discipline not in LADDER_DISCIPLINES:
            continue
        if comp['best'] is None:
            continue
        bests.setdefault(discipline, []).append(comp['best'])
    bands = {}
    for discipline, values in bests.items():
        ordered = sorted(values)
        bands[discipline] = {
            'lo': _nearest_rank(ordered, 5),
            'hi': 1.5 * statistics.median(ordered),
        }
    return bands


def comp_is_valid(comp, bands):
    """True when comp is usable for the summary: klassefoerende, a
    positive best, and — for ladder øvelser — a best within the
    discipline's closed [lo, hi] band (a ladder øvelse with no band
    cannot be validated). Bands apply to ladder øvelser only; non-ladder
    comps are valid on flag and best alone. Comps whose best is None
    or ≤ 0 get no pcts and are invalid."""
    if not comp['klassefoerende']:
        return False
    best = comp['best']
    if best is None or best <= 0:
        return False
    discipline = comp['discipline']
    if discipline not in LADDER_DISCIPLINES:
        return True
    band = bands.get(discipline)
    if band is None:
        return False
    return band['lo'] <= best <= band['hi']


def attach_pct(comps):
    """Set row['pct'] = 100 * score / best (float, unrounded) on every
    scored row of every comp with best > 0. Comps whose best is None
    or ≤ 0 get no pcts (and are invalid — see comp_is_valid); rows
    with a null score get no pct either."""
    for comp in comps:
        best = comp['best']
        if best is None or best <= 0:
            continue
        for row in comp['rows']:
            score = row['score']
            if score is not None:
                row['pct'] = 100 * score / best
