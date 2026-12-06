'use strict';
var assert = require('node:assert');
// Cross-module global the summary builders reference at call time —
// same pattern as club-stats.test.js (chart.js loads before
// club-summary.js in the browser).
global.StandplassChart = require('../../public/js/chart.js');
var Summary = require('../../public/js/club-summary.js');

// ── Fixtures (the summary-artifact entry shapes) ────────────────────────

// Club entry, keyed by club display name in klubber.json. The aar keys
// are deliberately out of order: chartSeriesFor must sort by year.
// v2 shape: arrangert (comps the club arranged), topp3aktiveTot (most
// active since 2021) and medaljer's felt/bane branch split.
var clubEntry = {
    w12: { aktive: 14, starter: 40, topp3: 6 },
    tot: { aktive: 37, starter: 105, topp3: 18 },
    arrangert: { w12: 2, tot: 7 },
    aar: {
        '2023': { felt: 8, bane: 6 },
        '2021': { felt: 3, bane: 2 },
        '2024': { felt: 9, bane: 7 },
        '2022': { felt: 5, bane: 4 }
    },
    aarUnike: {
        '2023': { felt: 5, bane: 4 },
        '2021': { felt: 2, bane: 1 },
        '2024': { felt: 6, bane: 5 },
        '2022': { felt: 3, bane: 3 }
    },
    medaljer: {
        gull: { nm: 2, km: 1, dm: 0 },
        solv: { nm: 0, km: 1, dm: 1 },
        bronse: { nm: 1, km: 0, dm: 0 }
    },
    topp3aktive: [
        { navn: 'Ola Nordmann', starter: 12 },
        { navn: 'Kari Hansen', starter: 9 },
        { navn: 'Per Olsen', starter: 1 }
    ],
    topp3aktiveTot: [
        { navn: 'Nils Nordsmann', starter: 25 },
        { navn: 'Ida Innvik', starter: 20 }
    ]
};

// Person entry, keyed by canonical personId in personer.json. Finfelt
// carries the current season (no suffix expected); Grovfelt an older
// one (suffix expected).
var NOW_SEASON = new Date().getUTCFullYear();
var personEntry = {
    w12: { starter: 9, seiere: 2 },
    tot: { starter: 41, seiere: 6 },
    pb: {
        '50m fripistol': { score: 512, aar: 2023 },
        '25m finpistol': { score: 577, aar: 2024 }
    },
    kf: {
        'Grovfelt': { klasse: 'B', sesong: 2023 },
        'Finfelt': { klasse: 'A', sesong: NOW_SEASON }
    },
    klubber: ['Nordre Follo Skytterklubb', 'Tidligere Klubb'],
    medaljer: {
        gull: { nm: 2, km: 0, dm: 0 },
        solv: { nm: 0, km: 0, dm: 1 },
        bronse: { nm: 0, km: 1, dm: 0 }
    }
};

function copy(entry) { return JSON.parse(JSON.stringify(entry)); }

// ── clubSummaryMarkup ───────────────────────────────────────────────────

var clubHtml = Summary.clubSummaryMarkup('Sortland Skytterklubb', clubEntry);

