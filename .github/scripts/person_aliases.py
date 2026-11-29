#!/usr/bin/env python3
"""Person-alias detection and merge rules for merged skyting.no accounts.

When skyting.no merges duplicate accounts, the person keeps their old
skytter-ID on historical results and gets a new one going forward. This
module owns the matching ladder and write rules for
`public/data/person-aliases.json`:

    {"aliases": {"<oldId>": "<canonicalId>"},
     "rejected": [["<idA>", "<idB>"]]}

- `aliases`: every non-canonical ID maps DIRECTLY to its cluster head —
  the map is transitively closed on every write, so runtime resolution
  is a single lookup with no chain-hopping.
- `rejected`: pair-scoped human rulings. That exact pairing is never
  re-suggested and can never be auto-applied; any new pairing involving
  either person still surfaces. Reversing a rejection is a hand edit.
- Write rules: the generator adds, never removes; an old ID that already
  has an alias keeps it (first write wins). Hand edits are the
  correction path (birthyears.json precedent).
- Only affected shooters appear — absence from the file means "no
  aliases", the normal path. IDs only, no names (names live in the
  results files).
- Matching uses year RANGES, never contiguity — inactivity gaps between
  IDs are normal and tolerated everywhere.

Detection ladder (identity = name + birth year; club is a scored signal,
never identity, because people legitimately switch clubs):
- Tier 1 (auto): same normalized full name + birth year + clean handoff
  (pairwise-disjoint year sets in year order) + same club at each seam.
  A rejected pair touching a cluster downgrades it out of tier 1.
- Tier 2 (review): same birth year + shared first-name token + temporal
  handoff, scored: shared club 2, same-year seam 1, comp-region overlap
  1, felt/bane continuity 1. Same-name clusters that fail tier 1 are
  review candidates too.
- Tier 3 (hand only): name and club both changed.
"""

import glob
import json
import os
import re
import sys

REPO_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '..'))
DEFAULT_DATA_ROOT = os.path.join(REPO_ROOT, 'public', 'data')

# Tier-2 review-list cut per the design: candidates scoring at least
# this are review material; below is noise.
REVIEW_SCORE_MIN = 4


def normalize_name(name):
    """Lowercase, collapse all whitespace runs to single spaces."""
    return re.sub(r'\s+', ' ', (name or '').strip().lower())


def load_registry(branch_years):
    """Build the person registry from per-branch year data.

    `branch_years` is `{'felt': {2021: [comp, ...]}}` where each comp is
    a year-file competition dict (`regionOrganizationId`, `results`).
    Returns `{personId: entry}` with
    `entry = {'names', 'clubs', 'years', 'rows', 'branches', 'regions',
    'club_years'}` (`club_years`: club -> set of years).
    """
    registry = {}
    for branch, years in (branch_years or {}).items():
        for year, comps in (years or {}).items():
            for comp in comps or []:
                region = comp.get('regionOrganizationId')
                comp_id = comp.get('id')
                for row in comp.get('results') or []:
                    pid = row.get('personId')
                    if not pid:
                        continue
                    entry = registry.setdefault(pid, {
                        'names': set(), 'clubs': set(), 'years': set(),
                        'rows': 0, 'branches': set(), 'regions': set(),
                        'club_years': {}, 'comps': set(),
                    })
                    entry['names'].add(row.get('name') or '')
                    club = row.get('club')
                    if club:
                        entry['clubs'].add(club)
                        entry['club_years'].setdefault(club, set()).add(year)
                    if region:
                        entry['regions'].add(region)
                    if comp_id:
                        entry['comps'].add(comp_id)
                    entry['years'].add(year)
                    entry['branches'].add(branch)
                    entry['rows'] += 1
    return registry


