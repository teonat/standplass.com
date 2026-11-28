#!/usr/bin/env python3
"""Tests for .github/scripts/result_file_parse.py — run directly:

    python3 tests/python/github-scripts/test_result_file_parse.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import json
import os
import unittest

import pdfplumber

from mestere_index import _classify
from result_file_parse import (
    PARSER_VERSION,
    UnsupportedFormatError,
    _parse_blinken_row,
    _parse_leon_row,
    _split_lag_team_head,
    _split_name_club,
    _status_token,
    detect_family,
    parse_blinken,
    parse_datotid,
    parse_inrx,
    parse_leon,
    parse_megalink,
    parse_plain_no,
    parse_result,
    parse_t96,
)

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')

_TEXT_CACHE = {}


def fixture_text(name):
    """Full text of a fixture PDF (pages joined with newlines), cached.

    Extracts at the same tight x_tolerance as parse_result, so family
    detection tests see exactly the text production sees.
    """
    if name not in _TEXT_CACHE:
        with pdfplumber.open(os.path.join(FIXTURES, name)) as pdf:
            _TEXT_CACHE[name] = '\n'.join(
                page.extract_text(x_tolerance=1) or '' for page in pdf.pages
            )
    return _TEXT_CACHE[name]


class DetectFamily(unittest.TestCase):
    def test_inrx_bane_fixture(self):
        self.assertEqual(detect_family(fixture_text('inrx-bane.pdf')), 'inrX')

    def test_blinken_fixtures(self):
        self.assertEqual(
            detect_family(fixture_text('blinken-felt.pdf')), 'blinken')
        self.assertEqual(
            detect_family(fixture_text('blinken-bane.pdf')), 'blinken')

    def test_leon_fixtures(self):
        self.assertEqual(
            detect_family(fixture_text('leon-fgmrs.pdf')), 'leon')
        self.assertEqual(
            detect_family(fixture_text('leon-vm.pdf')), 'leon')

    def test_t96_fixtures(self):
        self.assertEqual(
            detect_family(fixture_text('t96-open.pdf')), 't96')
        self.assertEqual(
            detect_family(fixture_text('t96-km.pdf')), 't96')

    def test_megalink_fixtures(self):
        self.assertEqual(
            detect_family(fixture_text('megalink-resultater.pdf')),
            'megalink')
        self.assertEqual(
            detect_family(fixture_text('megalink-fused.pdf')), 'megalink')
        self.assertEqual(
            detect_family(fixture_text('megalink-nm.pdf')), 'megalink')

    def test_inrx_felt_fixture(self):
        self.assertEqual(detect_family(fixture_text('inrx-felt.pdf')), 'inrX')

    def test_inrx_felt_km_fixture(self):
        self.assertEqual(detect_family(fixture_text('inrx-felt-km.pdf')), 'inrX')

    def test_inrx_bane_km_fixture(self):
        self.assertEqual(detect_family(fixture_text('inrx-bane-km.pdf')), 'inrX')

    def test_plain_no_fixture(self):
        self.assertEqual(detect_family(fixture_text('plain-no.pdf')), 'plain-NO')

    def test_datotid_fixture(self):
        self.assertEqual(detect_family(fixture_text('datotid.pdf')), 'datotid')

    def test_text_without_markers_is_unknown(self):
        self.assertEqual(detect_family('arbitrary text with no markers'), 'unknown')


def find_row(detail, ovelse, klasse, name):
    for o in detail['ovelser']:
        if o['navn'] == ovelse:
            for c in o['classes']:
                if c['klasse'] == klasse:
                    for r in c.get('rows', []):
                        if r['name'] == name:
                            return r
    raise AssertionError(f'row not found: {ovelse} / {klasse} / {name}')


def find_class(detail, ovelse, klasse):
    for o in detail['ovelser']:
        if o['navn'] == ovelse:
            for c in o['classes']:
                if c['klasse'] == klasse:
                    return c
    raise AssertionError(f'class not found: {ovelse} / {klasse}')


def find_lag(detail, navn):
    for o in detail['ovelser']:
        if o['navn'] == navn:
            return o
    raise AssertionError(f'lag øvelse not found: {navn}')


class ParseInrXFeltOpenSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-felt.pdf'))

    def test_felt_fin_klasse_a_row_1(self):
        row = find_row(self.detail, 'Felt Fin', 'A', 'Gustav Tisthamar')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bergen Pistolklubb')
        self.assertEqual(row['series'], [
            [9, 6], [10, 6], [10, 6], [11, 5], [10, 2],
            [9, 3], [12, 6], [11, 4], [12, 2], [10, 3],
        ])
        self.assertEqual(row['ix'], 43)
        self.assertEqual(row['sum'], 104)
        self.assertEqual(row['oppr'], 'A')

    def test_dnf_row_keeps_partial_series_and_has_no_pos(self):
        row = find_row(self.detail, 'Felt Fin', 'A', 'Jarle Kvalvik')
        self.assertEqual(row['status'], 'DNF')
        self.assertNotIn('pos', row)
        self.assertEqual(row['series'][0], [9, 6])
        self.assertEqual(row['series'][5], [0, 0])
        self.assertEqual(row['club'], 'Sartor Sportsskytterlag')

    def test_dns_row(self):
        row = find_row(self.detail, 'Felt Fin', 'B', 'Tor Kristian Holst')
        self.assertEqual(row['status'], 'DNS')
        self.assertNotIn('pos', row)

    def test_max_felt_points(self):
        self.assertEqual(
            self.detail['maxFeltPoints'], {'group1': 107, 'group2': 94}
        )

    def test_generator_stamp(self):
        self.assertEqual(self.detail['generator'], 'inrX 1.9.1.0')


class ParseInrXBaneOpenSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-bane.pdf'))

    def test_t96_fin_klasse_a_row_1(self):
        row = find_row(self.detail, 'T96 Fin', 'A', 'Lars Erik Fjelldal')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Stavanger Pistolklubb')
        self.assertEqual(len(row['series']), 16)
        self.assertEqual(row['series'][0], [16, 5])
        self.assertEqual(row['ix'], 51)
        self.assertEqual(row['sum'], 213)
        self.assertEqual(row['premie'], 125)

    def test_dns_row_all_zero_series(self):
        row = find_row(self.detail, 'T96 Fin', 'A', 'Mirvet Pupovic')
        self.assertEqual(row['status'], 'DNS')
        self.assertNotIn('pos', row)
        self.assertEqual(row['series'], [[0, 0]] * 16)
        self.assertEqual(row['sum'], 0)
        self.assertNotIn('premie', row)

    def test_multiple_ovelser(self):
        navn = {o['navn'] for o in self.detail['ovelser']}
        self.assertTrue({'T96 Fin', 'T96 Militær', 'T96 Sp-Pistol'} <= navn)


def find_champ_section(detail, key, navn, klasse):
    for sec in detail[key]['sections']:
        if sec['navn'] == navn and sec['klasse'] == klasse:
            return sec
    raise AssertionError(f'section not found: {key} / {navn} / {klasse}')


def find_champ_lag(detail, key, navn):
    for lag in detail[key]['lag']:
        if lag['navn'] == navn:
            return lag
    raise AssertionError(f'lag not found: {key} / {navn}')


def find_lag_class(detail, navn, klasse):
    """The class dict of one lag øvelse, requiring the teams shape."""
    for o in detail['ovelser']:
        if o['navn'] == navn:
            for c in o['classes']:
                if c['klasse'] == klasse:
                    if 'teams' not in c:
                        raise AssertionError(
                            f'{navn} / {klasse} carries no teams '
                            f'(keys: {sorted(c)})')
                    return c
    raise AssertionError(f'lag class not found: {navn} / {klasse}')


class ParseInrXFeltDmSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-felt-km.pdf'))

    def test_dm_felt_fin_klasse_m_medal_rows(self):
        sec = find_champ_section(self.detail, 'dm', 'DM: Felt Fin', 'M')
        rows = sec['rows']
        self.assertEqual(rows[0]['medal'], 'Gull')
        self.assertEqual(rows[0]['name'], 'Kjell Jomar Heltne')
        self.assertEqual(rows[0]['ix'], 44)
        self.assertEqual(rows[0]['sum'], 101)
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[1]['name'], 'Geir Atle Bruvik')
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertEqual(rows[2]['name'], 'Per Atle Bjørkum')
        self.assertEqual(rows[3]['pos'], 4)
        self.assertEqual(rows[3]['name'], 'Svein Arne Hagen')

    def test_dm_felt_fin_klasse_m_row_club_with_suffix(self):
        sec = find_champ_section(self.detail, 'dm', 'DM: Felt Fin', 'M')
        row = sec['rows'][3]
        self.assertEqual(row['club'], 'Årdal Sportsskyttarlag - pistol')

    def test_dm_classes_k_and_v55(self):
        k = find_champ_section(self.detail, 'dm', 'DM: Felt Fin', 'K')
        self.assertEqual(k['rows'][0]['medal'], 'Gull')
        self.assertEqual(k['rows'][0]['name'], 'Andrine Hagheim')
        v55 = find_champ_section(self.detail, 'dm', 'DM: Felt Fin', 'V55')
        self.assertEqual(v55['rows'][0]['medal'], 'Gull')
        self.assertEqual(v55['rows'][0]['name'], 'Tor Olav Sande')

    def test_dm_rows_have_ten_stand_pairs(self):
        for sec in self.detail['dm']['sections']:
            for row in sec['rows']:
                self.assertEqual(len(row['series']), 10, row['name'])
                for cell in row['series']:
                    self.assertIsInstance(cell[0], int)
                    self.assertIsInstance(cell[1], int)

    def test_no_km_key_when_only_dm(self):
        self.assertNotIn('km', self.detail)


class ParseInrXBaneKmLagSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-bane-km.pdf'))

    def test_km_hurtig_sp_pistol_klasse_a_medals(self):
        sec = find_champ_section(self.detail, 'km', 'KM: Hurtig Sp Pistol', 'Å')
        rows = sec['rows']
        self.assertEqual(rows[0]['medal'], 'Gull')
        self.assertEqual(rows[0]['name'], 'Tore Vrålstad')
        self.assertEqual(rows[0]['sum'], 574)
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[1]['name'], 'Robert Ilievski')
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertEqual(rows[2]['name'], 'Stian Rustøen')

    def test_km_lag_team_with_members(self):
        lag = find_champ_lag(self.detail, 'km', 'KM Lag: Hurtig Sp Pistol')
        team = lag['teams'][0]
        self.assertEqual(team['team'], 'GPK 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 1689)
        self.assertEqual(team['ix'], 36)
        self.assertEqual(team['series'][0], [284, None])
        self.assertEqual(
            [m['name'] for m in team['members']],
            ['Tore Vrålstad', 'Stian Rustøen', 'Arne Landsverk'],
        )
        for member in team['members']:
            self.assertEqual(member['klasse'], 'Å')

    def test_lag_second_team_keeps_pos(self):
        lag = find_champ_lag(self.detail, 'km', 'KM Lag: Hurtig Sp Pistol')
        second = lag['teams'][1]
        self.assertEqual(second['team'], 'GPK 2')
        self.assertEqual(second['pos'], 2)
        self.assertNotIn('medal', second)
        self.assertEqual(len(second['members']), 3)

    def test_open_sections_still_parsed_as_ovelser(self):
        navn = {o['navn'] for o in self.detail['ovelser']}
        self.assertIn('Hurtig Sp Pistol', navn)


class ParseInrXLagRobustness(unittest.TestCase):
    def test_fused_team_cells_parse_with_tight_tolerance(self):
        """inrX 1.6.3 lag tables print team cells so close that the
        default text extraction fuses them ('24/13' + '22/3' ->
        '24/1322/3'); the tight x_tolerance keeps them apart."""
        with pdfplumber.open(os.path.join(FIXTURES, 'inrx-felt-fused.pdf')) as pdf:
            detail = parse_result(pdf)
        lag = find_champ_lag(detail, 'km', 'KM Lag: Felt Magnum-2')
        team = lag['teams'][0]
        self.assertEqual(team['team'], 'Rena')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(len(team['series']), 10)
        self.assertEqual(team['series'][0], [24, 13])
        self.assertEqual(team['series'][1], [22, 3])
        self.assertEqual(team['ix'], 91)
        self.assertEqual(team['sum'], 243)
        self.assertEqual(
            [m['name'] for m in team['members']],
            ['Arne Che Sveen', 'Karl Egil Hanevik', 'Arne Granerud'],
        )
        second = lag['teams'][1]
        self.assertEqual(second['team'], 'Brumunddal')
        self.assertEqual(second['pos'], 2)
        self.assertEqual(len(second['series']), 10)

    def test_member_line_before_any_team_is_skipped_not_crashed(self):
        text = '\n'.join([
            'KM Lag: X :: Klasse Å 1 2 3 4 5 6 iX Sum',
            'Ola Nordmann (Å) 11 574',
            'Gull GPK 1 99 98 97 96 95 94 11 574',
            'Per Hansen (Å) 5 200',
        ])
        detail = parse_inrx(text)
        lag = detail['km']['lag'][0]
        self.assertEqual(len(lag['teams']), 1)
        team = lag['teams'][0]
        self.assertEqual(team['team'], 'GPK 1')
        self.assertEqual([m['name'] for m in team['members']], ['Per Hansen'])


class ParseInrxLagOvelser(unittest.TestCase):
    """v15: 'Lag: '/'Mix-lag: ' øvelser parse as team tables inside
    the øvelser list. Their team lines used to parse as fused person
    rows ('Gull Greipstad PK1' as a name, the medal kept fused) and
    the member sublines ('Name (Klasse) ix sum' — no series) were
    dropped by the person-row grammar; they now carry the same team
    shape as the championship lag sections, members included.

    Fixture: comp 02afbbe1 (felt 2024, NM), inrX 1.9.0.0."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-lag-ovelse.pdf'))

    def test_first_team_with_series_and_members(self):
        teams = find_lag_class(self.detail, 'Lag: Felt Fin', 'Å')['teams']
        gull = teams[0]
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['team'], 'Greipstad PK1')
        self.assertEqual(gull['ix'], 76)
        self.assertEqual(gull['sum'], 318)
        self.assertEqual(gull['series'][:2], [[27, 0], [36, 15]])
        self.assertEqual(
            [(m['name'], m['klasse'], m['ix'], m['sum'])
             for m in gull['members']],
            [('Tore Vrålstad', 'M', 26, 107),
             ('Ingunn Marie Engelsen', 'K', 22, 106),
             ('Arne Landsverk', 'M', 28, 105)],
        )

    def test_silver_and_pos_ranked_teams(self):
        teams = find_lag_class(self.detail, 'Lag: Felt Fin', 'Å')['teams']
        solv = teams[1]
        self.assertEqual(solv['medal'], 'Sølv')
        self.assertEqual(solv['team'], 'Bærum PK')
        self.assertEqual(solv['sum'], 310)
        self.assertEqual(len(solv['members']), 3)
        pos4 = next(t for t in teams if t.get('pos') == 4)
        self.assertEqual(pos4['team'], 'Bergen PK1')
        self.assertEqual(pos4['sum'], 301)

    def test_second_class_merges_under_same_ovelse(self):
        teams = find_lag_class(self.detail, 'Lag: Felt Fin', 'V')['teams']
        gull = teams[0]
        self.assertEqual(gull['team'], 'Farris SS1')
        self.assertEqual(gull['sum'], 306)
        self.assertEqual(
            [m['name'] for m in gull['members']],
            ['Tormod Strand', 'Bjørn Einar Norén', 'Per Arve Iversen'],
        )

    def test_mix_lag_is_a_lag_ovelse(self):
        teams = find_lag_class(self.detail, 'Mix-lag: Felt Fin',
                               'Å')['teams']
        self.assertEqual(len(teams), 27)
        gull = teams[0]
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['team'], 'Farris SS1')
        self.assertEqual(gull['sum'], 198)
        self.assertEqual(
            [(m['name'], m['sum']) for m in gull['members']],
            [('Kjetil Skogshagen', 101), ('Mona Gjelstad', 97)],
        )

    def test_lag_ovelser_carry_teams_not_rows(self):
        for o in self.detail['ovelser']:
            if 'lag: ' in o['navn'].lower():
                for c in o['classes']:
                    self.assertNotIn('rows', c, o['navn'])
                    self.assertIn('teams', c, o['navn'])

    def test_ordinary_ovelse_in_same_file_unchanged(self):
        fin = next(o for o in self.detail['ovelser']
                   if o['navn'] == 'Felt Fin')
        counts = {c['klasse']: len(c['rows']) for c in fin['classes']}
        self.assertEqual(counts, {
            'U': 9, 'Jk': 4, 'Jm': 4, 'K': 57, 'M': 220,
            'V55': 105, 'V65': 49, 'V73': 25,
        })
        first = find_row(self.detail, 'Felt Fin', 'U', 'Nikolai Rico Hansen')
        self.assertEqual(first['medal'], 'Gull')
        self.assertEqual(first['sum'], 95)


class ParseInrXMedalRows(unittest.TestCase):
    """inrX open øvelser print championship podiums with the medal as
    the first word ('Gull <name> <club> …'); NM comps carry all their
    results this way, so without the strip every podium row fails
    person matching and no mestere nm sections appear. Person øvelser
    now strip the medal into a row field (the KM/DM tables always
    did); Lag/Mix-lag øvelser are team tables — see
    ParseInrxLagOvelser. Multi-word club place parts ('Horten og
    Omegn PK', 'Nedre Eiker PK') used to leak into the name; the
    split now absorbs the connector pair and place-forming prefix.

    Fixture: comp 620ff3da (felt 2025, NM Spesialrevolver &
    Spesialpistol), inrX 1.9.1.0."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-nm-medal.pdf'))

    def test_person_ovelse_strips_medal_into_row_field(self):
        row = find_row(self.detail, 'Felt Sp-Pistol', 'U', 'Philip Thorshaug')
        self.assertEqual(row['medal'], 'Gull')
        self.assertNotIn('pos', row)
        self.assertEqual(row['name'], 'Philip Thorshaug')
        self.assertEqual(row['club'], 'Horten og Omegn Pistolklubb')

    def test_og_connector_place_part_stays_in_club(self):
        row = find_row(self.detail, 'Felt Sp-Revolver', 'U',
                       'Lucas Sebastian Sivertsen-Ekdahl')
        self.assertEqual(row['medal'], 'Bronse')
        self.assertEqual(row['club'], 'Horten og Omegn Pistolklubb')

    def test_directional_place_prefix_stays_in_club(self):
        rows = [r for c in next(o['classes'] for o in self.detail['ovelser']
                               if o['navn'] == 'Felt Sp-Pistol')
                for r in c['rows'] if r.get('name') == 'Kjetil Bromark']
        medal_row = next(r for r in rows if r.get('medal') == 'Bronse')
        # Clean since the omsk-count fix: this row's tail carries a bare
        # count, and the pre-fix parse slid its first series cell into
        # the club ('… Pistolklubb 8/5').
        self.assertEqual(medal_row['club'], 'Nedre Eiker Pistolklubb')
        pos_row = find_row(self.detail, 'Felt Sp-Revolver', 'Å',
                           'Kjetil Bromark')
        self.assertEqual(pos_row['pos'], 43)
        self.assertEqual(pos_row['club'], 'Nedre Eiker Pistolklubb')
        self.assertNotIn('medal', pos_row)

    def test_plain_two_word_club_split_unchanged(self):
        row = find_row(self.detail, 'Felt Sp-Revolver', 'Å', 'Tore Vrålstad')
        self.assertEqual(row['medal'], 'Gull')
        self.assertEqual(row['name'], 'Tore Vrålstad')
        self.assertEqual(row['club'], 'Greipstad Pistolklubb')

    def test_lag_ovelse_is_a_team_table(self):
        teams = find_lag_class(self.detail, 'Lag: Felt Sp-Pistol',
                               'Å')['teams']
        gull = teams[0]
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['team'], 'Brumunddal Pistolklubb 1 SP-Pistol')
        self.assertTrue(gull['members'])

    def test_mix_lag_ovelse_is_a_team_table(self):
        teams = find_lag_class(self.detail, 'Mix-lag: Felt Sp-Pistol',
                               'Å')['teams']
        gull = teams[0]
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['team'], 'Bjørkelangen Pistolklubb SP-Pistol')
        self.assertTrue(gull['members'])

    def test_place_prefix_rules_on_synthetic_text(self):
        text = '\n'.join([
            'Felt Grov :: Klasse Å 1 2 3 4 5 6 7 8 9 10 iX Sum',
            'Gull Per Hansen Tønsberg og Omegn PK 10/5 10/5 10/5 10/5'
            ' 10/5 10/5 10/5 10/5 10/5 10/5 55 505',
            '1 Kari Nordmann Øvre Eiker SK 10/5 10/5 10/5 10/5 10/5'
            ' 10/5 10/5 10/5 10/5 10/5 55 505',
        ])
        detail = parse_inrx(text)
        gull = find_row(detail, 'Felt Grov', 'Å', 'Per Hansen')
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['club'], 'Tønsberg og Omegn PK')
        pos = find_row(detail, 'Felt Grov', 'Å', 'Kari Nordmann')
        self.assertEqual(pos['club'], 'Øvre Eiker SK')


class ParseInrxOmskTail(unittest.TestCase):
    """inrX 1.9.x felt-NM files print trailing columns the row grammar
    rejected: an omsk column the header may name 'Omsk' (the parser
    only knew 'Oppr') or omit entirely while rows still carry the
    letter, sometimes with a count ('A 4'), star-prefixed prizes
    ('*2229') and prize-less letter tails ('… 55 C'). Every normal row
    failed the tail grammar and was silently dropped — only the DNS/DNF
    listing parsed — so whole championships produced empty podiums and
    vanished from the mestere index (the felt-NM Fin/Grov/Revolver/
    Militær comps).

    Fixture: comp 02afbbe1 (felt 2024, NM Feltpistol - Finpistol),
    inrX 1.9.0.0 — 473 starters, all in the Felt Fin øvelse."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-omsk-tail.pdf'))

    def ovelse(self):
        return next(o for o in self.detail['ovelser']
                    if o['navn'] == 'Felt Fin')

    def test_letter_between_sum_and_premie_parses(self):
        # class U headers print 'iX Sum Premie' — no oppr column —
        # yet the rows carry the letter anyway
        row = find_row(self.detail, 'Felt Fin', 'U', 'Nikolai Rico Hansen')
        self.assertEqual(row['medal'], 'Gull')
        self.assertEqual(row['name'], 'Nikolai Rico Hansen')
        self.assertEqual(row['club'], 'Kongsvinger Sportsskyttere')
        self.assertEqual(row['ix'], 18)
        self.assertEqual(row['sum'], 95)
        self.assertEqual(row['oppr'], 'B')
        self.assertEqual(row['premie'], 315)
        self.assertEqual(row['series'][0], [9, 0])

    def test_letter_without_premie_parses(self):
        # '… 5 55 C': the prize is simply not printed for low rows
        row = find_row(self.detail, 'Felt Fin', 'U', 'Marco Hardeland')
        self.assertEqual(row['pos'], 4)
        self.assertEqual(row['sum'], 55)
        self.assertEqual(row['oppr'], 'C')
        self.assertNotIn('premie', row)

    def test_omsk_count_pair_with_star_prize(self):
        # 'A 4 *2229': letter + count + star-prefixed prize; the count
        # has no schema slot and is dropped, the star is stripped
        row = find_row(self.detail, 'Felt Fin', 'M', 'Simon Øyvind Sørfosbog')
        self.assertEqual(row['medal'], 'Gull')
        self.assertEqual(row['sum'], 107)
        self.assertEqual(row['oppr'], 'A')
        self.assertEqual(row['premie'], 2229)

    def test_omsk_count_pair_with_plain_prize(self):
        # 'B 2 600': the count reads as its own token between the
        # letter and the prize — the prize stays the last token
        row = find_row(self.detail, 'Felt Fin', 'K', 'Kasia Røe')
        self.assertEqual(row['medal'], 'Sølv')
        self.assertEqual(row['sum'], 102)
        self.assertEqual(row['oppr'], 'B')
        self.assertEqual(row['premie'], 600)

    def test_dnf_rows_still_parse(self):
        row = find_row(self.detail, 'Felt Fin', 'M', 'Gustav Tisthamar')
        self.assertEqual(row['status'], 'DNF')
        self.assertEqual(row['sum'], 49)

    def test_full_coverage_deltakere(self):
        # the comp prints 'Deltakere / Starter: 473 / 473' and Felt Fin
        # is the whole person program — the silent-drop signature this
        # fixture pins must never come back
        classes = self.ovelse()['classes']
        counts = {c['klasse']: len(c['rows']) for c in classes}
        self.assertEqual(counts, {'U': 9, 'Jk': 4, 'Jm': 4, 'K': 57,
                                   'M': 220, 'V55': 105, 'V65': 49,
                                   'V73': 25})
        self.assertEqual(sum(counts.values()), 473)