// Cards row: three cards, w12 big numbers with the window stated on the
// card, tot counts as the since-2021 sub-text.
assert.ok(clubHtml.indexOf('<span class="club-summary-card-label">Aktive skyttere</span>') !== -1, 'card label: Aktive skyttere');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-label">Starter</span>') !== -1, 'card label: Starter');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-label">Topp-3 plasseringer</span>') !== -1, 'card label: Topp-3 plasseringer');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-value">14</span>') !== -1, 'aktive big number is the w12 value');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-value">40</span>') !== -1, 'starter big number is the w12 value');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-value">6</span>') !== -1, 'topp3 big number is the w12 value');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-window">siste 12 måneder</span>') !== -1, 'big numbers state their window (never "i år")');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-sub">siden 2021: 37</span>') !== -1, 'aktive sub-text');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-sub">siden 2021: 105</span>') !== -1, 'starter sub-text');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-sub">siden 2021: 18</span>') !== -1, 'topp3 sub-text');
// Fourth card: Arrangerte stevner — arrangert.w12 big number, since-2021
// sub-text, same window grammar as the others, after Topp-3 plasseringer.
assert.ok(clubHtml.indexOf('<span class="club-summary-card-label">Arrangerte stevner</span>') !== -1, 'card label: Arrangerte stevner');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-value">2</span>') !== -1, 'arrangert big number is the w12 value');
assert.ok(clubHtml.indexOf('<span class="club-summary-card-sub">siden 2021: 7</span>') !== -1, 'arrangert sub-text');
assert.ok(clubHtml.indexOf('Topp-3 plasseringer</span>') < clubHtml.indexOf('Arrangerte stevner</span>'),
    'arrangert card sits after Topp-3 plasseringer');
// A v1-shaped entry (no arrangert key) renders zeros, never crashes —
// missing keys read as 0 (the num() convention).
var v1Entry = copy(clubEntry);
delete v1Entry.arrangert;
var v1Html = Summary.clubSummaryMarkup('Gammel Klubb', v1Entry);
assert.ok(v1Html.indexOf('<span class="club-summary-card-value">0</span>') !== -1,
    'missing arrangert reads as 0 (num convention)');

// Medals section: "Mesterskapsmedaljer · siden 2021" over four boxes —
// Totalt plus one tinted box per metal, each carrying its count and
// its NM/KM/DM split (zero scopes omitted from the line).
assert.ok(clubHtml.indexOf('club-summary-medals') !== -1, 'medals section present when medals exist');
assert.ok(clubHtml.indexOf('>Mesterskapsmedaljer · siden 2021</h3>') !== -1,
    'section title names mesterskapsmedaljer and its window');
assert.ok(clubHtml.indexOf('club-summary-medal-boxes') !== -1, 'the four boxes share one grid');
// Totalt: grand total 3+2+1, scope totals summed across metals
// (nm 2+1, km 1+1, dm 1).
assert.ok(clubHtml.indexOf('<span class="club-summary-medal-box-value">6</span>') !== -1,
    'Totalt box count (3+2+1)');
assert.ok(clubHtml.indexOf('NM 3 · KM 2 · DM 1') !== -1, 'Totalt box scope totals across metals');
// Gull: 3, NM 2 + KM 1 (dm 0 omitted from the line).
assert.ok(clubHtml.indexOf('club-summary-medal-box--gull') !== -1, 'gull box carries its tint class');
assert.ok(clubHtml.indexOf('club-summary-medal-box--gull"><span class="club-summary-medal-box-value">3</span><span class="club-summary-medal-box-label">Gull</span><span class="club-summary-medal-box-scopes">NM 2 · KM 1</span>') !== -1,
    'gull box: count 3, scopes NM 2 · KM 1, zero dm omitted');
// Sølv: 2, KM 1 + DM 1 (nm 0 omitted).
assert.ok(clubHtml.indexOf('club-summary-medal-box--solv"><span class="club-summary-medal-box-value">2</span><span class="club-summary-medal-box-label">Sølv</span><span class="club-summary-medal-box-scopes">KM 1 · DM 1</span>') !== -1,
    'sølv box: count 2, scopes KM 1 · DM 1, zero nm omitted');
// Bronse: 1, NM 1 only.
assert.ok(clubHtml.indexOf('club-summary-medal-box--bronse"><span class="club-summary-medal-box-value">1</span><span class="club-summary-medal-box-label">Bronse</span><span class="club-summary-medal-box-scopes">NM 1</span>') !== -1,
    'bronse box: count 1, scopes NM 1 only');
