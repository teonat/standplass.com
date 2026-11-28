#!/usr/bin/env python3
"""Parse organizer result files (PDFs) from skyting.no competitions.

Result files live on NSF's Azure blob storage (resultFileUrl on each
competition in the scraped year JSONs). Three generator families cover
the corpus; detect_family classifies extracted text, and per-family
parsers (added incrementally) turn it into the detail-file shape.

Run tests directly:

    python3 .github/scripts/test_result_file_parse.py
"""

import re
import unicodedata

# Bump when parsing behavior changes: stored detail files carry the
# version they were parsed with, and older files are re-parsed.
PARSER_VERSION = 20

_INRX_FOOTER = re.compile(r'inrX\s*\d+\.\d+')
_INRX_STAMP = re.compile(r'inrX (\d+(?:\.\d+)*)')
_MAX_FELT = re.compile(r'Maks poeng felt gr\. (\d+): (\d+)')
_TABLE_HEADER = re.compile(r'^(.+?) :: Klasse (.+)$')
# 'Lag: Felt Fin', 'Mix-lag: Felt Fin', 'KM Mix-lag: Standard' — øvelser
# that are team tables, with or without a championship prefix. The
# champ-prefixed 'KM Lag: '/'DM Lag: ' forms are intercepted by the
# dispatch's championship branches before this regex is consulted.
_LAG_OVELSE = re.compile(r'^(?:(?:KM|DM) )?(?:Mix-)?[Ll]ag: ')
_SERIES_CELL = re.compile(r'^(\d+)(?:/(\d+))?$')
_SERIES_PAIR = re.compile(r'^\d+/\d+$')
_PREMIE_CELL = re.compile(r'^\*?(\d+)$')
# NM-finals classes print a comma-decimal finale score ('22,0')
# between the sum and the premie.
_FINALE_CELL = re.compile(r'\d+,\d+')
_LAG_MEMBER = re.compile(r'^(?P<name>.+) \((?P<klasse>[^)]+)\) (?P<ix>\d+) (?P<sum>\d+)$')

_MEDALS = ('Gull', 'Sølv', 'Bronse')

# inrX rows print name and club as one space-joined region with no
# delimiter; the club is anchored by its suffix word.
_CLUB_ENDINGS = (
    'klubb', 'klubben', 'lag', 'laget', 'selskap', 'samvirket', 'skyttere',
)
_CLUB_ACRONYMS = {'pk', 'sl', 'il', 'sk', 'ss', 'ssk', 'ssl', 'gsl',
                  'skl', 'pl'}
# club names may carry multi-word place parts: 'Horten og Omegn PK'
# (a connector pair) and 'Nedre Eiker PK' (a place-forming prefix)
_CLUB_PLACE_PREFIXES = {
    'nedre', 'øvre', 'søndre', 'nordre', 'østre', 'vestre',
}


class UnsupportedFormatError(Exception):
    """Raised when a result file matches no known generator family."""


def detect_family(text):
    """Classify a result file's text into its generator family.

    Returns 'inrX', 'plain-NO', 'datotid', or 'unknown' (anything we
    cannot recognize is quarantined by the caller, never guessed at).
    """
    if _INRX_FOOTER.search(text) or ':: Klasse' in text:
        return 'inrX'
    if 'Arrangert av' in text and 'Event #' in text:
        return 'blinken'
    if 'Pl. Navn Klubb' in text:
        return 'leon'
    if 'Stevnet er approbert' in text:
        return 't96'
    if 'MLRes' in text or 'www.megalink.no' in text:
        return 'megalink'
    if 'Dato/tid:' in text and (
        'Stevnenummer' in text or 'file:///C:/resultat' in text
    ):
        return 'datotid'
    if 'Stevne :' in text and 'Program :' in text:
        return 'plain-NO'
    return 'unknown'


def parse_result(pdf):
    """Dispatch an open pdfplumber PDF to its family parser.

    Text extraction uses a tight x_tolerance: some generators print
    table cells nearly touching, and the default tolerance fuses them
    into unparseable tokens ('24/13' '22/3' -> '24/1322/3').
    """
    text = '\n'.join(
        page.extract_text(x_tolerance=1) or '' for page in pdf.pages
    )
    family = detect_family(text)
    if family == 'inrX':
        return parse_inrx(text)
    if family == 'blinken':
        return parse_blinken(text)
    if family == 'leon':
        return parse_leon(text)
    if family == 't96':
        return parse_t96(text)
    if family == 'megalink':
        return parse_megalink(text)
    if family == 'plain-NO':
        return parse_plain_no(text)
    if family == 'datotid':
        return parse_datotid(pdf)
    raise UnsupportedFormatError(f'unrecognized result file family: {family}')


# plain-NO section furniture. Klasse lines print the column names
# after the class name — 'Klasse Åpen Klubb 1 2 3 4 5 6 ( * ) Sum
# Premie', 'Klasse A 1 2 3 4 5 6 (*) Sum Premie', the old 'Klasse
# C - <øvelse>' print, silhuett-2024's split 'Klasse Åpen Sum' +
# 'Klubb …' pair — so the name is cut free of everything from
# 'Klubb', a 1..N series enumeration, or a stranded column word on.
# 'Lagskyting klasse <X>' sections become their own 'Lag: <program>
# <X>' øvelser (the mestere index routes that prefix into nmLag),
# created lazily so a section whose lines match no team grammar
# attaches nothing. 'Finaleskyting'/'Finaleserie' sections re-list
# main-table people with finale-only sums — they stay out of the row
# lists (skipped whole) but are captured into the finale overlay (the
# viewer-fidelity ruling: the modal shows the finale machinery).
_PLAINNO_KLASSE = re.compile(r'^Klasse\s+(.+)$')
_PLAINNO_LAG = re.compile(r'^Lagskyting\s+[Kk]lasse\s+(.+)$')
_PLAINNO_FINALE = re.compile(r'^Final')
# 'Finaleskyting klasse Åpen' / 'Finaleserie klasse Junior Sum' /
# 'Finaleskyting klasse Åpen ______________' / 'Finaleskyting klasse
# Junior Kvinner 1 2 3 4 5 6 7 8 9 10 Sum' — group 1 is the round
# navn ('Finaleskyting'/'Finaleserie'), group 2 the class, cut free of
# column-enumeration words and stranded column names by
# _plainno_klasse_name (the same cut the Klasse lines get).
# Single-token ('Kvinner') and multi-token ('Junior Kvinner') class
# names both survive; 'Junior Sum' yields 'Junior' (Sum is a
# column-name remnant to strip).
_PLAINNO_FINALE_KLASSE = re.compile(r'^(Final\w*)\s+klasse\s+(.+)$')
# the standalone '(so)' marker trailing a finale row's sum (2024);
# 2023 fuses it into a series digit ('3(so)') — handled by not
# matching as a pure digit during the name/club split.
_PLAINNO_FINALE_SO = re.compile(r'^\(so\)$')
_PLAINNO_FINALE_SO_FUSED = re.compile(r'^(\d+)\(so\)$')
_PLAINNO_ROW = re.compile(
    r'^(?P<pos>\d+)\s+(?P<region>.+?)\s+'
    r'(?P<cells>(?:\d+\s+\d+x,\s+)+)(?P<sum>\d+)\s+(?P<ix>\d+)x$'
)
# bare-cell tail vocabulary: a marked ix ('22x', '12*', '6X' — one
# 2022 print capitalizes), a plusnum premie ('949+320'), a 'kr
# 30,00' premie, a premiegruppe letter (Kirkenes), and the
# dash-fused/spaced lag totals ('1707-40x', '560- 9x')
_PLAINNO_IX = re.compile(r'^(\d+)[xX*]$')
_PLAINNO_PLUSNUM = re.compile(r'^(\d+)\+(\d+)$')
_PLAINNO_MONEY = re.compile(r'^(\d+),\d\d$')
_PLAINNO_DASH_TOTAL = re.compile(r'^(\d+)-(\d+)[xX]$')
# column-name words a bare enumeration line or a Klasse tail can end in
_PLAINNO_COLWORD = re.compile(
    r'^(?:\(\s*\*\s*\)|\(\s*\)|Sum|SUM|Serie|Premie|Medalje)$')
_PLAINNO_COL_TAIL = {'Sum', 'Premie', 'Medalje', '(*)', '( * )',
                     '()', '( )'}


def parse_plain_no(text):
    """Parse plain-Norwegian-family text into the detail shape.

    Sections are 'Klasse <name>' lines (the øvelse name comes from
    the 'Program :' header) and 'Lagskyting klasse <name>' team
    sections; multi-section files title each section with a prose
    line, which opens a section of its own ('Hurtigpistol fin',
    'FINFELT', 'MAGNUM 1'), a class of the current øvelse (the
    'Navn Klubb Serie' print labels each class that way), or a
    championship ('Kretsmesterskap <X>') routed into the shared
    championship shape. The championship files also print
    'Finaleskyting'/'Finaleserie' sections whose rows match the row
    grammar but only re-list main-table people, so parsing skips to
    the next Klasse line; a 'Finale <disc> Finaleserie' title with
    the Klasse header on the next line routes the same way into
    the finale overlay. Rows are the 2021 comma-cell print or bare
    integer series cells with a decorated tail, split by the
    series-to-sum arithmetic. A row line whose region carries only
    the club is a wrapped name — the name halves print on the lines
    around it and are rejoined onto the row.
    """
    detail = {'generator': 'plain-NO'}
    program = re.search(r'^Program\s*:\s*(.+)$', text, re.MULTILINE)
    program = program.group(1).strip() if program else 'Ukjent'
    ovelser = [{'navn': program, 'classes': []}]
    ovelse = ovelser[0]
    by_navn = {program.casefold(): ovelse}
    lag_ovelser = []
    champs = {'km': {'sections': [], 'lag': []},
              'dm': {'sections': [], 'lag': []}}
    current = None
    lag = None
    # championship context while a 'Kretsmesterskap …' section's
    # Klasse tables flow: (scope, navn)
    km_ctx = None
    skipping = False
    # a wordy line with no row grammar — the first half of a wrapped
    # name, consumed by the next row whose own region is club-only
    pending_wrap = None
    # a line the parser already consumed by look-ahead — a wrapped
    # name's post-half, or a class label that opened a titled
    # section; the loop must not reinterpret it
    skip_idx = None
    # NM silhuett finale state: 'Finaleskyting klasse Åpen' /
    # 'Finaleserie klasse Junior Sum' sections print the official NM
    # medals (owner ruling) — their rows are sum-only re-lists that
    # never enter the row lists, but the printed Gull/Sølv/Bronse are
    # stamped on the matching qualification rows after the loop (the
    # leon Medaljematch stamping pattern), and every row is captured
    # into the finale
    # overlay (the viewer-fidelity ruling: a modal viewer sees the
    # finale machinery behind the medals). 'finale_entry' is the
    # overlay class entry the current section feeds; 'finale_medals'
    # collects (class, name, club, medal) per medal row. A two-line
    # finale header ('Finale <disc> Finaleserie' above a Klasse line)
    # parks its title in 'finale_pending' until that Klasse line
    # opens the entry.
    finale_class = None
    finale_entry = None
    finale_pending = None
    finale_medals = []
    finale_overlay = []
    lines = text.split('\n')
    for idx, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        if idx == skip_idx:
            skip_idx = None
            continue
        finale_header = _PLAINNO_FINALE_KLASSE.match(line)
        if finale_header:
            skipping = True
            current = lag = None
            km_ctx = None
            pending_wrap = None
            finale_class = _plainno_klasse_name(finale_header.group(2))
            finale_entry = {
                'klasse': finale_class,
                'rounds': [{'navn': finale_header.group(1), 'rows': []}],
            }
            finale_overlay.append(finale_entry)
            continue
        if _PLAINNO_FINALE.match(line):
            # a finale line without a fused klasse — a two-line
            # header holds its title for the Klasse line below,
            # anything else skips without a finale class context
            skipping = True
            current = lag = None
            km_ctx = None
            pending_wrap = None
            _j, nxt = _plainno_next(lines, idx)
            finale_pending = line if (
                nxt is not None and _PLAINNO_KLASSE.match(nxt)) else None
            finale_class = finale_entry = None
            continue
        if skipping and not _PLAINNO_KLASSE.match(line):
            if finale_entry is not None:
                row = _parse_plainno_finale_row(line)
                if row is not None:
                    finale_entry['rounds'][0]['rows'].append(row)
                    if row.get('medal'):
                        finale_medals.append(
                            (finale_class, row['name'],
                             row.get('club'), row['medal']))
            continue
        skipping = False
        finale_class = None
        finale_entry = None
        title = _plainno_section_title(lines, idx)
        if title is not None:
            kind, first, second, skip = title
            if kind == 'km':
                km_ctx = (first, second)
                current = None
            elif kind == 'ovelse':
                km_ctx = None
                # a title that restates the current øvelse's name
                # (case drift included) reuses it, the Program navn
                # kept as printed in the header
                ovelse = by_navn.get(first.casefold())
                if ovelse is None:
                    ovelse = {'navn': first, 'classes': []}
                    by_navn[first.casefold()] = ovelse
                    ovelser.append(ovelse)
                if second is not None:
                    # a bare class label follows the section's
                    # column header — it opens the first class
                    current = {'klasse': second, 'rows': []}
                    ovelse['classes'].append(current)
                    skip_idx = skip
                else:
                    current = None
            else:  # 'klasse': the title labels a class of the øvelse
                km_ctx = None
                current = {'klasse': first, 'rows': []}
                ovelse['classes'].append(current)
            lag = None
            finale_pending = None
            pending_wrap = None
            continue
        klasse = _PLAINNO_KLASSE.match(line)
        if klasse:
            if finale_pending is not None:
                # the two-line finale header's table: this Klasse
                # line opens the finale entry instead of a class
                finale_class = _plainno_klasse_name(klasse.group(1))
                finale_entry = {
                    'klasse': finale_class,
                    'rounds': [{'navn': finale_pending, 'rows': []}],
                }
                finale_overlay.append(finale_entry)
                finale_pending = None
                skipping = True
                current = lag = None
                km_ctx = None
                pending_wrap = None
                continue
            klasse_name = _plainno_klasse_name(klasse.group(1))
            if km_ctx is not None:
                scope, navn = km_ctx
                current = _champ_entry(champs[scope]['sections'], navn,
                                       klasse_name, 'rows')
            else:
                current = {'klasse': klasse_name, 'rows': []}
                ovelse['classes'].append(current)
            lag = None
            pending_wrap = None
            continue
        lag_header = _PLAINNO_LAG.match(line)
        if lag_header:
            current = None
            km_ctx = None
            finale_pending = None
            lag = {'klasse': _plainno_klasse_name(lag_header.group(1)),
                   'ovelse': None}
            pending_wrap = None
            continue
        if _plainno_bare_columns(line):
            # an anonymous table (a pokal re-list) starts here; its
            # rows must not land in the previous Klasse section
            current = lag = None
            km_ctx = None
            finale_pending = None
            pending_wrap = None
            continue
        if lag is not None:
            _parse_plain_no_lag_line(line, lag, lag_ovelser, program)
            continue
        if current is None:
            continue
        row = _parse_plain_no_row(line)
        if row is None:
            row = _plainno_status_line(line)
        if row is not None:
            if (pending_wrap and not row.get('club')
                    and _looks_like_club((row.get('name') or '').split())):
                # the row line printed only the club — the name wraps
                # around it ('Hannah Elisabeth Tombre' / '3 Tromsø PK …
                # Bronse' / 'Christensen'); the region becomes the
                # club and the fragments become the name
                row['club'] = row['name']
                nxt = lines[idx + 1].strip() if idx + 1 < len(lines) else ''
                if _plainno_fragment(nxt):
                    row['name'] = f'{pending_wrap} {nxt}'
                    skip_idx = idx + 1  # the post-half is consumed
                else:
                    row['name'] = pending_wrap
            current['rows'].append(row)
            pending_wrap = None
        elif _plainno_fragment(line):
            pending_wrap = line
    _stamp_plainno_finale_medals(ovelser + lag_ovelser, finale_medals)
    # a class whose rows all failed the row grammar (a pokal re-list
    # print) renders nothing — drop it with the same rule that
    # drops øvelser without classes
    live = []
    for o in ovelser:
        classes = [c for c in o['classes']
                   if c.get('rows') or c.get('teams')]
        if classes:
            live.append({'navn': o['navn'], 'classes': classes})
    detail['ovelser'] = live + lag_ovelser
    finale_overlay = [e for e in finale_overlay
                      if any(rd['rows'] for rd in e['rounds'])]
    if finale_overlay:
        detail['finale'] = finale_overlay
    for key, champ in champs.items():
        if champ['sections'] or champ['lag']:
            detail[key] = {
                k: v for k, v in champ.items() if v
            }
    return detail


def _plainno_enumeration(tokens, i):
    """True when tokens[i] starts a '1 2 3 …' series enumeration."""
    expect = 1
    seen = 0
    for token in tokens[i:]:
        if not token.isdigit() or int(token) != expect:
            break
        expect += 1
        seen += 1
    return seen >= 2


def _plainno_klasse_name(rest):
    """Cut a Klasse-line's tail down to the class name."""
    # the old print puts the øvelse after a dash: 'Klasse C - <øvelse>'
    dash = re.match(r'^(.+?)\s+-\s+.+$', rest)
    if dash:
        return dash.group(1).strip()
    tokens = rest.split()
    cut = len(tokens)
    for i, token in enumerate(tokens):
        if token == 'Klubb' or _plainno_enumeration(tokens, i):
            cut = i
            break
    name = tokens[:cut]
    while name and (name[-1] in _PLAINNO_COL_TAIL
                    or not any(c.isalnum() for c in name[-1])):
        # a stranded column word ('Klasse Åpen Sum') or a decoration
        # token ('Finaleskyting klasse Åpen ______________')
        name.pop()
    return ' '.join(name).rstrip(':')