class ParseInrxOmskCount(unittest.TestCase):
    """inrX felt files can print a BARE NUMERIC omsk count after the
    sum ('… iX Sum Omsk Premie' — e.g. '4 56 4 144'). The tail grammar
    only knew the letter forms, so the whole tail slid by one: the
    count read as sum, the real sum as ix, the real ix was absorbed as
    a series cell, and the first series cell slid into the club
    ('Stavanger Pistolklubb 6/0'). 97 rows corpus-wide carried the
    corruption signature (club ending in a series cell).

    Fixture: comp a56fe089 (felt 2026, NM Spesialfelt SP/SR),
    inrX 1.9.1.0."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-omsk-count.pdf'))

    def find(self, ovelse, klasse, name):
        return find_row(self.detail, ovelse, klasse, name)

    def test_omsk_count_row_parses_without_sliding(self):
        row = self.find('Felt Sp-Revolver', 'U', 'Isabella Finnestad Brandsø')
        self.assertEqual(row['medal'], 'Gull')
        self.assertEqual(row['club'], 'Stavanger Pistolklubb',
                         'the first series cell stays out of the club')
        self.assertEqual(row['ix'], 4)
        self.assertEqual(row['sum'], 56, 'the real sum, not the omsk count')
        self.assertEqual(row['premie'], 144)
        self.assertEqual(row['series'][0], [6, 0])
        self.assertEqual(len(row['series']), 10)

    def test_omsk_count_on_senior_rows(self):
        ingar = self.find('Felt Sp-Revolver', 'Å', 'Ingar Solberg')
        self.assertEqual(ingar['ix'], 13)
        self.assertEqual(ingar['sum'], 90)
        self.assertEqual(ingar['club'], 'Sunndal Sportsskytterklubb')
        adrian = self.find('Felt Sp-Revolver', 'Å', 'Adrian Nørstebø Tollefsen')
        self.assertEqual(adrian['ix'], 13)
        self.assertEqual(adrian['sum'], 90)
        bjorn = self.find('Felt Sp-Revolver', 'Å', 'Bjørn Johannessen')
        self.assertEqual(bjorn['ix'], 16)
        self.assertEqual(bjorn['sum'], 90)
        self.assertEqual(bjorn['pos'], 4)

    def test_rows_without_the_count_still_parse(self):
        arne = self.find('Felt Sp-Revolver', 'Å', 'Arne Landsverk')
        self.assertEqual(arne['ix'], 20)
        self.assertEqual(arne['sum'], 92)
        self.assertEqual(arne['premie'], 1478)
        iver = self.find('Felt Sp-Revolver', 'U', 'Iver Aamold Olden')
        self.assertEqual(iver['ix'], 9)
        self.assertEqual(iver['sum'], 56)


class ParsePlainNo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(fixture_text('plain-no.pdf'))

    def test_klasse_c_row_1(self):
        row = find_row(self.detail, 'Silhuett', 'C', 'Raymond Thorjussen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Porsgrunn Pk')
        self.assertEqual(
            row['series'],
            [[95, 0], [92, 1], [82, 2], [90, 3], [83, 2], [63, 0]],
        )
        self.assertEqual(row['ix'], 8)
        self.assertEqual(row['sum'], 505)

    def test_klasse_d_exists(self):
        row = find_row(self.detail, 'Silhuett', 'D', 'Bjørnar Vestnes')
        self.assertEqual(row['pos'], 1)

    def test_ovelse_navn_comes_from_program_header(self):
        self.assertEqual(
            [o['navn'] for o in self.detail['ovelser']], ['Silhuett']
        )

    def test_generator_stamp(self):
        self.assertEqual(self.detail['generator'], 'plain-NO')


class ParsePlainNoWrappedName(unittest.TestCase):
    """A wrapped name sandwiches its row line: the name halves print
    on the lines around a row whose own region carries only the club
    (NM Standardpistol 2023 Junior Kvinner: 'Hannah Elisabeth Tombre'
    / '3 Tromsø PK … Bronse' / 'Christensen'). The row reconstructs
    the full name and takes the club-only region as its club."""

    def test_three_line_name_sandwich(self):
        detail = parse_plain_no(
            'Program : Standardpistol\n'
            'Stevne : NM\n'
            'Klasse Junior Kvinner Klubb 1 2 3 4 5 6 ( * ) Sum Premie\n'
            '1 Malin Vik Ørland SS 83 89 69 83 88 77 7x 489 390 Gull\n'
            '2 Emmeline Ekrem Bryhn Tromsø PK 81 86 83 78 70 65 4x 463 Sølv\n'
            'Hannah Elisabeth Tombre\n'
            '3 Tromsø PK 62 67 38 74 73 52 1x 366 Bronse\n'
            'Christensen\n'
            'Klasse Menn Klubb 1 2 3 4 5 6 ( * ) Sum Premie\n'
            '1 Pål Hembre Bærum PK 97 97 96 96 95 96 22x 577 650 Gull\n')
        jk = find_class(detail, 'Standardpistol', 'Junior Kvinner')['rows']
        self.assertEqual(len(jk), 3)
        self.assertEqual(jk[0]['name'], 'Malin Vik')
        self.assertEqual(jk[1]['name'], 'Emmeline Ekrem Bryhn')
        hannah = jk[2]
        self.assertEqual(hannah['name'],
                         'Hannah Elisabeth Tombre Christensen')
        self.assertEqual(hannah['club'], 'Tromsø PK')
        self.assertEqual(hannah['sum'], 366)
        self.assertEqual(hannah['medal'], 'Bronse')
        # the trailing fragment must not leak into the next class
        menn = find_class(detail, 'Standardpistol', 'Menn')['rows']
        self.assertEqual(menn[0]['name'], 'Pål Hembre')

    def test_ny_norsk_rekord_never_becomes_a_name_fragment(self):
        detail = parse_plain_no(
            'Program : Silhuett\n'
            'Klasse Veteran 55 Klubb 1 2 3 4 5 6 ( * ) Sum Premie\n'
            '1 Erik Bækkevold Brumunddal PK 95 96 95 91 91 95 11x 563 650 Gull\n'
            'Ny norsk rekord\n'
            '2 Stjørdal SSK 90 91 89 92 88 90 5x 540 Sølv\n')
        rows = find_class(detail, 'Silhuett', 'Veteran 55')['rows']
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['name'], 'Stjørdal SSK')


class ParsePlainNoDispatch(unittest.TestCase):
    def test_parse_result_routes_plain_no(self):
        path = os.path.join(FIXTURES, 'plain-no.pdf')
        with pdfplumber.open(path) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 'plain-NO')
        self.assertTrue(detail['ovelser'])


class ParsePlainNoBareTails(unittest.TestCase):
    """The dominant plain-NO shape (AlphaReg 2022+): bare integer
    series cells, a bare or absent ix after the sum, premie as int
    or plusnum — pinned on the A-shape specimen fixture."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(fixture_text('plain-no-empty.pdf'))

    def test_one_ovelse_four_classes_25_rows(self):
        self.assertEqual([o['navn'] for o in self.detail['ovelser']],
                         ['25m Standardpistol'])
        counts = {c['klasse']: len(c['rows'])
                  for c in self.detail['ovelser'][0]['classes']}
        self.assertEqual(counts, {'A': 2, 'B': 7, 'C': 12, 'D': 4})
        self.assertEqual(sum(counts.values()), 25,
                         'matches Antall deltakere : 5P 25')

    def test_klasse_a_row_1(self):
        row = find_row(self.detail, '25m Standardpistol', 'A',
                       'Bjørn Martin Bruun')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Trondheim Sportsskyttere')
        self.assertEqual(row['series'], [
            [94, None], [94, None], [88, None],
            [90, None], [90, None], [84, None],
        ])
        self.assertEqual(row['ix'], 7)
        self.assertEqual(row['sum'], 540)
        self.assertEqual(row['premie'], 86)

    def test_klasse_a_row_2_has_ix_but_no_premie(self):
        row = find_row(self.detail, '25m Standardpistol', 'A', 'Roar Hembre')
        self.assertEqual(row['club'], 'Trondheim Sportsskyttere')
        self.assertEqual(row['series'], [
            [88, None], [90, None], [84, None],
            [89, None], [79, None], [91, None],
        ])
        self.assertEqual(row['ix'], 8)
        self.assertEqual(row['sum'], 521)
        self.assertNotIn('premie', row)

    def test_plusnum_premie_stores_the_int_sum(self):
        row = find_row(self.detail, '25m Standardpistol', 'B',
                       'Jan Arild Myrhaug')
        self.assertEqual(row['club'], 'Trondhjems Pistolklubb Tpk')
        self.assertEqual(row['series'], [
            [87, None], [96, None], [96, None],
            [87, None], [91, None], [91, None],
        ])
        self.assertEqual(row['ix'], 8)
        self.assertEqual(row['sum'], 548)
        self.assertEqual(row['premie'], 205, '155+50 prints as its sum')

    def test_zero_ix_row(self):
        row = find_row(self.detail, '25m Standardpistol', 'D',
                      'Halvard Nordfjæran')
        self.assertEqual(row['club'], 'Stjørdal Pistolklubb')
        self.assertEqual(row['series'], [
            [52, None], [62, None], [56, None],
            [59, None], [47, None], [57, None],
        ])
        self.assertEqual(row['ix'], 0)
        self.assertEqual(row['sum'], 333)
        self.assertNotIn('premie', row)

    def test_relist_and_lag_lines_attach_nothing(self):
        # the DM/KM re-list pages (37 Gull./Sølv./Bronse./N.-prefixed
        # rows) and the Lagskyting team lines (3) print after the
        # open-stevne tables and must not land in class D
        names = [r['name'] for c in self.detail['ovelser'][0]['classes']
                 for r in c['rows']]
        self.assertEqual(names.count('Tor Helge Haltvik'), 1,
                         'the DM re-list copy must not attach again')
        self.assertEqual(len(find_class(
            self.detail, '25m Standardpistol', 'D')['rows']), 4)
        self.assertEqual(len(self.detail['ovelser']), 1,
                         'no Lag: øvelse — the AlphaReg team lines '
                         'match no team grammar')


class ParsePlainNoMarkedIx(unittest.TestCase):
    """The 2021 x/star-marked ix variants, the ix-before-sum order,
    Kirkenes premie forms, and the trailing Finale marker — pinned on
    inline text (the corpus specimens are not committed fixtures)."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            'Stevne : Åpent stevne\n'
            'Program : Fin- og grovpistol\n'
            'Klasse A\n'
            '1 Håvard Hoff Ørland SS 93 93 94 92 97 95 12* 564 43+16\n'
            'Klasse B\n'
            '1 Raymond Thorjussen Porsgrunn Pk 94 85 88 83 75 81 506 7x\n'
            'Klasse C\n'
            '1 Stig Nordeng Farris SS 97 99 93 95 89 79 552 9*\n'
            'Klasse D\n'
            '1 Morten Jørgensen Kirkenes Pistolklubb 93 93 91 93 94 92'
            ' 556 5 kr 30,00 B\n'
            '2 Ingve Tobiassen Vadsø Sportskytterklubb 67 59 80 52 47 77'
            ' 382 C\n'
            'Klasse E\n'
            '1 JENSSEN Johnny Mo Pk 96 93 89 92 91 95 13x 556 714 Finale\n'
            'Klasse F\n'
            '1 Sondre Risan Haltvik Frosta SSL 92 92 96 90 90 93 11x'
            ' 553 432 + 220 Gull\n'
            'Tor Hoffs minnepokal\n'
            '1 2 3 (*) Sum\n'
            '1 Viggo Olden Ørland SS 96 90 95 4* 281 Napp i pokalen\n'
            '2 Håvard Hoff Ørland SS 93 93 94 6* 280\n'
        )

    def test_ix_before_sum_star_marked(self):
        row = find_row(self.detail, 'Fin- og grovpistol', 'A', 'Håvard Hoff')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Ørland SS')
        self.assertEqual(row['series'], [
            [93, None], [93, None], [94, None],
            [92, None], [97, None], [95, None],
        ])
        self.assertEqual(row['ix'], 12)
        self.assertEqual(row['sum'], 564)
        self.assertEqual(row['premie'], 59, '43+16 prints as its sum')

    def test_ix_after_sum_x_marked(self):
        row = find_row(self.detail, 'Fin- og grovpistol', 'B',
                       'Raymond Thorjussen')
        self.assertEqual(row['club'], 'Porsgrunn Pk')
        self.assertEqual(row['series'], [
            [94, None], [85, None], [88, None],
            [83, None], [75, None], [81, None],
        ])
        self.assertEqual(row['ix'], 7)
        self.assertEqual(row['sum'], 506)
        self.assertNotIn('premie', row)

    def test_star_variant_treats_the_star_like_x(self):
        row = find_row(self.detail, 'Fin- og grovpistol', 'C', 'Stig Nordeng')
        self.assertEqual(row['ix'], 9)
        self.assertEqual(row['sum'], 552)

    def test_kr_premie_and_premiegruppe_letter(self):
        row = find_row(self.detail, 'Fin- og grovpistol', 'D',
                       'Morten Jørgensen')
        self.assertEqual(row['ix'], 5)
        self.assertEqual(row['sum'], 556)
        self.assertEqual(row['premie'], 30, 'kr 30,00 prints as its kr amount')
        self.assertEqual(set(row), {'pos', 'name', 'club', 'series',
                                    'ix', 'sum', 'premie'},
                         'the premiegruppe letter is not stored')
        letter_only = find_row(self.detail, 'Fin- og grovpistol', 'D',
                               'Ingve Tobiassen')
        self.assertEqual(letter_only['sum'], 382)
        self.assertNotIn('ix', letter_only, 'the row prints no ix at all')
        self.assertNotIn('premie', letter_only)

    def test_finale_marker_is_captured(self):
        row = find_row(self.detail, 'Fin- og grovpistol', 'E', 'Johnny Jenssen')
        self.assertEqual(row['club'], 'Mo Pk')
        self.assertEqual(row['ix'], 13)
        self.assertEqual(row['sum'], 556)
        self.assertEqual(row['premie'], 714)
        self.assertTrue(row['finale'],
                        'the trailing Finale word is a marker, not a column')
        self.assertEqual(set(row), {'pos', 'name', 'club', 'series',
                                   'ix', 'sum', 'premie', 'finale'})

    def test_spaced_plusnum_premie(self):
        # the 2024 NM prints space the plusnum out ('432 + 220')
        row = find_row(self.detail, 'Fin- og grovpistol', 'F',
                       'Sondre Risan Haltvik')
        self.assertEqual(row['club'], 'Frosta SSL')
        self.assertEqual(row['ix'], 11)
        self.assertEqual(row['sum'], 553)
        self.assertEqual(row['premie'], 652)
        self.assertEqual(row['medal'], 'Gull')

    def test_pokal_table_rows_do_not_attach(self):
        # the pokal's anonymous '1 2 3 (*) Sum' table has no Klasse
        # line; its rows must not land in the previous class
        self.assertEqual(
            len(find_class(self.detail, 'Fin- og grovpistol', 'E')['rows']),
            1, 'Viggo Olden and Håvard Hoff stay out of Klasse E')


class ParsePlainNoNm(unittest.TestCase):
    """The NM championship shape (bane 2023–25): Klasse lines with the
    column header on the same line, medals in the row tail, 'Ny
    norsk rekord' lines between rows, and Lagskyting team sections."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(fixture_text('plain-no-nm.pdf'))

    def test_ovelse_and_klasse_names_cut_at_klubb(self):
        self.assertEqual(self.detail['ovelser'][0]['navn'],
                         'Hurtigpistol grov')
        self.assertEqual(
            [c['klasse'] for c in self.detail['ovelser'][0]['classes']],
            ['Åpen', 'Junior', 'V55', 'V65', 'V73'])

    def test_row_counts_match_deltakere(self):
        counts = {c['klasse']: len(c['rows'])
                  for c in self.detail['ovelser'][0]['classes']}
        self.assertEqual(counts,
                         {'Åpen': 36, 'Junior': 4, 'V55': 16,
                          'V65': 7, 'V73': 1})
        self.assertEqual(sum(counts.values()), 64,
                         'matches Antall deltakere : 64')

    def test_apen_row_1(self):
        row = find_row(self.detail, 'Hurtigpistol grov', 'Åpen', 'Pål Hembre')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bærum PK')
        self.assertEqual(row['series'], [
            [97, None], [98, None], [96, None],
            [96, None], [95, None], [96, None],
        ])
        self.assertEqual(row['ix'], 22)
        self.assertEqual(row['sum'], 578)
        self.assertEqual(row['premie'], 1269, '949+320 prints as its sum')
        self.assertEqual(row['medal'], 'Gull')

    def test_apen_row_2(self):
        row = find_row(self.detail, 'Hurtigpistol grov', 'Åpen', 'Lasse Hovd')
        self.assertEqual(row['pos'], 2)
        self.assertEqual(row['club'], 'Bærum PK')
        self.assertEqual(row['series'], [
            [96, None], [97, None], [97, None],
            [98, None], [91, None], [99, None],
        ])
        self.assertEqual(row['ix'], 16)
        self.assertEqual(row['sum'], 578)
        self.assertEqual(row['premie'], 832)
        self.assertEqual(row['medal'], 'Sølv')

    def test_apen_row_13_has_no_premie_or_medal(self):
        row = find_row(self.detail, 'Hurtigpistol grov', 'Åpen', 'Erik Eknes')
        self.assertEqual(row['pos'], 13)
        self.assertEqual(row['club'], 'Numedal SSK')
        self.assertEqual(row['series'], [
            [93, None], [99, None], [92, None],
            [92, None], [91, None], [94, None],
        ])
        self.assertEqual(row['ix'], 11)
        self.assertEqual(row['sum'], 561)
        self.assertNotIn('premie', row)
        self.assertNotIn('medal', row)

    def test_junior_row_1(self):
        row = find_row(self.detail, 'Hurtigpistol grov', 'Junior',
                      'Kristoffer Helgøy Henriksen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Sola PK')
        self.assertEqual(row['series'], [
            [94, None], [95, None], [83, None],
            [93, None], [81, None], [86, None],
        ])
        self.assertEqual(row['ix'], 7)
        self.assertEqual(row['sum'], 532)
        self.assertEqual(row['premie'], 390)
        self.assertEqual(row['medal'], 'Gull')

    def test_row_attaches_across_ny_norsk_rekord(self):
        row = find_row(self.detail, 'Hurtigpistol grov', 'V55',
                      'Erik Bækkevold')
        self.assertEqual(row['club'], 'Brumunddal PK')
        self.assertEqual(row['series'], [
            [95, None], [96, None], [95, None],
            [91, None], [91, None], [95, None],
        ])
        self.assertEqual(row['ix'], 11)
        self.assertEqual(row['sum'], 563)
        self.assertEqual(row['premie'], 650)
        self.assertEqual(row['medal'], 'Gull')

    def test_lag_ovelser_follow_the_lag_convention(self):
        self.assertEqual([o['navn'] for o in self.detail['ovelser'][1:]],
                         ['Lag: Hurtigpistol grov Åpen',
                          'Lag: Hurtigpistol grov Veteran'])

    def test_lag_open_team_1(self):
        teams = find_lag(self.detail,
                         'Lag: Hurtigpistol grov Åpen')['classes'][0]['teams']
        self.assertEqual(len(teams), 10)
        team = teams[0]
        self.assertEqual(team['pos'], 1)
        self.assertEqual(team['team'], 'Bærum PK 1')
        self.assertEqual(team['sum'], 1707)
        self.assertEqual(team['ix'], 40)
        self.assertEqual(team['medal'], 'Gull', 'from Gullplakett')
        self.assertEqual([(m['name'], m['sum'], m['ix'])
                          for m in team['members']],
                         [('Lasse Hovd', 578, 16),
                          ('Eirik Sjemmedal Ekeberg', 569, 15),
                          ('Frank Lien', 560, 9)])

    def test_lag_veteran_teams(self):
        teams = find_lag(self.detail, 'Lag: Hurtigpistol grov Veteran'
                         )['classes'][0]['teams']
        self.assertEqual(len(teams), 2)
        self.assertEqual((teams[0]['team'], teams[0]['sum'],
                          teams[0]['ix'], teams[0]['medal']),
                         ('Hamar SSK', 1601, 31, 'Gull'))
        self.assertEqual((teams[1]['team'], teams[1]['sum'], teams[1]['ix']),
                         ('Ørland SS', 1553, 26))
        self.assertNotIn('medal', teams[1])

    def test_mestere_index_sections(self):
        # the pipeline consequence: rows with pos + medals flow the
        # comp into nm sections, and the Lag: øvelser into nmLag
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nm']],
                         [('Hurtigpistol grov', k)
                          for k in ('Åpen', 'Junior', 'V55', 'V65', 'V73')])
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nmLag']],
                         [('Hurtigpistol grov Åpen', 'Åpen'),
                          ('Hurtigpistol grov Veteran', 'Veteran')])
        apen = sections['nm'][0]
        self.assertEqual([(p['medal'], p['name']) for p in apen['podium']],
                         [('Gull', 'Pål Hembre'),
                          ('Sølv', 'Lasse Hovd'),
                          ('Bronse', 'Ole-Harald Aas')])
        lag_podium = sections['nmLag'][0]['podium']
        self.assertEqual(lag_podium[0]['team'], 'Bærum PK 1')
        self.assertEqual(lag_podium[0]['sum'], 1707)
        self.assertEqual([m['name'] for m in lag_podium[0]['members']],
                         ['Lasse Hovd', 'Eirik Sjemmedal Ekeberg',
                          'Frank Lien'])


