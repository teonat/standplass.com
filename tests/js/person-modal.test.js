'use strict';
var assert = require('node:assert');
// person-modal.js resolves the shared band module as a browser global
// at call time (the site-chrome.test.js pattern for cross-module refs).
global.StandplassRankingBand = require('../../public/js/ranking-band.js');
var StandplassPersonModal = require('../../public/js/person-modal.js');

assert.strictEqual(StandplassPersonModal.parsePersonFromUrl('?klubb=eksempel'), null);
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFromUrl('?person=42&year=2026'),
    { personId: '42', year: 2026 }
);
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFromUrl('?person=42'),
    { personId: '42', year: null }
);

var built = StandplassPersonModal.buildPersonUrl('?klubb=eksempel', '42');
assert.strictEqual(built, '?klubb=eksempel&person=42',
    'the modal writes only the person param — the year is the page\'s own filter state');

var cleared = StandplassPersonModal.clearPersonFromUrl('?klubb=eksempel&person=42&year=2026');
assert.strictEqual(cleared, '?klubb=eksempel&year=2026',
    'closing keeps the page\'s year param — the modal never owns it');

// clearPersonFromUrl also strips the in-modal filter params — never the page's year
assert.strictEqual(
    StandplassPersonModal.clearPersonFromUrl('?klubb=eksempel&person=42&year=2026&p_year=2024,2025&p_disc=Felt'),
    '?klubb=eksempel&year=2026'
);
// ...including the meritter tab + branch params
assert.strictEqual(
    StandplassPersonModal.clearPersonFromUrl('?klubb=eksempel&person=42&year=2026&p_tab=meritter&p_branch=felt'),
    '?klubb=eksempel&year=2026'
);
// ...and the activated entry param
assert.strictEqual(
    StandplassPersonModal.clearPersonFromUrl('?klubb=eksempel&person=42&year=2026&p_entry=2026-06-06~c1~Felt+Fin~%C3%85'),
    '?klubb=eksempel&year=2026'
);

assert.strictEqual(StandplassPersonModal.shortDate('2024-01-15T00:00:00Z'), "15. jan '24");

// parsePersonFilterParams: absent params -> nulls (defaults), not empty arrays
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42'),
    { years: null, types: null, discs: null, classes: null, metric: null,
      tab: null, branch: null, entry: null }
);
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_year=2024,2025&p_disc=Felt,Bane&p_metric=score'),
    { years: [2024, 2025], types: null, discs: ['Felt', 'Bane'], classes: null, metric: 'score',
      tab: null, branch: null, entry: null }
);
// p_tab/p_branch: the Meritter deep link — only the meritter tab and a
// real branch value parse; anything else falls back to the defaults
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=meritter&p_branch=felt'),
    { years: null, types: null, discs: null, classes: null, metric: null,
      tab: 'meritter', branch: 'felt', entry: null }
);
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=resultater&p_branch=xyz').tab,
    null, 'an unknown tab value is not the meritter tab');
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=meritter&p_branch=xyz').branch,
    null, 'an unknown branch value falls back to Alle');

// p_entry: the activated entry's identity, date~competitionId~discipline~
// class — shareable, re-activated on open. Empty parts are wildcards on
// the match; a value with no anchor at all would match everything and
// parses as no entry.
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_entry=2026-06-06~c1~Felt Fin~Å').entry,
    { date: '2026-06-06', competitionId: 'c1', discipline: 'Felt Fin', class: 'Å' },
    'a full p_entry parses into the entry identity');
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_entry=2026-06-06~c1~Felt Fin~').entry,
    { date: '2026-06-06', competitionId: 'c1', discipline: 'Felt Fin', class: null },
    'an empty trailing class part is a wildcard');
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_entry=not-enough-parts').entry,
    null, 'a malformed p_entry (not four parts) is no entry');
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_entry=~~~').entry,
    null, 'an all-empty p_entry is no entry (it would match the first row)');

// buildPersonFilterParams: default state (single selected year === activeYear,
// no filters, default metric) writes nothing -- a plain ?person=X&year=Y link
// never gets p_* clutter just from opening the modal
assert.deepStrictEqual(
    StandplassPersonModal.buildPersonFilterParams({
        selectedYears: [2026], activeYear: 2026, types: null, discs: null, classes: null,
        metric: 'rankingScore', defaultMetric: 'rankingScore'
    }),
    { p_year: null, p_type: null, p_disc: null, p_class: null, p_metric: null,
      p_tab: null, p_branch: null, p_entry: null }
);
// a real change to each -- multi-year, a filter, and a non-default metric
assert.deepStrictEqual(
    StandplassPersonModal.buildPersonFilterParams({
        selectedYears: [2025, 2024], activeYear: 2026, types: null, discs: ['Felt'], classes: null,
        metric: 'score', defaultMetric: 'rankingScore'
    }),
    { p_year: '2024,2025', p_type: null, p_disc: 'Felt', p_class: null, p_metric: 'score',
      p_tab: null, p_branch: null, p_entry: null }
);
// the unfiltered state (empty filter lists) serializes to no params —
// an all-unticked or never-touched filter never writes p_* clutter,
// and a shared link reopens unfiltered.
assert.deepStrictEqual(
    StandplassPersonModal.buildPersonFilterParams({
        selectedYears: [2026], activeYear: 2026, types: [], discs: [], classes: [],
        metric: 'rankingScore', defaultMetric: 'rankingScore'
    }),
    { p_year: null, p_type: null, p_disc: null, p_class: null, p_metric: null,
      p_tab: null, p_branch: null, p_entry: null }
);
// the Meritter tab + branch filter ride the same patch, non-default only
assert.deepStrictEqual(
    StandplassPersonModal.buildPersonFilterParams({
        selectedYears: [2026], activeYear: 2026, types: null, discs: null, classes: null,
        metric: 'rankingScore', defaultMetric: 'rankingScore',
        tab: 'meritter', branch: 'felt'
    }),
    { p_year: null, p_type: null, p_disc: null, p_class: null, p_metric: null,
      p_tab: 'meritter', p_branch: 'felt', p_entry: null }
);
// the activated entry rides along too, and round-trips through the parse
var entryState = {
    selectedYears: [2026], activeYear: 2026, types: null, discs: null, classes: null,
    metric: 'rankingScore', defaultMetric: 'rankingScore',
    entry: { date: '2026-06-06', competitionId: 'c1', discipline: 'Felt Fin', class: 'Å' }
};
var entryPatch = StandplassPersonModal.buildPersonFilterParams(entryState);
assert.strictEqual(entryPatch.p_entry, '2026-06-06~c1~Felt Fin~Å',
    'an active entry writes its identity');
assert.deepStrictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_entry=' + entryPatch.p_entry).entry,
    entryState.entry,
    'the written p_entry parses back into the same spec');
assert.strictEqual(
    StandplassPersonModal.buildPersonFilterParams(Object.assign({}, entryState,
        { entry: { date: '2026-06-06', competitionId: 'c1', discipline: 'Felt Fin', class: null } })).p_entry,
    '2026-06-06~c1~Felt Fin~',
    'a null class part serializes as empty');
assert.strictEqual(
    StandplassPersonModal.buildPersonFilterParams(Object.assign({}, entryState,
        { entry: { date: null, competitionId: null, discipline: null, class: null } })).p_entry,
    null, 'an all-null entry spec writes nothing');

var entries = [
    { date: '2024-01-01', rankingScore: 0, position: 5 },
    { date: '2024-02-01', rankingScore: 42, position: 3 },
    { date: null, rankingScore: 50, position: 1 },
    { date: '2024-04-01', rankingScore: 560, position: 1 }
];
var filtered = StandplassPersonModal.chartPoints(entries, 'rankingScore');
assert.strictEqual(filtered.length, 1, 'drops zero-rankingScore, missing-date and score-scale-garbage entries');
assert.strictEqual(filtered[0].rankingScore, 42);

// renderChart: no DOM in this test environment, so verify against a minimal
// stand-in with just the one property (innerHTML) the function writes to.
var chartEntries = [
    { date: '2024-01-01', competition: 'Åpent stevne', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 80 },
    { date: '2024-02-01', competition: 'Klubbmesterskap', discipline: 'Felt', class: 'A', position: 1, score: 248, rankingScore: 97 },
    { date: '2024-03-01', competition: 'Kretsmesterskap', discipline: 'Felt', class: 'A', position: 2, score: 244, rankingScore: 90 }
];

var container = {};
StandplassPersonModal.renderChart(container, chartEntries, 'rankingScore');
assert.ok(container.innerHTML.includes('viewBox="0 0 400 120"'), 'renders the expected viewBox');
assert.ok(container.innerHTML.includes('<polyline'), 'renders a polyline for the best-per-date line');
assert.match(container.innerHTML, /<circle[^>]*>[\s\S]*<circle[^>]*>[\s\S]*<circle/, 'renders one circle per entry');
// 2 circles per plotted dot: a selection ring + the dot itself. No extra
// overlap rings — the three dates are distinct.
assert.strictEqual((container.innerHTML.match(/<circle/g) || []).length, 6, 'one ring + one dot per entry, no extra overlap rings');