def cluster_persons(registry, birthyears):
    """Union-find on (normalized name, birth year); null/absent birth
    years never join. Returns all clusters as lists of pids, including
    singletons."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keymap = {}
    for pid, entry in registry.items():
        birth_year = (birthyears or {}).get(pid)
        if birth_year is None:
            continue
        for name in entry['names']:
            normalized = normalize_name(name)
            if not normalized:
                continue  # an empty name is not a name — never a join key
            keymap.setdefault((normalized, birth_year), []).append(pid)
    for pids in keymap.values():
        for pid in pids[1:]:
            root_a, root_b = find(pids[0]), find(pid)
            if root_a != root_b:
                parent[root_a] = root_b

    clusters = {}
    for pid in registry:
        clusters.setdefault(find(pid), []).append(pid)
    return list(clusters.values())


def _clubs_in_year(entry, year):
    return {club for club, years in entry['club_years'].items()
            if year in years}


def is_tier1(pids, registry):
    """True when the cluster qualifies for auto-apply: len >= 2,
    pairwise-disjoint year sets (clean handoff, gaps allowed), and a
    shared club at each seam between consecutive IDs in year order."""
    if len(pids) < 2:
        return False
    entries = [registry[pid] for pid in pids]
    seen_years = set()
    for entry in entries:
        if seen_years & entry['years']:
            return False
        seen_years |= entry['years']
    ordered = sorted(entries, key=lambda e: min(e['years']))
    for prev, nxt in zip(ordered, ordered[1:]):
        prev_last = max(prev['years'])
        nxt_first = min(nxt['years'])
        if not (_clubs_in_year(prev, prev_last) & _clubs_in_year(nxt, nxt_first)):
            return False
    return True


def cluster_rejected(pids, existing):
    """True when any rejected pair has both endpoints inside `pids`."""
    members = set(pids)
    for pair in (existing or {}).get('rejected') or []:
        if len(pair) == 2 and pair[0] in members and pair[1] in members:
            return True
    return False


def score_candidate(old_pid, new_pid, registry):
    """Supporting-signal score for an ordered (old, new) pair:
    shared club 2 + same-year seam 1 + comp-region overlap 1 +
    felt/bane continuity 1. Max 5, min 0."""
    old, new = registry[old_pid], registry[new_pid]
    score = 0
    if old['clubs'] & new['clubs']:
        score += 2
    if max(old['years']) == min(new['years']):
        score += 1
    if old['regions'] & new['regions']:
        score += 1
    if old['branches'] & new['branches']:
        score += 1
    return score


def canonical_of(pids, registry):
    """The ID active in the latest year; ties broken by row count, then
    pid for determinism. It is the ID skyting.no serves going forward."""
    return max(pids, key=lambda pid: (max(registry[pid]['years']),
                                      registry[pid]['rows'], pid))


def flatten_cluster(pids, registry):
    """Every non-canonical pid -> cluster head, sorted. Chains are
    resolved here so runtime lookup is a single hop."""
    head = canonical_of(pids, registry)
    return sorted((pid, head) for pid in pids if pid != head)


def _resolve_head(pid, aliases):
    """Follow aliases transitively; raise on a cycle."""
    seen = set()
    while pid in aliases:
        if pid in seen:
            raise ValueError('alias cycle involving %r' % pid)
        seen.add(pid)
        pid = aliases[pid]
    return pid


def merge_aliases(existing, tier1_pairs):
    """Merge new (old, canonical) pairs into the alias file contents.

    Adds, never removes; an old ID that already has an alias keeps it;
    rejected pairs are skipped. The result is transitively closed so
    every old ID points directly at its cluster head. A cycle raises
    ValueError (hand fix required). Returns a new dict; the input is
    not mutated.
    """
    existing = existing or {}
    aliases = dict(existing.get('aliases') or {})
    rejected = [list(pair) for pair in existing.get('rejected') or []]
    rejected_keys = {frozenset(pair) for pair in rejected if len(pair) == 2}
    for old, new in tier1_pairs or []:
        if old == new or old in aliases:
            continue
        if frozenset((old, new)) in rejected_keys:
            continue
        aliases[old] = new
    closed = {old: _resolve_head(old, aliases) for old in aliases}
    return {'aliases': closed, 'rejected': rejected}


def _first_tokens(entry):
    tokens = set()
    for name in entry['names']:
        parts = normalize_name(name).split()
        if parts:
            tokens.add(parts[0])
    return tokens


def suggest_tier2(registry, birthyears, existing):
    """Name-change candidates: same birth year + shared first-name
    token + temporal handoff (ordered old -> new, same-year seam
    allowed). Excludes same-cluster pairs (full name + birth year
    already joins them — those surface as review clusters instead),
    rejected pairs, and pairs whose old side is already an aliased old
    ID. Returns candidates as dicts
    `{'old', 'new', 'birth_year', 'score'}`, best score first."""
    existing = existing or {}
    birthyears = birthyears or {}
    aliased_olds = set(existing.get('aliases') or {})
    rejected_keys = {frozenset(pair)
                     for pair in existing.get('rejected') or []
                     if len(pair) == 2}
    cluster_of = {}
    for index, cluster in enumerate(cluster_persons(registry, birthyears)):
        for pid in cluster:
            cluster_of[pid] = index

    groups = {}
    for pid, entry in registry.items():
        birth_year = birthyears.get(pid)
        if birth_year is None:
            continue
        for token in _first_tokens(entry):
            groups.setdefault((birth_year, token), []).append(pid)

    candidates = []
    seen_pairs = set()
    for pids in groups.values():
        for i, a in enumerate(pids):
            for b in pids[i + 1:]:
                pair_key = tuple(sorted((a, b)))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                if cluster_of.get(a) == cluster_of.get(b):
                    continue
                if frozenset((a, b)) in rejected_keys:
                    continue
                years_a, years_b = registry[a]['years'], registry[b]['years']
                if max(years_a) <= min(years_b):
                    old, new = a, b
                elif max(years_b) <= min(years_a):
                    old, new = b, a
                else:
                    continue
                if old in aliased_olds:
                    continue
                candidates.append({
                    'old': old,
                    'new': new,
                    'birth_year': birthyears[old],
                    'score': score_candidate(old, new, registry),
                })
    candidates.sort(key=lambda c: (-c['score'], c['old'], c['new']))
    return candidates


def review_clusters(clusters, registry, existing):
    """Same-name clusters that need human review: len >= 2, not tier 1,
    not touched by a rejected pair, and not already recorded in
    `aliases`. Returns `{'pids': [...]}` dicts."""
    existing = existing or {}
    aliases = existing.get('aliases') or {}
    out = []
    for pids in clusters or []:
        if len(pids) < 2:
            continue
        if is_tier1(pids, registry):
            continue
        if cluster_rejected(pids, existing):
            continue
        head = canonical_of(pids, registry)
        if all(pid in aliases for pid in pids if pid != head):
            continue
        out.append({'pids': sorted(pids)})
    return out


def rejected_touched_clusters(clusters, registry, existing):
    """Same-name clusters containing a rejected pair that ALSO have a
    pairing the rejection does not cover — a new id joined after the
    ruling, and neither tier-1 (rejected-touched never auto-applies)
    nor the review lists surface it anywhere else. These land in the
    report as hand-check items; a cluster whose every pairing is
    rejected or already aliased is not relisted (the ruling stands)."""
    existing = existing or {}
    aliases = existing.get('aliases') or {}
    rejected_keys = {frozenset(pair)
                     for pair in existing.get('rejected') or []
                     if len(pair) == 2}
    out = []
    for pids in clusters or []:
        if len(pids) < 2:
            continue
        if not cluster_rejected(pids, existing):
            continue
        members = list(pids)
        has_open_pair = False
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                pair = frozenset((a, b))
                if pair in rejected_keys:
                    continue
                if _resolve_head(a, aliases) == _resolve_head(b, aliases):
                    continue  # already aliased to the same head
                has_open_pair = True
                break
            if has_open_pair:
                break
        if has_open_pair:
            out.append({'pids': sorted(pids)})
    return out


def build_inputs(data_root):
    """Read felt+bane year files and birthyears under `data_root`.
    Returns `(branch_years, birthyears)`; missing branches/files are
    tolerated (empty). Birth years merge across branches, non-null
    wins."""
    branch_years = {}
    birthyears = {}
    for branch in ('felt', 'bane'):
        branch_dir = os.path.join(data_root, branch)
        if not os.path.isdir(branch_dir):
            continue
        years = {}
        for path in sorted(glob.glob(os.path.join(branch_dir, '20*.json'))):
            match = re.search(r'(\d{4})\.json$', path)
            if not match:
                continue
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            years[int(match.group(1))] = data.get('competitions') or []
        branch_years[branch] = years
        by_path = os.path.join(branch_dir, 'birthyears.json')
        if os.path.exists(by_path):
            with open(by_path, encoding='utf-8') as f:
                for pid, value in json.load(f).items():
                    if pid not in birthyears or (
                            birthyears[pid] is None and value is not None):
                        birthyears[pid] = value
    return branch_years, birthyears


def run_census(data_root, existing):
    """Full re-census over all year files under `data_root`. Stateless:
    detection is recomputed from whatever the files contain, never from
    a previous run. Returns registry, birth years, tier-1 pairs, review
    clusters, rejected-touched hand-check clusters, tier-2 candidates,
    and the null-birth-year skip count."""
    branch_years, birthyears = build_inputs(data_root)
    registry = load_registry(branch_years)
    clusters = cluster_persons(registry, birthyears)
    tier1_pairs = []
    for cluster in clusters:
        if len(cluster) < 2:
            continue
        if cluster_rejected(cluster, existing):
            continue
        if is_tier1(cluster, registry):
            tier1_pairs.extend(flatten_cluster(cluster, registry))
    return {
        'registry': registry,
        'birthyears': birthyears,
        'tier1_pairs': tier1_pairs,
        'review': review_clusters(clusters, registry, existing),
        'rejected_touched': rejected_touched_clusters(clusters, registry,
                                                      existing),
        'tier2': suggest_tier2(registry, birthyears, existing),
        'null_birthyear': sum(1 for pid in registry
                              if birthyears.get(pid) is None),
    }


def load_existing(path):
    """Load the alias file; a missing file -> empty contents. A corrupt
    file -> None: the caller must refuse to write rather than rebuild
    from scratch — the file is hand-maintained (birthyears.json
    precedent), and a silent rebuild would discard hand rulings and
    re-apply rejected pairs."""
    if not os.path.exists(path):
        return {'aliases': {}, 'rejected': []}
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print('warning: could not read %s (%s)' % (path, e),
              file=sys.stderr)
        return None
    return {
        'aliases': dict(data.get('aliases') or {}),
        'rejected': [list(p) for p in data.get('rejected') or []],
    }


def save_aliases(path, contents):
    """Write compact JSON with sorted keys, atomically (see
    birthyears.py for the rationale)."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({
                'aliases': {k: contents['aliases'][k]
                            for k in sorted(contents['aliases'])},
                'rejected': sorted(sorted(p) for p in contents['rejected']),
            }, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _display_name(pid, registry):
    entry = registry.get(pid) or {}
    names = sorted(entry.get('names') or [])
    return names[0] if names else pid