class ParsePlainNoSilhuett2024(unittest.TestCase):
    """The silhuett-NM 2024 print: two-line Klasse headers with a
    stranded Sum, surname-first main rows, DNS rows in the class
    tables, finale sections to skip, and the comma-form lag member."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-silhuett-2024.pdf'))

    def test_klasse_names_lose_the_stranded_sum(self):
        self.assertEqual(self.detail['ovelser'][0]['navn'], 'Silhuettpistol')
        self.assertEqual(
            [c['klasse'] for c in self.detail['ovelser'][0]['classes']],
            ['Åpen', 'Junior', 'V55', 'V65', 'V73'],
            'Åpen/Junior print split headers, not Åpen Sum/Junior Sum')

    def test_class_row_counts_match_deltakere(self):
        counts = {c['klasse']: len(c['rows'])
                  for c in self.detail['ovelser'][0]['classes']}
        self.assertEqual(counts,
                         {'Åpen': 32, 'Junior': 8, 'V55': 9,
                          'V65': 4, 'V73': 3})
        self.assertEqual(sum(counts.values()), 56,
                         'matches Antall deltakere : 56 (53 + 3 DNS)')

    def test_apen_row_1_flipped_surname_finale_gull(self):
        # Åpen medals come from the Finaleskyting table (owner ruling);
        # pos 1 Pål Hembre won Gull in the finale — medal stamped, pos
        # stays the qualification rank
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen', 'Pål Hembre')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['series'], [
            [94, None], [99, None], [88, None],
            [94, None], [95, None], [90, None],
        ])
        self.assertEqual(row['ix'], 12)
        self.assertEqual(row['sum'], 560)
        self.assertEqual(row['premie'], 934, '822+112 prints as its sum')
        self.assertEqual(row['medal'], 'Gull')
        self.assertTrue(row['finale'], 'the row prints the Finale marker')
        self.assertEqual(set(row), {'pos', 'name', 'club', 'series',
                                    'ix', 'sum', 'premie', 'medal',
                                    'finale'},
                         'no stray keys — medal is the finale stamp, '
                         'finale is the qualification marker')

    def test_apen_row_12(self):
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen', 'Roar Hembre')
        self.assertEqual(row['pos'], 12)
        self.assertEqual(row['club'], 'Trondheim Sportsskyttere')
        self.assertEqual(row['series'], [
            [89, None], [92, None], [86, None],
            [88, None], [89, None], [92, None],
        ])
        self.assertEqual(row['ix'], 5)
        self.assertEqual(row['sum'], 536)
        self.assertNotIn('premie', row)

    def test_junior_row_1_flipped_surname(self):
        row = find_row(self.detail, 'Silhuettpistol', 'Junior',
                      'Sondre Risan Haltvik')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Frosta SSL')
        self.assertEqual(row['series'], [
            [99, None], [93, None], [84, None],
            [97, None], [91, None], [89, None],
        ])
        self.assertEqual(row['ix'], 13)
        self.assertEqual(row['sum'], 553)
        self.assertEqual(row['premie'], 480)

    def test_v55_row_1_flipped_surname(self):
        row = find_row(self.detail, 'Silhuettpistol', 'V55',
                      'Ingunn Marie Engelsen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Greipstad Pk')
        self.assertEqual(row['series'], [
            [90, None], [87, None], [74, None],
            [89, None], [92, None], [75, None],
        ])
        self.assertEqual(row['ix'], 3)
        self.assertEqual(row['sum'], 507)
        self.assertEqual(row['premie'], 504)
        self.assertEqual(row['medal'], 'Gull')

    def test_dns_rows_keep_name_club_status(self):
        junior = find_row(self.detail, 'Silhuettpistol', 'Junior',
                          'Kristoffer Helgøy Henriksen')
        self.assertEqual(junior['club'], 'Sola Pk')
        self.assertEqual(junior['status'], 'DNS')
        self.assertNotIn('sum', junior)
        v55 = find_row(self.detail, 'Silhuettpistol', 'V55',
                       'Bjørn Harald Vik')
        self.assertEqual(v55['club'], 'Ørland Sportsskyttere')
        self.assertEqual(v55['status'], 'DNS')
        v65 = find_row(self.detail, 'Silhuettpistol', 'V65',
                       'Harald André Knoop')
        self.assertEqual(v65['club'], 'Sola Pk')
        self.assertEqual(v65['status'], 'DNS')

    def test_melendez_row_stays_as_printed(self):
        # 'O.' is not all-alpha, so the surname flip must not fire
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen',
                      'O. MELENDEZ Carlos D.')
        self.assertEqual(row['club'], 'Stavanger Pk')

    def test_finale_sections_do_not_leak_into_the_tables(self):
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual(len(apen), 32)
        # the Finaleskyting/Finaleserie rows are sum-only re-lists
        # of main-table people (sums 20/17/13…), never class rows
        self.assertNotIn(20, [r['sum'] for r in apen])
        self.assertNotIn(17, [r['sum'] for r in apen])

    def test_apen_finale_medals_override_qualification_pos(self):
        # Åpen finale: 1 Pål Hembre Gull, 2 Mattis Czternasty Hembre
        # Sølv, 3 Lasse Hovd Bronse — stamped on the matching qual rows
        # (pos 1/5/6); qual pos 2/3 (no finale medal) get medal: False
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')
        by_pos = {r['pos']: r for r in apen['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')
        self.assertEqual(by_pos[1]['name'], 'Pål Hembre')
        self.assertEqual(by_pos[2]['medal'], False,
                         'Jenssen qual pos 2 did not medal in finale')
        self.assertEqual(by_pos[3]['medal'], False,
                         'Yastrebov qual pos 3 did not medal in finale')
        self.assertEqual(by_pos[5]['medal'], 'Sølv')
        self.assertEqual(by_pos[5]['name'], 'Mattis Czternasty Hembre')
        self.assertEqual(by_pos[6]['medal'], 'Bronse')
        self.assertEqual(by_pos[6]['name'], 'Lasse Hovd')

    def test_junior_finale_medals_override_qualification_pos(self):
        # Junior finale: 1 Hans Wang Nøstvold Gull, 2 Ane Bjørkås
        # Torgersen Sølv, 3 Even Lien Akre Bronse — qual pos 3/2/4;
        # qual pos 1 (Sondre Risan Haltvik) gets medal: False
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')
        by_pos = {r['pos']: r for r in junior['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], False,
                         'Haltvik qual pos 1 did not medal in finale')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(by_pos[3]['medal'], 'Gull')
        self.assertEqual(by_pos[3]['name'], 'Hans Wang Nøstvold')
        self.assertEqual(by_pos[4]['medal'], 'Bronse')
        self.assertEqual(by_pos[4]['name'], 'Even Lien Akre')

    def test_v55_in_table_medals_untouched_by_finale_stamp(self):
        # V55 has no finale section — its printed in-table medals stay
        row = find_row(self.detail, 'Silhuettpistol', 'V55',
                       'Ingunn Marie Engelsen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['medal'], 'Gull')

    def test_finale_overlay_classes_and_rounds(self):
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Åpen', ['Finaleskyting']),
             ('Junior', ['Finaleserie'])])

    def test_finale_overlay_apen_rows(self):
        # the '(so)' marker prints standalone after the sum ('20 (so)
        # Gull') — not a series digit; names given-first here
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Pål Hembre', 'club': 'Bærum Pk',
            'series': [[1, None], [3, None], [2, None], [4, None],
                       [4, None], [1, None], [3, None], [2, None]],
            'sum': 20, 'medal': 'Gull'})
        self.assertEqual(rows[1]['name'], 'Mattis Czternasty Hembre')
        self.assertEqual(rows[1]['sum'], 20)
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[2]['name'], 'Lasse Hovd')
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertNotIn('medal', rows[3])
        self.assertEqual(len(rows), 6)

    def test_finale_overlay_junior_rows(self):
        rows = self.detail['finale'][1]['rounds'][0]['rows']
        self.assertEqual(rows[0]['name'], 'Hans Wang Nøstvold')
        self.assertEqual(rows[0]['club'], 'Tromsø Pk')
        self.assertEqual(rows[0]['sum'], 16)
        self.assertEqual(rows[0]['medal'], 'Gull')
        self.assertEqual(rows[4]['name'], 'Tim Leo Czternasty Hembre')
        self.assertEqual(rows[4]['sum'], 3)
        self.assertEqual(rows[5]['name'], 'Sondre Risan Haltvik')
        self.assertEqual(rows[5]['series'],
                         [[1, None], [1, None], [0, None], [0, None],
                          [0, None], [0, None], [0, None], [0, None]])
        self.assertEqual(len(rows), 6)

    def test_qualification_rows_carry_finale_marker(self):
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual([r['pos'] for r in apen if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')['rows']
        self.assertEqual([r['pos'] for r in junior if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])

    def test_mestere_index_nm_sections_from_finale(self):
        # _classify podiums = the finale's three, not qualification's;
        # the qual top-3 who didn't medal are suppressed (medal: False)
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nm']],
                         [('Silhuettpistol', 'Åpen'),
                          ('Silhuettpistol', 'Junior'),
                          ('Silhuettpistol', 'V55'),
                          ('Silhuettpistol', 'V65'),
                          ('Silhuettpistol', 'V73')])
        apen = sections['nm'][0]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in apen['podium']),
            [('Bronse', 'Lasse Hovd'),
             ('Gull', 'Pål Hembre'),
             ('Sølv', 'Mattis Czternasty Hembre')])
        self.assertEqual(len(apen['podium']), 3,
                         'no duplicate Gull from pos-1 Hembre')
        junior = sections['nm'][1]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in junior['podium']),
            [('Bronse', 'Even Lien Akre'),
             ('Gull', 'Hans Wang Nøstvold'),
             ('Sølv', 'Ane Bjørkås Torgersen')])
        self.assertEqual(len(junior['podium']), 3,
                         'no duplicate Gull from pos-1 Haltvik')

    def test_lag_øvelse_and_comma_member(self):
        teams = find_lag(self.detail,
                         'Lag: Silhuettpistol Åpen')['classes'][0]['teams']
        self.assertEqual(len(teams), 7)
        team = teams[0]
        self.assertEqual(team['pos'], 1)
        self.assertEqual(team['team'], 'Bærum Pk 1')
        self.assertEqual(team['sum'], 1657)
        self.assertEqual(team['ix'], 38)
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual([(m['name'], m['sum'], m['ix'])
                          for m in team['members']],
                         [('Pål Hembre', 560, 12),
                          ('Ole-Harald Aas', 552, 16),
                          ('Lasse Hovd', 545, 10)])
        comma_form = teams[1]['members'][2]
        self.assertEqual((comma_form['name'], comma_form['sum'],
                          comma_form['ix']),
                         ('Lars Erik Fjelldal', 532, 8),
                         'FJELLDAL, Lars Erik flips like the megalink '
                         'surname rule')


class ParsePlainNoSilhuett2023Finale(unittest.TestCase):
    """The silhuett-NM 2023 print (Ørland): finale sections whose rows
    are given-first with a fused '(so)' marker ('3(so)'), and Åpen
    medals that share nobody with the qualification top-3. Medals come
    from the Finaleskyting/Finaleserie tables (owner ruling), stamped
    on the matching qualification rows; non-medaling qual top-3 rows
    get ``medal: False``."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-silhuett-2023.pdf'))

    def test_apen_finale_medals_override_qualification_pos(self):
        # Åpen finale: 1 Runar Magnussen Gull, 2 Ole-Harald Aas Sølv,
        # 3 Pål Hembre Bronse — qual pos 4/2/1; qual pos 3 (Kjell
        # Jomar Heltne, no finale medal) gets medal: False. Nobody in
        # the finale top-3 was a qualification top-3 shooter except
        # Ole-Harald Aas (qual pos 2) and Pål Hembre (qual pos 1).
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')
        by_pos = {r['pos']: r for r in apen['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Bronse',
                         'Pål Hembre qual pos 1 won Bronse in finale')
        self.assertEqual(by_pos[1]['name'], 'Pål Hembre')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Ole-Harald Aas')
        self.assertEqual(by_pos[3]['medal'], False,
                         'Heltne qual pos 3 did not medal in finale')
        self.assertEqual(by_pos[4]['medal'], 'Gull')
        self.assertEqual(by_pos[4]['name'], 'Runar Magnussen')

    def test_junior_finale_medals_override_qualification_pos(self):
        # Junior finale: 1 Kristoffer Helgøy Henriksen Gull, 2 Tim-Leo
        # Hembre Sølv, 3 Even Lien Akre Bronse — qual pos 1/4/2; qual
        # pos 3 (Sondre Risan Haltvik) gets medal: False
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')
        by_pos = {r['pos']: r for r in junior['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')
        self.assertEqual(by_pos[1]['name'], 'Kristoffer Helgøy Henriksen')
        self.assertEqual(by_pos[2]['medal'], 'Bronse')
        self.assertEqual(by_pos[2]['name'], 'Even Lien Akre')
        self.assertEqual(by_pos[3]['medal'], False,
                         'Haltvik qual pos 3 did not medal in finale')
        self.assertEqual(by_pos[4]['medal'], 'Sølv')
        self.assertEqual(by_pos[4]['name'], 'Tim-Leo Hembre')

    def test_v55_in_table_medals_untouched_by_finale_stamp(self):
        row = find_row(self.detail, 'Silhuettpistol', 'V55',
                       'Ingunn Marie Engelsen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['medal'], 'Gull')

    def test_finale_sections_do_not_leak_into_the_tables(self):
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        # finale sums (24/19/15…) never appear as class rows
        self.assertNotIn(24, [r['sum'] for r in apen])
        self.assertNotIn(19, [r['sum'] for r in apen])

    def test_finale_overlay_classes_and_rounds(self):
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Åpen', ['Finaleskyting']),
             ('Junior', ['Finaleserie'])])

    def test_finale_overlay_apen_rows(self):
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Runar Magnussen', 'club': 'Sola PK',
            'series': [[4, None], [4, None], [4, None], [1, None],
                       [3, None], [3, None], [4, None], [1, None]],
            'sum': 24, 'medal': 'Gull'})
        # the '(so)' marker fuses into a series digit ('3(so)') that
        # counts toward the sum
        self.assertEqual(rows[2], {
            'name': 'Pål Hembre', 'club': 'Bærum PK',
            'series': [[2, None], [2, None], [1, None], [3, None],
                       [3, None], [3, None], [1, None]],
            'sum': 15, 'medal': 'Bronse'})
        # 4th place onward carry no medal key
        self.assertEqual(rows[3]['name'], 'Ludvik Hembre')
        self.assertEqual(rows[3]['sum'], 14)
        self.assertNotIn('medal', rows[3])
        self.assertEqual(rows[5]['name'], 'Kjell Jomar Heltne')
        self.assertEqual(rows[5]['series'],
                         [[2, None], [1, None], [1, None], [1, None]])
        self.assertEqual(len(rows), 6)

    def test_finale_overlay_junior_rows(self):
        rows = self.detail['finale'][1]['rounds'][0]['rows']
        self.assertEqual(rows[0]['name'], 'Kristoffer Helgøy Henriksen')
        self.assertEqual(rows[0]['sum'], 9)
        self.assertEqual(rows[0]['medal'], 'Gull')
        self.assertEqual(rows[2]['name'], 'Even Lien Akre')
        self.assertEqual(rows[2]['club'], 'Hafrsfjord PK')
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertEqual(rows[5]['name'], 'Malin Vik')
        self.assertEqual(rows[5]['sum'], 2)
        self.assertEqual(len(rows), 6)

    def test_qualification_rows_carry_finale_marker(self):
        # the Åpen/Junior tables print a trailing 'Finale' word on the
        # 6 finalists each — captured as finale: True
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual([r['pos'] for r in apen if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')['rows']
        self.assertEqual([r['pos'] for r in junior if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])

    def test_mestere_index_nm_sections_from_finale(self):
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nm']],
                         [('Silhuettpistol', 'Åpen'),
                          ('Silhuettpistol', 'Junior'),
                          ('Silhuettpistol', 'V55'),
                          ('Silhuettpistol', 'V65'),
                          ('Silhuettpistol', 'V73')])
        apen = sections['nm'][0]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in apen['podium']),
            [('Bronse', 'Pål Hembre'),
             ('Gull', 'Runar Magnussen'),
             ('Sølv', 'Ole-Harald Aas')])
        self.assertEqual(len(apen['podium']), 3,
                         'no duplicate Bronse from pos-1 Hembre')
        junior = sections['nm'][1]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in junior['podium']),
            [('Bronse', 'Even Lien Akre'),
             ('Gull', 'Kristoffer Helgøy Henriksen'),
             ('Sølv', 'Tim-Leo Hembre')])
        self.assertEqual(len(junior['podium']), 3)


class ParsePlainNoSilhuett2025Finale(unittest.TestCase):
    """The silhuett-NM 2025 print: finale sections whose rows are
    surname-first (flipped per the megalink rule), with pos-split
    orphan lines ('2', '(so)') that must not match the medal-row
    grammar. Medals come from the Finaleskyting/Finaleserie tables
    (owner ruling)."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-silhuett-2025.pdf'))

    def test_apen_finale_medals_override_qualification_pos(self):
        # Åpen finale (surname-first): 1 AAS Ole-Harald Gull, 2 HEMBRE
        # Mattis Czternasty Sølv, 3 MAGNUSSEN Runar Bronse — qual pos
        # 1/2/4; qual pos 3 (Pål Hembre, no finale medal) gets
        # medal: False
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')
        by_pos = {r['pos']: r for r in apen['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')
        self.assertEqual(by_pos[1]['name'], 'Ole-Harald Aas')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Mattis Czternasty Hembre')
        self.assertEqual(by_pos[3]['medal'], False,
                         'Pål Hembre qual pos 3 did not medal in finale')
        self.assertEqual(by_pos[4]['medal'], 'Bronse')
        self.assertEqual(by_pos[4]['name'], 'Runar Magnussen')

    def test_junior_finale_medals_override_qualification_pos(self):
        # Junior finale (surname-first): 1 AKRE Even Lien Gull, 2
        # TORGERSEN Ane Bjørkås Sølv, 3 HENRIKSEN Kristoffer Helgøy
        # Bronse — qual pos 3/2/6; qual pos 1 (Sondre Risan Haltvik)
        # gets medal: False
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')
        by_pos = {r['pos']: r for r in junior['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], False,
                         'Haltvik qual pos 1 did not medal in finale')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(by_pos[3]['medal'], 'Gull')
        self.assertEqual(by_pos[3]['name'], 'Even Lien Akre')
        self.assertEqual(by_pos[6]['medal'], 'Bronse')
        self.assertEqual(by_pos[6]['name'], 'Kristoffer Helgøy Henriksen')

    def test_v55_in_table_medals_untouched_by_finale_stamp(self):
        row = find_row(self.detail, 'Silhuettpistol', 'V55',
                       'Jan Arild Myrhaug')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['medal'], 'Gull')

    def test_finale_sections_do_not_leak_into_the_tables(self):
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        # finale sums (23/17/14…) never appear as class rows
        self.assertNotIn(23, [r['sum'] for r in apen])
        self.assertNotIn(17, [r['sum'] for r in apen])

    def test_finale_overlay_classes_and_rounds(self):
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Åpen', ['Finaleskyting']),
             ('Junior', ['Finaleserie'])])

    def test_finale_overlay_apen_rows(self):
        # surname-first finale rows flip to given-first; the orphan
        # '(so)' digit lines (extraction splits them off) leave rows
        # whose digits cannot sum to the printed total — the series is
        # omitted there rather than shown incomplete
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Ole-Harald Aas', 'club': 'Bærum PK',
            'series': [[4, None], [4, None], [2, None], [3, None],
                       [1, None], [3, None], [3, None], [3, None]],
            'sum': 23, 'medal': 'Gull'})
        self.assertEqual(rows[2]['name'], 'Runar Magnussen')
        self.assertEqual(rows[2]['sum'], 14)
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertNotIn('series', rows[2],
                         'the stranded-(so) row omits its series')
        self.assertEqual(rows[4]['name'], 'Pål Hembre')
        self.assertEqual(rows[4]['sum'], 10)
        self.assertNotIn('series', rows[4])
        self.assertEqual(rows[3]['name'], 'Håvard Hoff')
        self.assertEqual(rows[3]['series'],
                         [[3, None], [1, None], [2, None], [3, None],
                          [2, None], [0, None]])
        self.assertEqual(len(rows), 6)

    def test_finale_overlay_junior_rows(self):
        rows = self.detail['finale'][1]['rounds'][0]['rows']
        self.assertEqual(rows[0]['name'], 'Even Lien Akre')
        self.assertEqual(rows[0]['sum'], 19)
        self.assertEqual(rows[0]['medal'], 'Gull')
        self.assertEqual(rows[1]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[3]['name'], 'Tim Leo Czternasty Hembre')
        self.assertEqual(rows[3]['sum'], 8)
        self.assertNotIn('series', rows[4], 'Haltvik stranded-(so) row')
        self.assertNotIn('series', rows[5], 'Sandnes stranded-(so) row')
        self.assertEqual(rows[5]['sum'], 4)
        self.assertEqual(len(rows), 6)

    def test_qualification_rows_carry_finale_marker(self):
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual([r['pos'] for r in apen if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')['rows']
        self.assertEqual([r['pos'] for r in junior if r.get('finale')],
                         [1, 2, 3, 4, 5, 6])

    def test_mestere_index_nm_sections_from_finale(self):
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nm']],
                         [('Silhuettpistol', 'Åpen'),
                          ('Silhuettpistol', 'Junior'),
                          ('Silhuettpistol', 'V55'),
                          ('Silhuettpistol', 'V65'),
                          ('Silhuettpistol', 'V73')])
        apen = sections['nm'][0]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in apen['podium']),
            [('Bronse', 'Runar Magnussen'),
             ('Gull', 'Ole-Harald Aas'),
             ('Sølv', 'Mattis Czternasty Hembre')])
        self.assertEqual(len(apen['podium']), 3,
                         'no duplicate Gull from pos-1 Aas')
        junior = sections['nm'][1]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in junior['podium']),
            [('Bronse', 'Kristoffer Helgøy Henriksen'),
             ('Gull', 'Even Lien Akre'),
             ('Sølv', 'Ane Bjørkås Torgersen')])
        self.assertEqual(len(junior['podium']), 3,
                         'no duplicate Gull from pos-1 Haltvik')


class ParsePlainNoFinpistol2023Finale(unittest.TestCase):
    """The Finpistol-NM 2023 print: a 'Finaleskyting klasse Kvinner'
    section whose rows use ' - ' series separators. The Kvinner medals
    come from the finale (owner ruling extended to all finale-bearing
    NM comps); the previously-wrong qual-pos-3 Britt Elena Wollan
    Bronse is suppressed (medal: False), and the finale's actual
    Bronse (Gunn Heidi Sønsterud Haugen, qual pos 4) takes her place.
    Classes without a finale (Menn, Junior Menn, V55…) keep their
    in-table medals."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-finpistol-2023.pdf'))

    def test_kvinner_finale_medals_override_qualification_pos(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')
        by_pos = {r['pos']: r for r in kvinner['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')
        self.assertEqual(by_pos[1]['name'], 'Mariell Olsen Vestnes')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Elena Eikevoll Heltne')
        self.assertEqual(by_pos[3]['medal'], False,
                         'Wollan qual pos 3 did not medal in finale')
        self.assertEqual(by_pos[4]['medal'], 'Bronse')
        self.assertEqual(by_pos[4]['name'],
                         'Gunn Heidi Sønsterud Haugen')

    def test_menn_in_table_medals_untouched(self):
        menn = find_class(self.detail, 'Finpistol', 'Menn')
        by_pos = {r['pos']: r for r in menn['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')

    def test_finale_overlay(self):
        # only Kvinner has a finale section; its rows print the series
        # dash-separated ('3 - 2 - 2 - …')
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Kvinner', ['Finaleskyting'])])
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Mariell Olsen Vestnes', 'club': 'Finnsnes PK',
            'series': [[3, None], [2, None], [2, None], [4, None],
                       [4, None], [4, None], [3, None], [4, None],
                       [2, None], [2, None]],
            'sum': 30, 'medal': 'Gull'})
        self.assertEqual(rows[2]['name'], 'Gunn Heidi Sønsterud Haugen')
        self.assertEqual(rows[2]['club'], 'Numedal SSK')
        self.assertEqual(rows[2]['sum'], 19)
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertNotIn('medal', rows[3])
        self.assertEqual(rows[7]['name'], 'Astrid Klara Fagerstrom Mjøen')
        self.assertEqual(rows[7]['series'],
                         [[1, None], [1, None], [2, None], [0, None]])
        self.assertEqual(len(rows), 8)

    def test_qualification_rows_carry_finale_marker(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')['rows']
        self.assertEqual([r['pos'] for r in kvinner if r.get('finale')],
                         [1, 2, 3, 4, 5, 6, 7, 8])

    def test_mestere_index_kvinner_podium_from_finale(self):
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        kvinner = next(s for s in sections['nm']
                       if s['klasse'] == 'Kvinner')
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in kvinner['podium']),
            [('Bronse', 'Gunn Heidi Sønsterud Haugen'),
             ('Gull', 'Mariell Olsen Vestnes'),
             ('Sølv', 'Elena Eikevoll Heltne')])
        self.assertEqual(len(kvinner['podium']), 3,
                         'no duplicate Bronse from pos-3 Wollan')


class ParsePlainNoFinpistol2024Finale(unittest.TestCase):
    """The Finpistol-NM 2024 print: two finale sections — 'Finaleskyting
    klasse Kvinner' (single-token class, stray column header line) and
    'Finaleskyting klasse Junior Kvinner 1 2 3 4 5 6 7 8 9 10 Sum'
    (multi-token class with the column enumeration fused onto the
    header). The Junior Kvinner finale also prints long-form club names
    ('Sola Pistolklubb') and a divergent character ('Schüller' vs
    'Schuller') — matched by the name-only + ascii-fold fallbacks."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-finpistol-2024.pdf'))

    def test_kvinner_finale_medals_override_qualification_pos(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')
        by_pos = {r['pos']: r for r in kvinner['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], False,
                         'Eikevoll Heltne qual pos 1 did not medal')
        self.assertEqual(by_pos[2]['medal'], False,
                         'Støle qual pos 2 did not medal')
        self.assertEqual(by_pos[3]['medal'], 'Gull')
        self.assertEqual(by_pos[3]['name'], 'Mariell Olsen Vestnes')
        self.assertEqual(by_pos[4]['medal'], 'Bronse')
        self.assertEqual(by_pos[4]['name'], 'Ann Helen Aune')
        self.assertEqual(by_pos[7]['medal'], 'Sølv')
        self.assertEqual(by_pos[7]['name'],
                         'Gunn Heidi Sønsterud Haugen')

    def test_junior_kvinner_finale_medals_from_multi_token_class(self):
        # the finale header 'Finaleskyting klasse Junior Kvinner 1 2 3
        # 4 5 6 7 8 9 10 Sum' must yield class 'Junior Kvinner' (not
        # 'Junior'), so the stamps land on the right qualification rows
        jk = find_class(self.detail, 'Finpistol', 'Junior Kvinner')
        by_pos = {r['pos']: r for r in jk['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')
        self.assertEqual(by_pos[1]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Tiril Fredrikke Schuller',
                         'finale printed Schüller; ascii-fold matched '
                         'the qualification Schuller')
        self.assertEqual(by_pos[3]['medal'], 'Bronse')
        self.assertEqual(by_pos[3]['name'], 'Eline Melkild Aalmo')

    def test_mestere_index_podiums_from_finale(self):
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        kvinner = next(s for s in sections['nm']
                       if s['klasse'] == 'Kvinner')
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in kvinner['podium']),
            [('Bronse', 'Ann Helen Aune'),
             ('Gull', 'Mariell Olsen Vestnes'),
             ('Sølv', 'Gunn Heidi Sønsterud Haugen')])
        jk = next(s for s in sections['nm']
                  if s['klasse'] == 'Junior Kvinner')
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in jk['podium']),
            [('Bronse', 'Eline Melkild Aalmo'),
             ('Gull', 'Ane Bjørkås Torgersen'),
             ('Sølv', 'Tiril Fredrikke Schuller')])

    def test_finale_overlay(self):
        # two finale classes; the Kvinner section prints a stray
        # column-header line ('1 2 3 4 5 6 7 8 9 10 Sum') that is not a
        # row, and the Junior Kvinner header carries the enumeration
        # fused on ('Finaleskyting klasse Junior Kvinner 1 2 … Sum')
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Kvinner', ['Finaleskyting']),
             ('Junior Kvinner', ['Finaleskyting'])])
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Mariell Olsen Vestnes', 'club': 'Finnsnes Pk',
            'series': [[4, None], [0, None], [2, None], [3, None],
                       [3, None], [3, None], [5, None], [3, None],
                       [3, None], [2, None]],
            'sum': 28, 'medal': 'Gull'})
        # the fused '(so)' digit ('2(so)') counts toward the sum
        self.assertEqual(rows[3]['name'], 'Reidun Ann Støle')
        self.assertEqual(rows[3]['series'],
                         [[3, None], [3, None], [1, None], [1, None],
                          [2, None], [3, None], [1, None], [2, None]])
        self.assertEqual(rows[3]['sum'], 16)
        self.assertNotIn('medal', rows[3])
        self.assertEqual(len(rows), 8)
        # long-form club names as printed
        jk = self.detail['finale'][1]['rounds'][0]['rows']
        self.assertEqual(jk[0], {
            'name': 'Ane Bjørkås Torgersen', 'club': 'Sola Pistolklubb',
            'series': [[3, None], [1, None], [3, None], [2, None],
                       [3, None], [5, None], [2, None], [4, None],
                       [3, None], [4, None]],
            'sum': 30, 'medal': 'Gull'})
        self.assertEqual(jk[1]['club'], 'Porsgrunn Pistolklubb')
        self.assertEqual(jk[3]['name'], 'Emmeline Bryhn')
        self.assertEqual(jk[3]['sum'], 13)
        self.assertEqual(len(jk), 4)

    def test_qualification_rows_carry_finale_marker(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')['rows']
        self.assertEqual([r['pos'] for r in kvinner if r.get('finale')],
                         [1, 2, 3, 4, 5, 6, 7, 8])
        jk = find_class(self.detail, 'Finpistol',
                        'Junior Kvinner')['rows']
        self.assertEqual([r['pos'] for r in jk if r.get('finale')],
                         [1, 2, 3, 4])


class ParsePlainNoFinpistol2025Finale(unittest.TestCase):
    """The Finpistol-NM 2025 print: two finale sections (Kvinner and
    Junior Kvinner), both with ' - ' series separators. The Kvinner
    finale prints 'Mysen PL' where the qual table prints 'Mysen
    Pistollag' — matched by the name-only fallback."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            fixture_text('plain-no-finpistol-2025.pdf'))

    def test_kvinner_finale_medals_override_qualification_pos(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')
        by_pos = {r['pos']: r for r in kvinner['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Bronse',
                         'Sønsterud Haugen qual pos 1 won Bronse')
        self.assertEqual(by_pos[2]['medal'], 'Sølv')
        self.assertEqual(by_pos[2]['name'], 'Ann Helen Aune',
                         'finale printed Mysen PL; name-only fallback '
                         'matched the qual Mysen Pistollag')
        self.assertEqual(by_pos[3]['medal'], 'Gull')
        self.assertEqual(by_pos[3]['name'], 'Mariell Olsen Vestnes')

    def test_junior_kvinner_finale_medals_override_qualification_pos(self):
        jk = find_class(self.detail, 'Finpistol', 'Junior Kvinner')
        by_pos = {r['pos']: r for r in jk['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Sølv',
                         'Aalmo qual pos 1 won Sølv in finale')
        self.assertEqual(by_pos[2]['medal'], 'Gull')
        self.assertEqual(by_pos[2]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(by_pos[3]['medal'], 'Bronse')
        self.assertEqual(by_pos[3]['name'], 'Elida Elisabeth Schmid')

    def test_menn_in_table_medals_untouched(self):
        menn = find_class(self.detail, 'Finpistol', 'Menn')
        by_pos = {r['pos']: r for r in menn['rows'] if r.get('pos')}
        self.assertEqual(by_pos[1]['medal'], 'Gull')

    def test_finale_overlay(self):
        # both sections dash-separated; the page footer ('NM 2025
        # Finpistol') inside the section is not a row
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Kvinner', ['Finaleskyting']),
             ('Junior Kvinner', ['Finaleskyting'])])
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Mariell Olsen Vestnes', 'club': 'Finnsnes PK',
            'series': [[3, None], [2, None], [3, None], [2, None],
                       [3, None], [1, None], [2, None], [1, None],
                       [2, None], [4, None]],
            'sum': 23, 'medal': 'Gull'})
        self.assertEqual(rows[1]['name'], 'Ann Helen Aune')
        self.assertEqual(rows[1]['club'], 'Mysen PL')
        self.assertEqual(rows[1]['sum'], 20)
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertNotIn('medal', rows[3])
        self.assertEqual(rows[7]['name'], 'Ann-Elin Bjørnsen')
        self.assertEqual(rows[7]['series'],
                         [[0, None], [4, None], [0, None], [0, None]])
        self.assertEqual(len(rows), 8)
        jk = self.detail['finale'][1]['rounds'][0]['rows']
        self.assertEqual(jk[0]['name'], 'Ane Bjørkås Torgersen')
        self.assertEqual(jk[0]['sum'], 29)
        self.assertEqual(jk[0]['medal'], 'Gull')
        self.assertEqual(jk[3]['name'], 'Lise Mae Alvero Sandnes')
        self.assertEqual(jk[3]['sum'], 8)
        self.assertEqual(len(jk), 4)

    def test_qualification_rows_carry_finale_marker(self):
        kvinner = find_class(self.detail, 'Finpistol', 'Kvinner')['rows']
        self.assertEqual([r['pos'] for r in kvinner if r.get('finale')],
                         [1, 2, 3, 4, 5, 6, 7, 8])
        jk = find_class(self.detail, 'Finpistol',
                        'Junior Kvinner')['rows']
        self.assertEqual([r['pos'] for r in jk if r.get('finale')],
                         [1, 2, 3, 4])

    def test_mestere_index_podiums_from_finale(self):
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        kvinner = next(s for s in sections['nm']
                       if s['klasse'] == 'Kvinner')
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in kvinner['podium']),
            [('Bronse', 'Gunn Heidi Sønsterud Haugen'),
             ('Gull', 'Mariell Olsen Vestnes'),
             ('Sølv', 'Ann Helen Aune')])
        jk = next(s for s in sections['nm']
                  if s['klasse'] == 'Junior Kvinner')
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in jk['podium']),
            [('Bronse', 'Elida Elisabeth Schmid'),
             ('Gull', 'Ane Bjørkås Torgersen'),
             ('Sølv', 'Eline Melkild Aalmo')])


