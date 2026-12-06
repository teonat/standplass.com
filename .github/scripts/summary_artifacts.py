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
  their old id on historical rows). dedupe_entries() then collapses
  rows sharing a result identity (compId, personId, discipline,
  class, score, position) — a championship listed in both branch
  files is one set of rows — and main() feeds the deduped walk to
  everything downstream (comps, bands, validity, both builders).

- Comp validity + entry percentages: group_by_comp() folds the flat
  entries into one dict per (compId, discipline) carrying the comp's
  best score; derive_plausibility_bands() computes, per ladder
  øvelse, a plausibility interval from True-flagged comps' bests
  (lo = 5th percentile by nearest rank, hi = 1.5 × median);
  comp_is_valid() keeps klassefoerende comps with a positive, plausible
  best (bands apply to ladder øvelser only); attach_pct() writes each
  row's percentage of the comp best.

- Klasseføring season simulation: infer_current_class() replays one
  shooter's rows in one ladder øvelse (valid comps only) as a
  year-boundary state machine over the held ferdighetsklasse —
  seeded and corrected from ladder-class starts, promoted or demoted
  at completed seasons' ends against LADDER_KRAV — and returns the
  class held after the last completed season plus the last entry's
  season.

- Counts, medals and artifact assembly: window_bounds() gives the
  rolling 12-month window the w12 stats live in; iter_mestere()
  walks the mestere-*.json sidecars and yields one row per
  individual podium placing and one per team member (the member's
  personId and club, canonicalized, the podium's teamId shared
  by every member row); medal_counts() folds those rows into the
  per-medal-colour × NM/DM/KM scope shape (individuelt/lag folded
  into the scope counts — the card does not differentiate, and no
  branch split: the summary states what was won, not in which
  program); build_clubs_artifact() / build_persons_artifact()
  assemble the klubber.json / personer.json payloads (the shapes
  the club-card markup consumes) from the flat entries, the grouped
  comps, the plausibility bands, the mestere rows and — clubs only
  — compute_arrangert()'s arranged-comps counts; infer_current_class()
  simulates the held ferdighetsklasse per class-tracked øvelse (felt
  ladders by percentage of the comp+øvelse best, bane 25m ladders by
  absolute tabell-5 points; the season's lowest started class is the
  class — owner ruling 2026-12-06 — except a D after any other
  class, which is bad data and never applies) and
  count_utfall() counts individual DNS/DNF/DSQ rows per person from
  the utfall sidecars — every row
  carries a podiumId (the team podium identity on team rows, the
  person-including podium identity on individual rows), and both
  levels dedupe medals by it: one count per podium per club and per
  person, so a championship listed in both branch files counts once
  everywhere while tied individual medals still count per shooter;
  the club level ranks
  topp3aktiveTot over all starts since 2021 the
  way topp3aktive ranks the window's, and lands
  normalize_club()-looked-up arrangert counts ('w12' inside the
  window, 'tot' since 2021) on every club entry (zeros when the
  club arranged nothing — uniform shape).

- Generator CLI: main() runs the whole pipeline over a data dir and
  writes both artifacts to the out dir (default
  <data-dir>/sammendrag) as compact JSON — separators (',', ':'),
  ensure_ascii=False, keys sorted — then prints a size report (raw
  byte size of each file, club and person counts) and the warning
  list of unknown discipline names (names seen in the data that
  classify as None), and exits non-zero when a file breaks its
  sanity bound (klubber.json < 1 MB, personer.json < 8 MB raw).