def _plainno_bare_columns(line):
    """True for a bare column header ('1 2 3 (*) Sum') — a table no
    Klasse line names, so row attachment stops until the next one."""
    tokens = line.split()
    if (len(tokens) < 3 or not tokens[0].isdigit()
            or int(tokens[0]) != 1):
        return False
    i = 0
    expect = 1
    while i < len(tokens) and tokens[i].isdigit():
        if int(tokens[i]) != expect:
            return False
        i += 1
        expect += 1
    return all(_PLAINNO_COLWORD.match(t) for t in tokens[i:])


_PLAINNO_WRAP_JUNK = re.compile(
    r'^(Ny norsk rekord|Stevne|Stevneleder|Arrang\w*|Program|Klasse |'
    r'Lagskyting |Final|Sted|Dato|Premiering|Max|Oppnåelig|Antall|'
    r'Elektronikk|Stevnenummer)', re.IGNORECASE)


def _plainno_fragment(line):
    """A wordy non-row line: candidate half of a wrapped name. Rows
    and headers all carry digits or the junk prefixes; a name half
    printed around its row line never does."""
    if not line or _PLAINNO_WRAP_JUNK.match(line):
        return False
    if any(ch.isdigit() for ch in line):
        return False
    return any(ch.isalpha() for ch in line)


# multi-section files title each section with a prose line; these
# never name a section
_PLAINNO_TITLE_JUNK = re.compile(
    r'^(Ny norsk rekord|Stevne|Stevneleder|Arrang\w*|Program|Klasse |'
    r'Lagskyting |Final|Premiering|Sted|Dato|Elektronikk|'
    r'Stevnenummer|Max|Oppnåelig|Antall)', re.IGNORECASE)
_PLAINNO_CHAMP_TITLE = re.compile(
    r'^(Kretsmesterskap|Distriktsmesterskap)\s+(.+?)\s*$', re.IGNORECASE)
_PLAINNO_SLASH_CELL = re.compile(r'^\d+/\d+$')
_PLAINNO_DECIMAL = re.compile(r'^\d+[.,]\d+$')
_PLAINNO_COLHDR_WORDS = frozenset(
    ('navn', 'klubb', 'øvelse', 'kl', 'nr', 'plass', 'plassering',
     'resultat', 'serie', 'sum', 'premie', 'medalje'))


def _plainno_column_header(line):
    """True for a table's column-header line ('Navn Klubb Serie
    1 2 3 4 5 6 Sum (*)', 'navn klubb resultat sum', 'Nr: Navn:
    Klubb: Øvelse: Kl: 1.s 2.s …') — column words, series
    enumerations and decorations only, never a title or a name
    half."""
    tokens = line.split()
    if not tokens:
        return False
    for token in tokens:
        word = token.rstrip(':').lower()
        if not word:
            continue
        if (word in _PLAINNO_COLHDR_WORDS or word in ('(', ')', '*')
                or word.isdigit()
                or _PLAINNO_COLWORD.match(word)
                or re.match(r'^\d+\.s$', word)):
            continue
        return False
    return True


def _plainno_status_words(tokens):
    """True for a DNF/DNS/DSQ row printed without verifiable series —
    bare ('… Ørland SS DNF'), spaced ('… Vadsø SSK D N S',
    optionally with a trailing sum column of '0'), or leading
    ('DNS … 0 0 0 0 0 0 DNS 0')."""
    if not tokens:
        return False
    tail = tokens[:-1] if (len(tokens) >= 4 and tokens[-1] == '0') \
        else list(tokens)
    if tail[-1].upper() in ('DNF', 'DNS', 'DSQ'):
        return True
    if (len(tail) >= 3
            and [t.upper() for t in tail[-3:]] in (
                ['D', 'N', 'S'], ['D', 'N', 'F'])):
        return True
    return tokens[0].upper() in ('DNF', 'DNS', 'DSQ')


def _plainno_next(lines, i):
    """(index, line) of the next non-blank line after i, or
    (None, None) at the end of the text."""
    for j in range(i + 1, len(lines)):
        if lines[j].strip():
            return j, lines[j].strip()
    return None, None


def _plainno_section_title(lines, i):
    """Classify the line at lines[i] as a section title: the wordy
    line that names a table the next non-blank line opens ('Klasse'
    header or a column-header print).

    Returns ('km', scope, navn, None) for championship titles
    ('Kretsmesterskap <X>'), ('ovelse', navn, klasse, skip_idx) for
    a section of its own (klasse/skip_idx set when a bare class
    label follows the column header), ('klasse', navn, None, None)
    when the title itself labels a class of the current øvelse (the
    'Navn Klubb Serie' print names each class that way), or None.

    Rows never qualify — a section's last row also sits right before
    the next section's header, so series, slash cells, decimals,
    status tails, page footers and anything the row grammars parse
    are rejected outright; a wrapped name's post-half is excluded
    by the caller's skip marking (its row consumed it)."""
    line = lines[i].strip()
    if not line or _PLAINNO_TITLE_JUNK.match(line):
        return None
    if _plainno_column_header(line):
        return None
    tokens = line.split()
    if (',' in line or '-' in tokens
            or any(_PLAINNO_SLASH_CELL.match(t) for t in tokens)
            or any(_PLAINNO_DECIMAL.match(t) for t in tokens)):
        return None
    if sum(1 for t in tokens if t.isdigit()) >= 2:
        return None
    if _plainno_status_words(tokens):
        return None
    if all(_PLAINNO_FINALE_SO.match(t) or t.isdigit() for t in tokens):
        return None
    if re.search(r'\bSide \d+ av \d+$', line):
        return None
    if (_parse_plain_no_row(line) is not None
            or _plainno_status_line(line) is not None
            or _parse_plainno_finale_row(line) is not None):
        return None
    j, nxt = _plainno_next(lines, i)
    if nxt is None:
        return None
    klasse_line = _PLAINNO_KLASSE.match(nxt)
    column_header = _plainno_column_header(nxt)
    label = None
    label_idx = None
    if not klasse_line and not column_header:
        # a bare class label may sit between the title and its
        # column header ('25m finpistol' / 'B' / 'Navn Klubb …') —
        # the label is the section's first class
        if not _plainno_fragment(nxt):
            return None
        k, after = _plainno_next(lines, j)
        if after is None or not _plainno_column_header(after):
            return None
        label = _plainno_klasse_name(nxt)
        label_idx = j
        j, nxt = k, after
        column_header = True
    navn = line.rstrip(':').strip()
    champ = _PLAINNO_CHAMP_TITLE.match(navn)
    if champ:
        scope = 'km' if champ.group(1)[0].lower() == 'k' else 'dm'
        rest = re.sub(r'^i\s+', '', champ.group(2), flags=re.IGNORECASE)
        return ('km', scope, f'{scope.upper()}: {rest}', None)
    if klasse_line:
        return ('ovelse', navn, label, label_idx)
    # nxt is a column header: what prints after it decides whether
    # the title names a section of its own or a class of the
    # current øvelse
    k, after = _plainno_next(lines, j)
    if label is not None:
        return ('ovelse', navn, label, label_idx)
    if after is not None and _plainno_fragment(after):
        return ('ovelse', navn, _plainno_klasse_name(after), k)
    if after is not None and _PLAINNO_KLASSE.match(after):
        return ('ovelse', navn, None, None)
    return ('klasse', navn, None, None)


def _plainno_surname_first(token):
    """True for an all-uppercase alphabetic surname token (≥ 2
    letters) — the surname-first print the 2024+ championship files
    use ('HEMBRE Pål'). 'O.' is not all-alpha and stays as printed."""
    token = token.rstrip(',')
    return len(token) >= 2 and token.isalpha() and token.isupper()


def _flip_surname_first(name):
    """'HEMBRE Pål' → 'Pål Hembre' for the surname-first prints —
    the megalink precedent. A trailing comma on the surname token
    ('FJELLDAL, Lars Erik' → 'Lars Erik Fjelldal') is stripped
    first."""
    tokens = name.split()
    if not tokens or not _plainno_surname_first(tokens[0]):
        return name
    surname = _cap_surname(tokens[0].rstrip(','))
    given = tokens[1:]
    return ' '.join(given + [surname]) if given else surname


def _plainno_person(pos, region, medal=None):
    name, club = _split_name_club(region)
    if not name:
        return None
    row = {'pos': pos, 'name': _flip_surname_first(name)}
    if club:
        row['club'] = club
    if medal:
        row['medal'] = medal
    return row


def _parse_plain_no_row(line):
    """Parse one plain-NO person row; None for non-row lines.

    Keeps the 2021 comma-cell grammar (the working control) and adds
    the bare-cell grammar every later plain-NO product prints:
    '<pos> <name> <club> <N scores> <tail>', the tail carrying the
    sum, an ix (marked 'Nx'/'N*' or bare, before or after the sum),
    a premie (int, plusnum, or 'kr X,YY'), a medal, a 'Finale' marker,
    a DNF/DNS/DSQ status, or a Kirkenes premiegruppe letter.
    """
    match = _PLAINNO_ROW.match(line)
    if match:
        cells = [
            [int(score), int(inner)]
            for score, inner in re.findall(r'(\d+)\s+(\d+)x', match.group('cells'))
        ]
        name, club = _split_name_club(match.group('region').split())
        row = {'pos': int(match.group('pos'))}
        row['name'] = name
        if club:
            row['club'] = club
        row['series'] = cells
        row['ix'] = int(match.group('ix'))
        row['sum'] = int(match.group('sum'))
        return row
    return _parse_plain_no_bare_row(line)


def _parse_plain_no_bare_row(line):
    tokens = line.split()
    if len(tokens) < 3 or not tokens[0].isdigit():
        return None
    pos = int(tokens[0])
    rest = tokens[1:]
    medal = None
    if rest[-1] in _MEDALS:
        medal = rest[-1]
        rest = rest[:-1]
    status = _status_token(rest[-1]) if rest else None
    if status:
        rest = rest[:-1]
    finale = False
    if rest and rest[-1] == 'Finale':
        rest = rest[:-1]  # a finale-qualification marker, not data
        finale = True
    if not rest:
        return None
    start = next((i for i, t in enumerate(rest) if t.isdigit()), None)
    region = rest[:start] if start is not None else rest
    row = _plainno_person(pos, region, medal)
    if row is None:
        return None
    if finale:
        # the trailing 'Finale' word marks finale qualification — the
        # modal's Finale badge (viewer-fidelity ruling)
        row['finale'] = True
    parsed = _plainno_tail(rest[start:]) if start is not None else None
    if parsed is None:
        if not status:
            return None
        row['status'] = status  # a DNF row with a partial or absent tail
        return row
    premie, ix, total, cells = parsed
    row['series'] = cells
    if ix is not None:
        row['ix'] = ix
    row['sum'] = total
    if premie is not None:
        row['premie'] = premie
    if status:
        row['status'] = status
    return row


def _plainno_series(cell_tokens, sum_token):
    """([[score, None], …], total) when every cell token is an
    integer and the cells sum to the printed total — the arithmetic
    that pins where a bare row's series ends."""
    if not cell_tokens or not sum_token.isdigit():
        return None
    values = []
    for token in cell_tokens:
        if not token.isdigit():
            return None
        values.append(int(token))
    total = int(sum_token)
    if sum(values) != total:
        return None
    return [[v, None] for v in values], total


def _plainno_tail(tail):
    """Split a bare row's numeric tail into (premie, ix, sum, cells).

    Prize decorations that cannot be confused with series cells are
    stripped first: a plusnum ('949+320', or spaced out as '432 +
    220' in the 2024 NM prints — either way it stores its int sum),
    a 'kr 30,00' pair (stores its kr amount), or a single
    premiegruppe letter (dropped — it is not a prize value). What
    remains is
    '<cells> <Nx|N*> <sum> [<premie int>]' (2021 and NM prints put
    the marked ix before the sum), '<cells> <sum> <Nx>' (AlphaReg
    puts it after), or all integers with one to three tail values —
    sum, bare ix, int premie — where the arithmetic picks the split.
    A bare int directly after the sum is the ix, never a premie: the
    ix-less rows that also print a premie carry it in a plusnum or
    'kr' form.
    """
    rest = list(tail)
    premie = None
    while rest:
        last = rest[-1]
        plus = _PLAINNO_PLUSNUM.match(last)
        if plus:
            premie = int(plus.group(1)) + int(plus.group(2))
            rest.pop()
            continue
        if (len(rest) >= 3 and rest[-2] == '+'
                and rest[-3].isdigit() and last.isdigit()):
            # the 2024 NM prints space the plusnum out ('432 + 220')
            premie = int(rest[-3]) + int(last)
            del rest[-3:]
            continue
        if len(last) == 1 and last.isalpha() and last not in 'xX':
            rest.pop()  # a Kirkenes premiegruppe letter
            continue
        if (len(rest) >= 2 and rest[-2] == 'kr'
                and _PLAINNO_MONEY.match(last)):
            premie = int(_PLAINNO_MONEY.match(last).group(1))
            del rest[-2:]
            continue
        break
    marked = [i for i, t in enumerate(rest) if _PLAINNO_IX.match(t)]
    if len(marked) > 1:
        return None
    if marked:
        mi = marked[0]
        ix = int(_PLAINNO_IX.match(rest[mi]).group(1))
        # marked ix before the sum: '<cells> 12x 564 [<premie int>]'
        if mi + 1 < len(rest):
            series = _plainno_series(rest[:mi], rest[mi + 1])
            if series is not None:
                cells, total = series
                after = rest[mi + 2:]
                if not after:
                    return premie, ix, total, cells
                if (len(after) == 1 and after[0].isdigit()
                        and premie is None):
                    return int(after[0]), ix, total, cells
                return None
        # marked ix after the sum: '<cells> 506 7x [<premie int>]'
        if mi >= 2:
            series = _plainno_series(rest[:mi - 1], rest[mi - 1])
            if series is not None:
                cells, total = series
                after = rest[mi + 1:]
                if not after:
                    return premie, ix, total, cells
                if (len(after) == 1 and after[0].isdigit()
                        and premie is None):
                    return int(after[0]), ix, total, cells
        return None
    # all-bare tail: '<cells> <sum> [<ix>] [<premie int>]'
    for n_tail in (3, 2, 1):
        if len(rest) < n_tail + 1:
            continue
        if not all(t.isdigit() for t in rest[len(rest) - n_tail + 1:]):
            continue
        series = _plainno_series(rest[:len(rest) - n_tail],
                                 rest[len(rest) - n_tail])
        if series is None:
            continue
        cells, total = series
        if n_tail == 3:
            return int(rest[-1]), int(rest[-2]), total, cells
        if n_tail == 2:
            return premie, int(rest[-1]), total, cells
        return premie, None, total, cells
    return None


def _plainno_status_line(line):
    """A pos-less 'NAME CLUB DNF/DNS' line — the 2024–25 prints
    close their class tables with them ('VIK Bjørn Harald Ørland
    Sportsskyttere DNS'), and the felt prints space the word out
    ('… Vadsø SSK D N S', with a trailing sum column of '0'). The
    region must be words only: the felt slash-cell prints also end
    rows with DNF, but their region carries the whole series and
    is not a name/club pair."""
    tokens = line.split()
    if len(tokens) < 2 or tokens[0].isdigit():
        return None
    if tokens[-1] == '0' and _plainno_status_words(tokens):
        # '… D N S 0' — the trailing sum column is not part of
        # the region
        tokens = tokens[:-1]
    status = _status_token(tokens[-1])
    if status is None and len(tokens) >= 3:
        spaced = [t.upper() for t in tokens[-3:]]
        if spaced in (['D', 'N', 'S'], ['D', 'N', 'F']):
            status = 'DNS' if spaced[-1] == 'S' else 'DNF'
            tokens = tokens[:-3] + [status]
    if status is None:
        return None
    if any(ch.isdigit() for tok in tokens[:-1] for ch in tok):
        return None
    name, club = _split_name_club(tokens[:-1])
    if not name:
        return None
    row = {'name': _flip_surname_first(name)}
    if club:
        row['club'] = club
    row['status'] = status
    return row