class FinaleOverlayNegativePins(unittest.TestCase):
    """Files without finale furniture carry no finale key — a detail
    without the overlay renders exactly as before it existed, and no
    øvelse row gains finale-only keys."""

    def test_plain_no_without_finale_sections(self):
        for name in ('plain-no.pdf', 'plain-no-nm.pdf'):
            self.assertNotIn('finale',
                             parse_plain_no(fixture_text(name)), name)

    def test_leon_without_finale_sections(self):
        self.assertNotIn('finale',
                         parse_leon(fixture_text('leon-fgmrs.pdf')))


class ParsePlainNoStatusRows(unittest.TestCase):
    """DNF/DNS furniture of the 2025 NM prints: pos-led and pos-less
    status rows, DNF teams, DNF members and bare-name DNS members."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_plain_no(
            'Stevne : Norgesmesterskap\n'
            'Program : Standardpistol\n'
            'Klasse Menn\n'
            '30 Irene Askeland Bjørkelangen Pk 84 84 82 0 0 0 2x 250 DNF\n'
            '25 Pål Kristoffer Sørvoll Tønsberg og Omegn PK 90 92 47 2x DNF\n'
            '35 Olav Melkild Sunndal PK DNF\n'
            'Klasse Kvinner\n'
            'Amanda Kristine Hansen Fredrikstad Sportsskyttere DNS\n'
            'Lagskyting klasse Åpen\n'
            '11 Sunndal PK DNF\n'
            'ØRSUND Jon 529- 6x\n'
            'MELKILD Olav DNF\n'
            'Hafrsfjord PK 2 DNS\n'
            'BJØRNSEN Ann-Elin\n'
        )

    def test_full_row_with_trailing_dnf(self):
        row = find_row(self.detail, 'Standardpistol', 'Menn', 'Irene Askeland')
        self.assertEqual(row['pos'], 30)
        self.assertEqual(row['series'], [
            [84, None], [84, None], [82, None],
            [0, None], [0, None], [0, None],
        ])
        self.assertEqual(row['ix'], 2)
        self.assertEqual(row['sum'], 250)
        self.assertEqual(row['status'], 'DNF')

    def test_partial_dnf_row_keeps_the_person(self):
        row = find_row(self.detail, 'Standardpistol', 'Menn',
                      'Pål Kristoffer Sørvoll')
        self.assertEqual(row['pos'], 25)
        self.assertEqual(row['club'], 'Tønsberg og Omegn PK')
        self.assertEqual(row['status'], 'DNF')
        self.assertNotIn('series', row)

    def test_pos_led_dnf_without_any_series(self):
        row = find_row(self.detail, 'Standardpistol', 'Menn', 'Olav Melkild')
        self.assertEqual(row['pos'], 35)
        self.assertEqual(row['club'], 'Sunndal PK')
        self.assertEqual(row['status'], 'DNF')
        self.assertNotIn('series', row)

    def test_posless_dns_row(self):
        row = find_row(self.detail, 'Standardpistol', 'Kvinner',
                      'Amanda Kristine Hansen')
        self.assertEqual(row['club'], 'Fredrikstad Sportsskyttere')
        self.assertEqual(row['status'], 'DNS')
        self.assertNotIn('pos', row)

    def test_dnf_team_with_members(self):
        teams = find_lag(self.detail,
                         'Lag: Standardpistol Åpen')['classes'][0]['teams']
        self.assertEqual(len(teams), 2)
        team = teams[0]
        self.assertEqual((team['pos'], team['team'], team['status']),
                         (11, 'Sunndal PK', 'DNF'))
        self.assertNotIn('sum', team)
        self.assertEqual([(m['name'], m.get('sum'), m.get('ix'))
                          for m in team['members']],
                         [('Jon Ørsund', 529, 6), ('Olav Melkild', None, None)])
        self.assertEqual(team['members'][1]['status'], 'DNF')

    def test_posless_dns_team_with_bare_members(self):
        team = find_lag(self.detail,
                        'Lag: Standardpistol Åpen')['classes'][0]['teams'][1]
        self.assertEqual(team['team'], 'Hafrsfjord PK 2')
        self.assertEqual(team['status'], 'DNS')
        self.assertEqual([m['name'] for m in team['members']],
                         ['Ann-Elin Bjørnsen'])


class ParsePlainNoSectionTitles(unittest.TestCase):
    """Multi-section files print each section under a prose title;
    the sections become their own øvelser (and 'Kretsmesterskap'
    sections route into the shared championship shape) instead of
    all appending to the first Program øvelse — the shape that
    doubled every multi-discipline shooter in one øvelse."""

    def test_sections_split_into_own_ovelser_and_km(self):
        text = (
            'Resultatliste\n'
            'Stevne : Åpent stevne m/Kretsmesterskap\n'
            'Program : Hurtigpistol fin og grov\n'
            'Hurtigpistol fin\n'
            'Klasse A 1 2 3 4 5 6 (*) Sum Premie\n'
            '1 Roar Haugan Støren SSK 96 98 99 98 97 95 13x 583\n'
            'Hurtigpistol grov\n'
            'Klasse A 1 2 3 4 5 6 (*) Sum Premie\n'
            '1 Roar Haugan Støren SSK 93 93 87 91 90 85 7x 539\n'
            'Kretsmesterskap Hurtigpistol fin\n'
            'Klasse Menn 1 2 3 4 5 6 (*) Sum Premie\n'
            '1 Roar Haugan Støren SSK 96 98 99 98 97 95 13x 583 Gull\n'
            'Klasse V55 1 2 3 4 5 6 (*) Sum Premie\n'
            '1 Arild Inge Wollan Støren SSK 97 98 95 92 91 86 '
            '8x 559 Gull\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Hurtigpistol fin', 'Hurtigpistol grov'])
        for navn in ('Hurtigpistol fin', 'Hurtigpistol grov'):
            rows = find_class(detail, navn, 'A')['rows']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['name'], 'Roar Haugan')
        sections = detail['km']['sections']
        self.assertEqual([(s['navn'], s['klasse']) for s in sections],
                         [('KM: Hurtigpistol fin', 'Menn'),
                          ('KM: Hurtigpistol fin', 'V55')])
        roar = sections[0]['rows'][0]
        self.assertEqual((roar['name'], roar['medal'], roar['sum']),
                         ('Roar Haugan', 'Gull', 583))
        arild = sections[1]['rows'][0]
        self.assertEqual(arild['name'], 'Arild Inge Wollan')
        self.assertEqual(arild['medal'], 'Gull')

    def test_class_labels_before_column_headers_open_classes(self):
        # the 'Navn Klubb Serie' print names each class as a bare
        # label line above the column header — the Program øvelse
        # keeps the rows, one class per label
        text = (
            'Program : 25m pistol\n'
            'A\n'
            'Navn Klubb Serie 1 2 3 4 5 6 Sum (*)\n'
            '1 Bjørn Martin Bruun Trondheim Sportsskyttere '
            '99 95 92 95 95 97 573 18\n'
            'B\n'
            'Navn Klubb Serie 1 2 3 4 5 6 Sum (*)\n'
            '1 Roar Hembre Trondheim Sportsskyttere '
            '94 94 95 96 92 88 559 14\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['25m pistol'])
        classes = detail['ovelser'][0]['classes']
        self.assertEqual([(c['klasse'], len(c['rows'])) for c in classes],
                         [('A', 1), ('B', 1)])

    def test_label_between_title_and_column_header(self):
        # '25m finpistol' / 'B' / 'Navn Klubb …' — a bare class
        # label may also sit between the title and the column
        # header; the discipline must not collapse into the Program
        # øvelse, which re-listed every two-discipline shooter
        text = (
            'Program : 25m VM\n'
            'Pistol\n'
            '25m finpistol\n'
            'B\n'
            'Navn Klubb Serie 1 2 3 4 5 6 Sum (*)\n'
            '1 Roar Haugan Støren Sportsskytterklubb '
            '88 93 95 92 99 98 565 12\n'
            '25m grovpistol\n'
            'B\n'
            'Navn Klubb Serie 1 2 3 4 5 6 Sum (*)\n'
            '1 Roar Haugan Støren Sportsskytterklubb '
            '94 86 88 89 97 93 547 10\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['25m finpistol', '25m grovpistol'])
        fin = find_class(detail, '25m finpistol', 'B')['rows']
        grov = find_class(detail, '25m grovpistol', 'B')['rows']
        self.assertEqual(fin[0]['sum'], 565)
        self.assertEqual(grov[0]['sum'], 547)

    def test_ovelse_title_with_class_label_after_column_header(self):
        # a titled section whose column header is followed by a bare
        # class label: the title opens the øvelse, the label its class
        text = (
            'Program : Silhuettpistol\n'
            'Resultatliste 25m silhuettpistol\n'
            'Navn Klubb Serie 1 2 3 4 5 6 Sum (*)\n'
            'Åpen\n'
            '1 Kai Inge Johansen Støren Sportsskytterklubb '
            '78 77 85 84 66 64 454 4\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Resultatliste 25m silhuettpistol'])
        rows = find_class(detail, 'Resultatliste 25m silhuettpistol',
                          'Åpen')['rows']
        self.assertEqual(rows[0]['name'], 'Kai Inge Johansen')
        self.assertEqual(rows[0]['sum'], 454)

    def test_klasse_line_after_column_header_keeps_title_ovelse(self):
        text = (
            'Program : Pistolstevne\n'
            'Standardpistol\n'
            'Navn: Klubb: 1 2 3 4 5 6 Sum ( * ) Premie\n'
            'Klasse A\n'
            '1 Solvang, Roger Mosjøen PK 81 82 86 71 81 70 471\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Standardpistol'])
        rows = find_class(detail, 'Standardpistol', 'A')['rows']
        # the mixed-case 'Surname, Given' print stays as parsed —
        # only the all-caps form flips (the megalink rule)
        self.assertEqual(rows[0]['name'], 'Solvang, Roger')
        self.assertEqual(rows[0]['club'], 'Mosjøen PK')
        self.assertEqual(rows[0]['sum'], 471)

    def test_sammenlagt_rows_never_land_in_the_program_ovelse(self):
        # the multi-sum sammenlagst print's rows match no row
        # grammar — its section must not leak them into the øvelse
        # the table follows
        text = (
            'Program : Felt fin og grov\n'
            'Klasse A 1 2 3 4 5 6 (*) Sum\n'
            '1 Ola Nordmann Oslo PK 50 50 50 50 50 50 5x 300\n'
            'Jarnskjegges pris - sammenlagt\n'
            'Felt VM Sammenlagt\n'
            'Navn Klubb (*) Sum (*) Sum (*) Sum\n'
            'Klasse Menn\n'
            '1 Morten Antonsen Ørland SS 38 104 9 554 47 658\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Felt fin og grov'])
        rows = find_class(detail, 'Felt fin og grov', 'A')['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'Ola Nordmann')

    def test_wrapped_name_half_never_becomes_ovelse(self):
        # the post-half of a wrapped name sits right before the next
        # section's Klasse line once its row has consumed it — it
        # must not open an øvelse of its own
        text = (
            'Program : Finpistol\n'
            'Klasse K 1 2 3 4 5 6 (*) Sum\n'
            'Hannah Elisabeth Tombre\n'
            '3 Tromsø PK 62 67 38 74 73 52 1x 366 Bronse\n'
            'Christensen\n'
            'Klasse Ungdom 1 2 3 4 5 6 (*) Sum Premie\n'
            '1 Johan Andre Rånås Jakobsen Mysen PL '
            '85 91 79 85 78 84 4x 502\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Finpistol'])
        row = find_row(detail, 'Finpistol', 'K',
                       'Hannah Elisabeth Tombre Christensen')
        self.assertEqual(row['club'], 'Tromsø PK')
        self.assertEqual(row['medal'], 'Bronse')
        self.assertEqual(
            len(find_class(detail, 'Finpistol', 'Ungdom')['rows']), 1)

    def test_two_line_finale_header_routes_to_overlay(self):
        # 'Finale <disc> Finaleserie' titles its table on one line
        # and the Klasse header follows on the next — the finale
        # rows re-list qualification people and must land in the
        # finale overlay, not double the øvelse's class
        text = (
            'Program : Silhuettpistol\n'
            'Klasse Åpen 1 2 3 4 5 6 7 8 Sum\n'
            '1 Lasse Hovd Bærum Pk 2 4 3 1 3 1 3 3 20\n'
            'Finale Silhuettpistol Finaleserie\n'
            'Klasse Åpen Klubb 1 2 3 4 5 6 7 8 Sum\n'
            '1 Lasse Hovd Bærum Pk 3 1 2 3 2 0 3 2 16 Gull\n'
            '5 Håvard Ellefsen Trondheim SS DNS\n'
        )
        detail = parse_plain_no(text)
        rows = find_class(detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['sum'], 20)
        overlay = detail['finale'][0]
        self.assertEqual(overlay['klasse'], 'Åpen')
        self.assertEqual(overlay['rounds'][0]['navn'],
                         'Finale Silhuettpistol Finaleserie')
        frow = overlay['rounds'][0]['rows'][0]
        self.assertEqual(frow['sum'], 16)
        self.assertEqual(frow['medal'], 'Gull')
        # a finale participant who did not start stays in the overlay
        dns = overlay['rounds'][0]['rows'][1]
        self.assertEqual(dns['name'], 'Håvard Ellefsen')
        self.assertEqual(dns['club'], 'Trondheim SS')
        self.assertEqual(dns['status'], 'DNS')
        # the finale's printed medal is the official one — it
        # stamps onto the qualification row (the leon
        # Medaljematch stamping pattern)
        self.assertEqual(rows[0]['medal'], 'Gull')

    def test_junk_lines_and_status_rows_never_become_ovelser(self):
        text = (
            'Program : Hurtigpistol fin og grov\n'
            'Premiering / Premiegrunnlag C\n'
            'Klasse A 1 2 3 4 5 6 (*) Sum\n'
            '1 Ola Nordmann Oslo PK 90 90 90 90 90 90 0x 540\n'
            'Bengt Erik Erlandsen Ørland SS DNF\n'
            'Klasse D 1 2 3 4 5 6 (*) Sum\n'
            '1 Finn Nordmann Vadsø SSK 70 70 70 70 70 70 0x 420\n'
            'Eystein Jahnsen Vadsø SSK D N S\n'
            'Hurtig Finpistol 13. juli 2024 NM Pistol Bane '
            '50m/25m 2024 Side 2 av 5\n'
            'Klasse B 1 2 3 4 5 6 (*) Sum\n'
            '1 Kari Nordmann Oslo PK 80 80 80 80 80 80 0x 480\n'
        )
        detail = parse_plain_no(text)
        self.assertEqual([o['navn'] for o in detail['ovelser']],
                         ['Hurtigpistol fin og grov'])
        self.assertEqual(
            len(find_class(detail, 'Hurtigpistol fin og grov',
                           'A')['rows']), 2)
        d_rows = find_class(detail, 'Hurtigpistol fin og grov',
                            'D')['rows']
        self.assertEqual(len(d_rows), 2)
        self.assertEqual(d_rows[1]['name'], 'Eystein Jahnsen')
        self.assertEqual(d_rows[1]['status'], 'DNS')
        self.assertEqual(
            len(find_class(detail, 'Hurtigpistol fin og grov',
                           'B')['rows']), 1)


class ParseDatotid(unittest.TestCase):
    STEVNE = '7F 25m hurtigpistol fin'

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(os.path.join(FIXTURES, 'datotid.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_klasse_b_row_1(self):
        row = find_row(self.detail, self.STEVNE, 'B', 'Sondre Risan Haltvik')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Frosta Salongskytterlag')
        self.assertEqual(
            row['series'],
            [[99, None], [96, None], [95, None],
             [96, None], [98, None], [96, None]],
        )
        self.assertEqual(row['ix'], 20)
        self.assertEqual(row['sum'], 580)
        self.assertEqual(row['oppr'], 'A')
        self.assertEqual(row['mrk'], 'S')
        self.assertEqual(row['premie'], 0)

    def test_series_values_sum_to_row_sum(self):
        """The interleaved pair subtotals are validated then dropped —
        the surviving invariant is that the series values sum to the
        row's total."""
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    self.assertEqual(
                        sum(cell[0] for cell in row['series']),
                        row['sum'],
                        row['name'],
                    )

    def test_stacked_names_and_clubs(self):
        row = find_row(self.detail, self.STEVNE, 'B', 'Roar Hembre')
        self.assertEqual(row['club'], 'Trondheim Sportsskyttere')
        row = find_row(self.detail, self.STEVNE, 'C', 'Kjell Åke Lappen Andresen')
        self.assertEqual(row['club'], 'Verdal Sportsskytterlag')

    def test_hyphen_continuation_and_four_line_name_block(self):
        row = find_row(
            self.detail, self.STEVNE, 'C', 'Linda-Marie Neshagen Haakonsen'
        )
        self.assertEqual(row['club'], 'Stjørdal sportsskytterklubb')
        self.assertEqual(row['sum'], 485)

    def test_row_count_matches_deltakere(self):
        rows = [r for o in self.detail['ovelser'] for c in o['classes']
                for r in c['rows']]
        self.assertEqual(len(rows), 11)

    def test_every_parsed_pair_is_exact_api_or_known_variant(self):
        from result_file_matching import normalize
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2024.json')))
        comp = next(c for c in year['competitions']
                    if c['title'] == 'Romjulskrus hurtigpistol')
        api_pairs = {(normalize(r['name']), normalize(r['club']))
                     for r in comp['results']}
        parsed = {(normalize(r['name']), normalize(r.get('club') or ''))
                  for o in self.detail['ovelser'] for c in o['classes']
                  for r in c['rows']}
        exact = parsed & api_pairs
        self.assertGreaterEqual(len(exact), 8)
        variants = parsed - api_pairs
        self.assertTrue(variants <= {
            ('eva olaug iversen', 'trondheim sportsskyttere'),
            ('håvard haakonsen', 'stjørdal sportsskytterklubb'),
            ('linda marie neshagen haakonsen', 'stjørdal sportsskytterklubb'),
        })


class ParseDatotidDispatch(unittest.TestCase):
    def test_parse_result_routes_datotid(self):
        path = os.path.join(FIXTURES, 'datotid.pdf')
        with pdfplumber.open(path) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 'datotid')
        self.assertTrue(detail['ovelser'])


class ParseDatotidEmptySections(unittest.TestCase):
    """datotid-empty.pdf — the landscape Mo Pistolklubb bane 2021
    'Standardpistol' print (comp 033a5ea4-…). Every absolute x-band in
    the old parse_datotid is wrong for this layout: the pos column
    prints at x0≈73 (not < 44), names and clubs are inline on the row
    line straddling the 102/200 bands, and the club column sits inside
    the ≥ 200 tail — so the old parser attached zero rows. The
    header-anchored fix derives column geometry from each Klasse
    header's label words instead.
    """

    STEVNE = '25m standardpistol'

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-empty.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_one_ovelse_with_stevne_navn(self):
        self.assertEqual(len(self.detail['ovelser']), 1)
        self.assertEqual(self.detail['ovelser'][0]['navn'], self.STEVNE)

    def test_klasse_labels_are_b_and_c(self):
        classes = self.detail['ovelser'][0]['classes']
        self.assertEqual([c['klasse'] for c in classes], ['B', 'C'])

    def test_klasse_b_row_1_inline_name_and_club(self):
        row = find_row(self.detail, self.STEVNE, 'B', 'Johnny Jenssen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Mo Pistolklubb')
        self.assertEqual(row['series'], [
            [97, None], [92, None], [85, None],
            [92, None], [90, None], [94, None],
        ])
        self.assertEqual(row['ix'], 7)
        self.assertEqual(row['sum'], 550)
        self.assertEqual(row['oppr'], 'A')
        self.assertEqual(row['mrk'], 'S')
        self.assertEqual(row['premie'], 0)

    def test_klasse_b_row_2_hyphenated_name(self):
        row = find_row(self.detail, self.STEVNE, 'B',
                       'Martin Rushfeldt Sævrøy-Krüger')
        self.assertEqual(row['pos'], 2)
        self.assertEqual(row['club'], 'Mo Pistolklubb')
        self.assertEqual(
            [s[0] for s in row['series']], [78, 81, 81, 70, 68, 78])
        self.assertEqual(row['ix'], 2)
        self.assertEqual(row['sum'], 456)
        self.assertEqual(row['oppr'], 'C')
        self.assertNotIn('mrk', row)
        self.assertEqual(row['premie'], 0)

    def test_klasse_c_row_1(self):
        row = find_row(self.detail, self.STEVNE, 'C',
                       'Arne Richard Rishaug')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Mo Pistolklubb')
        self.assertEqual(
            [s[0] for s in row['series']], [89, 89, 80, 82, 85, 88])
        self.assertEqual(row['ix'], 5)
        self.assertEqual(row['sum'], 513)
        self.assertEqual(row['oppr'], 'C')
        self.assertNotIn('mrk', row)

    def test_klasse_c_last_row(self):
        row = find_row(self.detail, self.STEVNE, 'C', 'Patrick Brose')
        self.assertEqual(row['pos'], 5)
        self.assertEqual(
            [s[0] for s in row['series']], [74, 64, 61, 79, 74, 61])
        self.assertEqual(row['ix'], 2)
        self.assertEqual(row['sum'], 413)

    def test_subtotal_columns_dropped_not_stored_as_series(self):
        """The interleaved pair subtotals (189/177/184 in Klasse B row 1)
        must be identified by the header's wider-span labels and dropped,
        not stored as series values."""
        row = find_row(self.detail, self.STEVNE, 'B', 'Johnny Jenssen')
        self.assertEqual(len(row['series']), 6)
        values = [s[0] for s in row['series']]
        self.assertNotIn(189, values)
        self.assertNotIn(177, values)
        self.assertNotIn(184, values)

    def test_series_values_sum_to_row_sum(self):
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    self.assertEqual(
                        sum(cell[0] for cell in row['series']),
                        row['sum'],
                        row['name'],
                    )

    def test_row_count_matches_deltakere(self):
        rows = [r for o in self.detail['ovelser'] for c in o['classes']
                for r in c['rows']]
        self.assertEqual(len(rows), 7)

    def test_every_row_club_is_mo_pistolklubb(self):
        """Inline name/club on the row line: the name/club split must
        work without stacked-column x0 bands — every row's club is the
        same (Mo Pistolklubb), parsed from inline words."""
        for o in self.detail['ovelser']:
            for c in o['classes']:
                for r in c['rows']:
                    self.assertEqual(r['club'], 'Mo Pistolklubb', r['name'])