// Plot-area inset: the first dot sits half an x-step right of the y-axis
// (PL=40, three points a month apart → half-step ≈ 28 → first cx ≈ 68).
(function () {
    var cxMatch = /<circle[^>]*cx="([0-9.]+)"/.exec(container.innerHTML);
    assert.ok(cxMatch, 'renderChart produced a dot');
    var firstCx = Number(cxMatch[1]);
    assert.ok(firstCx > 60, 'first dot clears the y-axis (got ' + firstCx + ')');
})();

// Legend: a fixed 5-item legend describing what each color *means*
// (2+ over/at opprykk/in class/under/2+ under), not per-class numeric
// thresholds -- same regardless of which classes are actually in view.
assert.ok(container.innerHTML.includes('2+ klasser over'), 'rankingScore legend uses the fixed semantic labels');
assert.ok(container.innerHTML.includes('Opprykksgrense nådd'));
assert.ok(!container.innerHTML.includes('Klasse A'), 'legend is not grouped/labeled per class');

// Y-axis inversion for `position`: lower position (better) must plot higher
// (smaller cy) than a higher position (worse) at the same metric range.
var posEntries = [
    { date: '2024-01-01', position: 5 },
    { date: '2024-02-01', position: 1 }
];
var posContainer = {};
StandplassPersonModal.renderChart(posContainer, posEntries, 'position');
var cys = [].concat(posContainer.innerHTML.match(/class="person-chart-dot"[^>]*cy="([\d.]+)"/g)).map(function (m) {
    return parseFloat(m.match(/cy="([\d.]+)"/)[1]);
});
assert.ok(cys[1] < cys[0], 'position=1 (better) plots higher (smaller cy) than position=5 (worse)');
assert.ok(posContainer.innerHTML.includes('Andre'), 'position legend includes the 4th "Andre" (non-podium) color');

// Fewer than 2 points: renders a fallback message, not a broken chart.
var emptyContainer = {};
StandplassPersonModal.renderChart(emptyContainer, [chartEntries[0]], 'rankingScore');
assert.ok(!emptyContainer.innerHTML.includes('<svg'), 'single data point falls back to a message instead of a chart');

// dotColor: rankingScore bands per class. B has no orange band — nothing
// is 2+ classes below B (C is below B; D is the entry class, doesn't count).
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'A', rankingScore: 98 }, 'rankingScore'), 'var(--chart-blue)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'A', rankingScore: 96 }, 'rankingScore'), 'var(--chart-red)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'A', rankingScore: 84 }, 'rankingScore'), 'var(--chart-orange)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'B', rankingScore: 98 }, 'rankingScore'), 'var(--chart-green)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'B', rankingScore: 86 }, 'rankingScore'), 'var(--chart-blue)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'B', rankingScore: 80 }, 'rankingScore'), 'var(--chart-red)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'B', rankingScore: 60 }, 'rankingScore'), 'var(--chart-red)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'C', rankingScore: 98 }, 'rankingScore'), 'var(--chart-purple)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'C', rankingScore: 86 }, 'rankingScore'), 'var(--chart-green)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'C', rankingScore: 70 }, 'rankingScore'), 'var(--chart-blue)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'D', rankingScore: 86 }, 'rankingScore'), 'var(--chart-purple)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'D', rankingScore: 70 }, 'rankingScore'), 'var(--chart-blue)');
// Non-klasseføring competition classes (Åpen, Menn, veteran, '') and unknown
// classes fall back to the neutral chart line color — never red.
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'Åpen', rankingScore: 90 }, 'rankingScore'), 'var(--chart-blue)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: '', rankingScore: 90 }, 'rankingScore'), 'var(--chart-blue)');
assert.strictEqual(StandplassPersonModal.dotColor({ class: 'E', rankingScore: 99 }, 'rankingScore'), 'var(--chart-blue)');

// dotColor: position medal colors, 1st/2nd/3rd plus the "other" fallback.
assert.strictEqual(StandplassPersonModal.dotColor({ position: 1 }, 'position'), 'var(--chart-gold)');
assert.strictEqual(StandplassPersonModal.dotColor({ position: 2 }, 'position'), 'var(--chart-silver)');
assert.strictEqual(StandplassPersonModal.dotColor({ position: 3 }, 'position'), 'var(--chart-bronze)');
assert.strictEqual(StandplassPersonModal.dotColor({ position: 4 }, 'position'), 'var(--chart-blue)');

var e2024 = [{ date: '2024-05-01', discipline: 'Grovfelt', class: 'A', competitionType: 'Feltskyting', score: 28 }];
var e2025 = [{ date: '2025-05-01', discipline: 'Fellesfelt', class: 'B', competitionType: 'Feltskyting', score: 30 }];
var merged = StandplassPersonModal.mergeYearEntries({ 2024: e2024, 2025: e2025 }, [2024, 2025]);
assert.strictEqual(merged.length, 2);
assert.strictEqual(merged[0].date, '2024-05-01', 'merged entries are date-sorted ascending');

var filtered = StandplassPersonModal.getFilteredEntries(merged, { types: null, discs: ['Grovfelt'], classes: null });
assert.strictEqual(filtered.length, 1);
assert.strictEqual(filtered[0].discipline, 'Grovfelt');

// nothing picked = everything shown: empty filter lists are no
// restriction, so unticking every box is the unfiltered state
var emptyIsAll = StandplassPersonModal.getFilteredEntries(merged, { types: [], discs: [], classes: [] });
assert.strictEqual(emptyIsAll.length, 2, 'empty filter lists mean unfiltered, not "nothing"');

assert.deepStrictEqual(StandplassPersonModal.resolveInitialFilter('Grovfelt', ['Grovfelt', 'Fellesfelt']), ['Grovfelt']);
assert.deepStrictEqual(StandplassPersonModal.resolveInitialFilter('Stang', ['Grovfelt', 'Fellesfelt']), [], 'unmatched initial value falls back to unfiltered');
assert.deepStrictEqual(StandplassPersonModal.resolveInitialFilter(null, ['Grovfelt']), []);

var overlapEntries = [
    { date: '2025-05-01', rankingScore: 90 }, { date: '2025-05-01', rankingScore: 90 }, { date: '2025-06-01', rankingScore: 80 }
];
var counts = StandplassPersonModal.computeOverlapCounts(overlapEntries, 'rankingScore');
assert.strictEqual(counts['2025-05-01|90.00'], 2);
assert.strictEqual(counts['2025-06-01|80.00'], 1);

var html = StandplassPersonModal.buildTooltipContent({ date: '2025-05-01', rankingScore: 90, discipline: 'Grovfelt', class: 'A' },
    [{ date: '2025-05-01', rankingScore: 90, discipline: 'Grovfelt', class: 'A' }, { date: '2025-05-01', rankingScore: 90, discipline: 'Fellesfelt', class: 'B' }],
    'rankingScore');
assert.ok(html.indexOf('90.00') !== -1);
assert.ok(html.indexOf('Grovfelt') !== -1 && html.indexOf('Fellesfelt') !== -1, 'both overlapping entries get their own line');

// renderChart dots carry data-idx — the entry's index into the entries
// array passed in, so rows and dots can find each other. Entries filtered
// out of the plot keep their original array position.
(function () {
    var entries = [
        { date: '2024-01-01', competition: 'A', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 80 },
        { date: '2024-02-01', competition: 'B', discipline: 'Felt', class: 'A', position: 1, score: 248, rankingScore: 0 },
        { date: '2024-03-01', competition: 'C', discipline: 'Felt', class: 'A', position: 2, score: 244, rankingScore: 90 }
    ];
    var linkContainer = {};
    StandplassPersonModal.renderChart(linkContainer, entries, 'rankingScore');
    // rankingScore 0 drops entry B from the plot; dots 0 and 2 remain.
    assert.ok(linkContainer.innerHTML.indexOf('data-idx="0"') !== -1, 'first dot carries data-idx 0');
    assert.ok(linkContainer.innerHTML.indexOf('data-idx="1"') === -1, 'filtered entry has no dot');
    assert.ok(linkContainer.innerHTML.indexOf('data-idx="2"') !== -1, 'third dot carries data-idx 2 (original position)');
})();

// Every dot gets a paired selection ring (same data-idx) — the visible
// active indicator when a dot is activated from the chart or from a
// table row. Counted per dot, so the plot has 2 circles per plotted entry.
(function () {
    var ringContainer = {};
    StandplassPersonModal.renderChart(ringContainer, chartEntries, 'rankingScore');
    var rings = ringContainer.innerHTML.match(/class="person-chart-dot-ring"/g) || [];
    assert.strictEqual(rings.length, 3, 'one selection ring per plotted dot');
    var dots = ringContainer.innerHTML.match(/class="person-chart-dot"/g) || [];
    assert.strictEqual(dots.length, 3, 'one dot per plotted entry');
    // ring and dot share the data-idx so activation can pair them
    ['0', '1', '2'].forEach(function (i) {
        assert.ok(
            ringContainer.innerHTML.indexOf('person-chart-dot-ring" data-idx="' + i + '"') !== -1,
            'selection ring carries data-idx ' + i
        );
    });
    // renderChart hands back an interaction handle for the caller (the
    // modal controller) to activate dots from table-row clicks.
    var handle = StandplassPersonModal.renderChart(ringContainer, chartEntries, 'rankingScore');
    assert.strictEqual(typeof handle.activateDot, 'function', 'renderChart returns an activateDot handle');
    assert.strictEqual(typeof handle.clearActive, 'function', 'renderChart returns a clearActive handle');
})();