def _parse_plainno_finale_row(line):
    """Parse one plain-NO finale row → {name, club, series?, sum,
    medal?} (None for non-row lines).

    The finale sections ('Finaleskyting klasse Åpen' / 'Finaleserie
    klasse Junior Sum') print the official NM medals (owner ruling):
    '<pos> <name> <club> <series…> <sum> [<so>] [<medal>]', and close
    with finale participants who did not start ('<pos> <name> <club>
    DNS'). Names are given-first in 2023/2024, surname-first in 2025
    (flipped per the megalink rule). The '(so)' marker prints
    standalone in 2024 ('20 (so) Gull'), fused into a series digit
    in 2023 ('3(so)', which counts toward the sum), and on its own
    line in 2025 — extraction splits the pos and the marker off, and
    the row's own digits then cannot sum to the printed total; those
    rows keep their sum but omit the series (a series that cannot
    verify is not shown incomplete — the arithmetic-guard house
    rule, never a guess). The Finpistol prints space the series as
    '3 - 2 - 2' dashes. Orphan lines ('2', '(so)') and column headers
    ('1 2 3 4 5 6 7 8 9 10 Sum') parse as non-rows.
    """
    tokens = line.split()
    if len(tokens) < 4 or not tokens[0].isdigit():
        return None
    medal = None
    if tokens[-1] in _MEDALS:
        medal = tokens[-1]
        tokens = tokens[:-1]
    status = _status_token(tokens[-1]) if len(tokens) > 2 else None
    if status is not None:
        # a finale participant who did not start — the overlay keeps
        # the person, without series or sum
        name, club = _split_name_club(tokens[1:-1])
        if not name:
            return None
        row = {'name': _flip_surname_first(name)}
        if club:
            row['club'] = club
        row['status'] = status
        return row
    while tokens and _PLAINNO_FINALE_SO.match(tokens[-1]):
        tokens = tokens[:-1]  # a standalone '(so)' after the sum (2024)
    if len(tokens) < 3 or not tokens[-1].isdigit():
        return None
    sum_val = int(tokens[-1])
    body = tokens[1:-1]
    # the name/club region ends at the first series digit — pure or
    # fused with '(so)' ('3(so)' carries a digit but is not a clean
    # int, so it must count as the region's end too when it leads)
    start = next((i for i, t in enumerate(body)
                  if t.isdigit() or _PLAINNO_FINALE_SO_FUSED.match(t)),
                 None)
    if start is None or start < 1:
        return None
    values = []
    for t in body[start:]:
        if t == '-':
            continue  # the Finpistol dash-separated series
        fused = _PLAINNO_FINALE_SO_FUSED.match(t)
        if fused:
            values.append(int(fused.group(1)))
        elif t.isdigit():
            values.append(int(t))
        else:
            return None  # junk in the series region — not a row
    name, club = _split_name_club(body[:start])
    if not name:
        return None
    row = {'name': _flip_surname_first(name)}
    if club:
        row['club'] = club
    if sum(values) == sum_val:
        row['series'] = [[v, None] for v in values]
    row['sum'] = sum_val
    if medal:
        row['medal'] = medal
    return row


def _stamp_plainno_finale_medals(ovelser, finale_medals):
    """Stamp silhuett-NM finale medals on matching qualification rows.

    The finale's printed Gull/Sølv/Bronse are the official NM medals —
    they override the qualification pos ranking. Each medal is matched
    to a qualification row by normalized name + club (with a prefix
    fallback for name variants), the leon Medaljematch stamping
    pattern. Non-medalist
    top-3 rows (qualification pos 1/2/3 without a finale medal) get
    ``medal: False`` to suppress pos-based medal derivation in
    ``_person_podium`` — otherwise a pos-2 row would derive Sølv and
    duplicate the finale's actual Sølv.
    """
    for medal_class, m_name, m_club, medal in finale_medals:
        for o in ovelser:
            for c in o.get('classes', []):
                if c.get('klasse') != medal_class:
                    continue
                row = _match_plainno_medal_row(m_name, m_club,
                                               c.get('rows', []))
                if row is not None:
                    row['medal'] = medal
    # suppress pos-based medals for non-finale-medalist top-3 rows of
    # any class that received at least one finale medal
    stamped_classes = {m[0] for m in finale_medals}
    for o in ovelser:
        for c in o.get('classes', []):
            if c.get('klasse') not in stamped_classes:
                continue
            rows = c.get('rows', [])
            if not any(r.get('medal') in _MEDALS for r in rows):
                continue
            for r in rows:
                if (r.get('pos') in (1, 2, 3)
                        and r.get('medal') not in _MEDALS):
                    r['medal'] = False


def _ascii_fold(s):
    """Fold Scandinavian characters to their ascii base for name
    matching: 'Schüller' → 'Schuller', 'Østli' → 'Ostli'. NFKD
    decomposes combined characters, and the non-ascii combining marks
    are dropped."""
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore') \
        .decode('ascii')


def _match_plainno_medal_row(medal_name, medal_club, rows):
    """Find the qualification row matching a finale medalist.

    Exact normalized name+club first, then a prefix fallback (the
    finale may print a name variant). Club matching is
    case-insensitive with trailing dots stripped ('Bærum Pk' ==
    'Bærum PK'). Mirrors the leon finale-medal matcher for the first
    two passes.

    The Finpistol finale sections print long-form club names
    ('Sola Pistolklubb') where the qualification table prints the
    abbreviation ('Sola Pk'), and occasionally diverge on a character
    ('Schüller' vs 'Schuller'). Two name-only fallback passes handle
    these: exact name (ignoring club) with ascii-folding of
    Scandinavian characters, then a prefix name match with the same
    folding. Both are scoped to the class's rows, so same-name
    different-person collisions are not a practical risk.
    """
    norm_m_name = medal_name.lower()
    norm_m_club = (medal_club or '').lower().rstrip('.')
    for r in rows:
        if (r.get('name', '').lower() == norm_m_name
                and r.get('club', '').lower().rstrip('.') == norm_m_club):
            return r
    for r in rows:
        r_name = r.get('name', '').lower()
        r_club = r.get('club', '').lower().rstrip('.')
        if (r_club == norm_m_club
                and (r_name.startswith(norm_m_name)
                     or norm_m_name.startswith(r_name))):
            return r
    fold_m_name = _ascii_fold(norm_m_name)
    for r in rows:
        if _ascii_fold(r.get('name', '').lower()) == fold_m_name:
            return r
    for r in rows:
        r_name = _ascii_fold(r.get('name', '').lower())
        if (r_name.startswith(fold_m_name)
                or fold_m_name.startswith(r_name)):
            return r
    return None


def _plainno_lag_medal(token):
    """'Gull'/'Gullplakett' → 'Gull' (2025 drops the plakett)."""
    if token in _MEDALS:
        return token
    if token.endswith('plakett') and token[:-len('plakett')] in _MEDALS:
        return token[:-len('plakett')]
    return None


def _plainno_dash_total(tokens):
    """(sum, ix, tokens_consumed) for a lag total at the tail —
    fused ('1707-40x') or with the dash's space kept ('1504- 7x')."""
    if not tokens:
        return None
    fused = _PLAINNO_DASH_TOTAL.match(tokens[-1])
    if fused:
        return int(fused.group(1)), int(fused.group(2)), 1
    if (len(tokens) >= 2 and tokens[-2].endswith('-')
            and _PLAINNO_IX.match(tokens[-1])):
        return (int(tokens[-2].rstrip('-')),
                int(_PLAINNO_IX.match(tokens[-1]).group(1)), 2)
    return None


def _plainno_lag_entry(lag, lag_ovelser, program):
    """The lag section's class dict, creating the 'Lag: <program>
    <klasse>' øvelse on the first line that attaches — sections
    whose team lines match nothing (the AlphaReg team print) never
    create one."""
    if lag['ovelse'] is None:
        lag['ovelse'] = {
            'navn': f'Lag: {program} {lag["klasse"]}',
            'classes': [{'klasse': lag['klasse'], 'teams': []}],
        }
        lag_ovelser.append(lag['ovelse'])
    return lag['ovelse']['classes'][0]


def _parse_plain_no_lag_line(line, lag, lag_ovelser, program):
    """Parse one 'Lagskyting' section line.

    Teams print '<pos> <club> <sum>-<ix>x [Gull|Sølv|Bronse]plakett'
    or, when they did not finish, '<pos> <club> DNF' / '<club> DNS'
    (2025 forms). Members print surname-first with their own dash
    total ('HOVD Lasse 560- 9x'), with a DNF of their own, or as
    bare names under a DNS team. A member-status line and a pos-less
    DNS team line look alike; the surname-first token tells them
    apart ('MELKILD Olav DNF' vs 'Hafrsfjord PK 2 DNS').
    """
    tokens = line.split()
    if len(tokens) < 2:
        return
    medal = _plainno_lag_medal(tokens[-1])
    head = tokens[:-1] if medal else list(tokens)
    status = _status_token(head[-1]) if len(head) > 1 else None
    if status:
        head = head[:-1]
    if not head:
        return
    if head[0].isdigit():
        pos = int(head[0])
        team_tokens = head[1:]
        total = _plainno_dash_total(team_tokens)
        if total is not None:
            team_tokens = team_tokens[:len(team_tokens) - total[2]]
        if team_tokens and (total is not None or status):
            team = {'pos': pos, 'team': ' '.join(team_tokens)}
            if total is not None:
                team['sum'], team['ix'] = total[0], total[1]
            if medal:
                team['medal'] = medal
            if status:
                team['status'] = status
            team['members'] = []
            _plainno_lag_entry(
                lag, lag_ovelser, program)['teams'].append(team)
        return
    if status and not _plainno_surname_first(head[0]):
        # a pos-less team line: '<club> DNS'
        team = {'team': ' '.join(head), 'status': status, 'members': []}
        _plainno_lag_entry(lag, lag_ovelser, program)['teams'].append(team)
        return
    # member sublines carry a dash total or a status; anything else
    # is a member only as a bare name under a DNS/DNF team
    total = _plainno_dash_total(head)
    if total is None and status is None:
        if lag['ovelse'] is None:
            return
        teams = lag['ovelse']['classes'][0]['teams']
        if (not teams or not teams[-1].get('status')
                or any(t.isdigit() for t in head)):
            return
    if lag['ovelse'] is None:
        return
    name_tokens = head[:len(head) - total[2]] if total is not None else head
    if not name_tokens:
        return
    member = {'name': _flip_surname_first(' '.join(name_tokens))}
    if total is not None:
        member['sum'], member['ix'] = total[0], total[1]
    if status:
        member['status'] = status
    lag['ovelse']['classes'][0]['teams'][-1]['members'].append(member)


# 'Aron S. Drammen' (Aron Skytterklubb, Drammen) — a medial single
# initial between two words marks an abbreviated club
_SINGLE_INITIAL = re.compile(r'^[A-ZÆØÅ]\.$')


def _is_dotted_club_abbr(token):
    """True for abbreviated club words ('Sp.Sk.', 'Komm.Tj.M.',
    'Pres.Sk') — dot-separated alphabetic segments, at least two,
    one of them multi-letter. Single initials ('J.') are names."""
    if '.' not in token:
        return False
    segments = token.rstrip('.').split('.')
    return (len(segments) >= 2 and all(segments)
            and any(len(s) >= 2 for s in segments)
            and all(s.isalpha() for s in segments))


def _split_name_club(tokens):
    """Split a row's pre-series region into (name, club).

    The club is found in one of four ways, strongest marker first:
    a 'Norske Offiserers Pistolklubb' branch token ('NOP-Bergen',
    'NOP Voss'), a dot-separated abbreviation word ('Farris
    Sp.Sk.', 'Oslo Komm.Tj.M. SKL' — the club starts one word
    before it), a suffix word (…klubb, …lag, PK, SKL — with
    multi-word place parts like 'Horten og Omegn' and 'Nedre
    Eiker' absorbed, and a ', City' tail's comma on the ending
    token tested stripped), or a medial single initial between two words
    ('Aron S. Drammen'). The split only has to be reasonable: the
    person matcher joins rows against the API results and
    canonicalizes both fields there, so unmatched rows are the
    only consumers of this heuristic.
    """
    if not tokens:
        return '', None
    for i, tok in enumerate(tokens):
        if tok == 'NOP' or tok.startswith('NOP-'):
            name = ' '.join(tokens[:i])
            if name:
                return name, ' '.join(tokens[i:])
            break
    # the abbreviated club word must beat the suffix anchor below —
    # 'SKL' is an acronym, and 'Oslo Komm.Tj.M. SKL' would otherwise
    # split mid-club
    for i, tok in enumerate(tokens):
        if _is_dotted_club_abbr(tok):
            start = i - 1
            if start >= 1:
                return ' '.join(tokens[:start]), ' '.join(tokens[start:])
            break
    for i in range(len(tokens) - 1, -1, -1):
        # a ', City' club tail leaves its comma on the ending token
        # ('Skytterklubb,') — test the token stripped; the club keeps
        # the printed comma form
        low = tokens[i].lower().rstrip(',')
        if low.endswith(_CLUB_ENDINGS) or low in _CLUB_ACRONYMS:
            start = max(0, i - 1)
            while start >= 2 and tokens[start - 1].lower() in ('og', '&'):
                start -= 2
            while (start >= 1
                   and tokens[start - 1].lower() in _CLUB_PLACE_PREFIXES):
                start -= 1
            name = ' '.join(tokens[:start])
            if name:
                return name, ' '.join(tokens[start:])
            break
    if (len(tokens) >= 4
            and _SINGLE_INITIAL.fullmatch(tokens[-2])
            and tokens[-1][0].isupper()
            and tokens[-3][0].isupper()):
        return ' '.join(tokens[:-3]), ' '.join(tokens[-3:])
    return ' '.join(tokens), None


def _cap_surname(token):
    """Capitalize a flipped surname per hyphen segment:
    'Berven-Hanssen'/'BERVEN-HANSSEN' → 'Berven-Hanssen'
    (str.capitalize would lowercase everything after the hyphen)."""
    return '-'.join(part.capitalize() for part in token.split('-'))


def _looks_like_club(tokens):
    """True when the tokens carry a club marker — the suffix words,
    acronyms, dotted abbreviations, and NOP branches that
    _split_name_club anchors its split on."""
    for tok in tokens:
        low = tok.lower().rstrip(',')
        if low.endswith(_CLUB_ENDINGS) or low in _CLUB_ACRONYMS:
            return True
        if tok == 'NOP' or tok.startswith('NOP-'):
            return True
        if _is_dotted_club_abbr(tok):
            return True
    return False


def _parse_table_header(line):
    """Parse '<øvelse> :: Klasse <klasse> 1 2 … N iX Sum [cols]'.

    Returns (øvelse, klasse, n_series, trailing_cols) or None. The
    series enumeration always counts 1..N, which separates it from
    class names that contain digits (Åpen-2, V55, …).
    """
    match = _TABLE_HEADER.match(line)
    if not match:
        return None
    ovelse = match.group(1).strip()
    tokens = match.group(2).split()
    if 'iX' not in tokens:
        # NM-finals exports fuse the enumeration tail into one token
        # ('… 5 6 iXSum Premie'); normalize before the iX anchor
        tokens = [piece for tok in tokens
                  for piece in tok.replace('iXSum', 'iX Sum').split()]
    if 'iX' not in tokens:
        return None
    ix_at = tokens.index('iX')
    trailing_cols = tokens[ix_at:]
    head = tokens[:ix_at]
    n_series = 0
    expected = None
    while head:
        token = head[-1]
        if not token.isdigit():
            break
        if expected is None:
            expected = int(token)
        if expected < 1 or int(token) != expected:
            break
        head.pop()
        n_series += 1
        expected -= 1
    if n_series == 0 or expected != 0 or not head:
        return None
    return ovelse, ' '.join(head), n_series, trailing_cols


def _split_digit_run(token, k, remaining, max_val):
    """Split one fused digit run into exactly k series values.

    Every part must stay ≤ max_val and the parts must sum to
    `remaining` (the row total minus the cells already parsed). A
    unique split wins; zero or several candidates reject — a wrong
    split is never guessed at.
    """
    solutions = []

    def walk(pos, acc, acc_sum):
        if len(acc) == k:
            if pos == len(token) and acc_sum == remaining:
                solutions.append(list(acc))
            return
        if len(token) - pos < k - len(acc) or acc_sum >= remaining:
            return
        value = 0
        for end in range(pos + 1, len(token) + 1):
            value = value * 10 + int(token[end - 1])
            if value > max_val or value > remaining - acc_sum:
                break
            walk(end, acc + [value], acc_sum + value)

    walk(0, [], 0)
    return solutions[0] if len(solutions) == 1 else None


def _split_fixed_width(token, n, total):
    """Split a fixed-width fused digit run into n parts.

    The NM-finals lag blobs fuse because the printer emits
    constant-width columns; when the length divides evenly the split
    is the printed one, validated against the team total.
    """
    if len(token) % n:
        return None
    width = len(token) // n
    parts = [int(token[i * width:(i + 1) * width]) for i in range(n)]
    return parts if sum(parts) == total else None


def _series_cells_and_region(rest, n_series, total):
    """Slice the series cells and the name/club region from a row
    tail; ix and sum are still in `rest`.

    Standard shape first: exactly n_series series tokens before
    them. Returns (cells, region) or (None, None).
    """
    if len(rest) >= n_series + 3:
        series_toks = rest[len(rest) - n_series - 2: len(rest) - 2]
        if all(_SERIES_CELL.match(t) for t in series_toks):
            cells = []
            for token in series_toks:
                match = _SERIES_CELL.match(token)
                cells.append([int(match.group(1)),
                              int(match.group(2)) if match.group(2) else None])
            return cells, rest[:len(rest) - n_series - 2]
    return _fused_series_and_region(rest, n_series, total)


def _fused_series_and_region(rest, n_series, total):
    """Fallback for rows whose series digits fused into one token.

    NM-finals exports print two series values as one digit run
    ('95 94 92 97 99100' = … 99|100), leaving the tail one token
    short. The series region is the maximal run of series-shaped
    tokens immediately left of ix; when it is short, exactly one
    over-long digit run (≥4 digits — series values are at most
    three) must split into the missing values, arithmetically
    validated: every part ≤ 100 and the whole series summing to the
    row total.
    """
    body = rest[:-2]
    end = len(body)
    while end > 0 and _SERIES_CELL.match(body[end - 1]):
        end -= 1
    series_toks = body[end:]
    region = body[:end]
    short = n_series - len(series_toks)
    if not region or not series_toks or short < 1:
        return None, None
    runs = [t for t in series_toks if t.isdigit() and len(t) >= 4]
    if len(runs) != 1:
        return None, None
    others = 0
    for token in series_toks:
        if token == runs[0]:
            continue
        match = _SERIES_CELL.match(token)
        if not match:
            return None, None
        others += int(match.group(1))
    parts = _split_digit_run(runs[0], short + 1, total - others, 100)
    if parts is None:
        return None, None
    cells = []
    for token in series_toks:
        if token == runs[0]:
            cells.extend([[part, None] for part in parts])
        else:
            match = _SERIES_CELL.match(token)
            cells.append([int(match.group(1)),
                          int(match.group(2)) if match.group(2) else None])
    return cells, region