class SplitNameClubAmpersand(unittest.TestCase):
    """'_split_name_club' must absorb '&' in club names the same way it
    absorbs 'og' — 'Birkenes & Lillesand Sportsskytterlag' should not
    split at 'Lillesand'. Datotid felt prints carry these long &-form
    club names inline on the row line.
    """

    def test_ampersand_connector_absorbed(self):
        self.assertEqual(
            _split_name_club(
                ['Ola', 'Nordmann', 'Birkenes', '&', 'Lillesand',
                 'Sportsskytterlag']),
            ('Ola Nordmann', 'Birkenes & Lillesand Sportsskytterlag'))

    def test_og_connector_still_absorbed(self):
        self.assertEqual(
            _split_name_club(
                ['Per', 'Hansen', 'Tofte', 'og', 'Hurum', 'SKL']),
            ('Per Hansen', 'Tofte og Hurum SKL'))


class ParseDatotidMultiOvelse(unittest.TestCase):
    """datotid-multi.pdf — Verdal Sportsskytterlag, bane 2021 'Hurtig
    SpSr' (comp 35ea82c3-…). Two øvelser (spesialpistol and
    spesialrevolver) print under separate 'Stevne:' blocks; each has
    its own Klasse B.  The form-style layout prints 'Stevne: 600 0,00'
    (no name on the line), so both øvelser carry the fallback navn
    'Ukjent' — but the rows must still separate by øvelse, not merge
    into one global class list.

    The critical collision: Knut Inge Kjesbu appears in Klasse B in
    BOTH øvelser (sum 526 in øvelse 0, sum 516 in øvelse 1); Terje
    Kolstad appears in Klasse C in øvelse 0 and Klasse B in øvelse 1.
    Under the old single-øvelse model these would collapse into one
    øvelse with three class dicts, making it impossible to tell which
    rows belong to which øvelse.  The øvelse-aware bucket fix (fix
    point 5) keeps them separate.
    """

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-multi.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_two_ovelser_separated(self):
        self.assertEqual(len(self.detail['ovelser']), 2)

    def test_ovelser_carry_the_wrapped_navn(self):
        # The form-style 'Stevne:' lines carry the øvelse navn
        # wrapped onto the adjacent spec lines — the extraction reads
        # it from there ('7SP 25m hurtig Maks …' above, '
        # spesialpistol poengsum: …' below).
        self.assertEqual(
            [o['navn'] for o in self.detail['ovelser']],
            ['7SP 25m hurtig spesialpistol',
             '7SR 25m hurtig spesialrevolver'])

    def test_ovelse_0_klasse_b_kjesbu(self):
        ovelse = self.detail['ovelser'][0]
        row = self._find_row(ovelse, 'B', 'Knut Inge Kjesbu')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Verdal Sportsskytterlag')
        self.assertEqual(
            [s[0] for s in row['series']], [85, 89, 92, 88, 89, 83])
        self.assertEqual(row['ix'], 8)
        self.assertEqual(row['sum'], 526)
        self.assertEqual(row['oppr'], 'C')
        self.assertNotIn('mrk', row)
        self.assertEqual(row['premie'], 0)

    def test_ovelse_0_klasse_c_kolstad(self):
        ovelse = self.detail['ovelser'][0]
        row = self._find_row(ovelse, 'C', 'Terje Kolstad')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Verdal Sportsskytterlag')
        self.assertEqual(
            [s[0] for s in row['series']], [94, 91, 87, 86, 86, 89])
        self.assertEqual(row['ix'], 6)
        self.assertEqual(row['sum'], 533)
        self.assertEqual(row['oppr'], 'B')

    def test_ovelse_1_klasse_b_vikan(self):
        ovelse = self.detail['ovelser'][1]
        row = self._find_row(ovelse, 'B', 'Torstein Vikan')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Verdal Sportsskytterlag')
        self.assertEqual(
            [s[0] for s in row['series']], [96, 91, 85, 90, 87, 88])
        self.assertEqual(row['ix'], 9)
        self.assertEqual(row['sum'], 537)
        self.assertEqual(row['oppr'], 'B')

    def test_ovelse_1_klasse_b_kjesbu_different_sum(self):
        """Kjesbu appears in Klasse B in BOTH øvelser but with different
        sums (526 in øvelse 0, 516 in øvelse 1) — the øvelse-aware
        bucket fix keeps them in separate øvelse dicts."""
        ovelse = self.detail['ovelser'][1]
        row = self._find_row(ovelse, 'B', 'Knut Inge Kjesbu')
        self.assertEqual(row['pos'], 2)
        self.assertEqual(
            [s[0] for s in row['series']], [83, 84, 81, 90, 89, 89])
        self.assertEqual(row['ix'], 3)
        self.assertEqual(row['sum'], 516)
        self.assertEqual(row['oppr'], 'C')

    def test_kjesbu_526_not_in_ovelse_1(self):
        """Cross-øvelse isolation: Kjesbu's øvelse-0 row (sum 526) must
        not appear in øvelse 1's Klasse B."""
        ovelse = self.detail['ovelser'][1]
        for c in ovelse['classes']:
            if c['klasse'] == 'B':
                for r in c['rows']:
                    if r['name'] == 'Knut Inge Kjesbu':
                        self.assertNotEqual(r['sum'], 526)

    def test_vikan_not_in_ovelse_0(self):
        """Cross-øvelse isolation: Vikan (øvelse 1 only) must not appear
        in øvelse 0."""
        ovelse = self.detail['ovelser'][0]
        names = [r['name'] for c in ovelse['classes']
                 for r in c.get('rows', [])]
        self.assertNotIn('Torstein Vikan', names)

    def test_series_values_sum_to_row_sum(self):
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    self.assertEqual(
                        sum(cell[0] for cell in row['series']),
                        row['sum'],
                        row['name'],
                    )

    @staticmethod
    def _find_row(ovelse, klasse, name):
        for c in ovelse['classes']:
            if c['klasse'] == klasse:
                for r in c.get('rows', []):
                    if r['name'] == name:
                        return r
        raise AssertionError(
            f'row not found in øvelse: {klasse} / {name}')


class ParseDatotidKmChamp(unittest.TestCase):
    """datotid-km-champ.pdf — Spesialfelt KM, felt 2021 (comp
    0a9fa2e1-…, pages 1–3 of six).  Every øvelse prints three
    sections: the class table ('Stevne: <navn> … Maks poengsum'), the
    championship standings ('Stevne: [navn] Dato/tid: … Mesterskap:
    [KM] <region>'), and the team table ('… Mesterskap lag: KM
    <region>').  The championship lines must route into the shared
    championship shape instead of opening 'Ukjent' øvelser (the
    navn-less standings line), forking code-navn øvelser ('1SM2'),
    and dumping team rows into the standings table — the shapes
    that tripled championship shooters and printed team lines as
    persons."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-km-champ.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_ovelser_are_the_class_tables_only(self):
        self.assertEqual(
            [(o['navn'], [(c['klasse'], len(c['rows']))
                          for c in o['classes']])
             for o in self.detail['ovelser']],
            [('1SM1 Magnumfelt 1', [('A', 14)]),
             ('1SM2 Magnumfelt 2', [('A', 11)]),
             ('1SP Spesialpistol', [('A', 12)])])

    def test_km_sections(self):
        self.assertEqual(
            [(s['navn'], s['klasse'], len(s['rows']))
             for s in self.detail['km']['sections']],
            [('KM: 1SM1 Magnumfelt 1', 'Å', 11),
             ('KM: 1SM2 Magnumfelt 2', 'Å', 8)])

    def test_km_medal_rows(self):
        rows = self.detail['km']['sections'][0]['rows']
        self.assertEqual(
            [(r.get('medal'), r['name'], r['sum']) for r in rows[:4]],
            [('Gull', 'Sigbjørn Andersen', 77),
             ('Sølv', 'Øyvind Aurstad', 70),
             ('Bronse', 'Terje Kolstad', 70),
             (None, 'Torstein Vikan', 66)])
        # the medal word prints in the pos column — the pos is absent
        self.assertNotIn('pos', rows[0])
        self.assertEqual(rows[3]['pos'], 4)
        self.assertEqual(
            sum(cell[0] for cell in rows[0]['series']), 77)

    def test_km_lag_teams(self):
        self.assertEqual(
            [(l['navn'], l['klasse'], len(l['teams']))
             for l in self.detail['km']['lag']],
            [('KM Lag: 1SM1 Magnumfelt 1', 'Å', 2),
             ('KM Lag: 1SM2 Magnumfelt 2', 'Å', 1)])

    def test_team_rows(self):
        teams = self.detail['km']['lag'][0]['teams']
        first, second = teams
        self.assertEqual(first['team'], 'Verdal Sportsskytterlag 1')
        self.assertEqual(first['medal'], 'Gull')
        self.assertEqual(first['sum'], 208)
        self.assertEqual(first['ix'], 44)
        self.assertEqual(
            sum(cell[0] for cell in first['series']), 208)
        self.assertEqual(
            [(m['name'], m['sum']) for m in first['members']],
            [('Sigbjørn Andersen', 77), ('Knut Inge Kjesbu', 61),
             ('Terje Kolstad', 70)])
        self.assertEqual(second['team'], 'Verdal Sportsskytterlag 2')
        self.assertEqual(second['pos'], 2)
        self.assertEqual(second['sum'], 163)
        self.assertNotIn('medal', second)
        self.assertEqual(
            [(m['name'], m['sum']) for m in second['members']],
            [('Torstein Vikan', 66), ('Espen Normann', 44),
             ('Jon Vuku', 53)])

    def test_lag_members_wrap_around_the_team_row(self):
        team = self.detail['km']['lag'][1]['teams'][0]
        self.assertEqual(team['team'], 'Verdal Sportsskytterlag 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 209)
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Sigbjørn Andersen', 72), ('Torstein Vikan', 68),
             ('Terje Kolstad', 69)])

    def test_footer_junk_never_fuses(self):
        pool = [r['name'] for o in self.detail['ovelser']
                for c in o['classes'] for r in c['rows']]
        pool += [r['name'] for s in self.detail['km']['sections']
                 for r in s['rows']]
        pool += [t['team'] for l in self.detail['km']['lag']
                 for t in l['teams']]
        pool += [m['name'] for l in self.detail['km']['lag']
                 for t in l['teams'] for m in t['members']]
        for text in pool:
            self.assertNotRegex(text, r'HTML|file:|31\.5\.2021')


class ParseDatotidAddressFallback(unittest.TestCase):
    """datotid-address-fallback.pdf — Østerdalsfelt dag 1, felt 2021
    (comp 3c0dc0ef-…, pages 1–4 of twenty).  The comp prints no clean
    'Stevne: <navn> Maks poengsum' line for its first øvelse: the
    address block carries a bare 'Stevne:' form label, and the
    øvelse's spec line wraps its 'Maks poengsum' onto the next line.
    The whole-text fallback match therefore swallows the entire spec
    line ('1M Militærfelt Dato/tid: … Deltakere: 70') as the øvelse
    navn — which then flowed into the championship section navns.  The
    fallback navn must cut at the first field keyword like every
    other Stevne line."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES,
                             'datotid-address-fallback.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_fallback_navn_cuts_at_field_keyword(self):
        self.assertEqual(
            [o['navn'] for o in self.detail['ovelser']],
            ['1M Militærfelt'])

    def test_champ_sections_inherit_the_cut_navn(self):
        self.assertEqual(
            [(s['navn'], s['klasse'], len(s['rows']))
             for s in self.detail['dm']['sections']],
            [('DM: 1M Militærfelt', 'K', 9),
             ('DM: 1M Militærfelt', 'V55', 5)])

    def test_dm_medal_rows(self):
        rows = self.detail['dm']['sections'][0]['rows']
        self.assertEqual(
            (rows[0].get('medal'), rows[0]['name'], rows[0]['sum']),
            ('Gull', 'Ingrid Karoline Hervard', 91))


class ParseDatotidDmLagGap(unittest.TestCase):
    """datotid-dm-lag-gap.pdf — NNM Felt 2026 FG (comp 17ce5190-…,
    pages 7–8 of fifteen).  The DM lag tables print three club/member
    column layouts a fixed x0 band cannot split: a horizontally
    wrapping club cell ('Bodø Sportsskytterklubb' on one line, the
    members in their own column right of it), a vertically stacked
    club cell with the member list inline on the team row, and member
    tails stacked around a row whose club prints inline.  The club is
    the pooled words left of the widest x0 gap before the first
    member sum."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-dm-lag-gap.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_club_wraps_horizontally(self):
        # Jr: the club prints on the line above the row, the team
        # number below it, the members in their own column
        team = self.detail['dm']['lag'][0]['teams'][0]
        self.assertEqual(team['team'], 'Bodø Sportsskytterklubb 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 241)
        self.assertEqual(team['ix'], 52)
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Tobias Thomassen Jørgensen', 73),
             ('Guro Aase Helgesdatter Solbakk', 71),
             ('Nikolai Thomassen Jørgensen', 97)])

    def test_club_stacks_members_inline(self):
        # K: the club stacks above and below the row, the member list
        # prints inline on the row itself
        team = self.detail['dm']['lag'][1]['teams'][0]
        self.assertEqual(team['team'], 'Bodø Sportsskytterklubb 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 252)
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Susanne Solhaug', 81), ('Paulina Bludzien', 78),
             ('Ragnhild Kristin Askevold', 93)])

    def test_member_tails_stack_around_inline_row(self):
        # Å: the Gull team's club and member heads print above the
        # row, the last member's sum below it; the Sølv team's club
        # prints inline with its members stacked above
        gull = self.detail['dm']['lag'][4]['teams'][0]
        self.assertEqual(gull['team'], 'Bodø Sportsskytterklubb 1')
        self.assertEqual(gull['sum'], 325)
        self.assertEqual(
            [(m['name'], m['sum']) for m in gull['members']],
            [('Holger Hanssen Vilter', 108),
             ('Simon Engmo Christensen', 108),
             ('Erik Christensen', 109)])
        solv = self.detail['dm']['lag'][4]['teams'][1]
        self.assertEqual(solv['team'], 'Tromsø Pistolklubb 1')
        self.assertEqual(solv['medal'], 'Sølv')
        self.assertEqual(solv['sum'], 321)
        self.assertEqual(
            [(m['name'], m['sum']) for m in solv['members']],
            [('Bjørn Hugo Kristian Iversen', 109),
             ('Elias Kalstad Lauritzen', 107),
             ('Ole Simen Johnsen', 105)])


class ParseDatotidLagInline(unittest.TestCase):
    """datotid-km-lag-inline.pdf — Harstadtreffen 2021 (comp
    af7be29a-…, pages 5–6 of eleven).  The KM lag tables print the
    club, team number and full member list inline on the team row,
    with footer junk (an ISO-datetime + .HTML filename line, a
    file:/// path line) interleaved at the page bottom."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-km-lag-inline.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_lag_teams(self):
        self.assertEqual(
            [(l['navn'], l['klasse'], len(l['teams']))
             for l in self.detail['km']['lag']],
            [('KM Lag: 1M Militærfelt', 'Jr', 1),
             ('KM Lag: 1M Militærfelt', 'V55', 1),
             ('KM Lag: 1M Militærfelt', 'Å', 11)])

    def test_team_rows(self):
        teams = self.detail['km']['lag'][2]['teams']
        gull, solv = teams[0], teams[1]
        self.assertEqual(gull['team'], 'Tromsø Pistolklubb 1')
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['sum'], 259)
        self.assertEqual(
            [(m['name'], m['sum']) for m in gull['members']],
            [('Bjørn Hugo Kristian Iversen', 96),
             ('Ole-Morten Ringmo', 73), ('Odd Erik Lauritzen', 90)])
        # a member's name can sit as wide a gap from its sum as the
        # club cell sits from the member column — the club-suffix
        # word anchors the split, not the widest gap
        self.assertEqual(solv['team'], 'Harstad Pistolklubb 1')
        self.assertEqual(solv['medal'], 'Sølv')
        self.assertEqual(solv['sum'], 249)
        self.assertEqual(
            [(m['name'], m['sum']) for m in solv['members']],
            [('Tore Gudbrandsen', 76), ('Stig Indregaard Lilleng', 89),
             ('Jan-Viggo Solstad', 84)])

    def test_footer_junk_never_fuses(self):
        pool = [r['name'] for o in self.detail['ovelser']
                for c in o['classes'] for r in c['rows']]
        pool += [t['team'] for l in self.detail['km']['lag']
                 for t in l['teams']]
        pool += [m['name'] for l in self.detail['km']['lag']
                 for t in l['teams'] for m in t['members']]
        for text in pool:
            self.assertNotRegex(text, r'HTML|file:|2021-09-18|17:57')


class ParseDatotidFormLineChamp(unittest.TestCase):
    """datotid-form-line-champ.pdf — Hurtig Fin/grov KM, felt 2021
    (comp e42ef6b1-…, pages 2–4 of four).  Each øvelse after the
    first prints its header form-style: 'Stevne: 600 0,00' with the
    navn wrapped onto the adjacent spec lines ('7G 25m hurtigpistol
    Maks …' above, 'grov poengsum: …' below).  The wrapped navn must
    become the new øvelse's navn — without it the øvelse forks as
    'Ukjent' and the following navn-less championship sections
    inherit the wrong navn (or none)."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES,
                             'datotid-form-line-champ.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_form_line_header_carries_the_wrapped_navn(self):
        self.assertEqual(
            [(o['navn'], [(c['klasse'], len(c['rows']))
                          for c in o['classes']])
             for o in self.detail['ovelser']],
            [('7G 25m hurtigpistol grov',
              [('B', 1), ('C', 3), ('D', 0)])])

    def test_øvelse_table_rows(self):
        rows = self.detail['ovelser'][0]['classes'][0]['rows']
        self.assertEqual(
            (rows[0]['pos'], rows[0]['name'], rows[0]['club'],
             rows[0]['sum']),
            (1, 'Nils Håvard Dahl', 'Verdal Sportsskytterlag', 544))
        c_rows = self.detail['ovelser'][0]['classes'][1]['rows']
        self.assertEqual(
            [(r['pos'], r['name'], r['sum']) for r in c_rows],
            [(1, 'Knut Inge Kjesbu', 557),
             (2, 'Kjell Åke Lappen Andresen', 498),
             (3, 'Erik Stai', 470)])

    def test_navnless_sections_inherit_the_øvelse_navn(self):
        self.assertEqual(
            [(s['navn'], s['klasse'], len(s['rows']))
             for s in self.detail['km']['sections']
             if s['navn'] != 'KM: 7F 25m'],
            [('KM: 7G 25m hurtigpistol grov', 'V65', 1),
             ('KM: 7G 25m hurtigpistol grov', 'V73', 2),
             ('KM: 7G 25m hurtigpistol grov', 'Å', 3)])

    def test_no_lag_sections(self):
        # the lag headers at both ends print no table of their own
        self.assertNotIn('lag', self.detail['km'])


class ParseDatotidLagWideClub(unittest.TestCase):
    """datotid-lag-wide-club.pdf — 1FGMRSPSR KM1FG, felt 2023 (comp
    a5a02f37-…, pages 3–4 of the PDF).  The KM lag tables print a
    club whose intra-club wrap gap ('Ørsta/Volda Pistolklubb') is
    wider than the club-to-member column gap — the club-suffix word
    must anchor the club cell, not the widest x0 gap."""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-lag-wide-club.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_wide_club_team(self):
        teams = self.detail['km']['lag'][0]['teams']
        first, second = teams
        self.assertEqual(first['team'], 'Ørsta/Volda Pistolklubb 1')
        self.assertEqual(first['medal'], 'Gull')
        self.assertEqual(first['sum'], 294)
        self.assertEqual(
            [(m['name'], m['sum']) for m in first['members']],
            [('Kim Henrik Bertheussen Tafjord', 101),
             ('Ronny Bergmann Stokke', 98),
             ('Are Andreas Berg', 95)])
        self.assertEqual(second['team'], 'Ørsta/Volda Pistolklubb 2')
        self.assertEqual(second['pos'], 2)
        self.assertEqual(second['sum'], 257)
        self.assertEqual(
            [(m['name'], m['sum']) for m in second['members']],
            [('Inge Varholm', 84), ('Mass Langvatn', 84),
             ('Dag Ola Myklebust', 89)])

    def test_second_øvelse_lag(self):
        teams = self.detail['km']['lag'][1]['teams']
        self.assertEqual(teams[0]['team'], 'Ørsta/Volda Pistolklubb 1')
        self.assertEqual(teams[0]['medal'], 'Gull')
        self.assertEqual(teams[0]['sum'], 267)
        self.assertEqual(
            [(m['name'], m['sum']) for m in teams[0]['members']],
            [('Are Andreas Berg', 88), ('Mass Langvatn', 83),
             ('Dag Ola Myklebust', 96)])


class ParseDatotidDmStandings(unittest.TestCase):
    """datotid-dm-standings.pdf — Østerdalsfelt Dag 1, felt 2022
    (comp e88bea62-…, pages 5–7 of twenty).  The DM standings header
    is navn-less with its championship value wrapped onto the line
    above ('… DM Østlandet- Deltakere: 55') — a standalone scope
    word on an adjacent line decides the scope.  The same lag teams
    enter both the KM and the DM championship at the same stevne, so
    both lag tables list them.  (The øvelse and section navns are
    page-trim artifacts — the fixture starts mid-document; the full
    file resolves them from its øvelse headers.)"""

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-dm-standings.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_dm_scope_resolved_from_the_wrapped_value(self):
        dm = self.detail['dm']['sections']
        self.assertEqual(len(dm), 1)
        rows = dm[0]['rows']
        self.assertEqual(len(rows), 55)
        self.assertEqual(
            (rows[0].get('medal'), rows[0]['name'], rows[0]['sum']),
            ('Gull', 'Erik Bækkevold', 92))

    def test_km_and_dm_lag_both_parse(self):
        self.assertEqual(
            [(l['klasse'], len(l['teams']))
             for l in self.detail['km']['lag']],
            [('Å', 5)])
        self.assertEqual(
            [(l['klasse'], len(l['teams']))
             for l in self.detail['dm']['lag']],
            [('Å', 5)])

    def test_parenthesized_club_tail_stays_in_the_team(self):
        team = self.detail['dm']['lag'][0]['teams'][2]
        self.assertEqual(team['team'],
                         'Hamar Sportsskytterklubb (hsk) 1')
        self.assertEqual(team['pos'], 3)
        self.assertEqual(team['sum'], 241)


class ParseDatotidKvinesdalOvelser(unittest.TestCase):
    """datotid-kvinesdal.pdf — Kvinesdal Pistolklubb, felt 2025
    'Felt 1FGMRS Aushommen' (comp 513ec9dc-…).  10 øvelser across 5
    pages, exercising two øvelse-boundary layouts that the original
    fix point 5 mishandled:

    1. **Embedded first-øvelse Stevne line**: the first øvelse's
       'Stevne: 1F Finfelt Startkontingent: 100,00' is printed in the
       club address block without 'Maks poengsum' on the same line.
       The old whole-text fallback resolved this to '1G Grovfelt'
       (the second øvelse), and the navn-equality guard then
       suppressed the split — merging Finfelt (27 rows) and Grovfelt
       (10 rows) into one øvelse named '1G Grovfelt'.

    2. **Empty øvelse swallows the next**: the '1R-R
       Revolverfelt-Rødpunkt' øvelse has Deltakere: 0 (zero classes),
       so the following '1SM1 Magnumfelt 1' Stevne line failed the
       old `current_ovelse['classes']` guard — landing Magnumfelt's
       11 rows under the '1R-R' øvelse.

    API ground truth (public/data/felt/2025.json): 9 populated
    disciplines (Revolverfelt-Rødpunkt has zero results and is absent
    from the API).  The parse must produce 10 øvelser — 9 populated
    matching the API, plus the empty 1R-R as its own øvelse.
    """

    @classmethod
    def setUpClass(cls):
        with pdfplumber.open(
                os.path.join(FIXTURES, 'datotid-kvinesdal.pdf')) as pdf:
            cls.detail = parse_datotid(pdf)

    def test_ten_ovelser_nine_populated_plus_empty(self):
        self.assertEqual(len(self.detail['ovelser']), 10)
        populated = [o for o in self.detail['ovelser'] if o['classes']]
        self.assertEqual(len(populated), 9)

    def test_ovelse_navns_in_order(self):
        navns = [o['navn'] for o in self.detail['ovelser']]
        self.assertEqual(navns, [
            '1F Finfelt', '1G Grovfelt', '1M Militærfelt',
            '1M-R Militærfelt-Rødpunkt', '1R Revolverfelt',
            '1R-R Revolverfelt-Rødpunkt', '1SM1 Magnumfelt 1',
            '1SM2 Magnumfelt 2', '1SP Spesialpistol',
            '1SR Spesialrevolver',
        ])

    def test_empty_ovelse_is_own_dict(self):
        """The 1R-R øvelse (Deltakere: 0) must remain its own empty
        øvelse — not swallow the next øvelse's name or rows."""
        ovelse = self._find_ovelse('1R-R Revolverfelt-Rødpunkt')
        self.assertEqual(ovelse['classes'], [])

    def test_magnumfelt_1_not_swallowed_by_empty_ovelse(self):
        """1SM1 Magnumfelt 1 must be its own øvelse with 11 rows,
        not merged into the empty 1R-R øvelse."""
        ovelse = self._find_ovelse('1SM1 Magnumfelt 1')
        rows = sum(len(c.get('rows', [])) for c in ovelse['classes'])
        self.assertEqual(rows, 11)

    def test_finfelt_not_merged_with_grovfelt(self):
        """Finfelt (27 rows) and Grovfelt (10 rows) must be separate
        øvelser — the embedded first-øvelse Stevne line must not
        resolve to Grovfelt's name."""
        finfelt = self._find_ovelse('1F Finfelt')
        grovfelt = self._find_ovelse('1G Grovfelt')
        finfelt_rows = sum(len(c.get('rows', [])) for c in finfelt['classes'])
        grovfelt_rows = sum(len(c.get('rows', [])) for c in grovfelt['classes'])
        self.assertEqual(finfelt_rows, 27)
        self.assertEqual(grovfelt_rows, 10)

    def test_finfelt_klasse_a_row_1(self):
        """Note-pinned + API-verified: Tore Vrålstad / Greipstad
        Pistolklubb, series 8 9 10 11 10 10 11 9 10 12, ix 33,
        sum 100, oppr A, mrk G, premie 266."""
        ovelse = self._find_ovelse('1F Finfelt')
        row = self._find_row(ovelse, 'A', 'Tore Vrålstad')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Greipstad Pistolklubb')
        self.assertEqual(
            [s[0] for s in row['series']],
            [8, 9, 10, 11, 10, 10, 11, 9, 10, 12])
        self.assertEqual(row['ix'], 33)
        self.assertEqual(row['sum'], 100)
        self.assertEqual(row['oppr'], 'A')
        self.assertEqual(row['mrk'], 'G')
        self.assertEqual(row['premie'], 266)

    def test_grovfelt_klasse_a_row_1(self):
        """API-verified: Stian Flotvik Lauvrak / Greipstad
        Pistolklubb, sum 97 — must be in Grovfelt, NOT Finfelt."""
        ovelse = self._find_ovelse('1G Grovfelt')
        row = self._find_row(ovelse, 'A', 'Stian Flotvik Lauvrak')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Greipstad Pistolklubb')
        self.assertEqual(row['sum'], 97)

    def test_magnumfelt_1_klasse_a_row_1(self):
        """API-verified: Arild Knudsen / Sandnes Pistolklubb,
        sum 79 — must be in 1SM1 Magnumfelt 1, NOT 1R-R."""
        ovelse = self._find_ovelse('1SM1 Magnumfelt 1')
        row = self._find_row(ovelse, 'A', 'Arild Knudsen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Sandnes Pistolklubb')
        self.assertEqual(row['sum'], 79)

    def test_cross_ovelse_isolation(self):
        """Tore Vrålstad (Finfelt) must not appear in Grovfelt;
        Arild Knudsen (1SM1) must not appear in 1R-R."""
        grovfelt = self._find_ovelse('1G Grovfelt')
        grovfelt_names = {r['name'] for c in grovfelt['classes']
                          for r in c.get('rows', [])}
        self.assertNotIn('Tore Vrålstad', grovfelt_names)
        rr = self._find_ovelse('1R-R Revolverfelt-Rødpunkt')
        rr_names = {r['name'] for c in rr['classes']
                    for r in c.get('rows', [])}
        self.assertNotIn('Arild Knudsen', rr_names)

    def test_total_row_count_matches_api(self):
        """API ground truth: 148 results across 9 populated
        disciplines."""
        total = sum(len(c.get('rows', []))
                    for o in self.detail['ovelser']
                    for c in o['classes'])
        self.assertEqual(total, 148)

    def test_series_values_sum_to_row_sum(self):
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    self.assertEqual(
                        sum(cell[0] for cell in row['series']),
                        row['sum'],
                        row['name'],
                    )

    def _find_ovelse(self, navn):
        for o in self.detail['ovelser']:
            if o['navn'] == navn:
                return o
        raise AssertionError(f'øvelse not found: {navn}')

    @staticmethod
    def _find_row(ovelse, klasse, name):
        for c in ovelse['classes']:
            if c['klasse'] == klasse:
                for r in c.get('rows', []):
                    if r['name'] == name:
                        return r
        raise AssertionError(
            f'row not found in øvelse: {klasse} / {name}')