// Overlap rings (same-day dots) are classed so CSS can keep them from
// intercepting pointer events — without this they swallow taps aimed at
// the dot cluster without ever resolving to anything. ONE ring per
// coincident date|value key (the first point's color), never one ring
// per coincident point — N stacked rings at identical coordinates just
// thickened the stroke.
(function () {
    var ovContainer = {};
    StandplassPersonModal.renderChart(ovContainer, [
        // The two coincident points share the 2025-05-01|90.00 key but
        // paint different colors (class A @90 → red band, off-ladder
        // class E → neutral blue), so the single ring's stroke pins
        // "first point's color".
        { date: '2025-05-01', competition: 'A', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 90 },
        { date: '2025-05-01', competition: 'A', discipline: 'Felt', class: 'E', position: 3, score: 240, rankingScore: 90 },
        { date: '2025-06-01', competition: 'B', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 80 }
    ], 'rankingScore');
    assert.ok(ovContainer.innerHTML.indexOf('person-chart-overlap-ring') !== -1, 'overlap rings carry the pointer-events-none class');
    assert.strictEqual((ovContainer.innerHTML.match(/class="person-chart-overlap-ring"/g) || []).length, 1,
        'ONE overlap ring per coincident key, not one per coincident point');
    assert.strictEqual((ovContainer.innerHTML.match(/<circle/g) || []).length, 7,
        '3 dots + 3 selection rings + 1 overlap ring');
    var ringStroke = /<circle class="person-chart-overlap-ring"[^>]*stroke="([^"]+)"/.exec(ovContainer.innerHTML);
    assert.ok(ringStroke, 'the overlap ring carries a stroke color');
    assert.strictEqual(ringStroke[1], 'var(--chart-red)',
        'the single ring wears the first point\'s color (class A @90 → red, not the E-class blue)');
})();

// A three-point cluster still emits exactly one ring.
(function () {
    var triContainer = {};
    StandplassPersonModal.renderChart(triContainer, [
        { date: '2025-05-01', competition: 'A', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 90 },
        { date: '2025-05-01', competition: 'B', discipline: 'Felt', class: 'A', position: 4, score: 240, rankingScore: 90 },
        { date: '2025-05-01', competition: 'C', discipline: 'Felt', class: 'A', position: 5, score: 240, rankingScore: 90 },
        { date: '2025-06-01', competition: 'D', discipline: 'Felt', class: 'A', position: 3, score: 240, rankingScore: 80 }
    ], 'rankingScore');
    assert.strictEqual((triContainer.innerHTML.match(/class="person-chart-overlap-ring"/g) || []).length, 1,
        'a three-point cluster emits one ring, not three stacked rings');
})();

// findNearestPoint: nearest-point tap/hover resolution in viewBox units —
// a fat-fingered tap resolves to the *closest* dot, not the topmost one,
// and taps beyond the threshold resolve to nothing at all.
(function () {
    var pts = [{ x: 10, y: 10 }, { x: 20, y: 10 }, { x: 100, y: 50 }];
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 12, 11, 16), 0, 'tap near a dot resolves to it');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 19, 12, 16), 1, 'nearest dot wins, not topmost');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 15, 10, 16), 0, 'an exact tie resolves to the earlier dot');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 40, 10, 16), -1, 'beyond the threshold resolves to nothing');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 100, 50, 16), 2, 'a dead-center hit resolves to that dot');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 100, 60, 9.9), -1, 'just outside the threshold resolves to nothing');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 100, 60, 10), -1, 'exactly at the threshold does not resolve (threshold is exclusive)');
    assert.strictEqual(StandplassPersonModal.findNearestPoint(pts, 100, 60, 10.5), 2, 'just inside the threshold resolves');
    assert.strictEqual(StandplassPersonModal.findNearestPoint([], 10, 10, 16), -1, 'no dots resolves to nothing');
})();

// --- entry sources carry personId (merged-account name preference) -----
// The controller's header-name preference compares entry.personId
// against the resolved canonical id; every fetchEntriesForYear mapping
// must therefore include personId, or the preference silently degrades
// to the first entry's name. Source-scan pin (the embed.js precedent):
// DOM-adjacent page wiring verified by its source text.
var fs = require('node:fs');
var path = require('node:path');
['stevner-page.js', 'klubb-page.js', 'club-stats-page.js',
    'mesterskap-page.js', 'nasjonalt-page.js'].forEach(function (f) {
    var src = fs.readFileSync(
        path.resolve(__dirname, '../../public/js', f), 'utf8');
    var at = src.indexOf('fetchEntriesForYear');
    assert.ok(at !== -1, f + ' has a fetchEntriesForYear');
    assert.ok(src.indexOf('personId: r.personId', at) !== -1,
        f + ': fetchEntriesForYear entries must carry personId ' +
        '(the person-modal header prefers the canonical era\'s name)');
    // The header's "Name — Club" (owner QA round 2) needs the club
    // on every mapped row, same source-scan reasoning as personId.
    assert.ok(src.indexOf('club: r.club', at) !== -1,
        f + ': fetchEntriesForYear entries must carry club ' +
        '(the person-modal header shows the current club)');
});

// ── modal header structure (source-scan pin) ───────────────────────
// The club renders as its own smaller muted line just below the name
// (owner follow-up to round 2: the inline "Name — Club" almost always
// wrapped, club names are long), and the tabs + close button ride in
// one right-aligned side group so a wrapped header never parks the ×
// alone at a line start. Source-scan pin: the controller builds these
// structures verbatim.
(function () {
    var src = fs.readFileSync(
        path.resolve(__dirname, '../../public/js/person-modal-controller.js'),
        'utf8');
    assert.ok(src.indexOf('person-modal-title-wrap') !== -1,
        'the h2 and the club line share the title wrapper');
    assert.ok(src.indexOf('comp-modal-title-club') !== -1,
        'the club renders as a comp-modal-title-club element');
    assert.ok(src.indexOf('person-modal-header-side') !== -1,
        'tabs and close button share the header side group');
    var css = fs.readFileSync(
        path.resolve(__dirname, '../../public/styles.css'), 'utf8');
    assert.ok(css.indexOf('.comp-modal-title-club') !== -1,
        'styles.css styles the header club line (smaller, muted)');
    assert.ok(css.indexOf('.person-modal-title-wrap') !== -1,
        'styles.css styles the title wrapper');
    // F1 (gui-check-3): below ~540px the tabs+× side group is wider
    // than the shell — the pills must wrap as units and the group
    // must be allowed to shrink (the × keeps the group's top-right),
    // and the shell clips instead of scrolling when the close button
    // takes focus on open.
    assert.ok(css.indexOf('@media (max-width: 560px)') !== -1,
        'styles.css has the narrow-tabs media query');
    var F2note = css.indexOf('.person-modal-shell .person-modal-tabs');
    // F2 (gui-check-4): the narrow-tabs rule must outrank
    // ".person-modal-shell .program-toggle { flex-shrink: 0 }"
    // (styles.css ~1290, specificity 0,2,0) — a bare
    // ".person-modal-tabs" selector loses the cascade, the pills
    // never shrink, never wrap, and the × renders off-card below
    // ~511px. The media query's rule therefore names the shell too.
    assert.ok(F2note !== -1,
        'the narrow-tabs rule outranks the toggle\'s flex-shrink: 0');
    assert.ok(css.indexOf('.person-modal-tabs .program-btn') !== -1,
        'the tab pills wrap as units at narrow widths');
    assert.ok(css.indexOf('overflow: clip') !== -1,
        'the person-modal shell clips, never scrolls, its overflow');
    // The title wrapper grows from a content basis (owner find at
    // 516×817, round 2): a zero basis let the tabs join the title's
    // line whenever the tab group alone fit, crushing the name
    // column to the leftover pixels (~a 20px-wide title in the
    // 530–560px band — words overlapping the pills). With
    // flex: 1 1 auto the header stacks whenever the title's own
    // content cannot sit beside the tabs.
    var titleWrap = css.match(/\.person-modal-title-wrap\s*\{[^}]*\}/);
    assert.ok(titleWrap && /flex:\s*1 1 auto/.test(titleWrap[0]),
        'the title wrapper grows from its content basis');
    // The × pins to the header's top-right corner (owner finds,
    // round 2 — twice at 516×817): absolutely positioned against
    // the header, never in the flex flow, so no wrap and no
    // font-metric drift can move it off the corner; the title and
    // the tabs reserve the corner's width.
    var closeRule = css.match(/\.person-modal \.comp-modal-close\s*\{[^}]*\}/);
    assert.ok(closeRule && /position:\s*absolute/.test(closeRule[0]),
        'the person-modal close button is pinned, not in flow');
    var headerRule = css.match(
        /\.person-modal \.comp-modal-header\s*\{[^}]*\}/);
    assert.ok(headerRule && /position:\s*relative/.test(headerRule[0]),
        'the header is the close button\'s containing block');
    assert.ok(css.indexOf('.person-modal-header-side') !== -1
        && css.indexOf('margin-right: 2.25rem') !== -1,
        'the tabs reserve the corner\'s width');
})();