def _fmt_years(years):
    ordered = sorted(years or [])
    return ','.join(str(y) for y in ordered) if ordered else 'ingen'


def _fmt_person(pid, registry, birthyears):
    """One review-evidence line: everything needed to rule y/n without
    leaving the terminal — full id (copy-pasteable for the person modal
    or a data grep), name, birth year, active years (explicit list, so
    gaps and same-year activity are visible), row count, clubs."""
    entry = registry.get(pid) or {}
    birth = (birthyears or {}).get(pid)
    birth_txt = 'f. %s' % birth if birth is not None else 'f. ?'
    clubs = ', '.join(sorted(entry.get('clubs') or [])) or 'ingen klubb'
    return '%s %s (%s; år %s; rader: %d; %s)' % (
        pid, _display_name(pid, registry), birth_txt,
        _fmt_years(entry.get('years')), entry.get('rows') or 0, clubs[:60])


def _shared_comps_count(pids, registry):
    """Competitions appearing under two or more of the ids — the
    strongest namesake signal: a merge keeps history on the old id, it
    does not register the same human in a stevne twice."""
    seen = {}
    for pid in pids:
        for comp_id in (registry.get(pid) or {}).get('comps') or ():
            seen[comp_id] = seen.get(comp_id, 0) + 1
    return sum(1 for count in seen.values() if count > 1)