class ParseBlinken(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_blinken(fixture_text('blinken-felt.pdf'))

    def test_generator_and_ovelser(self):
        self.assertEqual(self.detail['generator'], 'blinken 3.0.15')
        self.assertEqual(
            [o['navn'] for o in self.detail['ovelser']],
            ['Fin felt', 'Grov felt', 'Militær felt', 'Revolver felt'],
        )

    def test_klasse_a_row_1(self):
        row = find_row(self.detail, 'Fin felt', 'A', 'Eirik Djønne')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Odda PK')
        self.assertEqual(
            row['series'],
            [[11, None], [11, None], [11, None], [11, None], [11, None],
             [10, None], [8, None], [11, None], [11, None], [12, None]],
        )
        self.assertEqual(row['ix'], 41)
        self.assertEqual(row['sum'], 107)
        self.assertEqual(row['mrk'], 'G')

    def test_series_values_sum_to_row_sum(self):
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    if 'sum' in row:
                        self.assertEqual(
                            sum(cell[0] for cell in row['series']),
                            row['sum'],
                            row['name'],
                        )

    def test_row_counts_match_deltakere(self):
        counts = {o['navn']: o['deltakere'] for o in self.detail['ovelser']}
        self.assertEqual(
            counts, {'Fin felt': 31, 'Grov felt': 17,
                     'Militær felt': 30, 'Revolver felt': 20},
        )
        for ovelse in self.detail['ovelser']:
            rows = sum(len(c['rows']) for c in ovelse['classes'])
            self.assertEqual(rows, ovelse['deltakere'], ovelse['navn'])

    def test_class_continues_across_page_break(self):
        klasse_a = next(c for o in self.detail['ovelser']
                        if o['navn'] == 'Grov felt'
                        for c in o['classes'] if c['klasse'] == 'A')
        self.assertEqual([r['pos'] for r in klasse_a['rows']], [1, 2, 3, 4, 5])
        klasse_c = next(c for o in self.detail['ovelser']
                        if o['navn'] == 'Militær felt'
                        for c in o['classes'] if c['klasse'] == 'C')
        self.assertEqual(len(klasse_c['rows']), 13)

    def test_dnf_row_keeps_partial_series_without_sum(self):
        row = find_row(self.detail, 'Fin felt', 'B', 'Geir Sivertsen')
        self.assertEqual(row['status'], 'DNF')
        self.assertEqual(row['series'],
                         [[11, None], [10, None], [8, None], [11, None]]
                         + [[0, None]] * 6)
        self.assertEqual(row['ix'], 0)
        self.assertNotIn('sum', row)
        self.assertNotIn('pos', row)

    def test_dns_row(self):
        row = find_row(self.detail, 'Fin felt', 'B', 'Jina Seo-Larsen')
        self.assertEqual(row['status'], 'DNS')
        self.assertEqual(row['series'], [[0, None]] * 10)
        self.assertEqual(row['ix'], 0)

    def test_multi_letter_mrk(self):
        row = find_row(self.detail, 'Grov felt', 'B', 'Dag Arild Hansen')
        self.assertEqual(row['mrk'], 'G A')
        row = find_row(self.detail, 'Fin felt', 'A', 'Morten Sleire')
        self.assertEqual(row['mrk'], 'S B')

    def test_rows_match_api_person_ids(self):
        """Blinken prints abbreviated clubs ('Odda PK' where the API has
        'Odda Pistolklubb'), so matching rides the name-unique fallback
        and the club-tail strip. The 16 unmatched rows: DNS/DNF
        participants the API omits and 'Ole-Christian' hyphen-style
        name variants."""
        from result_file_matching import attach_person_ids, match_stats
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'felt', '2022.json')))
        comp = next(c for c in year['competitions']
                    if c['id'].startswith('2f879487'))
        attach_person_ids(self.detail, comp['results'])
        matched, total = match_stats(self.detail)
        self.assertEqual(total, 98)  # 31 + 17 + 30 + 20 deltakere
        self.assertEqual(matched, 82)


class ParseBlinkenBane(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_blinken(fixture_text('blinken-bane.pdf'))

    def test_ovelser_and_series_count(self):
        self.assertEqual(
            [o['navn'] for o in self.detail['ovelser']],
            ['25m Hurtig spesialpistol', '25m Hurtig spesialrevolver'],
        )
        row = find_row(self.detail, '25m Hurtig spesialpistol', 'A',
                       'Gisle Enge')
        self.assertEqual(len(row['series']), 12)
        self.assertEqual(row['ix'], 12)
        self.assertEqual(row['sum'], 560)
        self.assertEqual(row['mrk'], 'B')

    def test_row_counts_match_deltakere(self):
        for ovelse in self.detail['ovelser']:
            rows = sum(len(c['rows']) for c in ovelse['classes'])
            self.assertEqual(rows, ovelse['deltakere'], ovelse['navn'])


class ParseBlinkenRowTail(unittest.TestCase):
    def test_kr_premie(self):
        row = _parse_blinken_row(
            '1 Test Person Oslo PK 11 11 11 11 11 10 8 11 11 12 '
            '41 107 G kr 311,50', 10)
        self.assertIsNotNone(row)
        self.assertEqual(row['premie'], 311.5)
        self.assertEqual(row['mrk'], 'G')
        row = _parse_blinken_row(
            '2 Annen Person Oslo PK 11 11 11 11 11 10 8 11 11 12 '
            '41 107 kr 311.00', 10)
        self.assertEqual(row['premie'], 311)
        self.assertEqual(row['name'], 'Annen Person')


class ParseBlinkenDispatch(unittest.TestCase):
    def test_parse_result_routes_blinken(self):
        with pdfplumber.open(os.path.join(FIXTURES, 'blinken-bane.pdf')) as pdf:
            detail = parse_result(pdf)
        self.assertTrue(detail['generator'].startswith('blinken'))
        self.assertTrue(detail['ovelser'])


class ParseLeon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_leon(fixture_text('leon-fgmrs.pdf'))

    def test_generator_and_deltagere(self):
        self.assertEqual(self.detail['generator'], 'leon')
        self.assertEqual(self.detail['deltakere'], 19)

    def test_ovelser_and_classes(self):
        self.assertEqual(
            [(o['navn'], [c['klasse'] for c in o['classes']])
             for o in self.detail['ovelser']],
            [('25m Fin', ['C', 'D']), ('25m Revolver', ['C']),
             ('25m Spesialpistol', ['C'])],
        )

    def test_row_pins(self):
        row = find_row(self.detail, '25m Fin', 'C', 'Jan Petter Wiger')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Hokksund PK')
        self.assertEqual(
            row['series'],
            [[74, None], [70, None], [75, None],
             [69, None], [48, None], [52, None]],
        )
        self.assertEqual(row['sum'], 388)
        self.assertEqual(row['ix'], 1)
        self.assertEqual(row['hurtig'],
                         [[3, None], [8, None], [8, None]])

    def test_abbreviated_club_is_split_off(self):
        # 'Aron S. Drammen' (Aron Skytterklubb, Drammen) has no
        # club-suffix word; the medial single initial between two
        # words marks it as an abbreviated club
        row = find_row(self.detail, '25m Fin', 'D', 'Håvard Ellingsen')
        self.assertEqual(row['name'], 'Håvard Ellingsen')
        self.assertEqual(row['club'], 'Aron S. Drammen')
        self.assertEqual(row['sum'], 530)

    def test_row_count_matches_deltagere(self):
        rows = [r for o in self.detail['ovelser'] for c in o['classes']
                for r in c['rows']]
        self.assertEqual(len(rows), self.detail['deltakere'])

    def test_sums_equal_api_scores(self):
        """sum = the enumerated series columns — the API's own score
        field confirms it for every matched row. The one unmatched
        row: 'Rune Finstad Oslo Komm.Tj.M. SKL' — 'Komm.Tj.M.'
        truncates inside compound words, which no exact rule reads."""
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if '7e11a2b0' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        by_pid = {r['personId']: r for r in comp['results']}
        checked = 0
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    if row.get('personId'):
                        self.assertEqual(
                            row['sum'],
                            by_pid[row['personId']]['score'],
                            row['name'],
                        )
                        checked += 1
        self.assertGreaterEqual(checked, 18)


class ParseLeonVm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_leon(fixture_text('leon-vm.pdf'))

    def test_columns_and_block_name(self):
        self.assertEqual(
            [(o['navn'], [c['klasse'] for c in o['classes']])
             for o in self.detail['ovelser']],
            [('25m Fin', ['B', 'C', 'D']), ('25m Grov', ['B'])],
        )
        row = find_row(self.detail, '25m Fin', 'B', 'Jan Olaf Sandvik')
        self.assertEqual(row['club'], 'Kongsberg PK')
        self.assertEqual(
            row['series'],
            [[81, None], [77, None], [73, None],
             [81, None], [73, None], [80, None]],
        )
        self.assertEqual(row['sum'], 465)
        self.assertEqual(row['ix'], 4)
        self.assertEqual(row['vm'], [[4, None], [6, None], [5, None]])

    def test_row_count_matches_deltagere(self):
        rows = [r for o in self.detail['ovelser'] for c in o['classes']
                for r in c['rows']]
        self.assertEqual(len(rows), self.detail['deltakere'])
        self.assertEqual(self.detail['deltakere'], 10)

    def test_sums_equal_api_scores(self):
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if '7c7b5693' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        by_pid = {r['personId']: r for r in comp['results']}
        checked = 0
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    if row.get('personId'):
                        self.assertEqual(
                            row['sum'],
                            by_pid[row['personId']]['score'],
                            row['name'],
                        )
                        checked += 1
        self.assertGreaterEqual(checked, 9)


class ParseLeonDispatch(unittest.TestCase):
    def test_parse_result_routes_leon(self):
        with pdfplumber.open(os.path.join(FIXTURES, 'leon-fgmrs.pdf')) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 'leon')
        self.assertTrue(detail['ovelser'])


class ParseT96(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_t96(fixture_text('t96-open.pdf'))

    def test_generator_and_comp_totals(self):
        self.assertEqual(self.detail['generator'], 't96 2.0.4')
        self.assertEqual(self.detail['deltakere'], 30)

    def test_ovelser_with_deltakere(self):
        self.assertEqual(
            [(o['navn'], o['deltakere']) for o in self.detail['ovelser']],
            [('T96 fin', 11), ('T96 grov', 7), ('T96 militær', 2),
             ('T96 revolver', 6), ('T96 spesialpistol', 3),
             ('T96 spesialrevolver', 1)],
        )

    def test_row_pins(self):
        row = find_row(self.detail, 'T96 fin', 'Å', 'Jakob Kråkevik')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Odda PK')
        # series cells are [treff+figur+inner, inner] per meter range
        self.assertEqual(row['series'],
                         [[92, 27], [83, 20], [47, 9]])
        self.assertEqual(row['ix'], 56)
        self.assertEqual(row['sum'], 222)
        self.assertEqual(row['premie'], 187)

    def test_row_counts_match_deltakere(self):
        for ovelse in self.detail['ovelser']:
            rows = sum(len(c['rows']) for c in ovelse['classes'])
            self.assertEqual(rows, ovelse['deltakere'], ovelse['navn'])
        total = sum(o['deltakere'] for o in self.detail['ovelser'])
        self.assertEqual(total, self.detail['deltakere'])

    def test_totals_triple_is_componentwise_sum(self):
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    values = [cell[0] for cell in row['series']]
                    inners = [cell[1] for cell in row['series']]
                    self.assertEqual(sum(values), row['sum'], row['name'])
                    self.assertEqual(sum(inners), row['ix'], row['name'])

    def test_sums_equal_api_scores(self):
        """The API's score field equals every matched row's sum. The 5
        unmatched rows are name variants: 'Kenneth E. Kristoffersen'
        (API 'Kenneth Eliussen Kristoffersen') and 'Edvin Heggland'
        (API 'Edvin Martin Heggland') — abbreviated and missing middle
        names stay unmatched by design."""
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if '8e9190b9' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        # one API row per person per øvelse — key by both
        by_pid = {(r['personId'], r['discipline']): r
                  for r in comp['results']}
        checked = 0
        for ovelse in self.detail['ovelser']:
            for cls in ovelse['classes']:
                for row in cls['rows']:
                    if row.get('personId'):
                        api = by_pid.get(
                            (row['personId'], ovelse['navn']))
                        if api is None:
                            continue
                        self.assertEqual(
                            row['sum'], api['score'], row['name'])
                        checked += 1
        self.assertGreaterEqual(checked, 25)


class ParseT96Km(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_t96(fixture_text('t96-km.pdf'))

    def test_generator_and_km_ovelser(self):
        self.assertEqual(self.detail['generator'], 't96 2.0.5')
        self.assertEqual(self.detail['deltakere'], 12)
        # the '(KM - Hordaland)' re-listings are separate øvelser
        # without a Deltakere line of their own
        self.assertEqual(
            [(o['navn'], [c['klasse'] for c in o['classes']])
             for o in self.detail['ovelser']],
            [('T96 fin', ['Å']), ('T96 grov', ['Å']),
             ('T96 fin (KM - Hordaland)', ['Å']),
             ('T96 grov (KM - Hordaland)', ['Å'])],
        )
        for ovelse in self.detail['ovelser']:
            if ovelse['navn'].endswith(')'):
                self.assertNotIn('deltakere', ovelse)
            else:
                self.assertIn('deltakere', ovelse)

    def test_km_rows_mirror_open_rows(self):
        row = find_row(self.detail, 'T96 fin (KM - Hordaland)', 'Å',
                       'Gisle Enge')
        self.assertEqual(row['sum'], 238)
        self.assertEqual(row['series'], [[101, 35], [81, 20], [56, 12]])


class ParseT96Dispatch(unittest.TestCase):
    def test_parse_result_routes_t96(self):
        with pdfplumber.open(os.path.join(FIXTURES, 't96-open.pdf')) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 't96 2.0.4')
        self.assertTrue(detail['ovelser'])


class ParseBlinkenClassColumn(unittest.TestCase):
    """Some Blinken versions print a person-class column (M/K/Å/V55…)
    between name and club; the club-anchored split used to leave it
    glued to the name, breaking person matching for the whole file.
    Fixture: comp f6a4c5c4 (felt 2022), blinken 3.0.18 layout."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_blinken(fixture_text('blinken-class.pdf'))

    def test_class_token_stripped_from_names(self):
        row = find_row(self.detail, 'Militær felt', 'B', 'Ove Humlestøl')
        self.assertEqual(row['club'], 'Sartor SSL')
        row = find_row(self.detail, 'Militær felt', 'C', 'Anette Christensen')
        self.assertEqual(row['club'], 'Åsane PK')

    def test_no_fused_class_tokens_remain(self):
        pat = __import__('re').compile(r'^(?:M|K|J|U|Å|V\d{2,3})$')
        for o in self.detail['ovelser']:
            for c in o['classes']:
                for r in c['rows']:
                    parts = r['name'].split()
                    self.assertFalse(
                        len(parts) >= 2 and pat.fullmatch(parts[-1]),
                        r['name'])

    def test_øvelse_level_klasse_untouched(self):
        classes = {c['klasse'] for c in
                   self.detail['ovelser'][0]['classes']}
        self.assertTrue(classes & {'A', 'B', 'C', 'D'})

    def test_matched_person_ids(self):
        """Post-fix membership: 41 of 51 rows match; the misses are the
        missing-middle-name ceiling (e.g. PDF 'Ove Humlestøl' vs API
        'Ove Ingar Humlestøl') and PDF-only people."""
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'felt', '2022.json')))
        comp = next(c for c in year['competitions']
                    if '82600911' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        rows = [r for o in self.detail['ovelser']
                for c in o['classes'] for r in c['rows']]
        matched = sum(1 for r in rows if r.get('personId'))
        self.assertGreaterEqual(matched, 40)
        row = find_row(self.detail, 'Militær felt', 'C', 'Anette Christensen')
        self.assertTrue(row.get('personId'))


class ParseBlinkenNopClub(unittest.TestCase):
    """Blinken (and t96) rows print 'Norske Offiserers
    Pistolklubb' branches as 'NOP-Bergen' / 'NOP Voss' — a
    prefix-anchored club with no suffix word, so the club-anchored
    split left it glued to the name and every NOP row failed person
    matching. The split now recognizes a leading NOP token as the
    club start; the person-class token still strips after the club
    split. Fixture: comp 39fb6515 (felt 2022, Felt FGRMSPSR),
    blinken 3.0.18 — carries both spellings and both branches."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_blinken(fixture_text('blinken-nop.pdf'))

    def test_hyphen_branch_becomes_club(self):
        row = find_row(self.detail, 'Fin felt', 'B', 'Johnny Aslaksen')
        self.assertEqual(row['name'], 'Johnny Aslaksen')
        self.assertEqual(row['club'], 'NOP-Bergen')

    def test_spaced_branch_becomes_club(self):
        row = find_row(self.detail, 'Fin felt', 'C', 'Stig Aldal')
        self.assertEqual(row['name'], 'Stig Aldal')
        self.assertEqual(row['club'], 'NOP Voss')

    def test_class_token_still_strips_after_club_split(self):
        row = find_row(self.detail, 'Spesialrevolver felt', 'A',
                       'Johnny Aslaksen')
        self.assertEqual(row['name'], 'Johnny Aslaksen')
        self.assertEqual(row['club'], 'NOP-Bergen')

    def test_no_fused_nop_tokens_remain(self):
        for o in self.detail['ovelser']:
            for c in o['classes']:
                for r in c['rows']:
                    self.assertNotIn('NOP', r['name'], r['name'])
                    if r.get('club'):
                        self.assertTrue('NOP' in r['club'] or r['club'] != '',
                                        r['club'])

    def test_matched_person_ids(self):
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'felt', '2022.json')))
        comp = next(c for c in year['competitions']
                    if '6abc23a5' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        row = find_row(self.detail, 'Fin felt', 'C', 'Stig Aldal')
        self.assertEqual(row.get('personId'),
                         'ea269560-3f20-4c41-0e6c-08d87c24af2c')
        row = find_row(self.detail, 'Fin felt', 'B', 'Johnny Aslaksen')
        self.assertEqual(row.get('personId'),
                         '43edbbe0-ecf7-48d1-0a94-08d87c24af2c')


class LeonClubAbbreviations(unittest.TestCase):
    """Leon files print clubs with no suffix anchor word: 'Aron S.
    Drammen' (Aron Skytterklubb, Drammen — the single largest fused
    shape), 'Farris Sp.Sk.' (Farris Sportsskyttere), 'Oslo Komm.Tj.M.
    SKL' (Oslo Kommunale Tjenestemenns Skytterlag), 'Tofte og Hurum
    SKL'. The anchored split left them fused into the name, so every
    such row failed person matching. Rules: a dot-separated
    abbreviation token marks the club, starting one word before it —
    and it must run before the suffix anchor, because 'SKL' is now
    an acronym and would otherwise split 'Oslo Komm.Tj.M. SKL'
    mid-club; a medial single initial between two words marks an
    abbreviated club as the last three tokens, but only when a name
    remainder survives, so a bare 'Per S. Hansen' stays whole.

    Fixtures: comps 00bd1727 + 08788bcb (bane 2021, Hurtig alle
    FGMRSPSR)."""

    @classmethod
    def setUpClass(cls):
        cls.abbrev = parse_leon(fixture_text('leon-club-abbrev.pdf'))
        cls.oslo = parse_leon(fixture_text('leon-oslo-komm.pdf'))

    def test_medial_initial_is_abbreviated_club(self):
        row = find_row(self.abbrev, '25m Fin', 'B', 'Rune Hammer')
        self.assertEqual(row['name'], 'Rune Hammer')
        self.assertEqual(row['club'], 'Aron S. Drammen')

    def test_dotted_abbreviation_is_club(self):
        row = find_row(self.abbrev, '25m Fin', 'B',
                       'Bjørn Johannes Øyestaul')
        self.assertEqual(row['name'], 'Bjørn Johannes Øyestaul')
        self.assertEqual(row['club'], 'Farris Sp.Sk.')

    def test_dotted_beats_acronym_anchor(self):
        row = find_row(self.oslo, '25m Fin', 'B', 'Rune Finstad')
        self.assertEqual(row['name'], 'Rune Finstad')
        self.assertEqual(row['club'], 'Oslo Komm.Tj.M. SKL')

    def test_suffix_anchored_clubs_unchanged(self):
        row = find_row(self.abbrev, '25m Fin', 'B', 'Gunnar Lier')
        self.assertEqual(row['name'], 'Gunnar Lier')
        self.assertEqual(row['club'], 'Oslo Feltskyttere')

    def test_og_connector_with_skl_acronym(self):
        row = _parse_leon_row(
            '2. Per Hansen Tofte og Hurum SKL 90 88 91 92 93 5 5 5 (7*)',
            5, 'vm')
        self.assertEqual(row['name'], 'Per Hansen')
        self.assertEqual(row['club'], 'Tofte og Hurum SKL')

    def test_bare_initial_name_stays_whole(self):
        row = _parse_leon_row(
            '1. Per S. Hansen 90 88 91 92 93 5 5 5 (7*)', 5, 'vm')
        self.assertEqual(row['name'], 'Per S. Hansen')
        self.assertNotIn('club', row)

    def test_matched_person_ids(self):
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if '9f95a954' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.abbrev, comp['results'])
        row = find_row(self.abbrev, '25m Fin', 'B', 'Rune Hammer')
        self.assertEqual(row.get('personId'),
                         'de0b653f-6763-41a7-94e5-08d87b5318bf')