"""

import argparse
import datetime
import json
import os
import re
import statistics
import sys

SKILL_CLASSES = ('A', 'B', 'C', 'D')

# Felt øvelser with klasseføring ladders (ferdighetsklasser A–D).
LADDER_DISCIPLINES = ('Finfelt', 'Grovfelt', 'Militærfelt', 'Revolverfelt')

# Krav for ladder-class opprykk at a completed season's end, as a
# percentage of the comp+øvelse best (Fellesreglementet 2026
# §2.3.1.3: feltpistol — and only feltpistol — sets classes by
# percentage): meeting the A krav promotes to A, meeting the B krav
# to B. C and D have no krav — C is the nedrykk floor and D a
# beginner class that expires to C.
LADDER_KRAV = {'A': 97.0, 'B': 85.0}

# Bane øvelser with the same A–D ladder, krav in absolute points
# (§2.3.1.3: every øvelse except feltpistol has krav i poeng) —
# tabell 5 2026, merke- og opprykkskrav, verified against the
# published PDF (the rows without merkekrav carry only A/B values).
# Øvelser marked "Kun klasse A, ingen klassekrav" (T96, NAIS, the
# felt spesial øvelser) have no ladder and no entry here; luft
# øvelser are deferred until luft lands as its own data branch.
# The tabeller are reissued each season — when thresholds change,
# this table must be reviewed against the new tabell 5 (see
# docs/klasseføring-reglement-reference.md).
BANE_LADDER_KRAV = {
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
}

# Every class-tracked øvelse -> (krav table, result basis). Felt
# øvelser compare their pct of the comp+øvelse best; bane øvelser
# their absolute score. The ladder DISCIPLINE_TABLE classification
# is untouched by this: bane øvelser stay 'pb' (they carry both a
# class and a personal best).
LADDER_KRAV_TABLE = {
    'Finfelt': (LADDER_KRAV, 'pct'),
    'Grovfelt': (LADDER_KRAV, 'pct'),
    'Militærfelt': (LADDER_KRAV, 'pct'),
    'Revolverfelt': (LADDER_KRAV, 'pct'),
}
for _name, _krav in BANE_LADDER_KRAV.items():
    LADDER_KRAV_TABLE[_name] = (_krav, 'score')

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


def iter_entries(data_dir, alias_map, include_placeholders=False):
    """Yield one flat entry per result row in
    {data_dir}/{felt,bane}/YYYY.json (year files only — mestere-*,
    utfall-* and birthyears.json are never walked).

    Rows with a non-positive numeric score are skipped: the result
    system submits score-0 placeholder rows for non-results (a DNS
    or DNF that also lives in the utfall sidecars — 87% of them
    correlate with a utfall entry for the same person+comp), and a
    placeholder is not activity — no start, no win, no PB anywhere
    in the artifacts (the comp-level convention "best ≤ 0 is
    invalid" applied per row; the utfall/Skammekroken side and the
    Sammendrag utfall line carry the status itself; the row's
    submitted class alone survives, as a startkort registration). A
    row with no score at all passes through — the year files always
    carry a numeric score, and None marks test fixtures' don't-care
    rows.

    Callers that need the registration classes (owner ruling
    2026-12-06, round 3: the submitted class on a placeholder row is
    a real class indication — the register does not accept entries
    below the held class) pass include_placeholders=True to surface
    those rows marked 'placeholder': True. They are never activity;
    only the startkort's registration feed consumes them.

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
                    score = row.get('score')
                    placeholder = score is not None and score <= 0
                    if placeholder and not include_placeholders:
                        # Placeholder row (a DNS/DNF that also lives
                        # in the utfall sidecars) — not a result;
                        # surfaced marked only for the startkort's
                        # registration feed.
                        continue
                    entry = {
                        'personId': canonical(alias_map,
                                              row.get('personId')),
                        'name': row.get('name'),
                        'club': row.get('club'),
                        'discipline': row.get('discipline'),
                        'class': row.get('class'),
                        'position': row.get('position'),
                        'score': score,
                        'date': date,
                        'season': season,
                        'branch': branch,
                        'compId': comp_id,
                        'compTitle': comp_title,
                        'klassefoerende': klassefoerende,
                    }
                    if placeholder:
                        entry['placeholder'] = True
                    yield entry