def _print_report(census, new_keys):
    registry = census['registry']
    birthyears = census.get('birthyears') or {}
    merges = len(census['tier1_pairs'])
    print('person-alias census: %d persons, %d tier-1 merge%s, '
          '%d review cluster%s, %d tier-2 candidate%s'
          % (len(registry), merges, '' if merges == 1 else 'es',
             len(census['review']), '' if len(census['review']) == 1 else 's',
             len(census['tier2']),
             '' if len(census['tier2']) == 1 else 's'))
    if census['review']:
        print('review clusters (same name + birth year):')
        for item in census['review']:
            _print_group(item['pids'], registry, birthyears)
    if census.get('rejected_touched'):
        print('rejected-touched clusters (hand check — a new pairing the '
              'rejections do not cover):')
        for item in census['rejected_touched']:
            _print_group(item['pids'], registry, birthyears)
    if census['tier2']:
        print('tier-2 candidates (score >= %d):' % REVIEW_SCORE_MIN)
        for cand in census['tier2']:
            if cand['score'] < REVIEW_SCORE_MIN:
                continue
            print('  %s' % _fmt_person(cand['old'], registry, birthyears))
            print('   -> %s  score %d' % (
                _fmt_person(cand['new'], registry, birthyears),
                cand['score']))
            print('  felles stevner: %d'
                  % _shared_comps_count([cand['old'], cand['new']],
                                        registry))
    print('skipped, no birth year: %d' % census['null_birthyear'])
    if new_keys:
        print('tier-1 would add %d new alias entr%s'
              % (len(new_keys), 'y' if len(new_keys) == 1 else 'ies'))