class ParseLeonNmSilhuettpistol(unittest.TestCase):
    """The NM Silhuettpistol 2022 Resultatliste layout: `Pl. Navn Klubb
    Resultat Sum Finale Bane` headers (no digit-ending column tokens →
    n_series=0 → every row failed the standard leon grammar), surname-
    first names, `Nx` ix format (not `(N*)`), and trailing qualifier/bane
    tokens. The single zero-row leon NM comp in the corpus; fix extends
    parse_leon with a Resultatliste row parser.

    NM medals come from the **Medaljematch** finale tables (explicit
    Gull/Sølv/Bronse), NOT qualification pos — the Medaljematch's medals
    are stamped on the matching Resultatliste rows, and non-medalist
    top-3 rows get ``medal: False`` to suppress pos-based fallback in
    ``_person_podium`` (otherwise pos 2 would duplicate the finale's
    Sølv). The row's ``pos`` stays the qualification rank (e.g. Jenssen
    keeps pos 4 with ``medal: 'Sølv'``).

    Fixture: comp ffc5268c (bane 2022, NM Silhuettpistol)."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_leon(fixture_text('leon-nm-2022.pdf'))

    def test_ovelse_and_klasse_structure(self):
        self.assertEqual(
            [(o['navn'], [c['klasse'] for c in o['classes']])
             for o in self.detail['ovelser']],
            [('Silhuettpistol', ['Åpen', 'Junior'])],
        )

    def test_apen_row_1_finale_gull(self):
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen',
                       'Ole-Harald Aas')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['series'], [
            [280, None], [97, None], [99, None], [91, None],
        ])
        self.assertEqual(row['sum'], 567)
        self.assertEqual(row['ix'], 12)
        self.assertEqual(row['medal'], 'Gull')

    def test_apen_row_2_no_finale_medal(self):
        # Hembre Pål (qualification pos 2) did not medal in the
        # Medaljematch — medal: False suppresses pos-based Sølv
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen', 'Pål Hembre')
        self.assertEqual(row['pos'], 2)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['sum'], 561)
        self.assertEqual(row['ix'], 15)
        self.assertEqual(row['medal'], False)

    def test_apen_row_3_finale_bronse(self):
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen',
                       'Ludvik Czternasty Hembre')
        self.assertEqual(row['pos'], 3)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['sum'], 555)
        self.assertEqual(row['ix'], 10)
        self.assertEqual(row['medal'], 'Bronse')

    def test_apen_row_4_finale_solv(self):
        # Jenssen (qualification pos 4) won Sølv in the Medaljematch —
        # pos stays 4, medal is the finale's
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen',
                       'Johnny Jenssen')
        self.assertEqual(row['pos'], 4)
        self.assertEqual(row['club'], 'Mo Pk')
        self.assertEqual(row['sum'], 552)
        self.assertEqual(row['ix'], 11)
        self.assertEqual(row['medal'], 'Sølv')

    def test_junior_row_1_no_finale_medal(self):
        # Nøstvold (qualification pos 1) was 4th in the Medaljematch —
        # medal: False suppresses pos-based Gull
        row = find_row(self.detail, 'Silhuettpistol', 'Junior',
                       'Hans Wang Nøstvold')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Tromsø Pk')
        self.assertEqual(row['series'], [
            [268, None], [99, None], [96, None], [86, None],
        ])
        self.assertEqual(row['sum'], 549)
        self.assertEqual(row['ix'], 18)
        self.assertEqual(row['medal'], False)

    def test_junior_row_2_finale_solv(self):
        # 'Akre Even Lien' (surname-first) → 'Even Lien Akre' (flipped);
        # the Medaljematch prints 'Even Lien' — matched by prefix
        row = find_row(self.detail, 'Silhuettpistol', 'Junior',
                       'Even Lien Akre')
        self.assertEqual(row['pos'], 2)
        self.assertEqual(row['club'], 'Hafrsfjord Pk')
        self.assertEqual(row['sum'], 539)
        self.assertEqual(row['ix'], 11)
        self.assertEqual(row['medal'], 'Sølv')

    def test_junior_row_3_finale_bronse(self):
        row = find_row(self.detail, 'Silhuettpistol', 'Junior',
                       'Tobias Skaarstad')
        self.assertEqual(row['pos'], 3)
        self.assertEqual(row['club'], 'Sola Pk')
        self.assertEqual(row['sum'], 535)
        self.assertEqual(row['ix'], 10)
        self.assertEqual(row['medal'], 'Bronse')

    def test_junior_row_4_finale_gull(self):
        # 'Torgersen Ane Bjørkås' (surname-first) → 'Ane Bjørkås Torgersen'
        row = find_row(self.detail, 'Silhuettpistol', 'Junior',
                       'Ane Bjørkås Torgersen')
        self.assertEqual(row['pos'], 4)
        self.assertEqual(row['club'], 'Sola Pk')
        self.assertEqual(row['sum'], 529)
        self.assertEqual(row['ix'], 7)
        self.assertEqual(row['medal'], 'Gull')

    def test_row_without_qualifier_or_bane(self):
        # row 9: '9 Haltvik Tor Helge Frosta SSL 268 95 87 90 540 6x'
        # — ix is the last token, no Q1/A trailing; no finale medal
        row = find_row(self.detail, 'Silhuettpistol', 'Åpen',
                       'Tor Helge Haltvik')
        self.assertEqual(row['pos'], 9)
        self.assertEqual(row['club'], 'Frosta SSL')
        self.assertEqual(row['sum'], 540)
        self.assertEqual(row['ix'], 6)
        self.assertNotIn('medal', row)

    def test_extraction_mangled_rows_drop_faithfully(self):
        # rows 12, 17, 27, 30 have the Resultat value fused into the
        # club token ('Sportsskytter2e50'); their series can't sum to
        # the total and they drop (the sportsskyttarklu2b4b precedent)
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual(len(apen), 28, '32 minus 4 mangled rows')

    def test_junior_all_rows_parse(self):
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')['rows']
        self.assertEqual(len(junior), 11)

    def test_series_sum_arithmetic_holds(self):
        for o in self.detail['ovelser']:
            for c in o['classes']:
                for r in c['rows']:
                    self.assertEqual(
                        sum(v[0] for v in r['series']), r['sum'], r['name'])

    def test_mestere_index_nm_sections(self):
        # _classify routes every øvelse into nm sections for NM comps;
        # the podium is the Medaljematch's three, NOT qualification
        # pos 1-3 (Åpen: Jenssen pos 4 is Sølv, Hembre Pål pos 2 is
        # suppressed; Junior: Torgersen pos 4 is Gull, Nøstvold pos 1
        # is suppressed). _person_podium returns entries in row order
        # (qualification pos), not medal order — the three people and
        # their medals are what matters.
        sections, _ = _classify(self.detail, {
            'competitionTypeName': 'Norgesmesterskap', 'results': []})
        self.assertEqual([(s['ovelse'], s['klasse'])
                          for s in sections['nm']],
                         [('Silhuettpistol', 'Åpen'),
                          ('Silhuettpistol', 'Junior')])
        apen = sections['nm'][0]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in apen['podium']),
            [('Bronse', 'Ludvik Czternasty Hembre'),
             ('Gull', 'Ole-Harald Aas'),
             ('Sølv', 'Johnny Jenssen')])
        self.assertEqual(len(apen['podium']), 3,
                         'no duplicate Sølv from pos-2 Hembre Pål')
        junior = sections['nm'][1]
        self.assertEqual(
            sorted((p['medal'], p['name']) for p in junior['podium']),
            [('Bronse', 'Tobias Skaarstad'),
             ('Gull', 'Ane Bjørkås Torgersen'),
             ('Sølv', 'Even Lien Akre')])
        self.assertEqual(len(junior['podium']), 3,
                         'no duplicate Gull from pos-1 Nøstvold')


class ParseLeonNmFinaleOverlay(unittest.TestCase):
    """The finale overlay for the NM Silhuettpistol 2022 print: the
    Finalerunde semifinals and the Medaljematch captured as a
    class-scoped display overlay (viewer-fidelity ruling 2026-11-27) —
    a modal viewer sees the machinery behind the stamped medals.
    Finalerunde rows are St.pl-led with a trailing 'Q' marking
    Medaljematch advancement; the Åpen tables print ragged scoring
    columns (E-columns beside the scored ones), so the series is
    captured as printed with the printed sum — no arithmetic guard.
    The Resultatliste's trailing Q1/Q2 tokens (dropped today) become
    ``finale: True`` on the qualification rows."""

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_leon(fixture_text('leon-nm-2022.pdf'))

    def test_overlay_classes_and_rounds(self):
        self.assertEqual(
            [(e['klasse'], [rd['navn'] for rd in e['rounds']])
             for e in self.detail['finale']],
            [('Åpen', ['Finalerunde 1. lag', 'Finalerunde 2. lag',
                       'Medaljematch']),
             ('Junior', ['Finalerunde 1. lag', 'Finalerunde 2. lag',
                         'Medaljematch'])])

    def test_apen_finalerunde_1_lag_rows(self):
        rows = self.detail['finale'][0]['rounds'][0]['rows']
        self.assertEqual(rows[0], {
            'name': 'Ole-Harald Aas', 'club': 'Bærum PK',
            'series': [[1, None], [1, None], [3, None], [4, None]],
            'sum': 9, 'q': True})
        # Ludvik's row prints five scoring digits (an E-column value
        # beside the four scored ones) with sum 8 — captured as printed
        self.assertEqual(rows[1], {
            'name': 'Ludvik Czternasty Hembre', 'club': 'Bærum PK',
            'series': [[2, None], [4, None], [0, None], [2, None],
                       [2, None]],
            'sum': 8, 'q': True})
        # Eirik and Hoff did not advance — no q key
        self.assertEqual(rows[2]['name'], 'Eirik Sjemmedal Ekeberg')
        self.assertEqual(rows[2]['sum'], 8)
        self.assertNotIn('q', rows[2])
        self.assertEqual(rows[3]['name'], 'Håvard Hoff')
        self.assertEqual(rows[3]['club'], 'Ørland SS')
        self.assertNotIn('q', rows[3])
        self.assertEqual(len(rows), 4)

    def test_apen_finalerunde_2_lag_rows(self):
        rows = self.detail['finale'][0]['rounds'][1]['rows']
        self.assertEqual(rows[1], {
            'name': 'Johnny Jenssen', 'club': 'Mo PK',
            'series': [[3, None], [2, None], [1, None], [3, None]],
            'sum': 9, 'q': True})
        self.assertEqual(rows[3]['name'], 'Mattis Czternasty Hembre')
        self.assertEqual(rows[3]['q'], True)
        self.assertNotIn('q', rows[0])
        self.assertNotIn('q', rows[2])
        self.assertEqual(len(rows), 4)

    def test_apen_medaljematch_rows(self):
        rows = self.detail['finale'][0]['rounds'][2]['rows']
        self.assertEqual(rows[0], {
            'name': 'Ole-Harald Aas', 'club': 'Bærum PK',
            'series': [[4, None], [2, None], [3, None], [2, None],
                       [4, None], [3, None], [3, None], [1, None]],
            'sum': 22, 'medal': 'Gull'})
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[1]['sum'], 19)
        # Ludvik's row: seven printed digits, printed sum 12 (an
        # E-column value among them) — as printed, no guard
        self.assertEqual(rows[2]['series'], [
            [3, None], [0, None], [2, None], [2, None], [2, None],
            [1, None], [4, None]])
        self.assertEqual(rows[2]['sum'], 12)
        self.assertEqual(rows[2]['medal'], 'Bronse')
        # the 4th finalist carries no medal
        self.assertEqual(rows[3]['name'], 'Mattis Czternasty Hembre')
        self.assertEqual(rows[3]['sum'], 7)
        self.assertNotIn('medal', rows[3])
        self.assertEqual(len(rows), 4)

    def test_junior_rounds(self):
        junior = self.detail['finale'][1]
        r1 = junior['rounds'][0]['rows']
        self.assertEqual(r1[0], {
            'name': 'Hans Wang Nøstvold', 'club': 'Tromsø PK',
            'series': [[1, None], [2, None], [2, None], [1, None]],
            'sum': 6, 'q': True})
        self.assertEqual(r1[1]['name'], 'Tobias Skaarstad')
        self.assertEqual(r1[1]['q'], True)
        self.assertNotIn('q', r1[2])
        self.assertEqual(r1[3]['club'], 'Mysen PL')
        match = junior['rounds'][2]['rows']
        self.assertEqual(match[0], {
            'name': 'Ane Bjørkås Torgersen', 'club': 'Sola PK',
            'series': [[2, None], [2, None], [2, None], [2, None],
                       [2, None], [2, None], [2, None], [1, None]],
            'sum': 15, 'medal': 'Gull'})
        self.assertEqual(match[1]['medal'], 'Sølv')
        # Tobias's Bronse row prints six digits summing to 4
        self.assertEqual(match[2]['sum'], 4)
        self.assertEqual(match[2]['medal'], 'Bronse')
        self.assertNotIn('medal', match[3])

    def test_qualification_rows_carry_finale_marker(self):
        # the Resultatliste 'Finale' column prints Q1/Q2 on the 8
        # qualifiers — captured as finale: True; rows 9+ print nothing
        apen = find_class(self.detail, 'Silhuettpistol', 'Åpen')['rows']
        self.assertEqual([r['pos'] for r in apen if r.get('finale')],
                         list(range(1, 9)))
        junior = find_class(self.detail, 'Silhuettpistol', 'Junior')['rows']
        self.assertEqual([r['pos'] for r in junior if r.get('finale')],
                         list(range(1, 9)))

    def test_finale_rows_stay_out_of_row_lists(self):
        # the finale sums (2-22) never appear as Resultatliste sums
        # (428+), and no row-list row carries the q marker
        for o in self.detail['ovelser']:
            for c in o['classes']:
                for r in c['rows']:
                    self.assertNotIn('q', r)
                    self.assertGreaterEqual(r['sum'], 428, r['name'])


class ParseMegalink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_megalink(fixture_text('megalink-resultater.pdf'))

    def test_generator_and_ovelse(self):
        self.assertEqual(self.detail['generator'], 'megalink')
        self.assertEqual([o['navn'] for o in self.detail['ovelser']],
                         ['Individuell'])

    def test_row_pins(self):
        row = find_row(self.detail, 'Individuell', 'C', 'Sigurd Nes')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Åsane Pk')
        self.assertEqual(
            row['series'],
            [[96, None], [91, None], [91, None],
             [93, None], [91, None], [90, None]],
        )
        self.assertEqual(row['ix'], 8)
        self.assertEqual(row['sum'], 552)

    def test_surname_first_names_are_flipped(self):
        row = find_row(self.detail, 'Individuell', 'B',
                       'Frank Henning Lillebuen')
        self.assertEqual(row['club'], 'Bergen Pk')
        self.assertEqual(row['sum'], 540)
        self.assertEqual(row['ix'], 7)

    def test_ssl_club_splits(self):
        row = find_row(self.detail, 'Individuell', 'B', 'Arild Hårklau')
        self.assertEqual(row['club'], 'Sartor SSL')

    def test_group_arithmetic_holds(self):
        for cls in self.detail['ovelser'][0]['classes']:
            for row in cls['rows']:
                self.assertEqual(
                    sum(cell[0] for cell in row['series']),
                    row['sum'], row['name'])

    def test_row_count(self):
        rows = [r for c in self.detail['ovelser'][0]['classes']
                for r in c['rows']]
        self.assertEqual(len(rows), 12)

    def test_sums_equal_api_scores(self):
        """sum = the Totalt column, API-verified for every matched row.
        The 2 unmatched rows are missing-middle-name variants ('Tor
        Ensrud' vs API 'Tor Magne Ensrud', 'Torgeir Ringstad' vs API
        'Torgeir Blaker Ringstad')."""
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if 'ace609df' in (c.get('resultFileUrl') or ''))
        attach_person_ids(self.detail, comp['results'])
        by_pid = {r['personId']: r for r in comp['results']}
        checked = 0
        for cls in self.detail['ovelser'][0]['classes']:
            for row in cls['rows']:
                if row.get('personId'):
                    self.assertEqual(
                        row['sum'], by_pid[row['personId']]['score'],
                        row['name'])
                    checked += 1
        self.assertGreaterEqual(checked, 10)


class ParseMegalinkFused(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail = parse_megalink(fixture_text('megalink-fused.pdf'))

    def test_fused_total_and_ix_token(self):
        # a two-digit x-count fuses with the total: '557-11x'
        row = find_row(self.detail, 'Individuell', 'B',
                       'Frank Henning Lillebuen')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['sum'], 557)
        self.assertEqual(row['ix'], 11)


class ParseMegalinkNmShape(unittest.TestCase):
    def test_text_without_any_known_shape_still_raises(self):
        # a megalink footer with neither an INDIVIDUELL resultater
        # table nor any championship section still quarantines with
        # an explicit reason
        with self.assertRaises(UnsupportedFormatError):
            parse_megalink('MLRes - www.megalink.no\n'
                           'Nothing here resembles a result table.')


class ParseMegalinkDispatch(unittest.TestCase):
    def test_parse_result_routes_megalink(self):
        with pdfplumber.open(os.path.join(
                FIXTURES, 'megalink-resultater.pdf')) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 'megalink')
        self.assertTrue(detail['ovelser'])

    def test_parse_result_routes_premiering(self):
        with pdfplumber.open(os.path.join(FIXTURES, 'megalink-nm.pdf')) as pdf:
            detail = parse_result(pdf)
        self.assertEqual(detail['generator'], 'megalink-premiering')
        self.assertTrue(detail['ovelser'])


class StripLeadingMedal(unittest.TestCase):
    def test_name_starting_like_a_medal_stays_a_name(self):
        # 'Gullbrand' begins with 'Gull' but continues lowercase — the
        # fused-medal split must not fire on it
        from result_file_parse import _strip_leading_medal
        medal, rest = _strip_leading_medal(['Gullbrand', 'Jan'])
        self.assertIsNone(medal)
        self.assertEqual(rest, ['Gullbrand', 'Jan'])


class ParseMegalinkPremieringSilhuett(unittest.TestCase):
    """megalink-premiering family, silhuett NM 2021: the finale
    sections ('Resultater fra Finaler og Norgesmester …') become a
    'Silhuett' øvelse ranked by pos, the Rapid Fire Pistol
    qualification carries Kr premie and ix counts, long names wrap in
    three-line sandwiches, and the foreign-discipline qualification
    podiums are suppressed via the medal: False sentinel.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_megalink(
            fixture_text('megalink-premiering-silhuett.pdf'))

    def test_generator_and_ovelser(self):
        self.assertEqual(self.detail['generator'], 'megalink-premiering')
        self.assertEqual([o['navn'] for o in self.detail['ovelser']],
                         ['Finale Silhuett', 'Rapid Fire Pistol'])

    def test_finale_aapen_rows(self):
        rows = find_class(self.detail, 'Finale Silhuett', 'Å')['rows']
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0],
                         {'pos': 1, 'name': 'Lasse Hovd', 'club': 'Bærum Pk',
                          'series': [[2, None], [4, None], [3, None], [1, None],
                                     [3, None], [1, None], [3, None], [3, None]],
                          'sum': 20})

    def test_finale_jr_rows_and_wrapped_name(self):
        rows = find_class(self.detail, 'Finale Silhuett', 'Jr')['rows']
        self.assertEqual(rows[0]['name'], 'Even Lien Akre')
        self.assertEqual(rows[0]['club'], 'Hafrsfjord Pk')
        self.assertEqual(rows[0]['sum'], 12)
        # 'Ane Bjørkås' / '2 Sola Pk Jr 0 1 5 1 1 0 1 0 9' / 'Torgersen'
        torgersen = find_row(self.detail, 'Finale Silhuett', 'Jr',
                             'Ane Bjørkås Torgersen')
        self.assertEqual(torgersen['pos'], 2)
        self.assertEqual(torgersen['club'], 'Sola Pk')
        self.assertEqual(torgersen['sum'], 9)

    def test_qualification_rows_with_premie_and_ix(self):
        row = find_row(self.detail, 'Rapid Fire Pistol', 'Å', 'Pål Hembre')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['series'],
                         [[97, None], [96, None], [91, None], [98, None],
                          [95, None], [90, None]])
        self.assertEqual(row['sum'], 567)
        self.assertEqual(row['premie'], 957)
        self.assertEqual(row['ix'], 18)

    def test_foreign_discipline_qualification_podiums_suppressed(self):
        for klasse in ('Å', 'Jr', 'V73', 'V65', 'V55'):
            rows = find_class(self.detail, 'Rapid Fire Pistol',
                              klasse)['rows']
            for row in rows[:3]:
                self.assertIs(row.get('medal'), False,
                              f'{klasse} pos {row.get("pos")}')
            if len(rows) > 3:
                self.assertNotIn('medal', rows[3])

    def test_v73_participation_marker_row_attaches(self):
        # '1 Peter Hirth Nedre Eiker Pk 79 57 56 80 70 61 403 Kr 165
        # 0x *NNCC' — the trailing participation marker ('No National
        # Championship Contender', per the file's own Forkortelser
        # legend) must not cost the row its place
        rows = find_class(self.detail, 'Rapid Fire Pistol', 'V73')['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'Peter Hirth')
        self.assertEqual(rows[0]['club'], 'Nedre Eiker Pk')
        self.assertEqual(rows[0]['sum'], 403)
        self.assertEqual(rows[0]['premie'], 165)
        self.assertEqual(rows[0]['ix'], 0)
        self.assertIs(rows[0]['nncc'], True)

    def test_person_ids_attach(self):
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2021.json')))
        comp = next(c for c in year['competitions']
                    if c['id'].startswith('7015d505'))
        detail = parse_megalink(
            fixture_text('megalink-premiering-silhuett.pdf'))
        attach_person_ids(detail, comp['results'])
        finale = detail['ovelser'][0]
        matched = [r for cl in finale['classes'] for r in cl['rows']
                   if r.get('personId')]
        self.assertGreaterEqual(len(matched), 8)
        # the given-first 2021 rows must match too
        hembre = find_row(detail, 'Rapid Fire Pistol', 'Å', 'Pål Hembre')
        self.assertTrue(hembre.get('personId'))


class ParseMegalinkPremieringFinpistol2021(unittest.TestCase):
    """megalink-premiering family, Finpistol NM 2021 (the former
    quarantine specimen): the Kvinner finale ('Klasse K Finaleserie')
    becomes a 'Finale Finpistol' øvelse, the 25m Finpistol
    qualification follows, the finale's class is podium-suppressed in
    the qualification, and the M class keeps its pos podium.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_megalink(fixture_text('megalink-nm.pdf'))

    def test_ovelser(self):
        self.assertEqual([o['navn'] for o in self.detail['ovelser']],
                         ['Finale Finpistol', 'Finpistol'])
        finale, kval = self.detail['ovelser']
        self.assertEqual([c['klasse'] for c in finale['classes']], ['K'])
        self.assertEqual(
            [c['klasse'] for c in kval['classes']],
            ['K', 'M', 'Jk', 'Jm', 'U', 'P3', 'V55', 'V65', 'V73'])

    def test_finale_rows(self):
        rows = find_class(self.detail, 'Finale Finpistol', 'K')['rows']
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0],
                         {'pos': 1, 'name': 'Mona Gjelstad',
                          'club': 'Farris Sportskyttere',
                          'series': [[4, None], [2, None], [2, None], [3, None],
                                     [2, None], [2, None], [1, None], [1, None],
                                     [4, None], [3, None]],
                          'sum': 24})

    def test_qualification_m_keeps_pos_podium(self):
        row = find_row(self.detail, 'Finpistol', 'M', 'Pål Hembre')
        self.assertEqual(row['pos'], 1)
        self.assertEqual(row['club'], 'Bærum Pk')
        self.assertEqual(row['sum'], 581)
        self.assertEqual(row['premie'], 1303)
        self.assertEqual(row['ix'], 15)
        self.assertNotIn('medal', row)

    def test_qualification_k_podium_suppressed(self):
        kval = self.detail['ovelser'][1]
        rows = next(c for c in kval['classes']
                    if c['klasse'] == 'K')['rows']
        for row in rows[:3]:
            self.assertIs(row.get('medal'), False)
        # 'Gunn Heidi Sønsterud' / '2 Numedal SSK 95 97 92 94 95 92
        # 565 Kr 660 12x' / 'Haugen' — wrap plus suppression
        haugen = next(r for r in rows
                      if r['name'] == 'Gunn Heidi Sønsterud Haugen')
        self.assertEqual(haugen['club'], 'Numedal SSK')
        self.assertEqual(haugen['sum'], 565)
        self.assertEqual(haugen['premie'], 660)
        self.assertEqual(haugen['ix'], 12)
        self.assertIs(haugen.get('medal'), False)


class ParseMegalinkPremieringNm2022(unittest.TestCase):
    """megalink-premiering family, Finpistol NM 2022 (pages trimmed
    from the cached comp): surname-first rows flip to given-first, the
    Grovpistol-style delsum rides before the series, the Sluttstilling
    prints the medals, the JK finale comes from a St.nr table, and the
    St.nr resultater and LAGSKYTING sections yield nothing.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_megalink(
            fixture_text('megalink-premiering-nm-2022.pdf'))

    def test_ovelser(self):
        finale, kval = self.detail['ovelser']
        self.assertEqual(finale['navn'], 'Finale Finpistol')
        self.assertEqual([c['klasse'] for c in finale['classes']], ['K', 'JK'])
        self.assertEqual(kval['navn'], 'Finpistol')
        self.assertEqual([c['klasse'] for c in kval['classes']], ['M'])

    def test_sluttstilling_medals(self):
        rows = find_class(self.detail, 'Finale Finpistol', 'K')['rows']
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0],
                         {'pos': 1, 'name': 'Mariell Olsen Vestnes',
                          'club': 'Finnsnes PK', 'medal': 'Gull'})
        self.assertEqual(rows[1]['medal'], 'Sølv')
        self.assertEqual(rows[2]['medal'], 'Bronse')
        self.assertNotIn('medal', rows[4])

    def test_jk_finale_rows(self):
        rows = find_class(self.detail, 'Finale Finpistol', 'JK')['rows']
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0],
                         {'pos': 1, 'name': 'Tiril Fredrikke Schüller',
                          'club': 'Porsgrunn Pk',
                          'series': [[3, None], [0, None], [0, None], [1, None],
                                     [4, None], [1, None], [2, None], [1, None]],
                          'sum': 12})
        # the last finalist's duel ended early — ragged series count
        self.assertEqual(rows[3]['name'], 'Malin Vik')
        self.assertEqual(rows[3]['club'], 'Ørland Pk')
        self.assertEqual(rows[3]['series'],
                         [[0, None], [1, None], [1, None], [1, None]])
        self.assertEqual(rows[3]['sum'], 3)

    def test_klasse_m_surname_flip_and_delsum(self):
        rows = find_class(self.detail, 'Finpistol', 'M')['rows']
        self.assertEqual(len(rows), 42)
        self.assertEqual(rows[0],
                         {'pos': 1, 'name': 'Ole-Harald Aas',
                          'club': 'Bærum Pk', 'delsum': 290,
                          'series': [[97, None], [97, None], [97, None]],
                          'sum': 581, 'ix': 21})
        # a row with no series at all: delsum equals the total
        self.assertEqual(rows[41],
                         {'pos': 42, 'name': 'Knut Inge Kjesbu',
                          'club': 'Verdal SSL', 'delsum': 250,
                          'series': [], 'sum': 250, 'ix': 2})

    def test_person_ids_attach_after_surname_flip(self):
        from result_file_matching import attach_person_ids
        year = json.load(open(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'public', 'data',
            'bane', '2022.json')))
        comp = next(c for c in year['competitions']
                    if c['id'].startswith('3286d147'))
        detail = parse_megalink(
            fixture_text('megalink-premiering-nm-2022.pdf'))
        attach_person_ids(detail, comp['results'])
        rows = find_class(detail, 'Finpistol', 'M')['rows']
        matched = [r for r in rows if r.get('personId')]
        self.assertGreaterEqual(len(matched), 30)