// ── select-all normalization (source-scan pin) ──────────────────────
// makeCheckboxDropdown's select-all passes the normalized id array of
// its items — mountFilterDropdown's wrapper passes it through and the
// value filters store it directly (the knownValues extraction the
// handlers used to hand-roll is gone).
var pmcSrc = fs.readFileSync(
    path.resolve(__dirname, '../../public/js/person-modal-controller.js'), 'utf8');
assert.ok(pmcSrc.indexOf('opts.onSelectAll(ids)') !== -1,
    'the dropdown wrapper passes the id array through');
['filters.types = ids;', 'filters.discs = ids;', 'filters.classes = ids;'].forEach(function (s) {
    assert.ok(pmcSrc.indexOf(s) !== -1,
        'the value filter stores the passed array: ' + s);
});

// ── resultsTableColumns: the shared-base spec for the modal's table ────
// (straight port of the hand-rolled markup it replaced)
var cols = StandplassPersonModal.resultsTableColumns();
assert.deepStrictEqual(cols.map(function (c) { return c.key; }),
    ['date', 'competition', 'discipline', 'class', 'position', 'score', 'rankingScore'],
    'seven columns in the original order');
assert.deepStrictEqual(cols.map(function (c) { return c.label; }),
    ['Dato', 'Stevne', 'Øvelse', 'Klasse', 'Plass', 'Poeng', 'Ranking'],
    'labels unchanged from the hand-rolled thead');
assert.ok(cols.every(function (c) { return c.sortable; }), 'every column sortable on the base');
assert.strictEqual(cols[0].format('2026-05-01T10:00:00Z'), "1. mai '26", 'dates render short-form');
assert.strictEqual(cols[0].format(null), '–', 'missing date renders –');
assert.strictEqual(cols[1].format(null), '–', 'missing competition renders –');
assert.strictEqual(cols[2].format(null), '', 'missing discipline renders empty, like before');
assert.strictEqual(cols[4].cell({ position: null }), '–', 'missing position renders –');
assert.strictEqual(cols[4].cell({ position: 2 }),
    '<span class="medal medal--silver">2</span>',
    'a 2nd place renders a silver badge from the shared module');
assert.ok(cols[4].raw, 'the Plass cell is raw HTML — it carries the medal badge');
assert.strictEqual(cols[6].cell({ rankingScore: 0.9, class: 'Åpen' }), '0.90', 'rankingScore renders two decimals');
assert.strictEqual(cols[6].cell({ rankingScore: null, class: 'A' }), '–', 'missing rankingScore renders –');
assert.ok(cols[6].raw, 'the Ranking cell is raw HTML — it carries the colored value');
assert.strictEqual(cols[6].cell({ rankingScore: 98, class: 'B' }),
    '<span class="rank-value" style="color:var(--chart-green-text)" title="Opprykksgrense nådd">98.00</span>',
    'a banded ranking renders its color from the shared module');

// Render through the base: the migration contract — date-asc default
// order (the order the table has always shown), rows stamped with
// data-idx = the entry's FILTER-order index (the chart's dot index, so
// the row↔dot linking keeps working), formats as above.
global.StandplassDataTable = require('../../public/js/data-table.js');
var pmEntries = [
    { date: '2026-06-01T00:00:00Z', competition: 'Høstfelt', discipline: 'Finfelt', class: 'A', position: 3, score: 90, rankingScore: 0.9 },
    { date: '2026-05-01T00:00:00Z', competition: 'Vårfelt', discipline: 'Grovfelt', class: 'B', position: 1, score: null, rankingScore: null },
    { date: '2026-07-01T00:00:00Z', competition: 'Sommerstevne', discipline: 'Finfelt', class: 'Åpen', position: 2, score: 85, rankingScore: 0.85 }
];
var pmRowIdx = new Map();
pmEntries.forEach(function (e, i) { pmRowIdx.set(e, i); });
var pmTable = StandplassDataTable.renderTable('qa-person-results', {
    columns: StandplassPersonModal.resultsTableColumns(),
    rows: pmEntries.slice().sort(function (a, b) {
        return (a.date || '') < (b.date || '') ? -1 : 1;
    }),
    ariaLabel: 'Resultater for Test Skytter',
    defaultSort: { key: 'date', dir: 'asc' },
    rowAttrs: function (row) {
        return 'data-idx="' + pmRowIdx.get(row) + '" tabindex="-1" aria-label="Klikk for å markere resultatet i grafen"';
    }
}, { sort: null });
// date-asc display order
assert.ok(pmTable.indexOf('Vårfelt') < pmTable.indexOf('Høstfelt')
    && pmTable.indexOf('Høstfelt') < pmTable.indexOf('Sommerstevne'),
    'default sort is date-ascending, the historical order');
// data-idx travels with the row, not the sort: Vårfelt is filter-index 1
// but sorts first (data-dt-row 0) — the two indices deliberately differ.
assert.ok(pmTable.indexOf('<tr data-dt-row="0" data-idx="1" tabindex="-1"') >= 0,
    'Vårfelt sorts first (data-dt-row 0) but keeps its filter-order index (1) as data-idx');
assert.ok(pmTable.indexOf('<tr data-dt-row="1" data-idx="0"') >= 0,
    'Høstfelt keeps filter-index 0 as data-idx at sorted position 1');
// cell formats through the base
assert.ok(pmTable.indexOf('<td>1. mai &#39;26</td>') >= 0, 'short date in the Dato cell');
assert.ok(pmTable.indexOf('<td>–</td>') >= 0, 'null score renders –');
assert.ok(pmTable.indexOf('<td><span class="rank-value" style="color:var(--chart-orange-text)" title="2+ klasser under">0.90</span></td>') >= 0,
    'rankingScore 0.9 renders 0.90 colored by its band (class A, far below)');
assert.ok(pmTable.indexOf('<td><span class="medal medal--gold">1</span></td>') >= 0,
    'a 1st place renders a gold badge in the Plass cell');
assert.ok(pmTable.indexOf('<td><span class="medal medal--silver">2</span></td>') >= 0,
    'a 2nd place renders a silver badge in the Plass cell');
assert.ok(pmTable.indexOf('<td><span class="medal medal--bronze">3</span></td>') >= 0,
    'a 3rd place renders a bronze badge in the Plass cell');
// every header sortable, Dato carrying the initial aria-sort
assert.strictEqual((pmTable.match(/dt-sort-btn/g) || []).length, 7, 'seven sortable header buttons');
assert.ok(pmTable.indexOf('aria-sort="ascending"') >= 0, 'the date column carries the initial ascending sort');

// ── Meritter tab: chips + body rendering (owner rulings 2026-11-23) ────
// Merit rows are meritterForPerson's shape; the chips split individual
// and lag kinds (separate chips), and lag rows carry the muted team span.

var meritFixture = [
    { year: 2026, scope: 'km', ovelse: 'Felt Fin', klasse: 'U', region: 'Buskerud',
      medal: 'Gull', compId: 'c1', compTitle: 'KM felt 2026', team: null, branch: 'felt' },
    { year: 2026, scope: 'km', ovelse: 'Felt Grov', klasse: 'Lag Å', region: 'Vestlandet',
      medal: 'Sølv', compId: 'c2', compTitle: 'KM felt 2026 lag', team: 'Tysnes SSK 1', branch: 'felt' },
    { year: 2025, scope: 'nm', ovelse: 'Felt Fin', klasse: null, region: null,
      medal: 'Bronse', compId: 'c3', compTitle: 'NM felt 2025', team: null, branch: 'felt' }
];

var chips = StandplassPersonModal.meritterChips(meritFixture);
assert.deepStrictEqual(chips.map(function (c) { return c.key; }), ['nm', 'km', 'kmLag'],
    'chip kinds in the fixed order, lag keyed off team, only non-zero kinds');
var chipByKey = {};
chips.forEach(function (c) { chipByKey[c.key] = c; });
assert.deepStrictEqual(chipByKey.km, { key: 'km', label: 'KM', counts: { Gull: 1, Sølv: 0, Bronse: 0 } },
    'counts keep all three medals, zeros included');
assert.deepStrictEqual(chipByKey.kmLag, { key: 'kmLag', label: 'KM-lag', counts: { Gull: 0, Sølv: 1, Bronse: 0 } },
    'a lag merit counts into its own kmLag chip');
assert.strictEqual(chipByKey.nm.label, 'NM');

var lagOnlyChips = StandplassPersonModal.meritterChips([
    { year: 2026, scope: 'dm', ovelse: '25m Grov', klasse: 'Mix-lag', region: 'Østlandet Sør',
      medal: 'Gull', compId: 'd1', compTitle: 'DM 2026', team: 'Brumunddal PK' }
]);
assert.deepStrictEqual(lagOnlyChips.map(function (c) { return c.key; }), ['dmLag'],
    'a lag-only shooter gets no individual chips');
assert.strictEqual(lagOnlyChips[0].label, 'DM-lag');
assert.deepStrictEqual(StandplassPersonModal.meritterChips([]), [], 'no merits → no chips');

var meritBody = StandplassPersonModal.renderMeritterBody(meritFixture, { compLinks: true });