// The round-1 shapes are gone: no lead line, no chips, no grid table,
// no branch split.
assert.ok(clubHtml.indexOf('medaljer siden 2021') === -1, 'the old lead line is gone');
assert.ok(clubHtml.indexOf('club-summary-medal-chip') === -1, 'the old chips are gone');
assert.ok(clubHtml.indexOf('club-summary-medals-grid') === -1, 'the old grid table is gone');
assert.ok(clubHtml.indexOf('Felt ') === -1, 'no branch split anywhere');
// A club with medals in only one metal still shows all four boxes —
// a zero box is honest context, and a zero box carries no scopes
// line (there is nothing to break down).
var noGold = copy(clubEntry);
noGold.medaljer = { gull: { nm: 0, km: 0, dm: 0 },
                    solv: { nm: 0, km: 0, dm: 0 },
                    bronse: { nm: 1, km: 0, dm: 0 } };
var noGoldHtml = Summary.clubSummaryMarkup('Bare Bronse', noGold);
assert.ok(noGoldHtml.indexOf('club-summary-medal-box--gull"><span class="club-summary-medal-box-value">0</span><span class="club-summary-medal-box-label">Gull</span></div>') !== -1,
    'zero gull box renders with no scopes line');

// Chart slot: a small heading names the metric (the chart shows starter
// per year), then the multi-series chart renders from the aar map.
assert.ok(clubHtml.indexOf('club-summary-chart') !== -1, 'chart slot present');
assert.ok(clubHtml.indexOf('<h3 class="club-summary-chart-title">Starter per år</h3>') !== -1,
    'chart heading names the metric');
assert.ok(clubHtml.indexOf('<svg') !== -1, 'chart renders for multi-year data');
assert.ok(clubHtml.indexOf('chart-legend') !== -1, 'chart legend present');
assert.ok(clubHtml.indexOf('aria-label="Starter per år: Sortland Skytterklubb"') !== -1,
    'chart title names the club and the metric');
assert.ok(clubHtml.indexOf('Aktive skyttere per år') === -1,
    'the old misleading chart title is gone');

// The second chart: unique shooters per year (aarUnike), rendered
// side-by-side with the starter chart in one grid.
assert.ok(clubHtml.indexOf('<h3 class="club-summary-chart-title">Unike skyttere per år</h3>') !== -1,
    'skytere chart heading names its metric');
assert.ok(clubHtml.indexOf('aria-label="Unike skyttere per år: Sortland Skytterklubb"') !== -1,
    'skytere chart title names the club and the metric');
assert.ok(clubHtml.indexOf('club-summary-charts') !== -1,
    'the two charts share one grid wrapper');

// A v1 artifact entry (no aarUnike) omits the second chart entirely —
// never a zero-filled skytere chart.
var v1ClubHtml = Summary.clubSummaryMarkup('Sortland Skytterklubb', (function () {
    var e = copy(clubEntry);
    delete e.aarUnike;
    return e;
})());
assert.ok(v1ClubHtml.indexOf('Unike skyttere per år') === -1,
    'v1 artifact: no skytere chart');
assert.ok(v1ClubHtml.indexOf('club-summary-charts') === -1,
    'v1 artifact: no charts grid, the single chart stands alone');
assert.ok(v1ClubHtml.indexOf('Starter per år') !== -1,
    'v1 artifact: the starter chart still renders');

// Top-3 lists: the w12 list and the siden-2021 list (topp3aktiveTot)
// sit side-by-side in one grid, each with its window in the heading.
assert.ok(clubHtml.indexOf('Mest aktive utøvere · siste 12 måneder') !== -1, 'w12 list heading states its window');
assert.ok(clubHtml.indexOf('Mest aktive utøvere · siden 2021') !== -1, 'siden-2021 list heading');
assert.ok(clubHtml.indexOf('Våre mest aktive') === -1, 'the old w12-only heading is gone');
assert.ok(clubHtml.indexOf('club-summary-top3-grid') !== -1, 'both lists share the grid wrapper');
assert.ok(clubHtml.indexOf('Mest aktive utøvere · siste 12 måneder') < clubHtml.indexOf('Mest aktive utøvere · siden 2021'),
    'w12 list renders before the siden-2021 list');