def _parse_row_tail(tokens, n_series, has_oppr, with_premie):
    """Pop the known tail off a row; returns None when it does not fit.

    Returns (premie, oppr, ix, sum, series_cells, region_tokens,
    finale).

    Some inrX versions print an omsk column the header names 'Omsk' —
    or omits from the header entirely while rows still carry it — as a
    single letter, sometimes followed by a count ('A 4'), or as a BARE
    COUNT after the sum ('… iX Sum Omsk Premie'). Letters are
    tolerated wherever the header declared them or not; counts have no
    schema slot and are dropped.
    """
    rest = list(tokens)
    premie = None
    oppr = None
    if with_premie:
        match = _PREMIE_CELL.match(rest[-1])
        if not match:
            return None
        premie = int(match.group(1))
        rest.pop()
    finale = None
    if rest and _FINALE_CELL.fullmatch(rest[-1]):
        finale = float(rest[-1].replace(',', '.'))
        rest.pop()
    # A bare numeric omsk count after the sum shifts the whole tail:
    # without the pop the count reads as sum, the real sum as ix, and
    # the first series cell slides into the club ('… Pistolklubb
    # 6/0'). The tell is the would-be region ending in a slash-shaped
    # series token — names and clubs never do. Strictly slash-shaped:
    # _SERIES_CELL also matches bare digits, and a bare digit here is
    # the ordinary parse's own boundary, not this shape.
    if (len(rest) >= n_series + 4
            and rest[-1].isdigit() and rest[-2].isdigit()
            and _SERIES_PAIR.match(rest[-(n_series + 3)])):
        rest.pop()
    if len(rest[-1]) == 1 and rest[-1].isalpha():
        oppr = rest[-1]
        rest.pop()
    elif (rest[-1].isdigit() and len(rest) >= 2
          and len(rest[-2]) == 1 and rest[-2].isalpha()):
        # 'A 4 <premie>': the count rides between letter and prize
        rest.pop()
        oppr = rest[-1]
        rest.pop()
    elif has_oppr and not rest[-1].isdigit():
        oppr = rest[-1]
        rest.pop()
    # region (>=1 word) + series + ix + sum; the fused-series
    # fallback may run one token short of the standard count
    if len(rest) < n_series + 2:
        return None
    sum_tok, ix_tok = rest[-1], rest[-2]
    if not (sum_tok.isdigit() and ix_tok.isdigit()):
        return None
    cells, region = _series_cells_and_region(rest, n_series, int(sum_tok))
    if cells is None:
        return None
    return (premie, oppr, int(ix_tok), int(sum_tok), cells, region,
            finale)


# Trailing status tokens. inrX prints DNF/DNS bare; a disqualified
# shooter keeps their full result line and prints 'DSQ' — sometimes
# with the violated rule cited in parentheses ('DSQ(8.25.4.9)').
_STATUS_TOKEN = re.compile(r'^(DNF|DNS|DSQ(?:\([^)]*\))?)$')


def _status_token(token):
    """Normalized status for a trailing row token, else None."""
    if _STATUS_TOKEN.match(token):
        return 'DSQ' if token.startswith('DSQ') else token
    return None


def _strip_leading_medal(tokens):
    """Pop a leading medal word from a row's tokens.

    NM-finals exports print the word fused onto the name with no
    space ('BronseAileen'); the fused form only counts when the
    remainder continues with an uppercase letter, so a name like
    'Gullbrand' stays a name. Returns (medal_or_None, remaining).
    """
    if not tokens:
        return None, tokens
    first = tokens[0]
    if first in _MEDALS:
        return first, tokens[1:]
    for medal in _MEDALS:
        if (first.startswith(medal) and len(first) > len(medal)
                and first[len(medal)].isupper()):
            return medal, [first[len(medal):]] + list(tokens[1:])
    return None, tokens


def _parse_row(line, n_series, has_oppr, has_premie, allow_medal=False):
    """Parse one table row; returns None for lines that are not rows."""
    tokens = line.split()
    if len(tokens) < n_series + 3:
        return None
    row = {}
    if allow_medal:
        medal, tokens = _strip_leading_medal(tokens)
        if medal:
            row['medal'] = medal
    if tokens and tokens[0].isdigit():
        row['pos'] = int(tokens[0])
        tokens = tokens[1:]
    status = _status_token(tokens[-1])
    if status:
        row['status'] = status
        tokens = tokens[:-1]
    attempts = [True, False] if has_premie else [False]
    for with_premie in attempts:
        tail = _parse_row_tail(tokens, n_series, has_oppr, with_premie)
        if tail is not None:
            break
    if tail is None:
        return None
    premie, oppr, ix, total, cells, region, finale = tail
    name, club = _split_name_club(region)
    if not name:
        return None
    row['name'] = name
    if club:
        row['club'] = club
    row['series'] = cells
    row['ix'] = ix
    row['sum'] = total
    if oppr:
        row['oppr'] = oppr
    if premie is not None:
        row['premie'] = premie
    if finale is not None:
        row['finale'] = finale
    return row


def _parse_lag_line(line, n_series, entry):
    """Parse a Lag-table line: a member line or a team-totals line."""
    member = _LAG_MEMBER.match(line)
    if member:
        if not entry['teams']:
            return  # member line before any team row: skip, never crash
        entry['teams'][-1]['members'].append({
            'name': member.group('name').strip(),
            'klasse': member.group('klasse'),
            'ix': int(member.group('ix')),
            'sum': int(member.group('sum')),
        })
        return
    tokens = line.split()
    # A disqualified team prints a bare 'DSQ' after its totals and
    # loses its leading medal/position — strip the status first and
    # allow the headless team line only when one was found.
    status = _status_token(tokens[-1]) if len(tokens) > 1 else None
    if status:
        tokens = tokens[:-1]
    team = {}
    medal, tokens = _strip_leading_medal(tokens)
    if medal:
        team['medal'] = medal
    elif tokens and tokens[0].isdigit():
        team['pos'] = int(tokens[0])
        tokens = tokens[1:]
    elif not status:
        return
    if len(tokens) < 3 or not (tokens[-1].isdigit()
                                and tokens[-2].isdigit()):
        return
    need = n_series + 2
    if len(tokens) >= need + 1 and all(
            _SERIES_CELL.match(t) for t in tokens[-need:]):
        team['team'] = ' '.join(tokens[:-need])
        team['series'] = [
            [int(c.group(1)), int(c.group(2)) if c.group(2) else None]
            for c in (_SERIES_CELL.match(t) for t in tokens[-need:-2])
        ]
    elif (len(tokens) >= 4 and len(tokens[-3]) > n_series
          and tokens[-3].isdigit()):
        # NM-finals lag rows fuse every per-series team total into
        # one fixed-width digit run ('Gull Sola K 259261262271271285
        # 30 1609'); split arithmetically against the team total.
        parts = _split_fixed_width(tokens[-3], n_series, int(tokens[-1]))
        if parts is None:
            parts = _split_digit_run(tokens[-3], n_series,
                                     int(tokens[-1]), 999)
        if parts is None:
            return
        team['team'] = ' '.join(tokens[:-3])
        team['series'] = [[part, None] for part in parts]
    else:
        return
    team['ix'] = int(tokens[-2])
    team['sum'] = int(tokens[-1])
    team['members'] = []
    if status:
        team['status'] = status
    entry['teams'].append(team)


_DATOTID_STEVNE = re.compile(r'^Stevne:\s*(.+?)\s*Maks poengsum', re.MULTILINE)
_DATOTID_KLASSE = re.compile(r'^Klasse\s+(\S+)')
# Field keywords that terminate the øvelse navn after 'Stevne:' on
# lines where 'Maks poengsum' is absent (the first øvelse's Stevne
# line is often embedded in the club address block with only
# 'Startkontingent' on the same line).
_DATOTID_STEVNE_FIELD = re.compile(
    r'(?:^|\s+)(?:Maks poengsum|Startkontingent|Deltakere|Premieandel|'
    r'Til bestemann|Bane|Stevnenummer|Stevneleder|Hjemmeside|'
    r'Telefon|Epost|Postboks|Dato/tid|Kl\.|Arrangert)\b'
)

# Label words in a Klasse header: '1', '1-2', '1-' (wrapped first half).
_DATOTID_LABEL = re.compile(r'^\d+(-\d+)?-?$')
# Championship headers: 'Stevne: [navn] Dato/tid: … Mesterskap:
# [KM|DM] <region>' (standings) and '… Mesterskap lag: …' (teams).
_DATOTID_CHAMP = re.compile(r'Mesterskap(?: lag)?:')
# Footer junk lines the print interleaves mid-table: the source
# file path, the date + filename line, and the ISO-datetime +
# filename line.
_DATOTID_JUNK_LINE = re.compile(
    r'^file:///|^\d{1,2}\.\d{1,2}\.\d{4}\b.*\.HTML\b'
    r'|^\d{4}-\d{2}-\d{2}\b', re.IGNORECASE)
# A lag member's sum token: '(77)' / '(61),'.
_DATOTID_MEMBER_SUM = re.compile(r'^\((\d+)\),?$')
# A club tail token between the club-suffix word and the member
# cell: the parenthesized acronym in 'Hamar Sportsskytterklubb
# (hsk) 1'.
_DATOTID_CLUB_TAIL = re.compile(r'^\([A-Za-z.]+\),?$')
# A form-style øvelse header: the navn is absent, the poengsum value
# prints instead ('Stevne: 600 0,00'), and the navn wraps onto the
# adjacent spec lines.
_DATOTID_FORM_VALUE = re.compile(r'^Stevne:\s*[\d\s,.]+$')
# Spec-field keywords that terminate the navn on a wrapped øvelse
# spec line ('7G 25m hurtigpistol Maks Startkontingent: …' — 'Maks'
# and 'poengsum:' are separate words when the wrap splits the
# phrase).
_DATOTID_SPEC_KEYWORD = re.compile(
    r'^(?:Maks|poengsum|Startkontingent|Premieandel|Dato/tid|'
    r'Deltakere|bestemann|Stevnenummer|Stevneleder|Telefon|Epost|'
    r'Hjemmeside|Dommer|Stevne|Mesterskap|Klasse|Postboks)'
    r'(?::|$)|^Maks$'
)
# Anchor column labels whose x0s position the tail columns.
_DATOTID_ANCHORS = ('InnerX', 'Omsk', 'Sum', 'Oppr.', 'Mrk.', 'Premie')
# Tolerance for matching a row word to a header anchor column x0.
_DATOTID_COL_TOL = 8
# Name/club words sit at most two stacked lines (about 20pt) from
# their row; class headers and page headers are 30pt+ away.
_DATOTID_ROW_WINDOW = 25


def parse_datotid(pdf):
    """Parse the 'Dato/tid' generator family from word coordinates.

    Column geometry and series grammar are derived from each Klasse
    header's label words — including wrapped halves on adjacent
    all-numeric lines — rather than hardcoded x-bands.  This lets one
    parser cover every print of the family: portrait and landscape
    layouts, pair-subtotal and flat-series øvelser, inline and stacked
    name/club columns.  Rows are the digit-first lines that carry a
    value at the Sum-column anchor; names and clubs are the words
    between the pos column and the series region (inline on the row
    line or stacked beside it within ±25 pt); and the series values
    are the digit words in the series region minus the subtotal
    columns identified by the header's wider-span or named labels.

    Øvelse boundaries are detected from 'Stevne:' lines.  Three forms
    exist in the corpus: clean ('Stevne: <navn> Maks poengsum: …'),
    embedded in the club address block ('Stevne: <navn>
    Startkontingent: …' with Maks poengsum on the next line), and
    form-style ('Stevne: <number> 0,00' with no navn).  A Stevne line
    that carries a real navn (letters present) and 'Maks poengsum' is
    a full øvelse spec; one without 'Maks poengsum' is an address-block
    hint that refines the first øvelse's navn but does not itself start
    a new øvelse.  The form-style lines start new øvelser only when the
    current øvelse already has classes (they appear between øvelser).
    An øvelse created from a full-spec line but with zero classes
    (Deltakere: 0) is kept as its own empty øvelse — the next Stevne
    line starts a new øvelse, not a rename.
    """
    detail = {'generator': 'datotid'}
    texts = [page.extract_text() or '' for page in pdf.pages]
    stevne = _DATOTID_STEVNE.search('\n'.join(texts))
    if stevne:
        # the lazy navn group runs to the end of its line whenever
        # 'Maks poengsum' wraps onto the next line ('\s*' crosses the
        # newline) — cut the fallback navn at the first field keyword
        # like every other Stevne line, so a whole spec line ('1M
        # Militærfelt Dato/tid: … Deltakere: 70') never becomes the
        # øvelse navn
        fallback_navn = (_extract_datotid_navn(stevne.group(0))
                         or stevne.group(1).strip())
    else:
        fallback_navn = 'Ukjent'

    ovelser = []
    champs = {'km': {'sections': [], 'lag': []},
              'dm': {'sections': [], 'lag': []}}
    current_ovelse = None
    current_from_full_spec = False
    current_class = None
    current_hdr = None
    # championship context while a 'Mesterskap:'/'Mesterskap lag:'
    # Stevne line's tables flow: ('sections'|'lag', scope, navn) —
    # the navn is the øvelse being re-listed (the championship line
    # prints a code-only or no navn at all)
    champ_mode = None
    for pageno, page in enumerate(pdf.pages):
        words = page.extract_words(
            x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False
        )
        lines = {}
        for word in words:
            lines.setdefault(round(word['top'] / 3), []).append(word)
        lines_sorted = [sorted(lines[k], key=lambda w: w['x0'])
                        for k in sorted(lines)]
        number_lines = []  # {'top', 'pos', 'line', 'class', 'hdr'}
        taken = set()
        for i, line in enumerate(lines_sorted):
            joined = ' '.join(w['text'] for w in line)
            if _DATOTID_JUNK_LINE.match(joined):
                # footer junk interleaved mid-table — its words must
                # not stack onto the rows around it
                taken.update(id(w) for w in line)
                continue
            if 'Stevne:' in joined:
                champ = _DATOTID_CHAMP.search(joined)
                if champ and 'Maks poengsum' not in joined:
                    # championship standings ('Mesterskap:') or team
                    # ('Mesterskap lag:') header — the section's navn
                    # is the øvelse it re-lists
                    scope = None
                    m = re.search(r'Mesterskap(?: lag)?:\s*(KM|DM)\b',
                                  joined)
                    if m:
                        scope = m.group(1).lower()
                    else:
                        # the value wraps to the adjacent lines (the
                        # navn-less header's 'DM Østlandet-' prints on
                        # the line above) — a standalone scope word
                        # there decides; region-only values (no scope
                        # word anywhere) are KM prints
                        top = line[0]['top']
                        for j2 in range(max(0, i - 2),
                                       min(len(lines_sorted), i + 3)):
                            other = lines_sorted[j2]
                            if other is line or (
                                    abs(other[0]['top'] - top) > 15):
                                continue
                            m2 = re.search(
                                r'\b(KM|DM)\b',
                                ' '.join(w['text'] for w in other))
                            if m2:
                                scope = m2.group(1).lower()
                                break
                    if scope is None:
                        scope = 'km'
                    navn = (current_ovelse['navn']
                            if current_ovelse is not None
                            and current_ovelse['navn'] != 'Ukjent'
                            else (_extract_datotid_navn(joined)
                                  or 'Ukjent'))
                    champ_mode = (
                        'lag' if ' lag' in champ.group(0) else 'sections',
                        scope, navn)
                    current_class = None
                    current_hdr = None
                    taken.update(id(w) for w in line)
                    continue
                navn = _extract_datotid_navn(joined)
                if navn is None and _DATOTID_FORM_VALUE.match(joined):
                    # a form-style øvelse header ('Stevne: 600 0,00')
                    # carries its navn wrapped onto the adjacent spec
                    # lines ('7G 25m hurtigpistol Maks …' above, 'grov
                    # poengsum: …' below)
                    navn = _datotid_wrapped_navn(lines_sorted, i)
                has_maks = 'Maks poengsum' in joined
                champ_mode = None
                if current_ovelse is None:
                    current_ovelse = _datotid_ovelse(
                        navn or fallback_navn, ovelser)
                    current_from_full_spec = has_maks
                elif (current_ovelse['classes']
                        and navn is not None
                        and navn == current_ovelse['navn']):
                    # Footer repeat of the same øvelse — don't split.
                    pass
                elif current_ovelse['classes']:
                    # Previous øvelse has classes — boundary (different
                    # navn or form-style line with no navn).
                    current_ovelse = _datotid_ovelse(
                        navn or 'Ukjent', ovelser)
                    current_from_full_spec = has_maks
                    current_class = None
                    current_hdr = None
                elif not current_from_full_spec:
                    # Current øvelse from an address-block hint (no
                    # Maks poengsum) with no classes yet — refine navn.
                    if navn:
                        current_ovelse['navn'] = navn
                    current_from_full_spec = has_maks
                else:
                    # Current øvelse from a full-spec line but no
                    # classes (empty øvelse, e.g. Deltakere: 0) — new
                    # øvelse.
                    current_ovelse = _datotid_ovelse(
                        navn or 'Ukjent', ovelser)
                    current_from_full_spec = has_maks
                    current_class = None
                    current_hdr = None
                taken.update(id(w) for w in line)
                continue
            klasse = _DATOTID_KLASSE.match(joined)
            if klasse:
                hdr = _parse_datotid_header(lines_sorted, i)
                if hdr:
                    if current_ovelse is None:
                        current_ovelse = _datotid_ovelse(
                            fallback_navn, ovelser)
                        current_from_full_spec = False
                    if champ_mode is not None:
                        # the championship line's table: the class
                        # opens on the championship entry, not on the
                        # øvelse
                        kind, scope, navn = champ_mode
                        if kind == 'lag':
                            current_class = _champ_entry(
                                champs[scope]['lag'],
                                f'{scope.upper()} Lag: {navn}',
                                hdr['klasse'], 'teams')
                        else:
                            current_class = _champ_entry(
                                champs[scope]['sections'],
                                f'{scope.upper()}: {navn}',
                                hdr['klasse'], 'rows')
                        current_hdr = hdr
                        taken.update(id(w) for w in line)
                        continue
                    classes = current_ovelse['classes']
                    if classes and classes[-1]['klasse'] == hdr['klasse']:
                        current_class = classes[-1]
                    else:
                        current_class = {'klasse': hdr['klasse'],
                                         'rows': []}
                        classes.append(current_class)
                    current_hdr = hdr
                    taken.update(id(w) for w in line)
                    continue
            # Row line: first word is a digit (or a medal word in a
            # championship table), a class is current, and the line
            # carries a digit at the Sum-column anchor (this rejects
            # wrapped-label continuation lines, which never reach
            # Sum).
            first = line[0]
            first_medal = first['text'] in _MEDALS
            if ((first['text'].isdigit()
                 or (first_medal and champ_mode is not None))
                    and current_class is not None
                    and current_hdr is not None
                    and 'Sum' in current_hdr['anchors']):
                sumw = _datotid_col_word(
                    line, current_hdr['anchors']['Sum'])
                if sumw and sumw['text'].rstrip('*').isdigit():
                    number_lines.append({
                        'top': first['top'],
                        'pos': (int(first['text'])
                                if first['text'].isdigit() else None),
                        'medal': first['text'] if first_medal else None,
                        'line': line,
                        'class': current_class,
                        'hdr': current_hdr,
                        'rows_key': ('teams' if champ_mode is not None
                                     and champ_mode[0] == 'lag'
                                     else 'rows'),
                    })
                    taken.update(id(w) for w in line)
        if not number_lines:
            continue
        # Assign stacked name/club words (x0 below the row's own
        # series_start) to the nearest row within the row window.
        for word in words:
            if id(word) in taken:
                continue
            nearest = min(
                number_lines,
                key=lambda row: abs(word['top'] - row['top']),
            )
            if (abs(word['top'] - nearest['top']) <= _DATOTID_ROW_WINDOW
                    and word['x0'] < nearest['hdr']['series_start']):
                nearest.setdefault('stacked', []).append(word)
        for row in number_lines:
            if row['rows_key'] == 'teams':
                entry = _parse_datotid_team_row(row)
            else:
                entry = _parse_datotid_row(row)
            if entry:
                row['class'][row['rows_key']].append(entry)

    detail['ovelser'] = ovelser
    for key, champ in champs.items():
        if champ['sections'] or champ['lag']:
            detail[key] = {
                k: v for k, v in champ.items() if v
            }
    return detail