def _print_group(pids, registry, birthyears):
    for pid in sorted(pids):
        print('  %s' % _fmt_person(pid, registry, birthyears))
    print('  felles stevner: %d' % _shared_comps_count(pids, registry))


def _review_loop(census, existing, path):
    """Interactive y/n walk over review clusters and tier-2 candidates.
    y writes the alias, n records the rejected pair; anything else
    skips. Hand-tuned loop, deliberately not unit-tested."""
    registry = census['registry']
    birthyears = census.get('birthyears') or {}
    aliases = dict(existing['aliases'])
    rejected = [list(p) for p in existing['rejected']]

    def apply(pairs):
        merged = merge_aliases({'aliases': aliases, 'rejected': rejected},
                               pairs)
        aliases.clear()
        aliases.update(merged['aliases'])
        del rejected[:]
        rejected.extend(merged['rejected'])

    items = [('cluster', c['pids']) for c in census['review']]
    items += [('pair', c) for c in census['tier2']
              if c['score'] >= REVIEW_SCORE_MIN]
    for kind, item in items:
        if kind == 'cluster':
            print('\nsame-name cluster:')
            _print_group(item, registry, birthyears)
            pairs = flatten_cluster(item, registry)
        else:
            print('\nname-change candidate (score %d):' % item['score'])
            print('  %s' % _fmt_person(item['old'], registry, birthyears))
            print('  -> %s' % _fmt_person(item['new'], registry, birthyears))
            print('  felles stevner: %d'
                  % _shared_comps_count([item['old'], item['new']], registry))
            pairs = [(item['old'], item['new'])]
        answer = input('same person? [y/n, Enter=skip] ').strip().lower()
        if answer == 'y':
            apply(pairs)
            print('  -> aliased')
        elif answer == 'n':
            if kind == 'cluster':
                ordered = sorted(item, key=lambda p: min(registry[p]['years']))
                rejected.extend([a, b] for a, b in zip(ordered, ordered[1:]))
            else:
                rejected.append([item['old'], item['new']])
            print('  -> rejected')
    save_aliases(path, {'aliases': aliases, 'rejected': rejected})


def main(argv=None, data_root=None, file_path=None):
    """CLI entry point. Default: print the census report only.
    --write also merges tier-1 pairs into the alias file; --review
    walks the review list interactively. Returns an exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    do_write = '--write' in args
    do_review = '--review' in args
    unknown = [a for a in args if a not in ('--write', '--review')]
    if unknown:
        print('usage: person_aliases.py [--write] [--review]',
              file=sys.stderr)
        print('unknown arguments: %s' % ' '.join(unknown),
              file=sys.stderr)
        return 2
    root = data_root or DEFAULT_DATA_ROOT
    path = file_path or os.path.join(root, 'person-aliases.json')
    existing = load_existing(path)
    if existing is None:
        # Corrupt hand-maintained file: never rebuild from scratch (the
        # file's rejections and hand aliases would be lost, and tier-1
        # would re-apply rejected pairs). Report-only still works.
        print('error: %s is corrupt — refusing to write; fix by hand'
              % path, file=sys.stderr)
        if do_write or do_review:
            return 1
        existing = {'aliases': {}, 'rejected': []}
    census = run_census(root, existing)

    merged = merge_aliases(existing, census['tier1_pairs'])
    before = existing.get('aliases') or {}
    new_keys = [k for k in merged['aliases'] if k not in before]
    _print_report(census, new_keys)

    if do_write:
        if merged != existing:
            save_aliases(path, merged)
        if new_keys:
            names = []
            for key in new_keys:
                name = _display_name(merged['aliases'][key],
                                     census['registry'])
                if name not in names:
                    names.append(name)
            print('COMMIT: chore(data): person aliases: %d new merge%s (%s)'
                  % (len(new_keys), '' if len(new_keys) == 1 else 's',
                     ', '.join(names)))
        else:
            print('no new tier-1 merges')

    if do_review:
        # Start from the POST-write state: --write --review in one
        # invocation must not revert the just-written tier-1 pairs.
        _review_loop(census, merged if do_write else existing, path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