// chips row: labels + medal spans with counts, zeros omitted
var chipsAt = meritBody.indexOf('person-meritt-chips');
assert.ok(chipsAt !== -1, 'the chips row renders');
var chipsHtml = meritBody.slice(chipsAt, meritBody.indexOf('</div>', chipsAt));
['km', 'kmLag', 'nm'].forEach(function (k) {
    assert.ok(chipsHtml.indexOf('data-kind="' + k + '"') !== -1, 'chip ' + k + ' renders');
});
assert.ok(chipsHtml.indexOf('data-kind="nmLag"') === -1 && chipsHtml.indexOf('data-kind="dm"') === -1,
    'zero kinds get no chip');
assert.ok(chipsHtml.indexOf('KM') !== -1 && chipsHtml.indexOf('KM-lag') !== -1
    && chipsHtml.indexOf('NM') !== -1, 'chip labels use the scope + -lag forms');
assert.strictEqual((chipsHtml.match(/class="medal /g) || []).length, 3,
    'one medal span per non-zero count');
assert.ok(chipsHtml.indexOf('>0<') === -1, 'zero counts are omitted from the chips');

// year groups, newest first; per-merit medal badges mirror ranking-band markup
assert.ok(meritBody.indexOf('person-meritt-year">2026') < meritBody.indexOf('person-meritt-year">2025'),
    'year headings group the list, newest first');
assert.ok(meritBody.indexOf('<span class="medal medal--gold">1</span>') !== -1,
    'a gull merit renders the gold badge with position 1');
assert.ok(meritBody.indexOf('<span class="medal medal--silver">2</span>') !== -1,
    'a sølv merit renders the silver badge with position 2');
assert.ok(meritBody.indexOf('<span class="medal medal--bronze">3</span>') !== -1,
    'a bronse merit renders the bronze badge with position 3');

// each row names its championship kind between the medal and the øvelse
assert.ok(meritBody.indexOf('<span class="person-meritt-scope">KM</span>') !== -1,
    'a km merit names its kind');
assert.ok(meritBody.indexOf('<span class="person-meritt-scope">NM</span>') !== -1,
    'an nm merit names its kind');
var goldBadgeAt = meritBody.indexOf('<span class="medal medal--gold">1</span>');
var kmScopeAt = meritBody.indexOf('<span class="person-meritt-scope">KM</span>');
var firstOvelseAt = meritBody.indexOf('<span class="person-meritt-ovelse">Felt Fin</span>');
assert.ok(goldBadgeAt !== -1 && kmScopeAt !== -1 && firstOvelseAt !== -1
    && goldBadgeAt < kmScopeAt && kmScopeAt < firstOvelseAt,
    'the scope sits between the medal badge and the øvelse');

// row parts: only when present; the lag team span sits between class and region
assert.strictEqual((meritBody.match(/person-meritt-klasse/g) || []).length, 2,
    'klasse renders only when present (2 of 3 merits)');assert.strictEqual((meritBody.match(/person-meritt-region/g) || []).length, 2,
    'region renders only when present (2 of 3 merits)');
assert.strictEqual((meritBody.match(/person-meritt-team/g) || []).length, 1,
    'only the lag merit carries a team span');
var teamAt = meritBody.indexOf('Tysnes SSK 1');
assert.ok(meritBody.indexOf('Lag Å') < teamAt && teamAt < meritBody.indexOf('Vestlandet'),
    'the team name sits inline between the class and the region, muted by its class');

// comp links on: buttons carrying id + year + title + branch for the
// resultfile delegation (owner ruling 2026-11-27: both tabs' comp
// links open the resultfile modal, mirroring the skammekroken attrs)
assert.ok(meritBody.indexOf('<button type="button" class="stevner-person-btn link-btn person-meritt-comp"'
    + ' data-comp-id="c2" data-comp-year="2026" data-comp-title="KM felt 2026 lag"'
    + ' data-comp-branch="felt">KM felt 2026 lag</button>') !== -1,
    'comp titles render as link buttons carrying id, year, title and branch for delegation');

// comp links off (and by default): plain spans, no buttons
var plainBody = StandplassPersonModal.renderMeritterBody(meritFixture, { compLinks: false });
assert.ok(plainBody.indexOf('<button') === -1, 'no link buttons without a comp-modal host');
assert.ok(plainBody.indexOf('<span class="person-meritt-comp">KM felt 2026</span>') !== -1,
    'comp titles render as plain spans');
assert.ok(StandplassPersonModal.renderMeritterBody(meritFixture).indexOf('<button') === -1,
    'compLinks defaults off');

// every dynamic text goes through esc, attribute values included
var hostile = StandplassPersonModal.renderMeritterBody([
    { year: 2026, scope: 'km', ovelse: 'Felt <Fin>', klasse: 'U', region: 'Buske&rud',
      medal: 'Gull', compId: 'c"<1>', compTitle: '<script>alert("x")</script>', team: 'T <&> PK' }
], { compLinks: true });
assert.ok(hostile.indexOf('<script>') === -1, 'a hostile comp title never reaches the DOM raw');
assert.ok(hostile.indexOf('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;') !== -1);
assert.ok(hostile.indexOf('data-comp-id="c&quot;&lt;1&gt;"') !== -1, 'attribute values are escaped');
assert.ok(hostile.indexOf('Felt &lt;Fin&gt;') !== -1 && hostile.indexOf('T &lt;&amp;&gt; PK') !== -1,
    'øvelse and team are escaped too');

// empty merits → the honest empty message, nothing else
assert.strictEqual(StandplassPersonModal.renderMeritterBody([], { compLinks: true }),
    '<p class="ranking-status-msg">Ingen mesterskapsmedaljer funnet.</p>',
    'empty merits → the honest empty message');

// ── open-from-entry activation helpers ────────────────────────────────
// Opening the modal from a specific result row should activate that
// entry like an in-modal row click: dot ring + row highlight. The row
// button carries the entry's identity (date, competitionId, discipline,
// class); a ranking chart cannot show an entry without a rank score,
// so the activation falls back to the poeng graph (owner ruling).

var entryFixture = [
    { date: '2026-06-06', competition: 'KM felt', competitionId: 'c1',
      discipline: 'Felt Fin', class: 'Å', rankingScore: 0.91, score: 88, position: 2 },
    { date: '2026-06-06', competition: 'KM felt', competitionId: 'c1',
      discipline: 'Felt Grov', class: 'Å', rankingScore: null, score: 94, position: 1 },
    { date: '2026-07-01', competition: 'Sommerstevne', competitionId: 'c2',
      discipline: 'Felt Fin', class: 'Å', rankingScore: 0.85, score: 80, position: 4 }
];

assert.strictEqual(StandplassPersonModal.findEntryIndex(entryFixture,
    { date: '2026-07-01', competitionId: 'c2', discipline: 'Felt Fin', class: 'Å' }), 2,
    'the entry is found by its full identity');
assert.strictEqual(StandplassPersonModal.findEntryIndex(entryFixture,
    { date: '2026-06-06', competitionId: 'c1', discipline: 'Felt Grov' }), 1,
    'a spec without class still matches (class skipped when absent)');
assert.strictEqual(StandplassPersonModal.findEntryIndex(entryFixture,
    { date: '2026-06-06', competitionId: 'c9', discipline: 'Felt Fin' }), -1,
    'another competition is no match');
assert.strictEqual(StandplassPersonModal.findEntryIndex(entryFixture, null), -1,
    'no spec is no match');

// ── resolveResultfileEntry (resultfile member → the modal's entry) ────
// The resultfile's parsed øvelse names and the API's discipline names
// are different vocabularies, so a member click resolves through the
// comp's own API rows: the printed sum (the API score) picks the
// øvelse when the person shot several in one comp. Null when nothing
// resolves — the modal then opens without a filter or activation.

var rfYear = {
    competitions: [
        { id: 'c1', startDate: '2026-07-28T12:30:00', results: [
            { personId: 'p1', name: 'A', discipline: 'Magnumfelt 1', class: 'Åpen',
              position: 1, score: 87 },
            { personId: 'p1', name: 'A', discipline: 'Magnumfelt 2', class: 'Åpen',
              position: 4, score: 83 },
            { personId: 'p2', name: 'B', discipline: 'Magnumfelt 1', class: 'Åpen',
              position: 2, score: 90 }
        ] },
        { id: 'c2', startDate: '2026-08-02T00:00:00', results: [
            { personId: 'p3', name: 'C', discipline: 'Grovfelt', class: 'Å',
              position: 1, score: 95 }
        ] }
    ]
};
assert.deepStrictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'c1', 'p1', '87'),
    { date: '2026-07-28', competitionId: 'c1', discipline: 'Magnumfelt 1', class: 'Åpen' },
    'a printed sum picks the right øvelse among several in one comp');
assert.deepStrictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'c1', 'p1', '83'),
    { date: '2026-07-28', competitionId: 'c1', discipline: 'Magnumfelt 2', class: 'Åpen' },
    'the other sum picks the other øvelse');
assert.deepStrictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'c2', 'p3', null),
    { date: '2026-08-02', competitionId: 'c2', discipline: 'Grovfelt', class: 'Å' },
    'a single row in the comp resolves without a sum');
assert.strictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'c1', 'p1', null), null,
    'several rows and no printed sum — ambiguous, no activation');
assert.strictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'c1', 'pX', '87'), null,
    'a person with no API row (DNS/DNF/DSQ or unmatched) resolves nothing');
assert.strictEqual(StandplassPersonModal.resolveResultfileEntry(rfYear, 'cX', 'p1', '87'), null,
    'an unknown comp resolves nothing');