def _extract_datotid_navn(joined):
    """Extract the øvelse navn from a line containing 'Stevne:'.

    The navn is the text between 'Stevne:' and the next field keyword
    (Maks poengsum, Startkontingent, …).  Returns None for form-style
    lines that carry only the poengsum value ('Stevne: 600 0,00' — all
    digits, no letters) and for bare 'Stevne:' labels with nothing
    after them.
    """
    idx = joined.find('Stevne:')
    if idx < 0:
        return None
    rest = joined[idx + len('Stevne:'):].strip()
    fm = _DATOTID_STEVNE_FIELD.search(rest)
    if fm:
        rest = rest[:fm.start()].strip()
    if not rest or not any(c.isalpha() for c in rest):
        return None
    return rest


def _datotid_wrapped_navn(lines_sorted, i):
    """Extract the øvelse navn wrapped around a form-style header.

    A form-style øvelse header prints only the poengsum value after
    'Stevne:' ('Stevne: 600 0,00'); its navn wraps onto the adjacent
    spec lines — the head before the first field keyword on the line
    above ('7G 25m hurtigpistol Maks …'), the tail before the keyword
    on the line below ('grov poengsum: …').  Only spec lines carry a
    keyword; a table row or footer next to the header contributes
    nothing.  Returns None when no adjacent line is a spec line.
    """
    top = lines_sorted[i][0]['top']
    parts = []
    for j in (i - 1, i + 1):
        if not (0 <= j < len(lines_sorted)):
            continue
        other = sorted(lines_sorted[j], key=lambda w: w['x0'])
        if abs(other[0]['top'] - top) > 15:
            continue
        if not any(_DATOTID_SPEC_KEYWORD.match(w['text'])
                   for w in other):
            continue
        for w in other:
            if _DATOTID_SPEC_KEYWORD.match(w['text']):
                break
            parts.append((w['top'], w['x0'], w['text']))
    if not parts:
        return None
    text = ' '.join(p[2] for p in sorted(parts))
    return text if any(c.isalpha() for c in text) else None


def _datotid_ovelse(navn, ovelser):
    """Create a new øvelse dict and append it to the ovelser list."""
    ovelse = {'navn': navn, 'classes': []}
    ovelser.append(ovelse)
    return ovelse


def _datotid_col_word(words, x0):
    """Find the word on a line whose x0 is within tolerance of a
    header anchor column's x0."""
    return next(
        (w for w in words if abs(w['x0'] - x0) <= _DATOTID_COL_TOL),
        None,
    )


def _parse_datotid_header(lines_sorted, i):
    """Parse a Klasse header line into column geometry.

    Returns a dict with the class letter, the anchor column x0s
    (InnerX/Omsk/Sum/Oppr./Mrk./Premie), the series and subtotal
    column x0-keys (derived from the label words between the class
    letter and InnerX, merged across adjacent wrapped-half lines),
    and the series-region start x0.  Returns None when the header
    is missing InnerX or a class letter.
    """
    line = lines_sorted[i]
    innerx = next((w for w in line if w['text'] == 'InnerX'), None)
    if innerx is None:
        return None
    kls_w = next((w for w in line if w['text'] == 'Klasse'), None)
    if kls_w is None:
        return None
    klasse = None
    for w in line:
        if w is kls_w:
            continue
        if w['x0'] < innerx['x0'] and not w['text'].isdigit():
            klasse = w['text']
            break
    if klasse is None:
        return None
    anchors = {w['text']: w['x0'] for w in line
               if w['text'] in _DATOTID_ANCHORS}
    # Label words live between the class letter and InnerX.  On the
    # header line itself they may be complete ('1-2', '1-4') or split
    # across two wrapped halves on adjacent all-numeric lines ('1-'
    # above, '2' below).  Merge both sources by x0 bucket.
    lo = kls_w['x1']
    for w in line:
        if w['x0'] > kls_w['x1'] and w['x0'] < innerx['x0']:
            lo = w['x1']
            break
    hi = innerx['x0']
    label_words = [w for w in line if lo < w['x0'] < hi]
    top = line[0]['top']
    for j in range(max(0, i - 8), min(len(lines_sorted), i + 9)):
        other = lines_sorted[j]
        if other is line or len(other) < 2:
            continue
        if not all(_DATOTID_LABEL.fullmatch(w['text']) for w in other):
            continue
        if abs(other[0]['top'] - top) <= 14:
            label_words += [w for w in other if lo < w['x0'] < hi]
    by_x0 = {}
    for w in label_words:
        by_x0.setdefault(round(w['x0'] / 5), []).append(w)
    labels = []
    for key in sorted(by_x0):
        ws = sorted(by_x0[key], key=lambda w: (w['top'], w['x0']))
        text = ''.join(w['text'] for w in ws)
        labels.append((min(w['x0'] for w in ws), text))
    # Classify: a minimal-span pair ('1-2') or single number ('1') is
    # a series column; a wider-span range ('1-4') or named word
    # ('Press', 'Duell') is a subtotal column.
    spans = []
    for _, text in labels:
        m = re.match(r'^(\d+)-(\d+)$', text)
        if m:
            spans.append(int(m.group(2)) - int(m.group(1)) + 1)
    min_span = min(spans) if spans else None
    series_x0s, subtotal_x0s = [], []
    for x0, text in labels:
        m = re.match(r'^(\d+)-(\d+)$', text)
        if m:
            span = int(m.group(2)) - int(m.group(1)) + 1
            if min_span and span > min_span:
                subtotal_x0s.append(x0)
            else:
                series_x0s.append(x0)
        elif text.isdigit():
            series_x0s.append(x0)
        else:
            subtotal_x0s.append(x0)
    series_start = (min(series_x0s + subtotal_x0s)
                    if series_x0s or subtotal_x0s else anchors['InnerX'])
    return {
        'klasse': klasse,
        'anchors': anchors,
        'series_x0s': series_x0s,
        'subtotal_x0s': subtotal_x0s,
        'series_start': series_start,
    }


def _parse_datotid_row(row):
    """Parse a datotid result row from its line, stacked words, and
    the header geometry.  Returns an entry dict or None when required
    cells (InnerX, Sum, or a name) are missing — some rows genuinely
    miss cells and are dropped faithfully.
    """
    line = row['line']
    hdr = row['hdr']
    entry = {}
    if row.get('pos') is not None:
        entry['pos'] = row['pos']
    if row.get('medal'):
        # championship standings print the medal word in the pos
        # column ('Gull Sigbjørn Andersen …') — the pos is absent
        entry['medal'] = row['medal']
    # Series: digit words in [series_start, InnerX) minus the subtotal
    # columns identified by the header.
    sub_keys = {round(x / 5) for x in hdr['subtotal_x0s']}
    series = []
    for w in line:
        if not (hdr['series_start'] <= w['x0'] < hdr['anchors']['InnerX']):
            continue
        if round(w['x0'] / 5) in sub_keys:
            continue
        if w['text'].isdigit():
            series.append([int(w['text']), None])
    ixw = _datotid_col_word(line, hdr['anchors']['InnerX'])
    sumw = _datotid_col_word(line, hdr['anchors']['Sum'])
    if not (ixw and ixw['text'].isdigit()
            and sumw and sumw['text'].rstrip('*').isdigit()):
        return None
    entry['series'] = series
    entry['ix'] = int(ixw['text'])
    entry['sum'] = int(sumw['text'])
    # Name/club: words between the pos column and the series region.
    # Inline words come from the row line; stacked words come from
    # adjacent lines within ±25 pt.  When stacked words are present
    # and a club-suffix word is found, split into name and club
    # columns by x0 and join each with _join_stacked (sort by top);
    # otherwise feed all tokens through _split_name_club.
    pos_x1 = line[0]['x1']
    inline = [w for w in line
              if w['x0'] >= pos_x1 and w['x0'] < hdr['series_start']]
    stacked = row.get('stacked', [])
    all_nc = inline + stacked
    suffix_x0s = [w['x0'] for w in all_nc
                  if w['text'].lower().rstrip(',').endswith(_CLUB_ENDINGS)]
    if stacked and suffix_x0s:
        boundary = min(suffix_x0s)
        name = _join_stacked(
            [w for w in all_nc if w['x0'] < boundary])
        club = _join_stacked(
            [w for w in all_nc if w['x0'] >= boundary])
    else:
        tokens = [w['text'] for w in
                  sorted(all_nc, key=lambda w: (w['top'], w['x0']))]
        name, club = _split_name_club(tokens)
    if not name:
        return None
    entry['name'] = name
    if club:
        entry['club'] = club
    for col, field in (('Oppr.', 'oppr'), ('Mrk.', 'mrk')):
        if col in hdr['anchors']:
            w = _datotid_col_word(line, hdr['anchors'][col])
            if w and not w['text'].isdigit():
                entry[field] = w['text']
    if 'Premie' in hdr['anchors']:
        pw = _datotid_col_word(line, hdr['anchors']['Premie'])
        if pw and re.fullmatch(r'\d+\*?', pw['text']):
            entry['premie'] = int(pw['text'].rstrip('*'))
    return entry


def _parse_datotid_team_row(row):
    """Parse one championship lag team row.

    The team line prints the medal or team number in the pos column
    and the series cells with the totals; the club, the team number
    and the member list ('Name (sum), …') print in the region between
    — inline on the row, wrapped across the lines around it, or any
    mix of the two. The club cell and the member cell are separate
    table columns: the club is the pooled words left of the widest x0
    gap before the first member sum (a horizontally wrapping club
    keeps its column gap to the members), plus every lone digit word
    (the team number, wherever it prints); the rest is the member
    cell, each member ending in '(sum)'.
    """
    line = row['line']
    hdr = row['hdr']
    team = {}
    if row.get('medal'):
        team['medal'] = row['medal']
    if row.get('pos') is not None:
        team['pos'] = row['pos']
    sub_keys = {round(x / 5) for x in hdr['subtotal_x0s']}
    series = []
    for w in line:
        if not (hdr['series_start'] <= w['x0'] < hdr['anchors']['InnerX']):
            continue
        if round(w['x0'] / 5) in sub_keys:
            continue
        if w['text'].isdigit():
            series.append([int(w['text']), None])
    ixw = _datotid_col_word(line, hdr['anchors']['InnerX'])
    sumw = _datotid_col_word(line, hdr['anchors']['Sum'])
    if not (ixw and ixw['text'].isdigit()
            and sumw and sumw['text'].rstrip('*').isdigit()):
        return None
    team['series'] = series
    team['ix'] = int(ixw['text'])
    team['sum'] = int(sumw['text'])
    # pooled club/member words: the row line's own region plus the
    # stacked words within the row window (x0 below series_start)
    pos_x1 = line[0]['x1']
    pooled = [w for w in line
              if w['x0'] >= pos_x1 and w['x0'] < hdr['series_start']]
    pooled += row.get('stacked', [])
    if not pooled:
        return None
    anchors = [w for w in pooled if _DATOTID_MEMBER_SUM.match(w['text'])]
    if anchors:
        # the member cell starts at the leftmost member sum
        left = min(w['x0'] for w in anchors)
        pre = [w for w in pooled if w['x0'] <= left]
        # a club-suffix word (…klubb, …lag, PK) anchors the club cell:
        # the club runs up to the last one before the member cell,
        # plus digit and parenthesized-acronym tails (the team number,
        # '(hsk)'). A wide club wraps with an intra-club gap wider
        # than its gap to the member column, and a member name can
        # sit as wide a gap from its sum — so the widest-gap split is
        # only the fallback for clubs without a suffix word
        suffix_edge = None
        for w in pre:
            if _looks_like_club([w['text'].rstrip('.,')]):
                if suffix_edge is None or w['x0'] > suffix_edge:
                    suffix_edge = w['x0']
        if suffix_edge is not None:
            club_words = [w for w in pre if w['x0'] <= suffix_edge]
            member_words = [w for w in pooled if w['x0'] > left]
            for w in pre:
                if w['x0'] > suffix_edge:
                    if (w['text'].isdigit()
                            or _DATOTID_CLUB_TAIL.match(w['text'])):
                        club_words.append(w)
                    else:
                        member_words.append(w)
        else:
            x0s = sorted({round(w['x0']) for w in pre})
            if len(x0s) >= 2:
                gaps = [(x0s[i + 1] - x0s[i], x0s[i])
                        for i in range(len(x0s) - 1)]
                edge = max(gaps)[1]
            else:
                edge = x0s[0] if x0s else None
            if edge is not None:
                club_words = [w for w in pre if round(w['x0']) <= edge]
                member_words = [w for w in pooled
                                if round(w['x0']) > edge]
            else:
                club_words = []
                member_words = pooled
    else:
        # no member sums — the whole cell is the club (a team whose
        # member list the print omits)
        club_words = pooled
        member_words = []
    # the team number can print in the club band or in its own slot
    # left of the member column — a lone digit word is never part of
    # a member name, so it joins the club string
    number_words = [w for w in member_words if w['text'].isdigit()]
    if number_words:
        member_words = [w for w in member_words
                        if not w['text'].isdigit()]
        club_words += number_words
    team['team'] = _join_stacked(club_words)
    if not team['team']:
        return None
    team['members'] = _datotid_team_members(member_words)
    return team


def _datotid_team_members(words):
    """Member names with sums from a team's wrapped member cell.

    Each member ends in '(sum)'; a name wrapping around the team
    row fuses in top-sorted word order ('Knut Inge' above the row,
    'Kjesbu (61)' below → 'Knut Inge Kjesbu' 61). Words without a
    sum anchor (a member whose sum the print omits) are dropped —
    best-effort, per the team-grammar ceiling."""
    if not words:
        return []
    text = ' '.join(w['text'] for w in
                    sorted(words, key=lambda w: (w['top'], w['x0'])))
    members = []
    for m in re.finditer(r'([\wÅÆØåæø.-]+(?: [\wÅÆØåæø.-]+)*)\s*\((\d+)\)',
                         text):
        name = ' '.join(m.group(1).split())
        if name:
            members.append({'name': name, 'sum': int(m.group(2))})
    return members


def _join_stacked(words):
    """Join y-sorted stacked words; a trailing hyphen continues onto
    the next line ('Linda-' + 'Marie' -> 'Linda-Marie')."""
    text = ''
    for word in sorted(words, key=lambda w: w['top']):
        if not text:
            text = word['text']
        elif text.endswith('-'):
            text += word['text']
        else:
            text += ' ' + word['text']
    return text


