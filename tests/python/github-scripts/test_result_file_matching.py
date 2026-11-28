#!/usr/bin/env python3
"""Tests for .github/scripts/result_file_matching.py — run directly:

    python3 tests/python/github-scripts/test_result_file_matching.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                '..', '..', '..',
                                '.github', 'scripts'))

import unittest

from result_file_matching import attach_person_ids, match_stats, normalize

API_RESULTS = [
    {'personId': 'p1', 'name': 'Gustav Tisthamar', 'club': 'Bergen Pistolklubb',
     'discipline': 'Felt Fin', 'class': 'A'},
    {'personId': 'p2', 'name': 'Gustav Tisthamar', 'club': 'Åsane Pistolklubb',
     'discipline': 'Felt Fin', 'class': 'B'},
    {'personId': 'p3', 'name': 'Tore Vrålstad', 'club': 'Greipstad Pistolklubb',
     'discipline': 'Hurtig Sp Pistol', 'class': 'A'},
    {'personId': 'p4', 'name': 'Arne Landsverk', 'club': 'Greipstad Pistolklubb',
     'discipline': 'Hurtig Sp Pistol', 'class': 'A'},
    {'personId': 'p5', 'name': 'Stian Rustøen', 'club': 'Greipstad Pistolklubb',
     'discipline': 'Hurtig Sp Pistol', 'class': 'A'},
]


def ovelse_detail(rows):
    return {'ovelser': [
        {'navn': 'Felt Fin', 'classes': [{'klasse': 'A', 'rows': rows}]},
    ]}


def lag_ovelse_detail(members):
    return {'ovelser': [
        {'navn': 'Lag: Felt Fin', 'classes': [{'klasse': 'Å', 'teams': [
            {'medal': 'Gull', 'team': 'Greipstad PK1', 'series': [[27, 0]],
             'ix': 76, 'sum': 318, 'members': members},
            {'medal': 'Sølv', 'team': 'Bærum PK', 'series': [], 'members': []},
        ]}]},
    ]}


class Normalize(unittest.TestCase):
    def test_folds_case_punctuation_and_whitespace(self):
        self.assertEqual(normalize('  GUSTAV   Tisthamar. '), 'gustav tisthamar')
        self.assertEqual(normalize('Åsane Pistolklubb'), 'åsane pistolklubb')
        self.assertEqual(normalize(''), '')


class SplitNameClub(unittest.TestCase):
    def test_skyttere_club_ending(self):
        from result_file_parse import _split_name_club
        name, club = _split_name_club(
            'Arnstein Skare Melhus Sportsskyttere'.split()
        )
        self.assertEqual(name, 'Arnstein Skare')
        self.assertEqual(club, 'Melhus Sportsskyttere')

    def test_ssk_acronym(self):
        from result_file_parse import _split_name_club
        name, club = _split_name_club(
            'Morten Aronsen Svelvik SSK'.split()
        )
        self.assertEqual(name, 'Morten Aronsen')
        self.assertEqual(club, 'Svelvik SSK')


class AttachPersonIds(unittest.TestCase):
    def test_case_and_punctuation_variance_matches(self):
        detail = ovelse_detail([
            {'name': 'gustav  TISTHAMAR.', 'club': 'bergen pistolklubb',
             'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p1')

    def test_same_name_different_clubs_disambiguated_by_club(self):
        detail = ovelse_detail([
            {'name': 'Gustav Tisthamar', 'club': 'Bergen Pistolklubb', 'series': [], 'ix': 1, 'sum': 2},
            {'name': 'Gustav Tisthamar', 'club': 'Åsane Pistolklubb', 'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        rows = detail['ovelser'][0]['classes'][0]['rows']
        self.assertEqual(rows[0]['personId'], 'p1')
        self.assertEqual(rows[1]['personId'], 'p2')

    def test_combined_match_is_independent_of_name_club_split(self):
        # a mis-split row (club word inside name) still matches on the
        # combined region
        detail = ovelse_detail([
            {'name': 'Gustav Tisthamar Bergen', 'club': 'Pistolklubb',
             'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p1')

    def test_name_only_row_with_ambiguous_name_stays_unmatched(self):
        detail = ovelse_detail([
            {'name': 'Gustav Tisthamar', 'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertNotIn('personId', row)

    def test_typo_stays_unmatched(self):
        detail = ovelse_detail([
            {'name': 'Gustav Tisthamarr', 'club': 'Bergen Pistolklubb',
             'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertNotIn('personId', row)

    def test_region_without_detected_club_matches_combined(self):
        # club endings outside the split vocabulary leave the whole
        # 'name club' region in name — it must still match on the
        # combined key
        api = API_RESULTS + [
            {'personId': 'p9', 'name': 'Arnstein Skare',
             'club': 'Melhus Sportsskyttere', 'discipline': 'd', 'class': 'A'},
        ]
        detail = ovelse_detail([
            {'name': 'Arnstein Skare Melhus Sportsskyttere',
             'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, api)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p9')

    def test_stranded_club_place_word_still_matches_on_trimmed_name(self):
        # the PDF prints 'Kristiansand Garnisons Pistolklubb' while the
        # API registers 'Kristiansand Pistolskyttere': the split strands
        # the club's place word at the end of the name, and the club
        # strings differ — only the trimmed name can match, guarded by
        # the dropped word appearing in the candidate's API club
        api = [
            {'personId': 'p1', 'name': 'Ole Thomas Furuseth',
             'club': 'Kristiansand Pistolskyttere', 'discipline': 'd', 'class': 'A'},
            {'personId': 'p2', 'name': 'Anette Christensen',
             'club': 'Åsane Pistolklubb', 'discipline': 'd', 'class': 'B'},
        ]
        detail = ovelse_detail([
            {'name': 'Ole Thomas Furuseth Kristiansand',
             'club': 'Garnisons Pistolklubb', 'series': [], 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, api)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p1')


class SurnameFlipRetry(unittest.TestCase):
    """The megalink-premiering parser flips every row's name order on
    a file-wide 'St.nr' heuristic; a few source rows print given-first
    inside otherwise surname-first files and end up transposed. Those
    rows retry the match with the token order flipped and take the
    API-confirmed order as their name. Other generators never flip —
    their names print as-is."""

    API = [
        {'personId': 'p1', 'name': 'Gunnar Lier',
         'club': 'Oslo Feltskyttere'},
        {'personId': 'p2', 'name': 'Tore Vrålstad',
         'club': 'Greipstad Pistolklubb'},
        {'personId': 'p3', 'name': 'Andreassen Gunnar Lier',
         'club': 'Oslo Feltskyttere'},
    ]

    @staticmethod
    def detail(generator, name):
        detail = ovelse_detail([
            {'name': name, 'club': 'Oslo Feltskyttere',
             'series': [], 'ix': 3, 'sum': 524},
        ])
        detail['generator'] = generator
        return detail

    @staticmethod
    def row(detail):
        return detail['ovelser'][0]['classes'][0]['rows'][0]

    def test_mis_flipped_row_retries_reversed_and_takes_api_order(self):
        detail = self.detail('megalink-premiering', 'Lier Gunnar')
        attach_person_ids(detail, self.API)
        row = self.row(detail)
        self.assertEqual(row['personId'], 'p1')
        self.assertEqual(row['name'], 'Gunnar Lier')

    def test_other_generators_do_not_flip(self):
        detail = self.detail('megalink', 'Lier Gunnar')
        attach_person_ids(detail, self.API)
        row = self.row(detail)
        self.assertNotIn('personId', row)
        self.assertEqual(row['name'], 'Lier Gunnar')

    def test_three_token_names_do_not_flip(self):
        # the exact reversal of this three-token name exists in the
        # API — the two-token gate must keep it from matching
        detail = self.detail('megalink-premiering', 'Lier Gunnar Andreassen')
        attach_person_ids(detail, self.API)
        row = self.row(detail)
        self.assertNotIn('personId', row)
        self.assertEqual(row['name'], 'Lier Gunnar Andreassen')

    def test_direct_match_wins_over_flip(self):
        detail = self.detail('megalink-premiering', 'Tore Vrålstad')
        attach_person_ids(detail, self.API)
        row = self.row(detail)
        self.assertEqual(row['personId'], 'p2')
        self.assertEqual(row['name'], 'Tore Vrålstad')


class ClubTailStrip(unittest.TestCase):
    API = [
        {'personId': 'p1', 'name': 'Håvard Ellingsen',
         'club': 'Aron Skytterklubb, Drammen'},
        {'personId': 'p2', 'name': 'Johnny Aslaksen',
         'club': 'Norske Offiserers Pistolklubb Bergen'},
        {'personId': 'p3', 'name': 'Annen Person', 'club': 'Bergen PK'},
        {'personId': 'p4', 'name': 'Håvard Ellingsen',
         'club': 'Åsane Pistolklubb'},
    ]

    def test_abbreviated_club_tail_stripped_from_name(self):
        # the split heuristic cannot anchor 'Aron S. Drammen' (no club
        # suffix word), so the whole region rides the name — the tail
        # matches when it reads as the candidate's club: 'aron' exact,
        # 'S.' the initial of 'Skytterklubb', 'Drammen' exact. The tail
        # also disambiguates the two same-named API persons.
        detail = ovelse_detail([
            {'name': 'Håvard Ellingsen Aron S. Drammen'},
        ])
        attach_person_ids(detail, self.API)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p1')

    def test_multi_word_initials_tail_stripped_from_name(self):
        # 'NOP' abbreviates 'Norske Offiserers Pistolklubb'
        detail = ovelse_detail([
            {'name': 'Johnny Aslaksen NOP-Bergen'},
        ])
        attach_person_ids(detail, self.API)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertEqual(row['personId'], 'p2')

    def test_initial_must_align(self):
        # 'B.' is not the initial of 'Skytterklubb'
        detail = ovelse_detail([
            {'name': 'Håvard Ellingsen Aron B. Drammen'},
        ])
        attach_person_ids(detail, self.API)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertNotIn('personId', row)

    def test_ambiguous_club_tail_stays_unmatched(self):
        # two API persons share the name AND the club the tail reads
        # as — the strip cannot pick between them
        detail = ovelse_detail([
            {'name': 'Håvard Ellingsen Aron S. Drammen'},
        ])
        api = [
            {'personId': 'p1', 'name': 'Håvard Ellingsen',
             'club': 'Aron Skytterklubb, Drammen'},
            {'personId': 'p9', 'name': 'Håvard Ellingsen',
             'club': 'Aron Skytterklubb, Drammen'},
        ]
        attach_person_ids(detail, api)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertNotIn('personId', row)

    def test_tail_must_reach_club_end(self):
        # 'Bergen PK' is not a suffix of 'Norske Offiserers
        # Pistolklubb Bergen'
        detail = ovelse_detail([
            {'name': 'Johnny Aslaksen Bergen PK'},
        ])
        attach_person_ids(detail, self.API)
        row = detail['ovelser'][0]['classes'][0]['rows'][0]
        self.assertNotIn('personId', row)


class LagOvelseMembers(unittest.TestCase):
    """v15: lag øvelser carry classes with teams; their members are
    person rows matched on the name alone (the km/dm lag rule —
    members print no club), and the team rows themselves are not
    person rows."""

    def test_members_match_by_name_and_count_as_person_rows(self):
        detail = lag_ovelse_detail([
            {'name': 'Tore Vrålstad', 'klasse': 'M', 'ix': 26, 'sum': 107},
            {'name': 'Ingunn Marie Engelsen', 'klasse': 'K',
             'ix': 22, 'sum': 106},
        ])
        attach_person_ids(detail, API_RESULTS)
        members = detail['ovelser'][0]['classes'][0]['teams'][0]['members']
        self.assertEqual(members[0]['personId'], 'p3')
        self.assertNotIn('personId', members[1])
        # the members are person rows; the team rows are not
        self.assertEqual(match_stats(detail), (1, 2))

    def test_ambiguous_member_name_stays_unmatched(self):
        detail = lag_ovelse_detail([
            {'name': 'Gustav Tisthamar', 'klasse': 'A', 'ix': 1, 'sum': 2},
        ])
        attach_person_ids(detail, API_RESULTS)
        member = detail['ovelser'][0]['classes'][0]['teams'][0]['members'][0]
        self.assertNotIn('personId', member)


class MatchStats(unittest.TestCase):
    def test_counts_across_ovelser_sections_and_lag_members(self):
        detail = {
            'ovelser': [{'navn': 'Felt Fin', 'classes': [{'klasse': 'A', 'rows': [
                {'name': 'Gustav Tisthamar', 'club': 'Bergen Pistolklubb'},
                {'name': 'Gustav Tisthamarr', 'club': 'Bergen Pistolklubb'},
            ]}]}],
            'km': {
                'sections': [{'navn': 'KM: Hurtig Sp Pistol', 'klasse': 'Å', 'rows': [
                    {'name': 'Tore Vrålstad', 'club': 'Greipstad Pistolklubb'},
                ]}],
                'lag': [{'navn': 'KM Lag: Hurtig Sp Pistol', 'klasse': 'Å', 'teams': [
                    {'team': 'GPK 1', 'series': [], 'members': [
                        {'name': 'Tore Vrålstad', 'klasse': 'Å', 'ix': 11, 'sum': 574},
                        {'name': 'Arne Landsverk', 'klasse': 'Å', 'ix': 13, 'sum': 553},
                    ]},
                ]}],
            },
        }
        attach_person_ids(detail, API_RESULTS)
        self.assertEqual(match_stats(detail), (4, 5))


if __name__ == '__main__':
    unittest.main()