assert.strictEqual(StandplassPersonModal.resolveResultfileEntry(null, 'c1', 'p1', '87'), null,
    'no year data resolves nothing');

assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: null, score: 94 }, 'rankingScore'), 'score',
    'a rankless entry activates on the poeng graph instead');
// The listing encodes "no ranking" as zero, not just null — chartPoints
// excludes ranking-0 rows from the ranking series, so the activation
// helpers must agree with the chart's own dot predicate.
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: 0, score: 94 }, 'rankingScore'), 'score',
    'a zero-ranking entry activates on the poeng graph instead');
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: 88, score: 94 }, 'rankingScore'), 'rankingScore',
    'a real ranking keeps the ranking graph');
// The Hurtig u*-class bane listings put the raw score in the
// rankingScore field (score-scale 500+ values). A ranking score lives
// on the 0–100 ladder; anything above it is not a ranking — the same
// source-encoding garbage class as the zero rule above.
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: 560, score: 560 }, 'rankingScore'), 'score',
    'a score-scale value in the ranking field activates on the poeng graph instead');
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: 560, score: 560 }, 'rankingScore'), 'score',
    'score-scale garbage falls back like a rankless entry');
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: null }, 'score'), 'score',
    'the poeng graph is never switched away from');
assert.strictEqual(StandplassPersonModal.activationMetric(
    { rankingScore: null }, 'position'), 'position',
    'the position graph is never switched away from');

assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { rankingScore: 0.91, score: 88, position: 2 }, 'rankingScore'), true);
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { rankingScore: null, score: 88 }, 'rankingScore'), false);
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { rankingScore: 0, score: 94 }, 'rankingScore'), false,
    'a zero ranking has no dot on the ranking chart');
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { rankingScore: 560, score: 560 }, 'rankingScore'), false,
    'score-scale garbage in the ranking field has no dot on the ranking chart');
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { rankingScore: 100, score: 560 }, 'rankingScore'), true,
    '100 is the ladder ceiling and stays a ranking value');
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { score: 88 }, 'score'), true);
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { score: 0 }, 'score'), true,
    'a zero poeng sum is still a dot on the poeng chart');
assert.strictEqual(StandplassPersonModal.hasMetricValue(
    { position: null }, 'position'), false);

// hasChartDot: whether an entry actually gets a dot on the rendered
// chart — the chart renders dots only with 2+ plotted points (fewer is
// the noop-chart path), and only for entries its series includes. The
// open-from-entry activation must treat a single-point chart like no
// chart at all: the row fallback (highlight + p_entry write) takes over
// instead of silently swallowing the activation into the noop handle.
var chartPts = [
    { date: '2026-06-06', competitionId: 'c1', discipline: 'Grovfelt', class: 'Å',
      score: 94, rankingScore: 0 },
    { date: '2026-07-01', competitionId: 'c2', discipline: 'Grovfelt', class: 'Å',
      score: 91, rankingScore: null }
];
assert.strictEqual(StandplassPersonModal.hasChartDot(chartPts, 'score', chartPts[0]), true,
    'two plotted points render dots — the entry gets one');
assert.strictEqual(StandplassPersonModal.hasChartDot(chartPts, 'score',
    { date: '2026-08-01', competitionId: 'c3', discipline: 'Grovfelt', class: 'Å', score: 88 }),
    false, 'an entry outside the series has no dot');
assert.strictEqual(StandplassPersonModal.hasChartDot(
    [chartPts[0]], 'score', chartPts[0]), false,
    'a single-point chart renders no dots — the row fallback takes over');
assert.strictEqual(StandplassPersonModal.hasChartDot(chartPts, 'rankingScore', chartPts[1]),
    false, 'the ranking series excludes rankless rows — no dot on that chart');

// ── branch switcher (owner ruling 2026-11-23: Alle/Felt/Bane, not ────
// per-row tags — scales with future branches; rows stay untagged)

var branchMerits = [
    { year: 2026, scope: 'km', ovelse: 'Felt Fin', klasse: 'U', region: 'Buskerud',
      medal: 'Gull', compId: 'c1', compTitle: 'KM felt 2026', team: null, branch: 'felt' },
    { year: 2026, scope: 'km', ovelse: '25m Grovpistol', klasse: 'Å', region: 'Hordaland',
      medal: 'Sølv', compId: 'c2', compTitle: 'KM bane 2026', team: null, branch: 'bane' },
    { year: 2025, scope: 'km', ovelse: 'Felt Grov', klasse: 'Lag Å', region: 'Vestlandet',
      medal: 'Gull', compId: 'c3', compTitle: 'KM felt 2025 lag', team: 'Tysnes SSK 1', branch: 'felt' }
];

var branchBody = StandplassPersonModal.renderMeritterBody(branchMerits, { compLinks: false });
var toggleAt = branchBody.indexOf('person-meritt-branch-toggle');
assert.ok(toggleAt !== -1, 'mixed-branch merits render the switcher');
var toggleHtml = branchBody.slice(toggleAt, branchBody.indexOf('</div>', toggleAt));
assert.deepStrictEqual(
    (toggleHtml.match(/data-branch="([^"]*)"/g) || []).map(function (s) { return s.slice(13, -1); }),
    ['', 'felt', 'bane'],
    'Alle first, then the present branches in fixed order');
assert.ok(toggleHtml.indexOf('data-branch="" aria-pressed="true"') !== -1,
    'Alle is the active default');
assert.ok(branchBody.indexOf('25m Grovpistol') !== -1 && branchBody.indexOf('medal--silver') !== -1,
    'Alle shows every branch');

var feltBody = StandplassPersonModal.renderMeritterBody(branchMerits, { branch: 'felt' });
assert.ok(feltBody.indexOf('25m Grovpistol') === -1, 'a branch filter drops the other branch\'s rows');
assert.ok(feltBody.indexOf('Felt Grov') !== -1, 'the branch\'s own rows stay');
assert.ok(feltBody.indexOf('medal--silver') === -1,
    'chips recompute from the filtered merits — the bane sølv is gone');
assert.ok(feltBody.indexOf('data-branch="felt" aria-pressed="true"') !== -1,
    'the active branch button is marked');
assert.ok(feltBody.indexOf('data-branch="" aria-pressed="false"') !== -1,
    'Alle is no longer active under a branch filter');

assert.ok(StandplassPersonModal.renderMeritterBody(
    branchMerits.filter(function (m) { return m.branch === 'felt'; }), {}
).indexOf('person-meritt-branch-toggle') === -1,
    'single-branch merits render no switcher — nothing to filter');

// The shared branch filter can point at a branch this person has
// nothing in on this tab (carried from the other tab's switcher, or
// a stale p_branch deep link); a filter that matches nothing falls
// back to unfiltered — never a blank, switcher-less panel.
var meritFallback = StandplassPersonModal.renderMeritterBody(
    branchMerits.filter(function (m) { return m.branch === 'bane'; }),
    { branch: 'felt' });
assert.ok(meritFallback.indexOf('25m Grovpistol') !== -1,
    'a felt filter on bane-only merits still shows the bane rows');
assert.ok(meritFallback.indexOf('person-meritt-chips"></div>') === -1,
    'never a bare empty chips div');

// --- Skammekroken: collectStatusEntries ----------------------------------

var utfallLoaded = [
    { year: 2024, branch: 'bane',
      index: { year: 2024,
          comps: { b1: { title: 'Baneskyting 2024', date: '2024-06-01',
                         resultFileUrl: 'https://example.com/b1.pdf' } },
          persons: { p1: [
              { compId: 'b1', ovelse: '25m Fin', klasse: 'A',
                status: 'DNS' } ] } } },
    { year: 2025, branch: 'felt',
      index: { year: 2025,
          comps: { f1: { title: 'Feltskyting 2025', date: '2025-08-16' },
                   f2: { title: 'KM 2025', date: '2025-06-01' } },
          persons: { p1: [
              { compId: 'f1', ovelse: 'KM: Felt Fin', klasse: 'A',
                status: 'DSQ' },
              { compId: 'f2', ovelse: 'Felt Grov', status: 'DNF',
                lag: true, team: 'K1' } ] } } },
    { year: 2023, branch: 'felt', index: null }  // failed fetch → absent
];

var collected = StandplassPersonModal.collectStatusEntries(utfallLoaded, 'p1');
assert.strictEqual(collected.length, 3, 'both years carry entries');
assert.strictEqual(collected[0].year, 2025, 'newest year first');
assert.strictEqual(collected[0].compId, 'f1', 'date desc within the year');
assert.deepStrictEqual(collected[0],
    { year: 2025, branch: 'felt', compId: 'f1', date: '2025-08-16',
      title: 'Feltskyting 2025', resultFileUrl: null,
      ovelse: 'KM: Felt Fin', klasse: 'A', status: 'DSQ',
      lag: false, team: null });
assert.deepStrictEqual(collected[2],
    { year: 2024, branch: 'bane', compId: 'b1', date: '2024-06-01',
      title: 'Baneskyting 2024',
      resultFileUrl: 'https://example.com/b1.pdf',
      ovelse: '25m Fin', klasse: 'A', status: 'DNS',
      lag: false, team: null });
assert.deepStrictEqual(
    StandplassPersonModal.collectStatusEntries(utfallLoaded, 'p2'), [],
    'a person with no statuses collects nothing');