class ParseMegalinkPremieringHyphenatedSurnames(unittest.TestCase):
    """Flipped surnames capitalize per hyphen segment: 'Berven-Hanssen'
    must stay 'Berven-Hanssen' (str.capitalize would lowercase the
    segment after the hyphen). Klasse rows print the surname in normal
    case; St.nr FINALE tables print it in caps."""

    def test_klasse_row_surname(self):
        detail = parse_megalink(
            'St.nr\n'
            'Klasse V55 25m Grovpistol\n'
            '2 Berven-Hanssen Bjørn Sola Pk 281 93 94 94 562 2x')
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['name'], 'Bjørn Berven-Hanssen')
        self.assertEqual(row['club'], 'Sola Pk')
        self.assertEqual(row['delsum'], 281)
        self.assertEqual(row['sum'], 562)

    def test_stnr_finale_row_caps_surname(self):
        detail = parse_megalink(
            '25M PISTOL JK\n'
            'FINALE\n'
            'Nr St.nr Navn Forening Ser 1 Ser 2 Totalt\n'
            '1 12 CARL-FREDERIK Mariell Oslo Pk 8 4 12')
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['name'], 'Mariell Carl-Frederik')


class ParseInrxCommaClub(unittest.TestCase):
    """Comma-form club tails ('Aron Skytterklubb, Drammen'): the club
    ends with ', City', so the club-ending token carries a trailing
    comma. The split must test the token comma-stripped; the club
    keeps its printed comma form (the API's registered club names
    carry it too).
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-comma-club.pdf'))

    def test_comma_city_club_splits(self):
        row = find_row(self.detail, 'Felt Revolver', 'A', 'Rune Hammer')
        self.assertEqual(row.get('club'), 'Aron Skytterklubb, Drammen')

    def test_another_comma_city_row_splits(self):
        row = find_row(self.detail, 'Felt Fin', 'B', 'Dag Kristiansen')
        self.assertEqual(row.get('club'), 'Aron Skytterklubb, Drammen')

    def test_plain_club_rows_unchanged(self):
        row = find_row(self.detail, 'Felt Fin', 'A', 'Per Andre Kulbraaten')
        self.assertEqual(row['name'], 'Per Andre Kulbraaten')
        self.assertEqual(row.get('club'), 'Lillestrøm Og Omegn Pistolklubb')

    def test_split_name_club_comma_city(self):
        self.assertEqual(
            _split_name_club(
                ['Rune', 'Hammer', 'Aron', 'Skytterklubb,', 'Drammen']),
            ('Rune Hammer', 'Aron Skytterklubb, Drammen'))

    def test_split_name_club_plain(self):
        self.assertEqual(
            _split_name_club(
                ['Per', 'Andre', 'Kulbraaten', 'Lillestrøm', 'Og',
                 'Omegn', 'Pistolklubb']),
            ('Per Andre Kulbraaten', 'Lillestrøm Og Omegn Pistolklubb'))


class ParseInrxDsq(unittest.TestCase):
    """DSQ rows (NM Magnumfelt 2026, inrX 1.9.1.0): disqualified
    shooters print 'DSQ(<rule>)' after a complete series/ix/sum line
    (they keep their results, unlike DNF/DNS rows which print no
    sum), and a disqualified team prints a bare 'DSQ' with no leading
    medal or position. Both must parse with status 'DSQ' — before
    v18 the token defeated the tail-shape checks and the rows (and
    the whole team) dropped.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-dsq.pdf'))

    @staticmethod
    def _klass(detail, ovelse, klasse='Å'):
        o = next(o for o in detail['ovelser'] if o['navn'] == ovelse)
        return next(c for c in o['classes'] if c['klasse'] == klasse)

    def test_status_token_forms(self):
        self.assertEqual(_status_token('DNF'), 'DNF')
        self.assertEqual(_status_token('DNS'), 'DNS')
        self.assertEqual(_status_token('DSQ'), 'DSQ')
        self.assertEqual(_status_token('DSQ(8.25.4.9)'), 'DSQ')
        self.assertIsNone(_status_token('DSQX'))
        self.assertIsNone(_status_token('DSQ('))
        self.assertIsNone(_status_token('70'))

    def test_dsq_person_rows_parse(self):
        for ovelse, expected in (('Felt Magnum-1', 5), ('Felt Magnum-2', 3)):
            rows = self._klass(self.detail, ovelse)['rows']
            self.assertEqual(len(rows), 249 if ovelse.endswith('1') else 169,
                             f'{ovelse}: ranked + DSQ rows')
            dsq = [r for r in rows if r.get('status') == 'DSQ']
            self.assertEqual(len(dsq), expected, f'{ovelse}: DSQ rows kept')

    def test_dsq_row_keeps_series_sum_and_no_pos(self):
        row = find_row(self.detail, 'Felt Magnum-1', 'Å', 'Toralf Mjøen')
        self.assertEqual(row.get('status'), 'DSQ')
        self.assertNotIn('pos', row)
        self.assertEqual(row.get('club'), 'Oppdal Pistolklubb')
        self.assertEqual(row.get('ix'), 8)
        self.assertEqual(row.get('sum'), 61)
        self.assertEqual(len(row['series']), 10)

    def test_dnf_rows_still_parse(self):
        rows = self._klass(self.detail, 'Felt Magnum-2')['rows']
        dnf = [r for r in rows if r.get('status') == 'DNF']
        self.assertEqual(len(dnf), 2)

    def test_dsq_team_parses_with_members(self):
        teams = self._klass(self.detail, 'Lag: Felt Magnum-1')['teams']
        self.assertEqual(len(teams), 39)
        team = next(t for t in teams if t['team'] == 'Trondhjems PK 1')
        self.assertEqual(team.get('status'), 'DSQ')
        self.assertNotIn('pos', team)
        self.assertNotIn('medal', team)
        self.assertEqual(team.get('sum'), 204)
        self.assertEqual([m['name'] for m in team['members']],
                         ['Jan Arild Myrhaug', 'Eirik Myrhaug',
                          'Sonja Lillesand'])


class ParseInrxNmFinals2026(unittest.TestCase):
    """2026 bane-NM finals layout (inrx-nm-finals.pdf = NM Finpistol
    2026, inrX 1.9.1.0): headers print the enumeration tail fused
    ('… 5 6 iXSum Premie'), the Jk/K classes carry a comma-decimal
    Finale column between sum and premie, the Bronze medal word fuses
    to the following name ('BronseAileen'), series digits fuse (person
    pairs like '99100' = 99|100 and whole-team lag blobs of 3-digit
    columns), and long names/clubs wrap around the row line so
    pdfplumber interleaves the fragments.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_inrx(fixture_text('inrx-nm-finals.pdf'))

    @staticmethod
    def _klass(detail, ovelse, klasse):
        o = next(o for o in detail['ovelser'] if o['navn'] == ovelse)
        return next(c for c in o['classes'] if c['klasse'] == klasse)

    def test_fused_ixsum_headers_parse(self):
        self.assertEqual([o['navn'] for o in self.detail['ovelser']],
                         ['Finpistol', 'Lag: Finpistol'])
        finp = next(o for o in self.detail['ovelser']
                    if o['navn'] == 'Finpistol')
        self.assertEqual(
            [c['klasse'] for c in finp['classes']],
            ['U-NM', 'Jk', 'Jm', 'K', 'M', 'V55', 'V65', 'V73', 'SH1-P1'])
        lag = next(o for o in self.detail['ovelser']
                   if o['navn'] == 'Lag: Finpistol')
        self.assertEqual([c['klasse'] for c in lag['classes']],
                         ['K', 'Å', 'V'])

    def test_u_nm_medal_rows_and_fused_bronse(self):
        gull = find_row(self.detail, 'Finpistol', 'U-NM', 'Iver Aamold Olden')
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['club'], 'Trondheim Sportsskyttere')
        self.assertEqual(gull['series'],
                         [[83, None], [75, None], [68, None],
                          [86, None], [77, None], [67, None]])
        self.assertEqual(gull['ix'], 3)
        self.assertEqual(gull['sum'], 456)
        self.assertEqual(gull['premie'], 390)
        # 'BronseAileen' — the medal word fuses onto the name
        bronse = find_row(self.detail, 'Finpistol', 'U-NM', 'Aileen Helland')
        self.assertEqual(bronse['medal'], 'Bronse')
        self.assertEqual(bronse['name'], 'Aileen Helland')
        self.assertEqual(bronse['club'], 'Egersund Pistolklubb')
        self.assertEqual(bronse['sum'], 397)
        self.assertNotIn('premie', bronse)

    def test_jk_finale_column(self):
        rows = self._klass(self.detail, 'Finpistol', 'Jk')['rows']
        self.assertEqual(len(rows), 3)
        gull = rows[0]
        self.assertEqual(gull['medal'], 'Gull')
        self.assertEqual(gull['name'], 'Nandika Ramkumar')
        self.assertEqual(gull['club'], 'Sola Pistolklubb')
        self.assertEqual(gull['sum'], 541)
        self.assertEqual(gull['ix'], 9)
        self.assertEqual(gull['finale'], 22.0)
        self.assertEqual(gull['premie'], 390)
        # bronze row: finale value but no premie
        self.assertEqual(rows[2]['name'], 'Sigrid Lorentzen')
        self.assertEqual(rows[2]['finale'], 8.0)
        self.assertNotIn('premie', rows[2])

    def test_k_fused_series_pair_and_star_premie(self):
        rows = self._klass(self.detail, 'Finpistol', 'K')['rows']
        # 30 ranked (8 of them with finale scores) + 2 DNS
        self.assertEqual(len(rows), 32)
        # 'BronseAne Bjørkås Torgersen … 95 94 92 97 99100 16 577
        # 22,0 *1596': fused medal word, '99100' = 99|100 fused series
        # pair, the finale column and a star-prefixed premie — four
        # quirks chained on one row
        torgersen = find_row(self.detail, 'Finpistol', 'K',
                             'Ane Bjørkås Torgersen')
        self.assertEqual(torgersen['medal'], 'Bronse')
        self.assertEqual(torgersen['club'], 'Sola Pistolklubb')
        self.assertEqual(torgersen['series'],
                         [[95, None], [94, None], [92, None],
                          [97, None], [99, None], [100, None]])
        self.assertEqual(torgersen['ix'], 16)
        self.assertEqual(torgersen['sum'], 577)
        self.assertEqual(torgersen['finale'], 22.0)
        self.assertEqual(torgersen['premie'], 1596)

    def test_lag_k_teams_from_fused_blob(self):
        teams = self._klass(self.detail, 'Lag: Finpistol', 'K')['teams']
        self.assertEqual(len(teams), 3)
        sola = teams[0]
        self.assertEqual(sola['medal'], 'Gull')
        self.assertEqual(sola['team'], 'Sola K')
        self.assertEqual(sola['series'],
                         [[259, None], [261, None], [262, None],
                          [271, None], [271, None], [285, None]])
        self.assertEqual(sola['ix'], 30)
        self.assertEqual(sola['sum'], 1609)
        self.assertEqual([(m['name'], m['klasse'], m['ix'], m['sum'])
                          for m in sola['members']],
                         [('Ane Bjørkås Torgersen', 'K', 16, 577),
                          ('Nandika Ramkumar', 'Jk', 9, 541),
                          ('Torill Strand', 'K', 5, 491)])

    def test_lag_member_list_survives_page_footer(self):
        teams = self._klass(self.detail, 'Lag: Finpistol', 'K')['teams']
        baerum = teams[1]
        self.assertEqual(baerum['pos'], 2)
        self.assertEqual(baerum['team'], 'Bærum K')
        self.assertEqual(baerum['sum'], 1534)
        # Maria Sølversen's subline prints after the 'inrX … Side 2
        # av 3' footer — the member list must survive the interruption
        self.assertEqual([m['name'] for m in baerum['members']],
                         ['Irene Askeland', 'Tone Hovd Kopås',
                          'Maria Sølversen'])

    def test_lag_fused_bronse_team_name(self):
        teams = self._klass(self.detail, 'Lag: Finpistol', 'Å')['teams']
        self.assertEqual(len(teams), 10)
        bronse = teams[2]
        self.assertEqual(bronse['medal'], 'Bronse')
        self.assertEqual(bronse['team'], 'Bærum A 1')
        self.assertEqual(bronse['ix'], 32)
        self.assertEqual(bronse['sum'], 1677)
        self.assertEqual([m['name'] for m in bronse['members']],
                         ['Pål Hembre', 'Tim Leo Czternasty Hembre',
                          'Lasse Hovd'])

    def test_name_wrap_around_row_line(self):
        # 'Josefine Margreta Krogh' / '18 Aron Skytterklubb, Drammen
        # 78 …' / 'Berntzen' — the wrapped name fragments must rejoin,
        # and the region (the club) must not masquerade as the name
        row = find_row(self.detail, 'Finpistol', 'K',
                       'Josefine Margreta Krogh Berntzen')
        self.assertEqual(row['pos'], 18)
        self.assertEqual(row['club'], 'Aron Skytterklubb, Drammen')
        self.assertEqual(row['sum'], 501)

    def test_club_wrap_around_row_line(self):
        row = find_row(self.detail, 'Finpistol', 'V55',
                       'Erlend Tyldum Stordahl')
        self.assertEqual(row['pos'], 12)
        self.assertEqual(row['club'], 'Oslo Kommunale Tjenestemenns Skytterlag')
        self.assertEqual(row['sum'], 521)
        dns = find_row(self.detail, 'Finpistol', 'M', 'Sander Løken Berntsen')
        self.assertEqual(dns['status'], 'DNS')
        self.assertEqual(dns['club'], 'Oslo Kommunale Tjenestemenns Skytterlag')

    def test_dsq_citation_wrapped_onto_club_lines(self):
        # 'Hærens Våpentekniske Korps DSQ(ISSF Rule …' / row /
        # 'Skytterklubb (DSQ))' — the citation rides the wrapped club
        # fragments; both the club and the status must be recovered
        row = find_row(self.detail, 'Finpistol', 'V65',
                      'Petter Normann Aabakken')
        self.assertEqual(row['club'], 'Hærens Våpentekniske Korps Skytterklubb')
        self.assertEqual(row['status'], 'DSQ')


class ParseBlinkenChampLag(unittest.TestCase):
    """Blinken championship tables ('… (KM …) Deltakere: N' øvelse
    headers, class headers with a Medalje column) and lag tables
    ('Lag …' øvelse headers, class headers with no Klubb column,
    team lines with inline 'Name(sum)' members that wrap across
    lines). Both route into the inrX championship shape so the
    matcher and mestere index consume them unchanged.
    """

    @classmethod
    def setUpClass(cls):
        cls.detail = parse_blinken(fixture_text('blinken-champ-lag.pdf'))

    def test_stevne_ovelser_keep_their_own_rows(self):
        fin = next(o for o in self.detail['ovelser']
                   if o['navn'] == '25m Finpistol')
        # the U14 row is extraction-mangled (digits fused into the
        # club token, a series value lost) — its arithmetic fails and
        # it stays dropped, exactly as before champ tables were parsed
        self.assertEqual(
            {c['klasse']: len(c['rows']) for c in fin['classes']},
            {'B': 3, 'C': 11, 'D': 1, 'P3-SH1': 1, 'U14': 0})
        self.assertEqual(fin['deltakere'], 17)
        grov = next(o for o in self.detail['ovelser']
                    if o['navn'] == '25m Grovpistol')
        self.assertEqual(
            {c['klasse']: len(c['rows']) for c in grov['classes']},
            {'B': 2, 'C': 10, 'D': 0})
        self.assertEqual(grov['deltakere'], 14)

    def test_champ_sections_carry_medal_rows(self):
        a = next(s for s in self.detail['km']['sections']
                 if s['klasse'] == 'Å')
        self.assertEqual(a['navn'], 'KM: 25m Finpistol')
        self.assertEqual(a.get('deltakere'), 16)
        self.assertEqual(len(a['rows']), 10)
        eirik = next(r for r in a['rows'] if r['name'] == 'Eirik Djønne')
        self.assertEqual((eirik['medal'], eirik['sum']), ('Gull', 558))
        frank = next(r for r in a['rows']
                     if r['name'] == 'Frank Henning Lillebuen')
        self.assertEqual(frank['medal'], 'Sølv')

    def test_champ_class_set(self):
        self.assertEqual(
            {s['klasse'] for s in self.detail['km']['sections']},
            {'P3-SH1', 'U14', 'V55', 'V65', 'V73', 'Å'})

    def test_lag_teams_with_inline_members(self):
        lag = next(l for l in self.detail['km']['lag']
                   if l['klasse'] == 'Å')
        self.assertEqual(lag['navn'], 'KM Lag: 25m Finpistol')
        team = lag['teams'][0]
        self.assertEqual(team['team'], 'Tysnes SSK 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 1417)
        self.assertEqual(team['ix'], 10)
        self.assertEqual(len(team['series']), 12)
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Ronnie Borgen', 457), ('Steffen Fossli', 480),
             ('Terje Vikøren', 480)])

    def test_lag_vet_class(self):
        vet = next(l for l in self.detail['km']['lag']
                   if l['klasse'] == 'VET')
        self.assertEqual(vet['teams'][0]['team'], 'Tysnes SSK 2')
        self.assertEqual(vet['teams'][0]['sum'], 1573)
        self.assertEqual(len(vet['teams'][0]['members']), 3)

    def test_grov_lag(self):
        lag = next(l for l in self.detail['km']['lag']
                   if l['navn'] == 'KM Lag: 25m Grovpistol'
                   and l['klasse'] == 'Å')
        self.assertEqual(lag['teams'][0]['sum'], 1256)
        self.assertEqual(len(lag['teams'][0]['members']), 3)

    def test_team_name_split_without_digit_boundary(self):
        team, member_tokens = _split_lag_team_head(
            ['Aron', 'PK', 'John', 'Smith(500)'])
        self.assertEqual(team, 'Aron PK')
        self.assertEqual(member_tokens, ['John', 'Smith(500)'])

    def test_page_break_inside_lag_members(self):
        # the member cell wraps across a page break: footer lines and
        # the repeated øvelse/class headers must not lose the team or
        # its pending name fragments
        text = (
            'Lag 6F - 25m Finpistol (KM Hordaland)\n'
            'Klasse Å 1 2 3 4 5 6 7 8 9 10 11 12 X Total Mrk\n'
            '1 Tysnes SSK 1 Ronnie Borgen(457) Steffen '
            '118 106 113 114 117 111 110 116 119 130 135 128 10 1417 G\n'
            'Blinken (V3.0.15 Build: 1448) Side 1 av 2\n'
            'Lag 6F - 25m Finpistol (KM Hordaland)\n'
            'Klasse Å 1 2 3 4 5 6 7 8 9 10 11 12 X Total Mrk\n'
            'Fossli(480) Terje Vikøren(480)\n'
        )
        detail = parse_blinken(text)
        team = detail['km']['lag'][0]['teams'][0]
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Ronnie Borgen', 457), ('Steffen Fossli', 480),
             ('Terje Vikøren', 480)])

    def test_bare_lag_ovelse_is_ignored(self):
        # a Lag øvelse with no championship scope has no section to
        # attach to — its teams must not leak into the previous øvelse
        text = (
            'Lag 6F - 25m Finpistol (KM Hordaland)\n'
            'Klasse Å 1 2 3 4 5 6 7 8 9 10 11 12 X Total Mrk\n'
            '1 Tysnes SSK 1 Ronnie Borgen(457) Steffen '
            '118 106 113 114 117 111 110 116 119 130 135 128 10 1417 G\n'
            'Fossli(480) Terje Vikøren(480)\n'
            'Lag 6G - 25m Grovpistol\n'
            'Klasse Å 1 2 3 4 5 6 7 8 9 10 11 12 X Total Mrk\n'
            '1 Odda PK 2 Eirik Djønne(500) Ola Nordmann(480) '
            '100 100 100 100 100 100 100 100 100 100 100 100 9 1200 G\n'
        )
        detail = parse_blinken(text)
        self.assertEqual(len(detail['km']['lag']), 1)
        self.assertEqual(len(detail['km']['lag'][0]['teams']), 1)


class ParseBlinkenChampCodeDigit(unittest.TestCase):
    """Øvelse codes with a trailing digit before the dash ('1M1 - ')
    must route their championship and lag tables into the shared
    championship shape exactly like '6F - ' codes do — with the narrow
    code prefix the KM and Lag re-lists of such stevner landed in the
    plain øvelse's class and doubled every championship shooter."""

    def test_trailing_digit_code_routes_champ_and_lag(self):
        text = (
            'Event #312\n'
            '1M1 - Magnum 1 felt Max poeng : 100\n'
            'Deltakere : 2\n'
            'Klasse A Klubb 1 2 3 4 5 6 7 8 9 10 11 12 '
            'X OS Total Mrk OR Premie\n'
            '1 Gisle Enge Å Odda PK 30 30 30 30 30 30 30 30 '
            '30 30 30 30 12 360\n'
            '1M1 - Magnum 1 felt (KM Hordaland) Deltakere: 2\n'
            'Klasse Å Klubb 1 2 3 4 5 6 7 8 9 10 11 12 '
            'X OS Total Medalje\n'
            '1 Gisle Enge Odda PK 30 30 30 30 30 30 30 30 '
            '30 30 30 30 12 360 G\n'
            'Lag 1M1 - Magnum 1 felt (KM Hordaland)\n'
            'Klasse A 1 2 3 4 5 6 7 8 9 10 11 12 X Total Mrk\n'
            '1 Odda PK 1 Eirik Djønne(360) '
            '30 30 30 30 30 30 30 30 30 30 30 30 12 360 G\n'
            'Sjur Børve(280)\n'
        )
        detail = parse_blinken(text)
        plain = next(o for o in detail['ovelser']
                     if o['navn'] == 'Magnum 1 felt')
        self.assertEqual(
            {c['klasse']: len(c['rows']) for c in plain['classes']},
            {'A': 1})
        sec = next(s for s in detail['km']['sections'] if s['klasse'] == 'Å')
        self.assertEqual(sec['navn'], 'KM: Magnum 1 felt')
        gisle = sec['rows'][0]
        self.assertEqual(gisle['name'], 'Gisle Enge')
        self.assertEqual(gisle['medal'], 'Gull')
        self.assertEqual(gisle['sum'], 360)
        lag = next(l for l in detail['km']['lag'] if l['klasse'] == 'A')
        self.assertEqual(lag['navn'], 'KM Lag: Magnum 1 felt')
        team = lag['teams'][0]
        self.assertEqual(team['team'], 'Odda PK 1')
        self.assertEqual(team['medal'], 'Gull')
        self.assertEqual(team['sum'], 360)
        self.assertEqual(
            [(m['name'], m['sum']) for m in team['members']],
            [('Eirik Djønne', 360), ('Sjur Børve', 280)])


class ParserVersionBump(unittest.TestCase):
    def test_parser_version_is_20(self):
        self.assertEqual(PARSER_VERSION, 20)


class ParseResultDispatch(unittest.TestCase):
    def test_dispatches_inrx_fixture(self):
        path = os.path.join(FIXTURES, 'inrx-bane.pdf')
        with pdfplumber.open(path) as pdf:
            detail = parse_result(pdf)
        self.assertTrue(detail['generator'].startswith('inrX'))
        self.assertTrue(detail['ovelser'])

    def test_unknown_family_raises(self):
        class _Page:
            def extract_text(self, **kwargs):
                return 'no family markers in here'

        class _Pdf:
            pages = [_Page()]

        with self.assertRaises(UnsupportedFormatError):
            parse_result(_Pdf())


if __name__ == '__main__':
    unittest.main()
