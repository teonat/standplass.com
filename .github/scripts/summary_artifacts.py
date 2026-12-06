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
"""

import json
import os
import re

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