assert.ok(clubHtml.indexOf('>Ola Nordmann<') !== -1, 'top-3 name');
assert.ok(clubHtml.indexOf('>12 starter<') !== -1, 'top-3 start count');
assert.ok(clubHtml.indexOf('>Per Olsen<') !== -1, 'third top-3 name');
assert.ok(clubHtml.indexOf('>1 start<') !== -1, 'Norwegian singular: 1 start');
// The siden-2021 list uses the same row grammar.
assert.ok(clubHtml.indexOf('>Nils Nordsmann<') !== -1, 'siden-2021 list name');
assert.ok(clubHtml.indexOf('>25 starter<') !== -1, 'siden-2021 start count');
assert.ok(clubHtml.indexOf('>Ida Innvik<') !== -1, 'second siden-2021 name');

// Link to the full club statistics.
assert.ok(clubHtml.indexOf('href="/klubbstatistikk?klubb=Sortland%20Skytterklubb"') !== -1, 'root-absolute link with the club encoded');
assert.ok(clubHtml.indexOf('>Se hele klubbstatistikken →</a>') !== -1, 'link text');

// Zero medals: the section is omitted entirely (title, boxes, all).
var zeroMedals = copy(clubEntry);
zeroMedals.medaljer = { gull: { nm: 0, km: 0, dm: 0 },
                         solv: { nm: 0, km: 0, dm: 0 },
                         bronse: { nm: 0, km: 0, dm: 0 } };
var zeroMedalsHtml = Summary.clubSummaryMarkup('Null MK', zeroMedals);
assert.ok(zeroMedalsHtml.indexOf('club-summary-medals') === -1, 'zero-medals club omits the medals section');
assert.ok(zeroMedalsHtml.indexOf('medalje') === -1, 'no medal wording at all');
assert.ok(zeroMedalsHtml.indexOf('club-summary-cards') !== -1, 'cards stay without medals');

// Empty w12 list, siden-2021 list present: only the w12 list is
// omitted — the section (and the siden-2021 list) stays.
var emptyTop3 = copy(clubEntry);
emptyTop3.topp3aktive = [];
var emptyTop3Html = Summary.clubSummaryMarkup('Null MK', emptyTop3);
assert.ok(emptyTop3Html.indexOf('Mest aktive utøvere · siste 12 måneder') === -1, 'empty w12 list omits that list');
assert.ok(emptyTop3Html.indexOf('Mest aktive utøvere · siden 2021') !== -1, 'siden-2021 list stays');
assert.ok(emptyTop3Html.indexOf('club-summary-top3-grid') !== -1, 'the grid wrapper stays with one list');
// Empty siden-2021 list: only that list is omitted.
var emptyTot = copy(clubEntry);
emptyTot.topp3aktiveTot = [];
var emptyTotHtml = Summary.clubSummaryMarkup('Null MK', emptyTot);
assert.ok(emptyTotHtml.indexOf('Mest aktive utøvere · siden 2021') === -1, 'empty siden-2021 list omits that list');
assert.ok(emptyTotHtml.indexOf('Mest aktive utøvere · siste 12 måneder') !== -1, 'w12 list stays');
// Both lists empty: the whole section is omitted.
var bothEmpty = copy(clubEntry);
bothEmpty.topp3aktive = [];
bothEmpty.topp3aktiveTot = [];
var bothEmptyHtml = Summary.clubSummaryMarkup('Null MK', bothEmpty);
assert.ok(bothEmptyHtml.indexOf('club-summary-top3') === -1, 'both lists empty omits the whole section');
assert.ok(bothEmptyHtml.indexOf('Mest aktive utøvere') === -1, 'no top-3 heading without rows');