// --- collectStatusEntries: merged-account ID sets -----------------------
// Old utfall entries live under the pre-merge personId — an ID set
// (old + canonical) collects both eras' statuses as one history.
var utfallLoadedOld = [
    { year: 2023, branch: 'felt',
      index: { year: 2023,
          comps: { f0: { title: 'Feltskyting 2023', date: '2023-08-19' } },
          persons: { 'p1-old': [
              { compId: 'f0', ovelse: 'Felt Grov', klasse: 'A',
                status: 'DNF' } ] } } }
];
var collectedSet = StandplassPersonModal.collectStatusEntries(
    utfallLoadedOld.concat(utfallLoaded), ['p1', 'p1-old']);
assert.strictEqual(collectedSet.length, 4,
    'the ID set collects the old-id year plus the canonical-id years');
assert.strictEqual(collectedSet[3].year, 2023,
    'the old-id entry sorts as the oldest year');
assert.strictEqual(collectedSet[3].compId, 'f0');
assert.deepStrictEqual(
    StandplassPersonModal.collectStatusEntries(utfallLoaded, ['p2', 'p3']), [],
    'an ID set of statusless persons collects nothing');

// --- Skammekroken: renderSkammekrokenBody ---------------------------------

assert.strictEqual(StandplassPersonModal.renderSkammekrokenBody([]),
    '<p class="ranking-status-msg">Ingen registrerte utfall.</p>');

var skamBody = StandplassPersonModal.renderSkammekrokenBody(collected,
    { compLinks: true });
assert.ok(skamBody.indexOf('DNS<span class="person-utfall-count">1</span>') !== -1
    && skamBody.indexOf('DSQ<span class="person-utfall-count">1</span>') !== -1,
    'individual-only chips: status word plus one count badge');
assert.ok(skamBody.indexOf('DNF<span class="person-utfall-count">0</span>Lag<span class="person-utfall-count">1</span>') !== -1,
    'a lag-only status keeps its pill with a zero count badge');
assert.ok(skamBody.indexOf('|') === -1 && skamBody.indexOf('×') === -1,
    'no literal pipe or × separators remain');
assert.ok(skamBody.indexOf('data-kind="DNS"') < skamBody.indexOf('data-kind="DNF"')
    && skamBody.indexOf('data-kind="DNF"') < skamBody.indexOf('data-kind="DSQ"'),
    'chips render in fixed DNS → DNF → DSQ order');
assert.ok(StandplassPersonModal.renderSkammekrokenBody(
    collected.filter(function (s) { return s.compId === 'f1'; }),
    { compLinks: true }).indexOf('data-comp-file') === -1,
    'no resultFileUrl → no data-comp-file attribute');
assert.ok(skamBody.indexOf('resultfile-status">DNS</span>') !== -1,
    'row badges show the raw abbreviation, the resultfile-modal idiom');
assert.ok(skamBody.indexOf('person-utfall-legend') !== -1,
    'the body carries the legend line');
assert.ok(skamBody.indexOf('DNS = Did Not Start (startet aldri runden)') !== -1
    && skamBody.indexOf('DNF = Did Not Finish (fullførte ikke runden)') !== -1
    && skamBody.indexOf('DSQ = Disqualified (diskvalifisert)') !== -1,
    'the legend expands each abbreviation with a Norwegian gloss');
assert.ok(skamBody.indexOf('Ikke startet') === -1,
    'no verbose Norwegian status titles');
assert.ok(skamBody.indexOf('2025') !== -1
    && skamBody.indexOf('2024') !== -1, 'per-year headings');
assert.ok(skamBody.indexOf('person-utfall-comp') !== -1,
    'comp links render as buttons under compLinks');
assert.ok(skamBody.indexOf('data-comp-id="f1"') !== -1
    && skamBody.indexOf('data-comp-year="2025"') !== -1
    && skamBody.indexOf('data-comp-branch="felt"') !== -1,
    'the comp button carries its deep-link attrs');
assert.ok(skamBody.indexOf('data-comp-file="https://example.com/b1.pdf"') !== -1,
    'the comp button carries the result file url when present');
assert.ok(skamBody.indexOf('lag: K1') !== -1,
    'team rows carry the lag sub-line');
assert.ok(skamBody.indexOf('person-meritt-branch-toggle') !== -1,
    'entries in both branches render the switcher');

var skamPlain = StandplassPersonModal.renderSkammekrokenBody(collected, {});
assert.ok(skamPlain.indexOf('stevner-person-btn') === -1,
    'no compLinks → plain comp spans');
assert.ok(skamPlain.indexOf('<span class="person-utfall-comp">') !== -1,
    'comp titles render as spans without compLinks');
assert.ok(skamPlain.indexOf('person-utfall-team') !== -1);

var skamFelt = StandplassPersonModal.renderSkammekrokenBody(collected,
    { branch: 'felt' });
assert.ok(skamFelt.indexOf('Baneskyting 2024') === -1,
    'the branch filter drops the other branch\'s rows');

var skamFallback = StandplassPersonModal.renderSkammekrokenBody(
    collected.filter(function (s) { return s.branch === 'bane'; }),
    { branch: 'felt' });
assert.ok(skamFallback.indexOf('Baneskyting 2024') !== -1,
    'a felt filter on bane-only statuses still shows the bane rows');
assert.ok(skamFallback.indexOf('person-meritt-chips"></div>') === -1,
    'never a bare empty chips div');

// One physical start, two classifications: an individual DSQ and
// the lag DSQ on the same øvelse (Sonja Lillesand at NM Magnumfelt
// 2026, found in owner QA) — one pill, both counts inline, never a
// summed number.
var doubleDSQ = [
    { year: 2026, branch: 'felt', compId: 'nm-mag', date: '2026-07-28',
      title: 'NM Magnumfelt 2026', resultFileUrl: null,
      ovelse: 'Felt Magnum-1', klasse: 'Å', status: 'DSQ',
      lag: false, team: null },
    { year: 2026, branch: 'felt', compId: 'nm-mag', date: '2026-07-28',
      title: 'NM Magnumfelt 2026', resultFileUrl: null,
      ovelse: 'Lag: Felt Magnum-1', klasse: 'Å', status: 'DSQ',
      lag: true, team: 'Trondhjems PK 1' }
];
var doubleBody = StandplassPersonModal.renderSkammekrokenBody(doubleDSQ, {});
assert.ok(doubleBody.indexOf('DSQ<span class="person-utfall-count">1</span>Lag<span class="person-utfall-count">1</span>') !== -1,
    'one pill: both counts as sub-pills, lag segment only when present');
assert.strictEqual(doubleBody.split('person-meritt-chip"').length - 1, 1,
    'one chip per status definition');
assert.ok(doubleBody.indexOf('person-utfall-count">2<') === -1,
    'never a summed count');

var hostileSkam = StandplassPersonModal.renderSkammekrokenBody([{
    year: 2025, branch: 'felt', compId: '<x>', date: '2025-01-01',
    title: '<script>', resultFileUrl: null, ovelse: '<img>',
    klasse: '<b>', status: 'DNS', lag: false, team: '<t>'
}], { compLinks: true });
assert.ok(hostileSkam.indexOf('<script>') === -1
    && hostileSkam.indexOf('<img>') === -1
    && hostileSkam.indexOf('<b>') === -1
    && hostileSkam.indexOf('<t>') === -1,
    'skammekroken rows escape their input');

// --- p_tab=skammekroken round-trip -----------------------------------------

assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?p_tab=skammekroken&p_branch=felt').tab,
    'skammekroken');
assert.strictEqual(
    StandplassPersonModal.buildPersonFilterParams(
        { selectedYears: [2026], activeYear: 2026, types: [], discs: [],
          classes: [], metric: null, defaultMetric: null,
          tab: 'skammekroken', branch: 'felt' }).p_tab,
    'skammekroken');
assert.strictEqual(
    StandplassPersonModal.buildPersonFilterParams(
        { selectedYears: [2026], activeYear: 2026, types: [], discs: [],
          classes: [], metric: null, defaultMetric: null,
          tab: 'bogus', branch: null }).p_tab,
    null);

// --- Sammendrag tab: p_tab round-trip --------------------------------------
// The Sammendrag tab deep-links exactly like Meritter/Skammekroken:
// p_tab parses 'sammendrag', unknown (and default) values still parse
// as Resultater, and the sync writes the param only on the tab itself.
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=sammendrag').tab,
    'sammendrag', 'p_tab=sammendrag parses like the meritter deep link');
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=Sammendrag').tab,
    null, 'the tab value is matched exactly, like the existing tabs');
assert.strictEqual(
    StandplassPersonModal.parsePersonFilterParams('?person=42&p_tab=resultater').tab,
    null, 'the default tab never carries a param');
assert.strictEqual(
    StandplassPersonModal.buildPersonFilterParams(
        { selectedYears: [2026], activeYear: 2026, types: [], discs: [],
          classes: [], metric: null, defaultMetric: null,
          tab: 'sammendrag' }).p_tab,
    'sammendrag', 'the sammendrag tab serializes to p_tab=sammendrag');