_BLINKEN_OVELSE = re.compile(r'^(.+?) Max poeng\s*:\s*\d+\s*$')
_BLINKEN_CODE = re.compile(r'^\d+[A-Z]+\d*\s*-\s*')
_BLINKEN_KLASSE = re.compile(
    r'^Klasse (\S+) Klubb ((?:\d+ )+)X OS Total Mrk OR Premie\s*$'
)
_BLINKEN_CHAMP_OVELSE = re.compile(
    r'^\d+[A-Z]+\d*\s*-\s*(.+?) \((KM|DM)[^)]*\) Deltakere\s*:\s*(\d+)\s*$'
)
_BLINKEN_CHAMP_KLASSE = re.compile(
    r'^Klasse (\S+) Klubb ((?:\d+ )+)X OS Total Medalje\s*$'
)
_BLINKEN_LAG_OVELSE = re.compile(
    r'^Lag \d+[A-Z]+\d*\s*-\s*(.+?) \((KM|DM)[^)]*\)\s*$'
)
_BLINKEN_LAG_PLAIN = re.compile(r'^Lag \d+[A-Z]+\d*\s*-\s*\S')
_BLINKEN_LAG_KLASSE = re.compile(
    r'^Klasse (\S+) ((?:\d+ )+)X Total Mrk\s*$'
)
_BLINKEN_DELTAKERE = re.compile(r'^Deltakere\s*:\s*(\d+)\s*$')
_BLINKEN_VERSION = re.compile(r'Blinken \(V([\d.]+)')
_BLINKEN_LETTER = re.compile(r'[A-Z]')
_BLINKEN_MEDAL = {'G': 'Gull', 'S': 'Sølv', 'B': 'Bronse'}
_MEMBER_SUM = re.compile(r'^(.+)\((\d+)\)$')


def _split_lag_team_head(tokens):
    """Split a lag team line's head region into (team, member tokens).

    The team number rides the team name ('Tysnes SSK 1'): the team
    runs up to and including the last digits-only token before the
    first 'Name(sum)' member token. Without a digit boundary the
    member's first name is the word before that token — a heuristic,
    exactly like the row name/club split.
    """
    first = next(
        (i for i, t in enumerate(tokens) if _MEMBER_SUM.match(t)), None
    )
    if first is None:
        return ' '.join(tokens), []
    digits = [i for i in range(first) if tokens[i].isdigit()]
    cut = digits[-1] + 1 if digits else max(first - 1, 0)
    return ' '.join(tokens[:cut]), tokens[cut:]


def _accumulate_members(tokens, members, fragments):
    """Fold 'Name(sum)' tokens into members. Bare tokens are name
    fragments waiting for the sum token: lag member lists wrap
    across lines, so a member's name can arrive split. Returns the
    leftover fragments."""
    for token in tokens:
        m = _MEMBER_SUM.match(token)
        if m:
            fragments.append(m.group(1))
            members.append(
                {'name': ' '.join(fragments), 'sum': int(m.group(2))}
            )
            fragments = []
        else:
            fragments.append(token)
    return fragments


def _is_member_continuation(tokens):
    """A wrapped member-cell line: every token is a 'Name(sum)' or a
    digit-free word."""
    return bool(tokens) and all(
        _MEMBER_SUM.match(t) or not any(c.isdigit() for c in t)
        for t in tokens
    )


def _parse_blinken_lag_team(line, n_series):
    """Parse one lag team line: 'pos team members… series… X Total
    [G|S|B]'. The member list can wrap onto following lines, so the
    team returns with its pending name fragments. Returns
    (team, fragments) or None when the line is not a team row."""
    tokens = line.split()
    if not tokens:
        return None
    pos = None
    if tokens[0] == '-':
        tokens = tokens[1:]
    elif tokens[0].isdigit():
        pos = int(tokens[0])
        tokens = tokens[1:]
    else:
        return None
    medal = None
    if tokens and _BLINKEN_LETTER.fullmatch(tokens[-1]):
        medal = _BLINKEN_MEDAL.get(tokens.pop())
    if len(tokens) < n_series + 2:
        return None
    tail = tokens[-(n_series + 2):]
    if not all(t.isdigit() for t in tail):
        return None
    series = [int(t) for t in tail[:-2]]
    if sum(series) != int(tail[-1]):
        return None
    team = {}
    if pos is not None:
        team['pos'] = pos
    if medal:
        team['medal'] = medal
    team['team'], member_tokens = _split_lag_team_head(
        tokens[:-(n_series + 2)]
    )
    team['series'] = [[value, None] for value in series]
    team['ix'] = int(tail[-2])
    team['sum'] = int(tail[-1])
    team['members'] = []
    fragments = _accumulate_members(member_tokens, team['members'], [])
    return team, fragments


def parse_blinken(text):
    """Parse the Blinken generator ('Arrangert av' header, 'Event #').

    Class headers enumerate the stand columns, so the series count is
    read per class; classes continue across page breaks, where the
    øvelse header and the interrupted class header repeat. The øvelse
    code prefix ('1F - ', '7SP - ') is stripped from the name.

    Championship øvelser ('6F - X (KM …) Deltakere: N' headers, class
    headers with a Medalje column) and their lag øvelser ('Lag 6F - X
    (KM …)' headers, class headers with no Klubb column, team lines
    with inline 'Name(sum)' members that wrap across lines) route into
    the shared championship shape — detail['km'|'dm'] sections and lag
    teams — exactly as the inrX parser emits, so the matcher and the
    mestere index consume them unchanged.
    """
    detail = {}
    stamp = _BLINKEN_VERSION.search(text)
    detail['generator'] = f'blinken {stamp.group(1)}' if stamp else 'blinken'
    ovelser = []
    by_navn = {}
    champs = {
        'km': {'sections': [], 'lag': []},
        'dm': {'sections': [], 'lag': []},
    }
    sink = None        # open stevne class
    champ_sink = None  # open championship section
    lag_sink = None    # open championship lag class
    champ_ctx = None   # (scope, navn, deltakere) of the champ øvelse
    lag_ctx = None     # (scope, navn) of the open Lag øvelse
    pending = None     # (team, name fragments) while members wrap
    n_series = 0
    for line in text.split('\n'):
        line = line.strip()
        if not line:
            continue
        ovelse = _BLINKEN_OVELSE.match(line)
        if ovelse:
            navn = _BLINKEN_CODE.sub('', ovelse.group(1)).strip()
            current = by_navn.get(navn)
            if current is None:
                current = {'navn': navn, 'classes': []}
                by_navn[navn] = current
                ovelser.append(current)
            sink = None
            champ_sink = None
            lag_sink = None
            champ_ctx = None
            lag_ctx = None
            pending = None
            continue
        champ_ovelse = _BLINKEN_CHAMP_OVELSE.match(line)
        if champ_ovelse:
            champ_ctx = (
                champ_ovelse.group(2).lower(),
                f'{champ_ovelse.group(2)}: {champ_ovelse.group(1)}',
                int(champ_ovelse.group(3)),
            )
            sink = None
            champ_sink = None
            lag_sink = None
            lag_ctx = None
            pending = None
            continue
        lag_ovelse = _BLINKEN_LAG_OVELSE.match(line)
        if lag_ovelse:
            new_ctx = (
                lag_ovelse.group(2).lower(),
                f'{lag_ovelse.group(2)} Lag: {lag_ovelse.group(1)}',
            )
            if lag_ctx != new_ctx:
                # a new Lag øvelse; a page break repeats the same
                # header, keeping the open class and any wrapping
                # member fragments
                lag_ctx = new_ctx
                lag_sink = None
                pending = None
            sink = None
            champ_sink = None
            champ_ctx = None
            continue
        if _BLINKEN_LAG_PLAIN.match(line):
            # a Lag øvelse with no championship scope has no section
            # to attach to — drop its tables rather than leak them
            # into the previous Lag øvelse
            lag_ctx = None
            lag_sink = None
            pending = None
            continue
        klasse = _BLINKEN_KLASSE.match(line)
        if klasse:
            n_series = len(klasse.group(2).split())
            current = ovelser[-1] if ovelser else None
            if current is None:
                continue
            classes = current['classes']
            if classes and classes[-1]['klasse'] == klasse.group(1):
                sink = classes[-1]
            else:
                sink = {'klasse': klasse.group(1), 'rows': []}
                classes.append(sink)
            champ_sink = None
            lag_sink = None
            pending = None
            continue
        champ_klasse = _BLINKEN_CHAMP_KLASSE.match(line)
        if champ_klasse:
            if champ_ctx is None:
                continue
            scope, navn, deltakere = champ_ctx
            n_series = len(champ_klasse.group(2).split())
            entry = _champ_entry(champs[scope]['sections'], navn,
                                champ_klasse.group(1), 'rows')
            entry.setdefault('deltakere', deltakere)
            champ_sink = entry
            sink = None
            lag_sink = None
            pending = None
            continue
        lag_klasse = _BLINKEN_LAG_KLASSE.match(line)
        if lag_klasse:
            if lag_ctx is None:
                continue
            scope, navn = lag_ctx
            n_series = len(lag_klasse.group(2).split())
            entry = _champ_entry(champs[scope]['lag'], navn,
                                lag_klasse.group(1), 'teams')
            if entry is not lag_sink:
                lag_sink = entry
                pending = None
            sink = None
            champ_sink = None
            continue
        deltakere = _BLINKEN_DELTAKERE.match(line)
        if deltakere and ovelser:
            by_navn[ovelser[-1]['navn']]['deltakere'] = int(
                deltakere.group(1)
            )
            continue
        if champ_sink is not None:
            row = _parse_blinken_row(line, n_series)
            if row is not None:
                if row.get('mrk') in _BLINKEN_MEDAL:
                    row['medal'] = _BLINKEN_MEDAL[row.pop('mrk')]
                champ_sink['rows'].append(row)
            continue
        if lag_sink is not None:
            parsed = _parse_blinken_lag_team(line, n_series)
            if parsed is not None:
                team, fragments = parsed
                lag_sink['teams'].append(team)
                pending = (team, fragments)
                continue
            tokens = line.split()
            if pending is not None and _is_member_continuation(tokens):
                team, fragments = pending
                pending = (team, _accumulate_members(
                    tokens, team['members'], fragments))
            continue
        if sink is None:
            continue
        row = _parse_blinken_row(line, n_series)
        if row is not None:
            sink['rows'].append(row)
    detail['ovelser'] = ovelser
    for key, champ in champs.items():
        if champ['sections'] or champ['lag']:
            detail[key] = {
                k: v for k, v in champ.items() if v
            }
    return detail


_BLINKEN_PERSON_CLASS = re.compile(r'^(?:M|K|J|U|Å|V\d{2,3})$')


def _strip_blinken_person_class(name):
    """Strip a fused person-class token from a Blinken row name.

    Some Blinken versions print a person-class column (M/K/Å/V55…)
    between the name and the club. The club-anchored split leaves
    that token glued to the name ('Ove Humlestøl M'), which breaks
    person matching for the whole file. Only a token that leaves at
    least one name word is stripped, and only in blinken rows — the
    øvelse-level klasse (A–D) is parsed from the table header and is
    never affected.
    """
    parts = name.split()
    if len(parts) >= 2 and _BLINKEN_PERSON_CLASS.fullmatch(parts[-1]):
        return ' '.join(parts[:-1])
    return name


def _parse_blinken_row(line, n_series):
    """Parse one Blinken table row; None for lines that are not rows.

    Row shape: 'pos name club series… X Total [Mrk letters]
    [kr premie] [DNF|DNS]'. Ranked rows must satisfy the series-sum
    == Total arithmetic; DNF/DNS rows print no Total.
    """
    tokens = line.split()
    if not tokens or not n_series:
        return None
    row = {}
    if tokens[0] == '-':
        tokens = tokens[1:]
    elif tokens[0].isdigit():
        row['pos'] = int(tokens[0])
        tokens = tokens[1:]
    else:
        return None
    status = None
    if tokens[-1] in ('DNF', 'DNS'):
        status = tokens[-1]
        tokens = tokens[:-1]
    premie = None
    if len(tokens) >= 2 and tokens[-2] == 'kr':
        try:
            amount = float(tokens[-1].replace(',', '.'))
        except ValueError:
            return None
        premie = int(amount) if amount.is_integer() else amount
        tokens = tokens[:-2]
    letters = []
    while tokens and _BLINKEN_LETTER.fullmatch(tokens[-1]):
        letters.append(tokens.pop())
    if letters:
        row['mrk'] = ' '.join(reversed(letters))
    count = None
    for candidate, has_total in ((n_series + 2, True), (n_series + 1, False)):
        if len(tokens) < candidate + 1:
            continue
        if not all(t.isdigit() for t in tokens[-candidate:]):
            continue
        if has_total:
            if sum(int(t) for t in tokens[-candidate:-2]) != int(tokens[-1]):
                continue
        elif status is None:
            continue  # a ranked row always prints a Total
        count = candidate
        break
    if count is None:
        return None
    if count == n_series + 2:
        series = [int(t) for t in tokens[-count:-2]]
        row['ix'] = int(tokens[-2])
        row['sum'] = int(tokens[-1])
    else:
        series = [int(t) for t in tokens[-count:-1]]
        row['ix'] = int(tokens[-1])
    name, club = _split_name_club(tokens[:-count])
    name = _strip_blinken_person_class(name)
    if not name:
        return None
    row['name'] = name
    if club:
        row['club'] = club
    row['series'] = [[value, None] for value in series]
    if status:
        row['status'] = status
    if premie is not None:
        row['premie'] = premie
    return row


_LEON_HEADER = re.compile(r'^Pl\. Navn Klubb (.+) (\S+)$')
_LEON_DELTAGERE = re.compile(r'^Antall deltagere:\s*(\d+)$')
_LEON_STAR = re.compile(r'^\((\d+)\*\)$')
# The NM Resultatliste variant: 'Resultatliste Silhuettpistol klasse Åpen
# NM 2022' titles the result-list tables whose `Pl. Navn Klubb Resultat
# Sum Finale Bane` header has no digit-ending column tokens (n_series=0).
_LEON_RESULTATLISTE_TITLE = re.compile(
    r'^Resultatliste\s+(.+?)\s+klasse\s+(\S+)\s+NM\s+\d+$')
_LEON_RESULTATLISTE_IX = re.compile(r'^(\d+)x$')
# NM finale furniture: 'Klasse Åpen' marks the finale section's class;
# 'Medaljematch' starts the medal table; 'Finalerunde …' starts a
# semifinal. Both feed the finale overlay (rows captured as printed)
# and the medal stamping (Medaljematch medals only).
_LEON_KLASSE = re.compile(r'^Klasse\s+(\S+)$')
# the Resultatliste 'Finale' column prints Q1/Q2 (the Finalerunde lag
# split) on the qualifiers
_LEON_FINALE_Q = re.compile(r'^Q\d$')


def parse_leon(text):
    """Parse the Leon generator ('Pl. Navn Klubb' tables, Kongsberg
    Target System electronics).

    Column names vary by program ('10s-1 … 6s-2 Hurtig',
    'Pre. 1 … Due. 3 VM') — the series count is the number of
    enumerated columns before the trailing block name, and the block
    name ('hurtig', 'vm') keys the extra series carried beside the
    scored ones. The line before each table header is the section
    title '<øvelse> <klasse>'. No totals are printed; the API's score
    field equals the sum of the enumerated columns.

    NM Resultatliste variant: some NM comps print a 'Resultatliste
    <øvelse> klasse <klasse> NM <year>' result list whose `Pl. Navn
    Klubb Resultat Sum Finale Bane` header has no digit-ending column
    tokens (n_series=0) — the standard row grammar rejects every row.
    The Resultatliste rows are pos-led (no period), surname-first,
    carry a 'Nx' ix (not '(N*)'), and trail a qualifier/bane pair. A
    dedicated row parser handles this layout; the title comes from the
    Resultatliste line, not the prev line.
    """
    detail = {'generator': 'leon'}
    ovelser = []
    by_navn = {}
    sink = None
    n_series = 0
    block = None
    prev = None
    resultatliste = False
    resultatliste_title = None
    # NM finale state: 'Klasse <class>' in the Finale section sets the
    # class context; 'Medaljematch' starts the medal table whose
    # Gull/Sølv/Bronse are the official NM medals (stamped on the
    # matching Resultatliste rows after the loop). The Finalerunde
    # semifinals and the Medaljematch are also captured into the
    # finale overlay (the viewer-fidelity ruling: a modal viewer sees
    # the machinery behind the medals). 'finale_round' is the overlay
    # round the current table feeds.
    finale_class = None
    in_medaljematch = False
    medaljematch_medals = []
    finale_round = None
    finale_overlay = []
    for line in text.split('\n'):
        line = line.strip()
        if not line:
            continue
        klasse_match = _LEON_KLASSE.match(line)
        if klasse_match:
            finale_class = klasse_match.group(1)
            in_medaljematch = False
            finale_round = None
            prev = line
            continue
        if line.startswith('Finalerunde'):
            in_medaljematch = False
            finale_round = _leon_open_finale_round(
                finale_overlay, finale_class, line)
            prev = line
            continue
        if line.startswith('Medaljematch'):
            in_medaljematch = True
            finale_round = _leon_open_finale_round(
                finale_overlay, finale_class, line)
            prev = line
            continue
        rl_title = _LEON_RESULTATLISTE_TITLE.match(line)
        if rl_title:
            resultatliste_title = (rl_title.group(1), rl_title.group(2))
            in_medaljematch = False
            finale_round = None
            prev = line
            continue
        if finale_round is not None or in_medaljematch:
            # finale table rows never reach the øvelse sinks — the
            # guard holds even when no class context opened a round
            if finale_round is not None:
                row = _parse_leon_finale_row(line)
                if row is not None:
                    finale_round['rows'].append(row)
                    if in_medaljematch and row.get('medal'):
                        medaljematch_medals.append(
                            (finale_class, row['name'], row.get('club'),
                             row['medal']))
            prev = line
            continue
        header = _LEON_HEADER.match(line)
        if header:
            cols = header.group(1).split()
            n_series = sum(1 for token in cols if token[-1].isdigit())
            block = header.group(2).casefold()
            resultatliste = n_series == 0 and 'Resultat' in cols
            if resultatliste and resultatliste_title:
                navn, klasse = resultatliste_title
                sink = _leon_open_class(navn, klasse, by_navn, ovelser)
            elif not resultatliste:
                title = (prev or '').split()
                if len(title) >= 2:
                    navn = ' '.join(title[:-1])
                    klasse = title[-1]
                    sink = _leon_open_class(navn, klasse, by_navn, ovelser)
                else:
                    sink = None
            else:
                sink = None  # Resultatliste header without a title
            prev = None
            continue
        deltakere = _LEON_DELTAGERE.match(line)
        if deltakere:
            detail['deltakere'] = int(deltakere.group(1))
            prev = None
            continue
        if resultatliste:
            row = _parse_leon_resultatliste_row(line)
        else:
            row = _parse_leon_row(line, n_series, block)
        if row is not None:
            if sink is not None:
                sink['rows'].append(row)
            prev = None
            continue
        prev = line
    _stamp_leon_finale_medals(ovelser, medaljematch_medals)
    detail['ovelser'] = ovelser
    finale_overlay = [e for e in finale_overlay
                      if any(rd['rows'] for rd in e['rounds'])]
    if finale_overlay:
        detail['finale'] = finale_overlay
    return detail