// Escaping: a <script> string in a club name never lands raw — it is
// escaped in the chart title and URL-encoded in the link.
var evilHtml = Summary.clubSummaryMarkup('<script>alert(1)</script>', clubEntry);
assert.ok(evilHtml.indexOf('<script') === -1, 'no raw <script> from the club name');
assert.ok(evilHtml.indexOf('&lt;script&gt;') !== -1, 'club name escaped in the chart title');
assert.ok(evilHtml.indexOf('klubb=%3Cscript%3Ealert(1)%3C%2Fscript%3E') !== -1, 'club name URL-encoded in the link href');

// Person names in the top-3 list escape too.
var evilNames = copy(clubEntry);
evilNames.topp3aktive = [{ navn: '<script>steal()</script>', starter: 3 }];
var evilNamesHtml = Summary.clubSummaryMarkup('Ok Klubb', evilNames);
assert.ok(evilNamesHtml.indexOf('<script') === -1, 'no raw <script> from a person name');
assert.ok(evilNamesHtml.indexOf('&lt;script&gt;steal()&lt;/script&gt;') !== -1, 'person name escaped');

// ── chartSeriesFor ─────────────────────────────────────────────────────

var series = Summary.chartSeriesFor(clubEntry.aar);
assert.strictEqual(series.length, 2, 'two series');
assert.strictEqual(series[0].id, 'felt', 'first series id');
assert.strictEqual(series[0].label, 'Felt', 'first series label');
assert.deepStrictEqual(series[0].points, [
    { year: 2021, value: 3 }, { year: 2022, value: 5 },
    { year: 2023, value: 8 }, { year: 2024, value: 9 }
], 'felt points, years sorted numerically');
assert.strictEqual(series[1].id, 'bane', 'second series id');
assert.strictEqual(series[1].label, 'Bane', 'second series label');
assert.deepStrictEqual(series[1].points, [
    { year: 2021, value: 2 }, { year: 2022, value: 4 },
    { year: 2023, value: 6 }, { year: 2024, value: 7 }
], 'bane points');

// A year present without one branch counts as 0 for that branch.
var gapSeries = Summary.chartSeriesFor({ '2021': { felt: 3 }, '2022': { felt: 5, bane: 4 } });
assert.deepStrictEqual(gapSeries[1].points, [
    { year: 2021, value: 0 }, { year: 2022, value: 4 }
], 'missing branch value reads as 0');

// A year absent between the first and the last is zero activity on
// BOTH branches — the chart's x positions are index-based, so a gap
// would plot its neighbouring years as adjacent.
var gapYears = Summary.chartSeriesFor({
    '2022': { felt: 3 },
    '2025': { felt: 5, bane: 4 },
    '2026': { felt: 7 }
});
assert.deepStrictEqual(gapYears[0].points, [
    { year: 2022, value: 3 }, { year: 2023, value: 0 }, { year: 2024, value: 0 },
    { year: 2025, value: 5 }, { year: 2026, value: 7 }
], 'absent years fill with 0: felt');
assert.deepStrictEqual(gapYears[1].points, [
    { year: 2022, value: 0 }, { year: 2023, value: 0 }, { year: 2024, value: 0 },
    { year: 2025, value: 4 }, { year: 2026, value: 0 }
], 'absent years fill with 0: bane');

// A missing/empty aar still yields the two-series shape with no points.
var emptySeries = Summary.chartSeriesFor(undefined);
assert.strictEqual(emptySeries.length, 2, 'shape survives a missing aar');
assert.deepStrictEqual(emptySeries[0].points, [], 'no felt points');
assert.deepStrictEqual(emptySeries[1].points, [], 'no bane points');

// ── personSummaryMarkup ─────────────────────────────────────────────────

var personHtml = Summary.personSummaryMarkup(personEntry);