// --- Sammendrag tab: renderSammendragBody ----------------------------------
// The tab renders the persons-artifact entry through the shared summary
// builder; a missing entry (person not in the artifact, or a failed
// fetch) renders the honest not-available message — the other tabs
// stay untouched and usable.
global.StandplassClubSummary = require('../../public/js/club-summary.js');
var summaryEntry = {
    w12: { starter: 9, seiere: 4 }, tot: { starter: 25, seiere: 7 },
    pb: { '25m finpistol': { score: 577, aar: 2024 } },
    kf: { 'Finfelt': { klasse: 'A', sesong: 2026 } },
    klubber: ['Tysnes SSK', 'Gamleklubben'],
    utfall: { dns: 1, dnf: 0, dsq: 0 },
    medaljer: { gull: { nm: 1, km: 0, dm: 0 },
                solv: { nm: 0, km: 0, dm: 0 },
                bronse: { nm: 0, km: 0, dm: 0 } }
};
var summaryBody = StandplassPersonModal.renderSammendragBody(summaryEntry);
assert.ok(summaryBody.indexOf('data-person-summary') !== -1,
    'the entry renders through StandplassClubSummary.personSummaryMarkup');
assert.ok(summaryBody.indexOf('Finfelt: A') !== -1
    && summaryBody.indexOf('25m finpistol: 577 (2024)') !== -1
    && summaryBody.indexOf('Tidligere klubber: Gamleklubben') !== -1
    && summaryBody.indexOf('DNS 1') !== -1,
    'the artifact entry\'s own values reach the panel');
assert.strictEqual(
    StandplassPersonModal.renderSammendragBody(null),
    '<p class="ranking-status-msg">Sammendrag er ikke tilgjengelig for denne skytteren ennå</p>',
    'a missing entry renders the not-available message');
assert.strictEqual(
    StandplassPersonModal.renderSammendragBody(undefined),
    '<p class="ranking-status-msg">Sammendrag er ikke tilgjengelig for denne skytteren ennå</p>',
    'an absent entry renders the not-available message');

// --- Sammendrag tab: fetchPersonSummaryArtifact ----------------------------
// The persons artifact fetch: a module-level cached promise per origin
// (the fetchClubSummaryArtifact pattern) — one fetch per page load,
// rejections cached too, and the no-op catch keeps the rejected
// promise nobody observes yet from surfacing as an unhandled
// rejection. The URL is (origin || '') + the site-relative artifact
// path, so site pages pass '' and the embed its absolute base.
var summaryFetchUrls = [];
function summaryFetchImpl(url) {
    summaryFetchUrls.push(url);
    if (url.indexOf('bad-origin') !== -1) { return Promise.reject(new Error('offline')); }
    return Promise.resolve({ ok: true, json: function () { return Promise.resolve({ personer: {} }); } });
}
var summaryA = StandplassPersonModal.fetchPersonSummaryArtifact('', summaryFetchImpl);
var summaryB = StandplassPersonModal.fetchPersonSummaryArtifact('', summaryFetchImpl);
assert.strictEqual(summaryA, summaryB, 'the same origin reuses the cached promise');
assert.strictEqual(summaryFetchUrls.length, 1,
    'one fetch per origin per page load — repeat opens never refetch');
assert.strictEqual(summaryFetchUrls[0], '/data/sammendrag/personer.json',
    'the site-relative default origin fetches the site-relative artifact path');
var summaryC = StandplassPersonModal.fetchPersonSummaryArtifact('https://standplass.com', summaryFetchImpl);
assert.strictEqual(summaryFetchUrls[1], 'https://standplass.com/data/sammendrag/personer.json',
    'an absolute origin prefixes the artifact path');
var summaryBad = StandplassPersonModal.fetchPersonSummaryArtifact('https://bad-origin.example', summaryFetchImpl);
var summaryBadAgain = StandplassPersonModal.fetchPersonSummaryArtifact('https://bad-origin.example', summaryFetchImpl);
assert.strictEqual(summaryBad, summaryBadAgain, 'rejections cache too');
assert.strictEqual(summaryFetchUrls.length, 3, 'the rejected fetch is not retried');
summaryBad.catch(function () { });

// ── Sammendrag tab wiring (source-scan pins) ─────────────────────────────
// DOM wiring is verified by its source text (the embed.js precedent):
// the tab button renders FIRST in the modal's tab row, the panel and
// its switcher exist, the deep link switches to it, the controller
// threads the artifact origin like aliasesOrigin (site-relative
// default), and stevner-page.js derives it from its own origins.
var pmSrc = fs.readFileSync(path.resolve(__dirname, '../../public/js/person-modal.js'), 'utf8');
assert.ok(pmSrc.indexOf("'/data/sammendrag/personer.json'") !== -1,
    'the module fetches the persons artifact at its site-relative path');
assert.ok(pmSrc.indexOf('Sammendrag er ikke tilgjengelig for denne skytteren ennå') !== -1,
    'the not-in-artifact message string exists');
assert.ok(pmSrc.indexOf('.catch(function () { });') !== -1,
    'the cached promise carries the no-op catch (unobserved rejections stay un surfacing)');

var ctrlSrcSammendrag = fs.readFileSync(
    path.resolve(__dirname, '../../public/js/person-modal-controller.js'), 'utf8');
var tabsAt = ctrlSrcSammendrag.indexOf('function personModalTabsMarkup');
var tabsEnd = ctrlSrcSammendrag.indexOf('function personModalBodyMarkup');
assert.ok(tabsAt !== -1 && tabsEnd !== -1, 'the tab row markup builder exists');
var tabsSrc = ctrlSrcSammendrag.slice(tabsAt, tabsEnd);
assert.ok(tabsSrc.indexOf('data-person-tab="sammendrag"') !== -1
    && tabsSrc.indexOf('data-person-tab="sammendrag"') < tabsSrc.indexOf('data-person-tab="resultater"'),
    'Sammendrag is the first tab button in the row, before Resultater');
assert.ok(ctrlSrcSammendrag.indexOf("'-person-tab-sammendrag'") !== -1
    && ctrlSrcSammendrag.indexOf('-person-tab-sammendrag" hidden') !== -1,
    'the sammendrag panel exists and starts hidden');
assert.ok(ctrlSrcSammendrag.indexOf("sammendragPanel.hidden = tab !== 'sammendrag'") !== -1,
    'switchTab shows the sammendrag panel only on its own tab');
assert.ok(ctrlSrcSammendrag.indexOf("if (personTab === 'sammendrag') { switchTab('sammendrag'); }") !== -1,
    'a p_tab=sammendrag deep link switches the tab on open');
assert.ok(ctrlSrcSammendrag.indexOf("cfg.sammendragOrigin || ''") !== -1,
    'the controller threads the artifact origin with the site-relative default');
assert.ok(ctrlSrcSammendrag.indexOf('StandplassPersonModal.fetchPersonSummaryArtifact(') !== -1,
    'the panel renders through the module\'s cached-promise fetch helper');

var stevnerSrc = fs.readFileSync(path.resolve(__dirname, '../../public/js/stevner-page.js'), 'utf8');
assert.ok(stevnerSrc.indexOf("sammendragOrigin: mestereOrigin.replace(/\\/data$/, '')") !== -1,
    'stevner-page passes the artifact origin, derived like aliasesOrigin');

// The Sammendrag panel's styles (review finding: the tab must not ship
// unstyled) — the club-summary card grammar on the modal's column,
// covering every class personSummaryMarkup emits.
var sammendragCss = fs.readFileSync(path.resolve(__dirname, '../../public/styles.css'), 'utf8');
['.person-summary ',
 '.person-summary-cards',
 '.person-summary-card ',
 '.person-summary-card-label',
 '.person-summary-card-value',
 '.person-summary-card-window',
 '.person-summary-card-sub',
 '.person-summary-medals',
 '.person-summary-medal-boxes',
 '.person-summary-medal-box--gull',
 '.person-summary-medal-box-value',
 '.person-summary-section',
 '.person-summary-section-title',
 '.person-summary-levels-list',
 '.person-summary-level ',
 '.person-summary-utfall',
 '.person-summary-club ',
 '.person-summary-footnote'].forEach(function (sel) {
    assert.ok(sammendragCss.indexOf(sel) !== -1,
        'styles.css styles the Sammendrag panel (' + sel.trim() + ')');
});

// --- controller wiring: the alias resolver warms at create ----------------
// ensureAliasResolver memoizes the alias-file fetch lazily, so the
// first person click used to pay the round trip. Source pin: create()
// now calls it eagerly (right after ensureModalEl), and open() still
// resolves through the same promise — the bare call is the warm, the
// .then() chain is the per-open resolve.
var fs = require('fs');
var ctrlSrc = fs.readFileSync(__dirname + '/../../public/js/person-modal-controller.js', 'utf8');
var createWarmIdx = ctrlSrc.indexOf('ensureModalEl();');
assert.ok(createWarmIdx >= 0, 'create() sets up its modal element');
var warmIdx = ctrlSrc.indexOf('ensureAliasResolver();', createWarmIdx);
assert.ok(warmIdx >= 0 && warmIdx < ctrlSrc.indexOf('function open('),
    'create() warms the alias resolver (memoized fetch starts at controller create, not first person click)');
assert.ok(ctrlSrc.indexOf('ensureAliasResolver().then(') >= 0,
    'open() still resolves through the warmed resolver promise');

console.log('person-modal.test.js: all assertions passed');