def _leon_open_finale_round(finale_overlay, finale_class, navn):
    """Open the current finale class's round table, creating the
    class entry lazily — a 'Klasse' line in a non-finale context (or a
    round whose rows never parse) leaves no phantom overlay entry."""
    if finale_class is None:
        return None
    entry = next((e for e in finale_overlay
                  if e['klasse'] == finale_class), None)
    if entry is None:
        entry = {'klasse': finale_class, 'rounds': []}
        finale_overlay.append(entry)
    round_ = {'navn': navn, 'rows': []}
    entry['rounds'].append(round_)
    return round_


def _leon_open_class(navn, klasse, by_navn, ovelser):
    """Find or create the øvelse + class dict for a leon table title."""
    current = by_navn.get(navn)
    if current is None:
        current = {'navn': navn, 'classes': []}
        by_navn[navn] = current
        ovelser.append(current)
    classes = current['classes']
    if classes and classes[-1]['klasse'] == klasse:
        return classes[-1]
    sink = {'klasse': klasse, 'rows': []}
    classes.append(sink)
    return sink


def _parse_leon_row(line, n_series, block):
    """Parse one Leon row: 'N. name club series… <block>… (N*)'.

    The parenthesized star count ends every row. Returns None for
    lines that are not rows.
    """
    tokens = line.split()
    if not tokens or not tokens[0].endswith('.'):
        return None
    if not tokens[0][:-1].isdigit() or not n_series:
        return None
    star = _LEON_STAR.match(tokens[-1])
    if not star:
        return None
    body = tokens[1:-1]
    start = next((i for i, t in enumerate(body) if t.isdigit()), None)
    if start is None or start < 1:
        return None
    numbers = body[start:]
    if not all(t.isdigit() for t in numbers):
        return None
    if len(numbers) < n_series + 1:
        return None
    name, club = _split_name_club(body[:start])
    if not name:
        return None
    row = {'pos': int(tokens[0][:-1]), 'name': name}
    if club:
        row['club'] = club
    row['series'] = [[int(v), None] for v in numbers[:n_series]]
    row['sum'] = sum(int(v) for v in numbers[:n_series])
    row['ix'] = int(star.group(1))
    extra = numbers[n_series:]
    if extra:
        row[block] = [[int(v), None] for v in extra]
    return row


def _parse_leon_resultatliste_row(line):
    """Parse one NM Resultatliste row: 'N name club resultat series…
    sum ix [Q1|Q2] [bane]'.

    No period on pos, surname-first names, ix as 'Nx' (not '(N*)').
    The trailing qualifier (Q1/Q2 — the Finale column, captured as
    ``finale: True``) and bane (A/B/C/D) tokens: the qualifier is
    kept as the row's Finale marker, the bane letter dropped. The
    numeric region is 'Resultat Sum1 … SumN Total' where the series
    values sum to Total (arithmetic guard). Returns None for non-rows
    or rows whose arithmetic fails — extraction-mangled rows (a series
    value fused into the club token, 'Sportsskytter2e50') drop
    faithfully, the sportsskyttarklu2b4b precedent.
    """
    tokens = line.split()
    if not tokens or not tokens[0].isdigit():
        return None
    # find the ix token (\d+x) — scan from the end
    ix_idx = None
    for i in range(len(tokens) - 1, 0, -1):
        if _LEON_RESULTATLISTE_IX.match(tokens[i]):
            ix_idx = i
            break
    if ix_idx is None:
        return None
    ix = int(_LEON_RESULTATLISTE_IX.match(tokens[ix_idx]).group(1))
    # collect numeric tokens before the ix (sum + series)
    end = ix_idx
    while end > 1 and tokens[end - 1].isdigit():
        end -= 1
    numbers = [int(t) for t in tokens[end:ix_idx]]
    if len(numbers) < 2:  # at least one series value + sum
        return None
    sum_val = numbers[-1]
    series = numbers[:-1]
    if sum(series) != sum_val:
        return None
    # name/club tokens: between pos and the numeric region
    name_tokens = tokens[1:end]
    if not name_tokens:
        return None
    name, club = _split_name_club(name_tokens)
    if not name:
        return None
    name = _flip_leon_resultatliste_name(name)
    row = {'pos': int(tokens[0]), 'name': name}
    if club:
        row['club'] = club
    row['series'] = [[v, None] for v in series]
    row['sum'] = sum_val
    row['ix'] = ix
    if any(_LEON_FINALE_Q.match(t) for t in tokens[ix_idx + 1:]):
        # the Finale column prints Q1/Q2 (the Finalerunde lag split)
        # on the 8 qualifiers — captured as a boolean marker for the
        # modal's Finale badge
        row['finale'] = True
    return row


def _flip_leon_resultatliste_name(name):
    """Flip a surname-first name to given-first: 'Aas Ole-Harald' →
    'Ole-Harald Aas'. The NM Resultatliste variant prints all names
    surname-first (first token = surname, rest = given). Double
    surnames stay imperfect — the same ceiling as the megalink parser.
    """
    tokens = name.split()
    if len(tokens) >= 2:
        return ' '.join(tokens[1:] + [tokens[0]])
    return name


def _parse_leon_finale_row(line):
    """Parse one leon finale row (Finalerunde/Medaljematch tables):
    '<St.pl> <name> <club> <series…> <sum> [Q] [<medal>]'.

    The finale tables print ragged scoring columns — the Åpen
    Finalerunde rows carry E-column values beside the scored ones, and
    the Medaljematch sums over a subset of the printed digits — so the
    series is captured as printed and the sum is the printed SUM/Poeng,
    with no arithmetic guard: the overlay shows exactly the digits the
    row prints. Names are given-first (no flip). 'Q' marks advancement
    to the Medaljematch. Returns None for non-row lines (column
    headers, table headers, dates).
    """
    tokens = line.split()
    if len(tokens) < 4 or not tokens[0].isdigit():
        return None
    medal = None
    if tokens[-1] in _MEDALS:
        medal = tokens[-1]
        tokens = tokens[:-1]
    q = False
    if tokens[-1] == 'Q':
        q = True
        tokens = tokens[:-1]
    if len(tokens) < 3 or not tokens[-1].isdigit():
        return None
    body = tokens[1:-1]
    start = next((i for i, t in enumerate(body) if t.isdigit()), None)
    if start is None or start < 1:
        return None
    numbers = body[start:]
    if not all(t.isdigit() for t in numbers):
        return None
    name, club = _split_name_club(body[:start])
    if not name:
        return None
    row = {'name': name}
    if club:
        row['club'] = club
    row['series'] = [[int(v), None] for v in numbers]
    row['sum'] = int(tokens[-1])
    if q:
        row['q'] = True
    if medal:
        row['medal'] = medal
    return row


def _stamp_leon_finale_medals(ovelser, medaljematch_medals):
    """Stamp finale medals on matching Resultatliste rows.

    The Medaljematch's printed Gull/Sølv/Bronse are the official NM
    medals — they override the qualification pos ranking. Each medal
    is matched to a Resultatliste row by normalized name + club (with
    a prefix fallback for name variants like 'Even Lien' vs 'Even Lien
    Akre'). Non-medalist top-3 rows (qualification pos 1/2/3 without a
    finale medal) get ``medal: False`` to suppress pos-based medal
    derivation in ``_person_podium`` — otherwise a pos-2 row would
    derive Sølv and duplicate the finale's actual Sølv.
    """
    for medal_class, m_name, m_club, medal in medaljematch_medals:
        for o in ovelser:
            for c in o.get('classes', []):
                if c.get('klasse') != medal_class:
                    continue
                row = _match_leon_medal_row(m_name, m_club, c.get('rows', []))
                if row is not None:
                    row['medal'] = medal
    # suppress pos-based medals for non-finale-medalist top-3 rows
    for o in ovelser:
        for c in o.get('classes', []):
            rows = c.get('rows', [])
            if not any(r.get('medal') in _MEDALS for r in rows):
                continue
            for r in rows:
                if (r.get('pos') in (1, 2, 3)
                        and r.get('medal') not in _MEDALS):
                    r['medal'] = False


def _match_leon_medal_row(medal_name, medal_club, rows):
    """Find the Resultatliste row matching a Medaljematch medalist.

    Exact normalized name+club first, then a prefix fallback (the
    Medaljematch may drop a surname: 'Even Lien' matches Resultatliste
    'Even Lien Akre'). Club matching is case-insensitive with trailing
    dots stripped ('Bærum Pk' == 'Bærum PK').
    """
    norm_m_name = medal_name.lower()
    norm_m_club = medal_club.lower().rstrip('.')
    for r in rows:
        if (r.get('name', '').lower() == norm_m_name
                and r.get('club', '').lower().rstrip('.') == norm_m_club):
            return r
    for r in rows:
        r_name = r.get('name', '').lower()
        r_club = r.get('club', '').lower().rstrip('.')
        if (r_club == norm_m_club
                and (r_name.startswith(norm_m_name)
                     or norm_m_name.startswith(r_name))):
            return r
    return None


_T96_OVELSE = re.compile(r'^Kaliber (.+?)(?: Deltakere:\s*(\d+))?$')
_T96_KLASSE = re.compile(r'^Klasse (.+)$')
_T96_STARTENDE = re.compile(r'^Startende totalt:\s*(\d+)$')
_T96_VERSION = re.compile(r'T96 \(V([\d.]+)')


def parse_t96(text):
    """Parse the T96 generator ('Stevnet er approbert' header, Haugesund
    Pistolklubb & Eirik Apeland).

    Column headers are interleaved letter salad, but rows are clean
    lines: 'pos name club' then meter-range triples (Treff, Figur,
    Inner), a componentwise totals triple, the total, and premie.
    Series cells carry [treff+figur+inner, inner] per range — the
    values sum to the API-verified total. '(KM - …)' championship
    re-listings are kept as separate øvelser with no Deltakere line;
    no medals are derived from positions.
    """
    detail = {}
    stamp = _T96_VERSION.search(text)
    detail['generator'] = f't96 {stamp.group(1)}' if stamp else 't96'
    ovelser = []
    by_navn = {}
    sink = None
    for line in text.split('\n'):
        line = line.strip()
        if not line:
            continue
        ovelse = _T96_OVELSE.match(line)
        if ovelse:
            navn = ovelse.group(1).strip()
            current = by_navn.get(navn)
            if current is None:
                current = {'navn': navn, 'classes': []}
                by_navn[navn] = current
                ovelser.append(current)
            if ovelse.group(2):
                current['deltakere'] = int(ovelse.group(2))
            sink = None
            continue
        klasse = _T96_KLASSE.match(line)
        if klasse and ovelser:
            classes = ovelser[-1]['classes']
            if classes and classes[-1]['klasse'] == klasse.group(1):
                sink = classes[-1]
            else:
                sink = {'klasse': klasse.group(1), 'rows': []}
                classes.append(sink)
            continue
        startende = _T96_STARTENDE.match(line)
        if startende:
            detail['deltakere'] = int(startende.group(1))
            continue
        row = _parse_t96_row(line)
        if row is not None and sink is not None:
            sink['rows'].append(row)
    detail['ovelser'] = ovelser
    return detail


def _parse_t96_row(line):
    """Parse one T96 row: 'pos name club <triples>… totals total premie'.

    The trailing digit run holds (Treff, Figur, Inner) triples per
    meter range, a componentwise totals triple, the total (equal to
    the API score) and the premie. Returns None for non-rows.
    """
    tokens = line.split()
    if not tokens or not tokens[0].isdigit():
        return None
    end = len(tokens)
    while end > 1 and tokens[end - 1].isdigit():
        end -= 1
    numbers = [int(t) for t in tokens[end:]]
    region = tokens[1:end]
    if not region or len(numbers) < 8:
        return None
    premie = numbers[-1]
    total = numbers[-2]
    triples = numbers[:-2]
    if len(triples) % 3 or len(triples) < 6:
        return None
    groups = [triples[i:i + 3] for i in range(0, len(triples), 3)]
    totals = groups[-1]
    ranges = groups[:-1]
    for i in range(3):
        if sum(g[i] for g in ranges) != totals[i]:
            return None
    if sum(totals) != total:
        return None
    name, club = _split_name_club(region)
    if not name:
        return None
    row = {'pos': int(tokens[0]), 'name': name}
    if club:
        row['club'] = club
    row['series'] = [
        [sum(g), g[2]] for g in ranges
    ]
    row['ix'] = totals[2]
    row['sum'] = total
    row['premie'] = premie
    return row


_MEGA_PERSON = re.compile(
    r'^(\d+) (\d+) (.+) ([A-Z]\d*) (\d+s) (\d+) (\d+) (\d+)$'
)
_MEGA_GROUP = re.compile(r'^(\d+s) (\d+) (\d+) (\d+)$')
_MEGA_END = re.compile(r'^(\d+s) (\d+) (\d+) (\d+) (\d+)- (\d+)x$')
_MEGA_END_FUSED = re.compile(r'^(\d+s) (\d+) (\d+) (\d+) (\d+)-(\d+)x$')


_CHAMP_IX = re.compile(r'(\d+)x')
# class codes the rows print after the club: 'Å', 'Jr', 'A', 'V55',
# 'SH1', 'JK' — caps with optional digits, or a two-letter Xx form
_CHAMP_CLASSCODE = re.compile(r'[A-ZÅØÆ]{1,3}\d{0,2}|[A-ZÅØÆ][a-zåøæ]')


def _champ_discipline(lines):
    """The discipline word for finale øvelse navns: the word after
    'med premiering' on the 2021 title lines, else the first word of
    the first comma-carrying title line."""
    for line in lines[:6]:
        if line:
            match = re.match(r'^Resultatliste\w* med premiering (\S+)', line)
            if match:
                return match.group(1)
    for line in lines[:6]:
        if line and ',' in line:
            return line.split(',')[0].split()[0]
    return 'Finale'


def _champ_klasse_split(body):
    """'Klasse <klasse> <navn>' tokens → (klasse, navn).

    The navn starts at the first '25m'-style distance token when one
    is present (the class codes can be multi-token: 'SH1 P3');
    otherwise the first token is the klasse. A leading '25m ' is
    dropped from the navn — the plain-NO comps name the discipline
    without the distance prefix."""
    cut = next((i for i, t in enumerate(body)
                if re.fullmatch(r'\d+m', t)), None)
    if cut is not None and cut >= 1:
        klasse = ' '.join(body[:cut])
        navn = ' '.join(body[cut:])
    else:
        klasse = body[0]
        navn = ' '.join(body[1:])
    return klasse, re.sub(r'^\d+m ', '', navn)


def _champ_row(line, surname_first, check_sum=True):
    """One '<pos> <name/club region> [class letter] [delsum]
    <series…> <sum> [Kr premie] [<n>x ix] [*NNCC]' table row.

    Returns (row, class_letter_or_None); the letter is the short
    non-club token the finale layouts print after the club ('… Bærum
    Pk Å 2 4 …'). The delsum (Grovpistol-style part totals, always
    >100 while series values stay ≤100) rides before the series. The
    trailing '*NNCC' participation marker (No National Championship
    Contender, per the files' Forkortelser legend) is captured as the
    row's nncc flag. Rows whose series do not sum to the printed
    total drop — except in finale tables, where handicap scoring can
    beat the series sum (check_sum=False)."""
    match = re.match(r'^(\d+) (.+)$', line)
    if not match:
        return None, None
    tokens = match.group(2).split()
    if not tokens:
        return None, None
    ix = premie = None
    nncc = False
    while tokens:
        last = tokens[-1]
        if len(last) > 1 and last.startswith('*') and last[1:].isalpha():
            nncc = True
            tokens.pop()
            continue
        if ix is None and _CHAMP_IX.fullmatch(last):
            ix = int(last[:-1])
            tokens.pop()
            continue
        if (premie is None and last.isdigit() and len(tokens) >= 2
                and tokens[-2] == 'Kr'):
            premie = int(last)
            tokens.pop()
            tokens.pop()
            continue
        break
    end = len(tokens)
    while end > 0 and tokens[end - 1].isdigit():
        end -= 1
    region = tokens[:end]
    numerics = tokens[end:]
    if not region or not numerics:
        return None, None
    letter = None
    if (_CHAMP_CLASSCODE.fullmatch(region[-1])
            and not _looks_like_club([region[-1]])):
        letter = region[-1]
        region = region[:-1]
        if not region:
            return None, None
    total = int(numerics[-1])
    head = [int(t) for t in numerics[:-1]]
    delsum = None
    if head and head[0] > 100 and all(v <= 100 for v in head[1:]):
        delsum = head[0]
        head = head[1:]
    if check_sum:
        if delsum is None:
            if sum(head) != total:
                return None, None
        elif delsum + sum(head) != total:
            return None, None
    row = {'pos': int(match.group(1))}
    if surname_first:
        surname = _cap_surname(region[0])
        given, club = _split_name_club(region[1:])
        if not given:
            return None, None
        row['name'] = f'{given} {surname}'
    else:
        name, club = _split_name_club(region)
        if not name:
            return None, None
        row['name'] = name
    if club:
        row['club'] = club
    row['series'] = [[v, None] for v in head]
    row['sum'] = total
    if delsum is not None:
        row['delsum'] = delsum
    if ix is not None:
        row['ix'] = ix
    if premie is not None:
        row['premie'] = premie
    if nncc:
        row['nncc'] = True
    return row, letter