def dedupe_entries(entries):
    """Yield each distinct result row once, collapsing entries that
    share the result identity (compId, personId, discipline, class,
    score, position) — first occurrence wins.

    A competition listed in both the felt and the bane year file
    (several real comps are) and rows duplicated inside a single
    file carry identical result rows; everything downstream of the
    walk must see each of them exactly once, so main() feeds its
    entries through this. Two rows for the same person in the same
    comp and øvelse with a different score or position — a genuine
    double registration — keep their distinct identities and stay
    two rows. Deterministic: the collapse keeps the walk's first
    occurrence (felt before bane, years ascending)."""
    seen = set()
    for entry in entries:
        identity = (entry['compId'], entry['personId'],
                    entry['discipline'], entry['class'],
                    entry['score'], entry['position'])
        if identity in seen:
            continue
        seen.add(identity)
        yield entry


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
    """Per class-tracked øvelse (felt and bane ladders alike), a
    plausibility interval from the bests of True-flagged comps:
    {discipline: {'lo': 5th percentile (nearest rank), 'hi': 1.5 ×
    median}}.

    Non-tracked disciplines never get bands, False-flagged comps and
    comps without a best never contribute, and a tracked discipline
    left with no values gets no band. A non-positive best (junk
    zero-valued comps exist) contributes nothing either — comp_is_valid
    rejects such comps, and they must not pull lo down and let other
    low-best comps through."""
    bests = {}
    for comp in comps:
        if not comp['klassefoerende']:
            continue
        discipline = comp['discipline']
        if discipline not in LADDER_KRAV_TABLE:
            continue
        if comp['best'] is None or comp['best'] <= 0:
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
    positive best, and — for class-tracked øvelser — a best within
    the discipline's closed [lo, hi] band (a tracked øvelse with no
    band cannot be validated). Bands apply to class-tracked øvelser
    only (felt and bane ladders alike); non-ladder comps are valid
    on flag and best alone. Comps whose best is None or ≤ 0 get no
    pcts and are invalid."""
    if not comp['klassefoerende']:
        return False
    best = comp['best']
    if best is None or best <= 0:
        return False
    discipline = comp['discipline']
    if discipline not in LADDER_KRAV_TABLE:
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


def _is_ladder_class(entry):
    """True when an entry's class is a ladder class (A–D) — the only
    classes that may seed or correct the held class."""
    return entry.get('class') in SKILL_CLASSES


def infer_current_class(entries, current_season, krav=None,
                        basis='pct'):
    """Simulate one shooter's held ladder class in one ladder øvelse
    and return {'klasse': 'A'|'B'|'C'|'D', 'sesong': int}, or None
    when the shooter never has a ladder-class entry in a valid comp.

    entries — the shooter's rows in one ladder øvelse from valid
    comps only, each {season, date, class, pct, score} (pct as
    attached by attach_pct; the submitted rankingScore is never
    read). Every entry counts as participation and krav basis,
    including non-ladder classes like Åpen/veteran/ungdom; only
    ladder-class entries (A–D) seed or correct the held class.

    krav — the øvelse's opprykkskrav {'A', 'B'}; basis — which row
    value the krav compares against: 'pct' (felt øvelser, percentage
    of the comp+øvelse best, §2.3.1.3) or 'score' (bane øvelser,
    absolute points, tabell 5).

    The reglement (Fellesreglementet 2026 §2.3.1.4, §2.4.2.1,
    tabell 5) defines a year-boundary state machine; the data shows
    each entry's started class, so held is simulated per season, in
    season order. Owner rulings 2026-12-06 govern how the submitted
    starts are read:

    - Starts carry the truth: in every season with ladder-class
      starts, held = the season's lowest started ladder class, up or
      down (an opt-up reads high only when every start that season
      opted up; an official promotion from results outside this
      dataset surfaces through the next season's starts).
    - Registrations are reports too (owner ruling 2026-12-06, round
      3): the register does not accept an entry below the shooter's
      held class, so the class submitted on a placeholder row (a
      DNS/DNF that never produced a result) is a real class
      indication. Rows marked 'registration': True join the
      per-season reported classes exactly like starts — lowest
      wins, the stray-D floor applies — but they are never
      participation: a registration-only season applies no krav
      transition (no opprykk, no nedrykk, no D expiry — inactivity
      never demotes), and it never counts as a start, win, PB or
      club appearance anywhere else.
    - The stray-D floor: D is only open to shooters who never
      started above it (§2.4.2.1 — D expires with participation), so
      a D start after any other ladder class is bad submitted data,
      never a correction — a D-only season leaves held alone, and a
      season mixing D with another class drops the D.
    - At each completed season's end (the in-progress season —
      current_season — never applies a transition), when the shooter
      participated in the øvelse that season:
        * season's best result ≥ the A krav -> held = 'A' (opprykk
          to the highest class whose krav was met — a C shooter
          meeting the A krav goes straight to A);
        * best ≥ the B krav            -> held = 'B';
        * otherwise one step down only (A->B->C, floor C, never
          below), and a held D expires to C (beginner class).
      A season without participation leaves held unchanged
      (inactivity never demotes).

    'sesong' is the season of the last entry handed in (any class;
    a registration is a sighting too); the returned klasse is the
    class held after the last completed season."""
    krav = LADDER_KRAV if krav is None else krav
    rows = list(entries)
    if not any(_is_ladder_class(row) for row in rows):
        return None

    by_season = {}
    for row in rows:
        by_season.setdefault(row['season'], []).append(row)

    held = None
    for season in sorted(by_season):
        season_rows = by_season[season]
        started = set(row['class'] for row in season_rows
                      if _is_ladder_class(row))
        if started:
            # The stray-D floor: once a non-D ladder class has
            # appeared, D is bad data — dropped from a mixed season,
            # and a D-only season carries no class information.
            if started == {'D'} and held not in (None, 'D'):
                started = set()
            elif len(started) > 1:
                started.discard('D')
            if started:
                # A=0 ... D=3 — a higher index is further down the
                # ladder; the lowest started class is the class.
                held = max(started, key=SKILL_CLASSES.index)
        if held is not None and season < current_season:
            results = [row[basis] for row in season_rows
                       if row.get(basis) is not None]
            best = max(results, default=None)
            if best is not None:
                # Participation that season — the krav transitions
                # apply. A registration-only season has no results:
                # a report, never participation, so no transition
                # (inactivity never demotes; D expires with
                # participation only).
                if best >= krav['A']:
                    held = 'A'
                elif best >= krav['B']:
                    held = 'B'
                elif held in ('A', 'B'):
                    held = SKILL_CLASSES[SKILL_CLASSES.index(held) + 1]
                elif held == 'D':
                    held = 'C'
                # held 'C' is the nedrykk floor — stays C.

    return {'klasse': held,
            'sesong': max(row['season'] for row in rows)}


# Mestere index sections, in walk order. The plain keys hold
# individual podium rows; the Lag-suffixed keys hold team rows.
_MESTERE_SECTIONS = ('km', 'kmLag', 'nm', 'nmLag', 'dm', 'dmLag')

# Mestere medal names (as written in the files) -> the artifact's
# ASCII keys ('Sølv' becomes 'solv').
_MEDAL_KEYS = {'Gull': 'gull', 'Sølv': 'solv', 'Bronse': 'bronse'}


# Utfall statuses the person summary counts (the Skammekroken tab's
# STATUS_ORDER vocabulary; anything else in the files stays
# uncounted).
_UTFALL_KEYS = {'DNS': 'dns', 'DNF': 'dnf', 'DSQ': 'dsq'}


def count_utfall(data_dir, alias_map):
    """Walk {felt,bane}/utfall-*.json and count, per canonical
    personId, the individual DNS/DNF/DSQ rows since 2021 —
    {'personId': {'dns': n, 'dnf': n, 'dsq': n}} for persons with at
    least one counted row, everyone else absent.

    Lag rows never count (owner ruling 2026-12-06: a status picked
    up because someone else on a lag got it is not this person's
    story); old pre-merge ids canonicalize through the alias map
    (utfall entries live under the id they were shot under). The
    comps metadata block is not needed for counting and never read.
    """
    counts = {}
    for branch in ('felt', 'bane'):
        branch_dir = os.path.join(data_dir, branch)
        if not os.path.isdir(branch_dir):
            continue
        for file_name in sorted(os.listdir(branch_dir)):
            if not re.match(r'^utfall-[0-9]{4}\.json$', file_name):
                continue
            with open(os.path.join(branch_dir, file_name),
                      encoding='utf-8') as f:
                data = json.load(f)
            for person_id, rows in (data.get('persons')
                                    or {}).items():
                for row in rows or []:
                    key = _UTFALL_KEYS.get(row.get('status'))
                    if key is None or row.get('lag') is True:
                        continue
                    person = counts.setdefault(
                        canonical(alias_map, person_id),
                        {'dns': 0, 'dnf': 0, 'dsq': 0})
                    person[key] += 1
    return counts


def window_bounds(today):
    """The rolling 12-month window ending today, as
    ('YYYY-MM-DD', 'YYYY-MM-DD') — 12 months back to the same day
    (Feb 29 clamps to Feb 28), both ends inclusive."""
    try:
        start = today.replace(year=today.year - 1)
    except ValueError:            # Feb 29 onto a non-leap year
        start = today.replace(year=today.year - 1, day=28)
    return start.isoformat(), today.isoformat()


def normalize_club(s):
    """Fold a club name down to bare lowercase letters/digits — a
    Python port of StandplassStevnerPage.normalizeClub in
    public/js/stevner-page.js, mirrored EXACTLY (the parity is
    pinned by a test that regex-extracts the chain from the JS
    source): None becomes '', the string is lowercased, æ -> ae,
    ø -> o, å -> a, and everything but a-z0-9 is then stripped."""
    text = '' if s is None else str(s)
    text = text.lower()
    text = text.replace('æ', 'ae').replace('ø', 'o').replace('å', 'a')
    return re.sub(r'[^a-z0-9]', '', text)


def compute_arrangert(data_dir, today):
    """Comps each club arranged, as {normalize_club name ->
    {'w12': n, 'tot': n}} — exactly the drilldown's Arrangerte stevner
    semantics (club-stats-page.js's clubCompIds/organizedComps walk):
    a comp belongs to a club when normalize_club(comp
    .organizationName) equals the key, and comps without an
    organizationName never count.

    The walk is over the year files' competitions, never their rows
    (mestere-*, utfall-* and birthyears.json are never touched) — a
    comp with no club-member participants still counts as arrangert.
    Distinct comp ids are counted once each across BOTH branch year
    files (comps cross-listed in felt and bane dedupe by id), per
    club key; w12 counts the comps whose startDate falls inside
    window_bounds(today), tot all of them (the year files start
    2021). Keys are normalize_club-processed, so two clubs whose
    display names fold to the same key share one bucket."""
    fra, til = window_bounds(today)
    by_club = {}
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
            for comp in data.get('competitions') or []:
                org = comp.get('organizationName')
                if not org:
                    continue
                club = normalize_club(org)
                bucket = by_club.setdefault(
                    club, {'w12': 0, 'tot': 0, 'ids': set()})
                comp_id = comp.get('id')
                if comp_id in bucket['ids']:
                    continue
                bucket['ids'].add(comp_id)
                bucket['tot'] += 1
                if fra <= (comp.get('startDate') or '')[:10] <= til:
                    bucket['w12'] += 1
    return {club: {'w12': bucket['w12'], 'tot': bucket['tot']}
            for club, bucket in by_club.items()}


def iter_mestere(data_dir, alias_map):
    """Yield one row per championship-medal placing in
    {data_dir}/{felt,bane}/mestere-*.json (mestere files only — year
    files, utfall-* and birthyears.json are never walked).

    Individual sections (km/nm/dm) yield one row per podium placing;
    team sections (kmLag/nmLag/dmLag) yield one row per team member
    with the member's personId and club (never the team row's own).
    Every personId is canonicalized through the alias map.

    Each row: {scope 'nm'|'dm'|'km', lag bool, medal
    'Gull'|'Sølv'|'Bronse', personId, name, club, year, teamId,
    podiumId, branch 'felt'|'bane'}. teamId is None on individual
    rows; on team rows it identifies the podium (compId/section/
    øvelse/klasse/medal/team name — the podium row's team field, so
    two distinct teams from the same club tied on one medal stay two
    podiums) so every member row of one team carries the same
    identity — deliberately without the branch or the year, because
    the same championship can be listed in both the felt and the
    bane file and is still one podium (the team name is identical
    across both listings of every real cross-branch duplicate).
    podiumId is the row's dedupe identity everywhere: it equals
    teamId on team rows, and on individual rows it is compId/
    section/øvelse/klasse/medal/personId (the canonicalized personId
    included so two shooters genuinely sharing a tied individual
    medal still count as two; a podium listing duplicated across
    files collapses to one). branch is the file's branch the row was
    walked from (felt before bane) — the club-level medal branch
    split attributes a podium to the branch of its first
    occurrence."""
    for branch in ('felt', 'bane'):
        branch_dir = os.path.join(data_dir, branch)
        if not os.path.isdir(branch_dir):
            continue
        for file_name in sorted(os.listdir(branch_dir)):
            if not (file_name.startswith('mestere-')
                    and file_name.endswith('.json')):
                continue
            with open(os.path.join(branch_dir, file_name),
                      encoding='utf-8') as f:
                data = json.load(f)
            year = data.get('year')
            for comp in data.get('comps') or []:
                for section in _MESTERE_SECTIONS:
                    lag = section.endswith('Lag')
                    scope = section[:-3] if lag else section
                    for group in comp.get(section) or []:
                        for podium in group.get('podium') or []:
                            if lag:
                                team_id = '/'.join((
                                    str(comp.get('compId')),
                                    section,
                                    str(group.get('ovelse')),
                                    str(group.get('klasse')),
                                    str(podium.get('medal')),
                                    str(podium.get('team')),
                                ))
                                members = podium.get('members') or []
                                for member in members:
                                    yield {
                                        'scope': scope,
                                        'lag': True,
                                        'medal': podium.get('medal'),
                                        'personId': canonical(
                                            alias_map,
                                            member.get('personId')),
                                        'name': member.get('name'),
                                        'club': member.get('club'),
                                        'year': year,
                                        'teamId': team_id,
                                        'podiumId': team_id,
                                    }
                            else:
                                person_id = canonical(
                                    alias_map, podium.get('personId'))
                                yield {
                                    'scope': scope,
                                    'lag': False,
                                    'medal': podium.get('medal'),
                                    'personId': person_id,
                                    'name': podium.get('name'),
                                    'club': podium.get('club'),
                                    'year': year,
                                    'teamId': None,
                                    'podiumId': '/'.join((
                                        str(comp.get('compId')),
                                        section,
                                        str(group.get('ovelse')),
                                        str(group.get('klasse')),
                                        str(podium.get('medal')),
                                        str(person_id),
                                    )),
                                }


def empty_medals():
    """The zeroed medaljer shape (a fresh dict per call): per medal
    colour, the count per scope (nm/km/dm) — individuelt/lag is folded
    into the scope count, and every total the card shows (metal
    totals, scope totals, the grand total) derives from these."""
    return {
        'gull': {'nm': 0, 'km': 0, 'dm': 0},
        'solv': {'nm': 0, 'km': 0, 'dm': 0},
        'bronse': {'nm': 0, 'km': 0, 'dm': 0},
    }


def medal_counts(rows):
    """Fold iter_mestere rows into a fresh empty_medals() dict: each
    row counts once towards its medal colour's scope count (a team
    row is already expanded to one row per member, and the callers
    dedupe per podium before folding)."""
    counts = empty_medals()
    for row in rows:
        medal = _MEDAL_KEYS.get(row['medal'])
        if medal is not None:
            counts[medal][row['scope']] += 1
    return counts


def _podium(position):
    """True when a result position is a topp-3 placing (1–3)."""
    return position in (1, 2, 3)


def build_clubs_artifact(entries, comps, bands, mestere_rows, today,
                         arrangert=None):
    """Assemble the klubber.json payload: {'generatedAt', 'vindu',
    'klubber': {club name: entry}}.

    entries — flat rows from iter_entries (walked once); comps and
    bands are accepted for signature symmetry with
    build_persons_artifact but are not used: the club counts need no
    validity filter. mestere_rows — iter_mestere output, grouped by
    club. today — a datetime.date; the w12 stats live in
    window_bounds(today). arrangert — compute_arrangert output
    (normalized club name -> counts); None counts every club as
    having arranged nothing.

    Club entry: {'w12': {'aktive', 'starter', 'topp3'}, 'tot': same,
    'aar': {'<season>': {'felt': n, 'bane': n}}, 'aarUnike': same
    shape with unique persons per year per branch, 'medaljer':
    <medals shape>, 'arrangert': {'w12': n, 'tot': n},
    'topp3aktive': [{'navn', 'starter'}] <= 3, 'topp3aktiveTot':
    same shape over tot.starter}. aktive = distinct personIds with
    >= 1 entry (in window for w12, ever for tot; rows without a
    personId never count as aktive); starter = entries; topp3 =
    positions 1-3; topp3aktive = the club's top w12 shooters by
    starter count, topp3aktiveTot the same ranking over all starts
    since 2021 — both descending, ties alphabetical (navn from the
    shooter's latest entry — in-window entries for topp3aktive, any
    entry for topp3aktiveTot). arrangert = the comps the club
    arranged (compute_arrangert, looked up by normalize_club(club
    name) — two display keys sharing a normalized name each claim
    the same counts; a club that arranged nothing gets zeros).
    Medal counting at club level dedupes by (club, podiumId): one
    count per podium per club, individual and team alike (a 3-member
    team gives each member's person entry the medal once per member
    row, but the club sees the podium once; a mixed-club team counts
    once for every club involved; tied individual medals still count
    per shooter because podiumId carries the personId). Rows
    without a club and medal rows
    without a club never count; a medal-only club still gets an
    entry, zeroed."""
    fra, til = window_bounds(today)
    clubs = {}
    w12_persons = {}   # club -> personId -> {'starter', 'navn', 'date'}
    tot_persons = {}   # same, over all starts (not just the window)
    arrangert = arrangert or {}

    def stats(club):
        if club not in clubs:
            clubs[club] = {
                'w12': {'aktive': set(), 'starter': 0, 'topp3': 0},
                'tot': {'aktive': set(), 'starter': 0, 'topp3': 0},
                'aar': {},
                'aarUnike': {},
                'medaljer': empty_medals(),
            }
        return clubs[club]

    def note_person(persons, entry):
        """Count one start for the entry's person, keeping the name
        of the latest occurrence (ties included — the walk's later
        row wins, matching the w12 variant's behavior)."""
        person = entry['personId']
        person_stats = persons.get(person)
        if person_stats is None:
            persons[person] = person_stats = {
                'starter': 0, 'navn': None, 'date': None}
        person_stats['starter'] += 1
        if (person_stats['date'] is None
                or entry['date'] >= person_stats['date']):
            person_stats['date'] = entry['date']
            person_stats['navn'] = entry['name']

    for entry in entries:
        club = entry['club']
        if not club:
            continue
        club_stats = stats(club)
        person = entry['personId']
        position = entry['position']
        club_stats['tot']['starter'] += 1
        if person:
            # Rows without a personId still count as starter/topp3
            # for the club but never as an active person — None must
            # not land in the aktive sets (build_persons_artifact
            # skips falsy ids the same way).
            club_stats['tot']['aktive'].add(person)
        if _podium(position):
            club_stats['tot']['topp3'] += 1
        by_year = club_stats['aar'].setdefault(
            str(entry['season']), {'felt': 0, 'bane': 0})
        by_year[entry['branch']] += 1
        if person:
            # Unique shooters per year per branch (the drilldown
            # chart's per-branch uniques): a person active in both
            # branches counts in both, personless rows never do.
            unike_year = club_stats['aarUnike'].setdefault(
                str(entry['season']), {'felt': set(), 'bane': set()})
            unike_year[entry['branch']].add(person)
        note_person(tot_persons.setdefault(club, {}), entry)
        if fra <= entry['date'] <= til:
            club_stats['w12']['starter'] += 1
            if person:
                club_stats['w12']['aktive'].add(person)
            if _podium(position):
                club_stats['w12']['topp3'] += 1
            note_person(w12_persons.setdefault(club, {}), entry)

    medals_by_club = {}
    seen_podiums = set()
    for row in mestere_rows:
        club = row['club']
        if not club:
            continue
        if row['podiumId'] is not None:
            # One count per podium per club, individual and team
            # alike: a 3-member team collapses to one row in the
            # club's bucket, and so does a podium listing duplicated
            # across files (podiumId carries the personId on
            # individual rows, so tied individual medals still count
            # per shooter). The surviving row is the walk's first
            # occurrence — its branch is the one the medal counts
            # towards.
            key = (club, row['podiumId'])
            if key in seen_podiums:
                continue
            seen_podiums.add(key)
        medals_by_club.setdefault(club, []).append(row)
    for club, rows in medals_by_club.items():
        stats(club)['medaljer'] = medal_counts(rows)

    result = {}
    for club, club_stats in clubs.items():
        ranked = sorted(
            w12_persons.get(club, {}).values(),
            key=lambda person: (-person['starter'], person['navn'] or ''))
        ranked_tot = sorted(
            tot_persons.get(club, {}).values(),
            key=lambda person: (-person['starter'], person['navn'] or ''))
        result[club] = {
            'w12': {'aktive': len(club_stats['w12']['aktive']),
                    'starter': club_stats['w12']['starter'],
                    'topp3': club_stats['w12']['topp3']},
            'tot': {'aktive': len(club_stats['tot']['aktive']),
                    'starter': club_stats['tot']['starter'],
                    'topp3': club_stats['tot']['topp3']},
            'aar': club_stats['aar'],
            'aarUnike': {year: {'felt': len(by['felt']), 'bane': len(by['bane'])}
                         for year, by in club_stats['aarUnike'].items()},
            'medaljer': club_stats['medaljer'],
            'arrangert': arrangert.get(
                normalize_club(club), {'w12': 0, 'tot': 0}),
            'topp3aktive': [{'navn': person['navn'],
                             'starter': person['starter']}
                            for person in ranked[:3]],
            'topp3aktiveTot': [{'navn': person['navn'],
                                'starter': person['starter']}
                               for person in ranked_tot[:3]],
        }
    return {
        'generatedAt': today.isoformat(),
        'vindu': {'fra': fra, 'til': til},
        'klubber': result,
    }


def build_persons_artifact(entries, comps, bands, mestere_rows, today,
                           utfall_counts=None, registrations=None):
    """Assemble the personer.json payload: {'generatedAt', 'vindu',
    'personer': {canonical personId: entry}}.

    entries — flat rows from iter_entries (walked once); comps —
    group_by_comp output with attach_pct applied; bands —
    derive_plausibility_bands output (together they pick the valid
    comps behind kf); mestere_rows — iter_mestere output, grouped by
    canonical personId. today — a datetime.date: w12 stats live in
    window_bounds(today) and kf's in-progress season is today.year.
    utfall_counts — count_utfall output (individual DNS/DNF/DSQ
    counts since 2021), or None. registrations — the placeholder
    rows from iter_entries(..., include_placeholders=True): their
    submitted classes feed kf as reports through the same
    comp-validity gate as starts (owner ruling 2026-12-06, round 3),
    and nothing else — or None.

    Person entry: {'w12': {'starter', 'seiere'}, 'tot': same, 'pb':
    {'<pb discipline>': {'score', 'aar'}}, 'kf': {'<ladder
    øvelse>': {'klasse', 'sesong'}}, 'klubber': [display names,
    last-appearance descending — current first], 'medaljer': <medals
    shape>, 'utfall': {'dns', 'dnf', 'dsq'}}. starter = entries;
    seiere = position 1; pb = the max
    score per 'pb'-classified discipline (all years, both branches —
    on a tie the latest season wins) with the season it was shot;
    kf = infer_current_class per class-tracked øvelse (felt ladders
    by pct, bane ladders by points) over valid comps only
    (current_season = today.year; øvelser with no ladder-class entry
    are omitted); klubber = clubs with >= 1 entry, newest
    last-appearance first, ties alphabetical; utfall lands only on
    persons with at least one counted individual status (lag rows
    never count — owner ruling 2026-12-06). Person-level medals
    dedupe by (personId, podiumId) — one count per podium per person,
    so a podium listing duplicated across files counts once per
    member while distinct shooters and distinct medals never collapse
    (see build_clubs_artifact for the club level). Entries without a
    personId never count; a medal-only person still gets an entry,
    zeroed."""
    fra, til = window_bounds(today)
    persons = {}

    def stats(person_id):
        if person_id not in persons:
            persons[person_id] = {
                'w12': {'starter': 0, 'seiere': 0},
                'tot': {'starter': 0, 'seiere': 0},
                'pb': {},
                'kf': {},
                'klubber': {},
                'medaljer': empty_medals(),
            }
        return persons[person_id]

    for entry in entries:
        person_id = entry['personId']
        if not person_id:
            continue
        person_stats = stats(person_id)
        win = fra <= entry['date'] <= til
        won = entry['position'] == 1
        person_stats['tot']['starter'] += 1
        if won:
            person_stats['tot']['seiere'] += 1
        if win:
            person_stats['w12']['starter'] += 1
            if won:
                person_stats['w12']['seiere'] += 1
        club = entry['club']
        if club:
            last = person_stats['klubber'].get(club)
            if last is None or entry['date'] >= last:
                person_stats['klubber'][club] = entry['date']
        discipline = entry['discipline']
        if classify_discipline(discipline) == 'pb':
            score = entry['score']
            if score is not None:
                best = person_stats['pb'].get(discipline)
                if (best is None or score > best['score']
                        or (score == best['score']
                            and entry['season'] > best['aar'])):
                    person_stats['pb'][discipline] = {
                        'score': score, 'aar': entry['season']}

    # kf — the shooter's class-tracked øvelse rows (felt ladders on
    # the pct basis, bane ladders on points) from valid comps only,
    # simulated with today's year as the in-progress season.
    # Placeholder-row registrations join as class reports through
    # the same comp-validity gate (owner ruling 2026-12-06, round
    # 3): the register does not accept an entry below the held
    # class, so a registration's class is an indication — never a
    # start, a result or any other activity.
    current_season = today.year
    ladder_rows = {}
    valid_comp_keys = set()
    for comp in comps:
        tracked = LADDER_KRAV_TABLE.get(comp['discipline'])
        if tracked is None:
            continue
        if not comp_is_valid(comp, bands):
            continue
        valid_comp_keys.add((comp['compId'], comp['discipline']))
        for row in comp['rows']:
            if not row['personId']:
                continue
            ladder_rows.setdefault(
                (row['personId'], comp['discipline']),
                []).append(row)
    for reg in registrations or []:
        if not reg.get('personId'):
            continue
        if ((reg['compId'], reg['discipline'])
                not in valid_comp_keys):
            continue
        if reg.get('class') not in SKILL_CLASSES:
            continue
        ladder_rows.setdefault(
            (reg['personId'], reg['discipline']),
            []).append({'season': reg['season'],
                        'class': reg['class'],
                        'registration': True})
    for (person_id, discipline), rows in ladder_rows.items():
        krav, basis = LADDER_KRAV_TABLE[discipline]
        current = infer_current_class(rows, current_season,
                                      krav=krav, basis=basis)
        if current is not None:
            stats(person_id)['kf'][discipline] = current

    medals_by_person = {}
    seen_podiums = set()
    for row in mestere_rows:
        if not row['personId']:
            continue
        if row['podiumId'] is not None:
            # One count per podium per person — (personId, podiumId)
            # is (personId, teamId) on team rows, so a podium
            # listing duplicated across files counts once per member;
            # individual podiumIds carry the personId, so distinct
            # shooters and distinct medals never collapse.
            key = (row['personId'], row['podiumId'])
            if key in seen_podiums:
                continue
            seen_podiums.add(key)
        medals_by_person.setdefault(row['personId'], []).append(row)
    for person_id, rows in medals_by_person.items():
        stats(person_id)['medaljer'] = medal_counts(rows)

    result = {}
    for person_id, person_stats in persons.items():
        # Last-appearance descending; alphabetical tie-break (a
        # stable second sort keeps the alphabetical order for clubs
        # sharing the same last date).
        ordered = sorted(person_stats['klubber'].items(),
                          key=lambda item: item[0])
        ordered.sort(key=lambda item: item[1], reverse=True)
        result[person_id] = {
            'w12': person_stats['w12'],
            'tot': person_stats['tot'],
            'pb': person_stats['pb'],
            'kf': person_stats['kf'],
            'klubber': [club for club, _ in ordered],
            'medaljer': person_stats['medaljer'],
        }
        if utfall_counts and person_id in utfall_counts:
            result[person_id]['utfall'] = utfall_counts[person_id]
    return {
        'generatedAt': today.isoformat(),
        'vindu': {'fra': fra, 'til': til},
        'personer': result,
    }


def main(argv=None):
    """CLI entry point: run the full pipeline over a data dir and
    write the two summary artifacts.

    --data-dir (default public/data) is the felt/bane tree to read;
    --out-dir (default <data-dir>/sammendrag) is where klubber.json
    and personer.json land, serialized compact with keys sorted.
    today is UTC — matching the JS side's getUTCFullYear() season
    rule and the workflow's UTC schedule. Prints a size report (raw
    byte size of each file, club and person counts) plus the warning
    list of unknown discipline names (names seen in the data that
    classify as None), and exits non-zero when a file is outside its
    sanity bound (klubber.json < 1 MB, personer.json < 8 MB raw)."""
    parser = argparse.ArgumentParser(
        description='Generate the club-card summary artifacts '
                    '(klubbkort): klubber.json and personer.json.')
    parser.add_argument('--data-dir', default='public/data')
    parser.add_argument('--out-dir', default='')
    args = parser.parse_args(argv)
    out_dir = args.out_dir or os.path.join(args.data_dir, 'sammendrag')

    today = datetime.datetime.now(datetime.timezone.utc).date()
    alias_map = load_alias_map(
        os.path.join(args.data_dir, 'person-aliases.json'))
    # One distinct row per result identity — a comp listed in both
    # branch files (and rows duplicated inside one file) must count
    # once everywhere downstream. The placeholder rows (score-0
    # DNS/DNF registrations) ride the same walk and dedupe, marked:
    # never activity, but their submitted classes feed the startkort
    # (owner ruling 2026-12-06, round 3).
    all_rows = list(dedupe_entries(
        iter_entries(args.data_dir, alias_map,
                     include_placeholders=True)))
    entries = [row for row in all_rows if not row.get('placeholder')]
    registrations = [row for row in all_rows
                      if row.get('placeholder')]
    comps = group_by_comp(entries)
    bands = derive_plausibility_bands(comps)
    attach_pct(comps)
    mestere_rows = list(iter_mestere(args.data_dir, alias_map))
    unknown = {}
    for entry in entries:
        if classify_discipline(entry['discipline']) is None:
            unknown[entry['discipline']] = (
                unknown.get(entry['discipline'], 0) + 1)

    clubs = build_clubs_artifact(entries, comps, bands, mestere_rows,
                                 today, compute_arrangert(
                                     args.data_dir, today))
    persons = build_persons_artifact(entries, comps, bands,
                                      mestere_rows, today,
                                      count_utfall(args.data_dir,
                                                   alias_map),
                                      registrations=registrations)

    os.makedirs(out_dir, exist_ok=True)
    sizes = {}
    for name, artifact in (('klubber.json', clubs),
                           ('personer.json', persons)):
        path = os.path.join(out_dir, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(json.dumps(artifact, separators=(',', ':'),
                               ensure_ascii=False, sort_keys=True))
        sizes[name] = os.path.getsize(path)
    print('klubber.json: %d bytes, %d clubs'
          % (sizes['klubber.json'], len(clubs['klubber'])))
    print('personer.json: %d bytes, %d persons'
          % (sizes['personer.json'], len(persons['personer'])))
    print('unknown discipline names: %r'
          % dict(sorted(unknown.items(),
                        key=lambda item: repr(item[0]))))

    # Sanity bounds on the raw file sizes — a runaway artifact must
    # fail the run loudly instead of landing in the commit.
    limits = (('klubber.json', 1024 * 1024),
              ('personer.json', 8 * 1024 * 1024))
    outside = [(name, sizes[name], limit)
               for name, limit in limits if sizes[name] >= limit]
    for name, size, limit in outside:
        print('error: %s is %d bytes — outside the sanity bound '
              '(< %d bytes)' % (name, size, limit), file=sys.stderr)
    if outside:
        sys.exit(1)


if __name__ == '__main__':
    main()
