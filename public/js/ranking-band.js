// public/js/ranking-band.js
//
// Shared result-value coloring: the class-relative ranking bands behind
// the person modal's chart dots, its legend, and the Ranking cells in
// the felt/bane result tables and the modal's results table — plus the
// placement-medal cells (Plass columns) and the signed-delta cells
// (klubbstatistikk). One source so the presentations can never drift.
//
// The ranking model (owner-confirmed): klasseførende stevner give each
// result a rankingssum (percentage) placing the performance on the
// ladder A >= 97, B >= 85, C/D zone < 85. D is the entry class and
// auto-converts to C after a year, so C and D are ONE zone: a C
// shooter scoring low is still in-zone (never a below-band), and a D
// shooter at C level is in-class (no promotion band below B). The
// band = performance level vs the class the shooter entered:
//
//   A: >=97 in class; 85-97 under (B level); <85 2+ under
//   B: >=97 opprykk (A level); 85-97 in class; <85 under (C/D level)
//   C: >=97 2+ over (A level); 85-97 opprykk (B level); <85 in class
//   D: >=85 2+ over (B level or higher); <85 in class
//
// rankingScore null/0 = no ranking (the chart already excludes 0 via
// chartPoints). Off-ladder classes (age/gender, anything not A-D)
// carry no band; consumers decide their own neutral presentation
// (the chart paints its fallback blue, table cells show no color).
//
// Colors: each band/medal carries BOTH palettes — `color` (chart, for
// dots via person-modal's dotColor) and `text` (the --chart-*-text
// variants, tuned to pass WCAG text contrast on cards; see
// tests/js/chart-text-contrast.test.js).
//
// File pattern: mode-resolve.js — a tiny pure global-IIFE with a
// Node require guard, no dependencies, loaded before its consumers.
var StandplassRankingBand = (function () {
    'use strict';

    // Legend order. Labels are the chart legend's strings verbatim.
    var BANDS = [
        { id: 'twoAbove',  color: 'var(--chart-purple)',     text: 'var(--chart-purple-text)',     label: '2+ klasser over' },
        { id: 'promotion', color: 'var(--chart-green)',      text: 'var(--chart-green-text)',      label: 'Opprykksgrense nådd' },
        { id: 'inClass',   color: 'var(--chart-blue)',       text: 'var(--chart-blue-text)',       label: 'I klassen' },
        { id: 'below',     color: 'var(--chart-red)',        text: 'var(--chart-red-text)',        label: 'Under klassen' },
        { id: 'twoBelow',  color: 'var(--chart-orange)',     text: 'var(--chart-orange-text)',     label: '2+ klasser under' }
    ];
    var BY_ID = {};
    BANDS.forEach(function (b) { BY_ID[b.id] = b; });

    function bandFor(cls, rankingScore) {
        if (rankingScore == null) { return null; }
        var v = Number(rankingScore);
        if (!isFinite(v) || v === 0) { return null; }
        cls = String(cls || '');
        if (cls === 'A') { return v >= 97 ? BY_ID.inClass : v >= 85 ? BY_ID.below : BY_ID.twoBelow; }
        if (cls === 'B') { return v >= 97 ? BY_ID.promotion : v >= 85 ? BY_ID.inClass : BY_ID.below; }
        if (cls === 'C') { return v >= 97 ? BY_ID.twoAbove : v >= 85 ? BY_ID.promotion : BY_ID.inClass; }
        if (cls === 'D') { return v >= 85 ? BY_ID.twoAbove : BY_ID.inClass; }
        return null;
    }

    // The shared table cell for a Ranking column (raw HTML — consumers
    // must set the column's raw flag): the value itself carries the
    // band's TEXT color (contrast-safe variant), with the band label as
    // its title so the color is never the only signal. No escaping
    // needed: the text is Number.toFixed output (digits, dot, minus
    // only) and the color and label are this module's own static
    // strings.
    // A ranking score lives on the 0–100 ladder. The Hurtig u*-class
    // bane listings put the raw score in the rankingScore field
    // (score-scale 500+ values) — anything above the ladder is source
    // garbage, not a ranking: the same source-encoding defense class
    // as the zero rule the chart/activation helpers already make.
    function isGarbageRankingScore(value) {
        return value != null && Number(value) > 100;
    }

    function cellHtml(rankingScore, cls) {
        if (rankingScore == null || isGarbageRankingScore(rankingScore)) { return '–'; }
        var text = Number(rankingScore).toFixed(2);
        var band = bandFor(cls, rankingScore);
        if (!band) { return text; }
        return '<span class="rank-value" style="color:' + band.text
            + '" title="' + band.label + '">' + text + '</span>';
    }

    // The shared table cell for a Plass/# column (raw HTML — set the
    // column's raw flag). Medals are ABSOLUTE: the badge keys on the
    // row's position field (1/2/3), never on the visible set — a
    // filter leaving only a 3rd place visible still shows bronze, the
    // same as the chart's position dots. Badge presentation (the
    // comp-modal-badge pattern) rather than colored text: a
    // 4.5:1-safe text color is too dark and muted to read as a medal
    // in light mode, but a chip tinted with the bright medal hue does.
    // No title attribute: the number itself is the signal.
    function positionCellHtml(position) {
        var n = Number(position);
        if (position == null || isNaN(n)) { return '–'; }
        var cls = n === 1 ? 'medal--gold' : n === 2 ? 'medal--silver' : n === 3 ? 'medal--bronze' : null;
        if (!cls) { return String(position); }
        return '<span class="medal ' + cls + '">' + String(position) + '</span>';
    }

    // The shared table cell for a signed-delta column (raw HTML — set
    // the column's raw flag): positive green, negative red, zero bare
    // and plain. The explicit sign is the accessibility signal; color
    // is reinforcement (colorblind-safe). Same convention as the old
    // formatSignedDelta: positives carry +, zeros render bare,
    // negatives keep their own minus.
    function deltaCellHtml(v) {
        var n = Number(v);
        if (v == null || isNaN(n)) { return v == null ? '–' : String(v); }
        var text = n > 0 ? '+' + n : String(n);
        if (n > 0) { return '<span class="rank-value" style="color:var(--chart-green-text)">' + text + '</span>'; }
        if (n < 0) { return '<span class="rank-value" style="color:var(--chart-red-text)">' + text + '</span>'; }
        return text;
    }

    return { bandFor: bandFor, cellHtml: cellHtml, positionCellHtml: positionCellHtml,
        isGarbageRankingScore: isGarbageRankingScore,
             deltaCellHtml: deltaCellHtml, BANDS: BANDS };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassRankingBand;
}