def _champ_stnr_row(line):
    """One championship 'FINALE' St.nr table row: '<Nr> <St.nr>
    <SURNAME> <given…> <club> <series…> <sum>' — the St.nr export
    always prints surname-first (caps). Series counts are ragged: a
    duel can end early."""
    match = re.match(r'^(\d+) (\d+) (.+)$', line)
    if not match:
        return None
    tokens = match.group(3).split()
    if not tokens:
        return None
    end = len(tokens)
    while end > 0 and tokens[end - 1].isdigit():
        end -= 1
    region = tokens[:end]
    numerics = tokens[end:]
    if not region or not numerics:
        return None
    total = int(numerics[-1])
    series = [int(t) for t in numerics[:-1]]
    if sum(series) != total:
        return None
    surname = _cap_surname(region[0])
    given, club = _split_name_club(region[1:])
    if not given:
        return None
    row = {'pos': int(match.group(1)), 'name': f'{given} {surname}'}
    if club:
        row['club'] = club
    row['series'] = [[v, None] for v in series]
    row['sum'] = total
    return row


def _champ_summary_row(line):
    """One 'Sluttstilling' row: '<pos>. <name>, <club> [Medal]'."""
    match = re.match(r'^(\d+)\. (.+?), (.+)$', line)
    if not match:
        return None
    club_tokens = match.group(3).split()
    medal = None
    if club_tokens and club_tokens[-1] in _MEDALS:
        medal = club_tokens.pop()
    name = match.group(2).strip()
    if not name or not club_tokens:
        return None
    row = {'pos': int(match.group(1)), 'name': name,
           'club': ' '.join(club_tokens)}
    if medal:
        row['medal'] = medal
    return row


def _champ_fragment(line):
    """A wordy non-row line: candidate half of a name or club that
    the premiering layouts wrap around the row line."""
    if not line or line.startswith('Klasse '):
        return False
    if ('MLRes' in line or 'megalink.no' in line.lower()
            or line.startswith(('www.', 'Side ', 'Forkortelser'))
            or re.fullmatch(r'[\d\s.:,+\-–—]+', line)):
        return False
    return any(ch.isalpha() for ch in line)


def parse_megalink_champ(text):
    """Parse the megalink championship layouts.

    Two layouts share this family: the 2021 premiering exports
    ('Resultatliste(r) med premiering …' — finale sections 'Resultater
    fra Finale(r) …' plus 'Klasse …' qualification sections with Kr
    premie and wrapped names) and the 2022 Løvenskiold exports
    ('Klasse …' sections with surname-first rows and a Grovpistol
    delsum, finale machinery headed by 'Sluttstilling'/'FINALE').
    St.nr resultater sections, Eliminasjon/Medal match duel tables
    and LAGSKYTING are other grammars and are skipped. Finale tables
    become their own øvelser; a qualification øvelse whose podiums a
    finale covers is suppressed through the medal: False sentinel so
    each NM victory yields exactly one podium. Raises
    UnsupportedFormatError when no section parses.
    """
    detail = {'generator': 'megalink-premiering'}
    lines = [l.strip() for l in text.split('\n')]
    # the St.nr export convention prints surname-first; the 2021/2026
    # hand-rolled exports print given-first
    surname_first = 'St.nr' in text
    discipline = _champ_discipline(lines)

    ovelser = []
    by_key = {}

    def ovelse_for(navn, kind, klasse):
        entry = by_key.get((navn, kind))
        if entry is None:
            entry = {'navn': navn, 'classes': []}
            by_key[(navn, kind)] = entry
            ovelser.append(entry)
        for c in entry['classes']:
            if c['klasse'] == klasse:
                return c
        c = {'klasse': klasse, 'rows': []}
        entry['classes'].append(c)
        return c

    def line_is_row(candidate, state):
        if state == 'summary':
            return _champ_summary_row(candidate) is not None
        if state == 'stnr_finale':
            return _champ_stnr_row(candidate) is not None
        if state in ('normal', 'finale'):
            return _champ_row(candidate, surname_first)[0] is not None
        return False

    state = 'normal'
    finale_klasse = None
    current = None
    pending_wrap = None
    for idx, line in enumerate(lines):
        if not line:
            continue
        # --- section markers (each resets the wrap buffer) ---
        if line.startswith('Resultater fra Finale'):
            state = 'finale'
            finale_klasse = None
            current = None
            pending_wrap = None
            continue
        if (line.startswith('Resultater fra ')
                or line in ('RESULTATER', 'ENDELIGE RESULTATER')):
            state = 'normal'
            current = None
            pending_wrap = None
            continue
        if line.startswith('Sluttstilling'):
            klasse = 'K'
            for back in range(idx - 1, max(-1, idx - 4), -1):
                low = lines[back].lower()
                if 'kvinner' in low:
                    klasse = 'JK' if 'junior' in low else 'K'
                    break
            state = 'summary'
            current = ovelse_for(discipline, 'finale', klasse)
            pending_wrap = None
            continue
        if line == 'FINALE':
            klasse = None
            back = idx - 1
            while back >= 0 and not lines[back]:
                back -= 1
            if back >= 0:
                prev = lines[back].split()
                if len(prev) > 1 and re.fullmatch(r'[A-Z0-9]{1,3}',
                                                   prev[-1]):
                    klasse = prev[-1]
            if klasse:
                state = 'stnr_finale'
                current = ovelse_for(discipline, 'finale', klasse)
            else:
                state = 'skip'
                current = None
            pending_wrap = None
            continue
        if (line.startswith('Eliminasjon ')
                or line.startswith('Medal match')
                or 'LAGSKYTING' in line
                or line.startswith('Nr Plassering')):
            state = 'skip'
            current = None
            pending_wrap = None
            continue
        if line.startswith('Nr St.nr'):
            if state != 'stnr_finale':
                state = 'skip'
                current = None
            pending_wrap = None
            continue
        if line.startswith('Klasse '):
            body = re.sub(r':\s*$', '', line[len('Klasse '):]).split()
            if state == 'finale' and body:
                finale_klasse = body[0]
            elif body:
                klasse, navn = _champ_klasse_split(body)
                state = 'normal'
                current = ovelse_for(navn, 'kval', klasse)
            pending_wrap = None
            continue
        # --- rows by state ---
        parsed = None
        sink = None
        if state == 'summary':
            parsed = _champ_summary_row(line)
            sink = current
        elif state == 'stnr_finale':
            parsed = _champ_stnr_row(line)
            sink = current
        elif state in ('normal', 'finale'):
            parsed, letter = _champ_row(
                line, surname_first, check_sum=state != 'finale')
            if parsed is not None:
                if state == 'finale':
                    klasse = letter or finale_klasse
                    if klasse:
                        sink = ovelse_for(discipline, 'finale', klasse)
                    else:
                        parsed = None
                else:
                    sink = current
        if parsed is not None and sink is not None:
            nxt = lines[idx + 1] if idx + 1 < len(lines) else ''
            if (pending_wrap is not None and _champ_fragment(nxt)
                    and not line_is_row(nxt, state)):
                _apply_wrap(parsed, pending_wrap, nxt)
            pending_wrap = None
            sink['rows'].append(parsed)
        elif (current is not None or state == 'finale') \
                and _champ_fragment(line):
            pending_wrap = line
        elif not _champ_fragment(line):
            pending_wrap = None

    # one podium per NM victory: suppress qualification podiums the
    # finales cover (same discipline and class, or the whole foreign
    # discipline when finale øvelser exist under another navn) — a
    # comp without any finale øvelse keeps every pos podium
    finale_keys = {(navn, c['klasse'])
                   for (navn, kind), entry in by_key.items()
                   if kind == 'finale' for c in entry['classes']}
    finale_navns = {navn for (navn, kind) in by_key if kind == 'finale'}
    for (navn, kind), entry in by_key.items():
        if kind != 'kval':
            continue
        foreign = bool(finale_navns) and navn not in finale_navns
        for c in entry['classes']:
            if not (foreign or (navn, c['klasse']) in finale_keys):
                continue
            for row in c['rows']:
                if row.get('pos') in (1, 2, 3):
                    row['medal'] = False

    # finale øvelser carry their kind in the navn — otherwise a finale
    # and its qualification øvelse share one name and the two tables
    # are indistinguishable
    for (_navn, kind), entry in by_key.items():
        if kind == 'finale':
            entry['navn'] = f'Finale {entry["navn"]}'
    detail['ovelser'] = ovelser
    if not ovelser:
        raise UnsupportedFormatError(
            'megalink shape without any parseable championship section')
    return detail


def parse_megalink(text):
    """Parse the Megalink RESULTATER shape ('MLRes - www.megalink.no').

    Persons print as a group of lines: the first carries placement,
    start number, SURNAME-first name, club, class and the first timed
    series group ('10s v1 v2 subtotal'); the last carries the total
    ('552- 8x' — total, tiebreak dash, inner count; a two-digit count
    fuses with the dash, '557-11x'). The championship premiering
    layouts route to parse_megalink_champ.
    """
    if 'INDIVIDUELL' not in text:
        return parse_megalink_champ(text)
    detail = {'generator': 'megalink'}
    classes = {}
    current = None

    def finalize(person, total, ix):
        groups = person['groups']
        for v1, v2, sub in groups:
            if v1 + v2 != sub:
                return
        if sum(sub for _, _, sub in groups) != total:
            return
        region = person['region']
        surname = _cap_surname(region[0])
        given, club = _split_name_club(region[1:])
        if not given:
            return
        row = {'pos': person['pos'], 'name': f'{given} {surname}'}
        if club:
            row['club'] = club
        row['series'] = [
            [v, None] for v1, v2, _ in groups for v in (v1, v2)
        ]
        row['ix'] = ix
        row['sum'] = total
        bucket = classes.setdefault(person['klasse'], [])
        bucket.append(row)

    for line in text.split('\n'):
        line = line.strip()
        if not line:
            continue
        person = _MEGA_PERSON.match(line)
        if person:
            current = {
                'pos': int(person.group(1)),
                'region': person.group(3).split(),
                'klasse': person.group(4),
                'groups': [(
                    int(person.group(6)), int(person.group(7)),
                    int(person.group(8)),
                )],
            }
            continue
        if current is None:
            continue
        end = _MEGA_END.match(line) or _MEGA_END_FUSED.match(line)
        if end:
            current['groups'].append((
                int(end.group(2)), int(end.group(3)), int(end.group(4)),
            ))
            finalize(current, int(end.group(5)), int(end.group(6)))
            current = None
            continue
        group = _MEGA_GROUP.match(line)
        if group:
            current['groups'].append((
                int(group.group(2)), int(group.group(3)),
                int(group.group(4)),
            ))
    detail['ovelser'] = [
        {'navn': 'Individuell',
         'classes': [{'klasse': k, 'rows': rows}
                     for k, rows in classes.items()]}
    ] if classes else []
    return detail


def _champ_entry(entries, navn, klasse, rows_key):
    """Reuse the last entry when a page break repeats the same table."""
    if entries and entries[-1]['navn'] == navn and entries[-1]['klasse'] == klasse:
        return entries[-1]
    entry = {'navn': navn, 'klasse': klasse, rows_key: []}
    entries.append(entry)
    return entry


def _wrap_fragment(line):
    """A wordy non-row line: candidate half of a name or club that
    inrX wrapped around the row line. Headers, footers and lag
    section titles never qualify."""
    if not line or ':: Klasse' in line:
        return False
    if _INRX_FOOTER.search(line) or line.startswith(('www.', 'Lag:')):
        return False
    return any(ch.isalpha() for ch in line)


def _apply_wrap(row, above, below):
    """Recover a wrapped name/club pair around an already-parsed row.

    inrX wraps long names and long club names around the row line
    itself; the row line then carries only the other half (the
    region parses as a bare name, or as a bare club). Exactly one
    side carries a club marker — the same anchors _split_name_club
    splits on — and the fragments rejoin into the other field. A DSQ
    citation riding the fragments ('DSQ(…' / '(DSQ…)') lands on the
    row's status. Sandwiches that stay ambiguous (both or neither
    side club-like) or rows that already carry their club are left
    exactly as parsed.
    """
    if row.get('club') is not None:
        return
    dsq = 'DSQ' in above or 'DSQ' in below
    above = re.sub(r'\s*(?:DSQ\(|\(DSQ).*$', '', above).strip()
    below = re.sub(r'\s*(?:DSQ\(|\(DSQ).*$', '', below).strip()
    fragments = (above + ' ' + below).split()
    region = row.get('name', '').split()
    if not fragments or not region:
        return
    fragments_club = _looks_like_club(fragments)
    if fragments_club == _looks_like_club(region):
        return
    if fragments_club:
        row['club'] = ' '.join(fragments)
    else:
        row['club'] = row['name']
        row['name'] = ' '.join(fragments)
    if dsq and not row.get('status'):
        row['status'] = 'DSQ'


def parse_inrx(text):
    """Parse inrX-generator text into the detail-file shape."""
    detail = {}
    stamp = _INRX_STAMP.search(text)
    detail['generator'] = 'inrX ' + stamp.group(1) if stamp else 'inrX'
    max_felt = {
        f'group{m.group(1)}': int(m.group(2))
        for m in _MAX_FELT.finditer(text)
    }
    if max_felt:
        detail['maxFeltPoints'] = max_felt

    ovelser = []
    by_navn = {}
    champs = {
        'km': {'sections': [], 'lag': []},
        'dm': {'sections': [], 'lag': []},
    }
    current = None  # ('rows', entry, n, has_oppr, has_premie) | ('lag', entry, n)
    # A wordy non-row line may be half of a name/club that inrX
    # wrapped around the row line (pdfplumber interleaves the
    # fragments); hold it until the next row line decides.
    pending_wrap = None
    lines = text.split('\n')
    for idx, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        header = _parse_table_header(line)
        if header:
            navn, klasse, n_series, trailing_cols = header
            has_oppr = 'Oppr' in trailing_cols
            has_premie = 'Premie' in trailing_cols
            if navn.startswith('KM Lag: ') or navn.startswith('DM Lag: '):
                champ = champs['km' if navn.startswith('KM') else 'dm']
                entry = _champ_entry(champ['lag'], navn, klasse, 'teams')
                current = ('lag', entry, n_series)
            elif navn.startswith('KM: ') or navn.startswith('DM: '):
                champ = champs['km' if navn.startswith('KM') else 'dm']
                entry = _champ_entry(champ['sections'], navn, klasse, 'rows')
                current = ('rows', entry, n_series, has_oppr, has_premie, True)
            else:
                ovelse = by_navn.get(navn)
                if ovelse is None:
                    ovelse = {'navn': navn, 'classes': []}
                    by_navn[navn] = ovelse
                    ovelser.append(ovelse)
                classes = ovelse['classes']
                # Lag/Mix-lag øvelser are team tables: their lines are
                # team rows with member sublines, exactly like the
                # championship lag sections
                is_lag = _LAG_OVELSE.match(navn) is not None
                if classes and classes[-1]['klasse'] == klasse:
                    class_dict = classes[-1]
                else:
                    class_dict = {'klasse': klasse,
                                  ('teams' if is_lag else 'rows'): []}
                    classes.append(class_dict)
                if is_lag:
                    current = ('lag', class_dict, n_series)
                else:
                    # open øvelser print championship podiums with
                    # the medal as the first word — strip it into a
                    # row field on person øvelser
                    current = (
                        'rows', class_dict, n_series, has_oppr,
                        has_premie, True,
                    )
            pending_wrap = None
            continue
        if current is None:
            continue
        if current[0] == 'lag':
            _parse_lag_line(line, current[2], current[1])
            continue
        _, sink, n_series, has_oppr, has_premie, allow_medal = current
        row = _parse_row(line, n_series, has_oppr, has_premie, allow_medal)
        if row is not None:
            nxt = lines[idx + 1].strip() if idx + 1 < len(lines) else ''
            if (pending_wrap is not None and _wrap_fragment(nxt)
                    and _parse_row(nxt, n_series, has_oppr, has_premie,
                                   allow_medal) is None):
                _apply_wrap(row, pending_wrap, nxt)
            pending_wrap = None
            sink['rows'].append(row)
        elif _wrap_fragment(line):
            pending_wrap = line
        else:
            pending_wrap = None
    detail['ovelser'] = ovelser
    for key, champ in champs.items():
        if champ['sections'] or champ['lag']:
            detail[key] = {
                k: v for k, v in champ.items() if v
            }
    return detail