// Cards: Starter, Mesterskapsmedaljer, 1.-plasser — same dual-window
// grammar (w12 big number + window, since-2021 sub-text); the medal
// card's only window is "siden 2021".
assert.ok(personHtml.indexOf('<span class="person-summary-card-label">Starter</span>') !== -1, 'card label: Starter');
assert.ok(personHtml.indexOf('<span class="person-summary-card-label">Mesterskapsmedaljer</span>') !== -1, 'card label: Mesterskapsmedaljer');
assert.ok(personHtml.indexOf('<span class="person-summary-card-label">1.-plasser</span>') !== -1, 'card label: 1.-plasser');
assert.ok(personHtml.indexOf('<span class="person-summary-card-value">9</span>') !== -1, 'starter big number is the w12 value');
assert.ok(personHtml.indexOf('<span class="person-summary-card-value">4</span>') !== -1, 'medal total (2+1+1)');
assert.ok(personHtml.indexOf('<span class="person-summary-card-value">2</span>') !== -1, 'seiere big number is the w12 value');
assert.ok(personHtml.indexOf('<span class="person-summary-card-window">siste 12 måneder</span>') !== -1, 'w12 cards state their window');
assert.ok(personHtml.indexOf('<span class="person-summary-card-window">siden 2021</span>') !== -1, 'medal card states its window');
assert.ok(personHtml.indexOf('<span class="person-summary-card-sub">siden 2021: 41</span>') !== -1, 'starter sub-text');
assert.ok(personHtml.indexOf('<span class="person-summary-card-sub">siden 2021: 6</span>') !== -1, 'seiere sub-text');

// Level rows: kf rows carry the season suffix only when the sesong is
// older than the current season; pb rows always carry their year.
assert.ok(personHtml.indexOf('<li class="person-summary-level">Finfelt: A</li>') !== -1, 'current-season kf row has no season suffix');
assert.ok(personHtml.indexOf('<li class="person-summary-level">Grovfelt: B (2023)</li>') !== -1, 'older-season kf row carries its season');
assert.ok(personHtml.indexOf('<li class="person-summary-level">25m finpistol: 577 (2024)</li>') !== -1, 'pb row with year');
assert.ok(personHtml.indexOf('<li class="person-summary-level">50m fripistol: 512 (2023)</li>') !== -1, 'second pb row with year');

// Club line: current club plus Tidligere when past clubs exist.
assert.ok(personHtml.indexOf('Klubb: Nordre Follo Skytterklubb') !== -1, 'club line names the current club');
assert.ok(personHtml.indexOf('Tidligere: Tidligere Klubb') !== -1, 'past clubs listed');

// Inference footnote.
assert.ok(personHtml.indexOf('Klasseføring er utledet fra resultater — kan avvike fra offisiell klasseføring') !== -1, 'inference footnote');

// One club: no Tidligere.
var singleClub = copy(personEntry);
singleClub.klubber = ['Bodø Østre Skytterlag'];
var singleClubHtml = Summary.personSummaryMarkup(singleClub);
assert.ok(singleClubHtml.indexOf('Klubb: Bodø Østre Skytterlag') !== -1, 'club line for a single club');
assert.ok(singleClubHtml.indexOf('Tidligere') === -1, 'no Tidligere with one club');

// Both kf and pb empty: the level section is omitted, footnote stays.
var noLevels = copy(personEntry);
noLevels.kf = {};
noLevels.pb = {};
var noLevelsHtml = Summary.personSummaryMarkup(noLevels);
assert.ok(noLevelsHtml.indexOf('person-summary-levels') === -1, 'level section omitted when kf and pb are both empty');
assert.ok(noLevelsHtml.indexOf('person-summary-footnote') !== -1, 'footnote stays without levels');

// ── notFoundMarkup ──────────────────────────────────────────────────────

var notFound = Summary.notFoundMarkup();
assert.ok(notFound.indexOf('Fant ikke klubben') !== -1, 'not-found state message');
assert.ok(notFound.indexOf('club-summary') !== -1, 'not-found state keeps the summary classes');
