'use strict';
var assert = require('node:assert');
var Chart = require('../../public/js/chart.js');

// ── renderMultiSeriesChart ─────────────────────────────────────────────

var multiSeries = [
    { label: 'Felt', color: 'var(--brand-accent)', points: [
        { year: 2021, value: 5 }, { year: 2022, value: 8 }, { year: 2023, value: 12 }
    ]},
    { label: 'Bane', color: 'var(--chart-blue)', points: [
        { year: 2021, value: 3 }, { year: 2022, value: 6 }, { year: 2023, value: 9 }
    ]}
];

var multiSvg = Chart.renderMultiSeriesChart(multiSeries, { title: 'Test chart' });
assert.ok(multiSvg.indexOf('<svg') !== -1, 'multi-series chart contains <svg>');
assert.ok(multiSvg.indexOf('<polyline') !== -1, 'multi-series chart contains <polyline>');
assert.strictEqual((multiSvg.match(/<polyline/g) || []).length, 2, 'two polylines (one per series)');
assert.ok(multiSvg.indexOf('role="img"') !== -1, 'multi-series chart has role="img"');
assert.ok(multiSvg.indexOf('Felt') !== -1, 'legend has Felt');
assert.ok(multiSvg.indexOf('Bane') !== -1, 'legend has Bane');
assert.ok(multiSvg.indexOf('tabindex="0"') !== -1, 'multi-series dots are focusable');

// Plot-area inset: the first point sits half an x-step right of the y-axis
// (W=400, PL=44, PR=12 → step 114.67 → first cx ≈ 101.3), and the last
// point half a step from the right edge.
(function () {
    var circles = multiSvg.match(/<circle[^>]*cx="([0-9.]+)"/g) || [];
    assert.ok(circles.length >= 2, 'multi-series chart has dots');
    var firstCx = Number(/cx="([0-9.]+)"/.exec(circles[0])[1]);
    var lastCx = Number(/cx="([0-9.]+)"/.exec(circles[circles.length - 1])[1]);
    assert.ok(firstCx > 100, 'first dot clears the y-axis (got ' + firstCx + ')');
    assert.ok(lastCx < 389, 'last dot clears the right edge (got ' + lastCx + ')');
})();

// Dashed series + line-swatches legend: series[].dash renders a dashed
// polyline; legend items are line swatches, not round dots.
(function () {
    var dashSeries = [
        { label: 'Gjennomsnitt', color: 'var(--chart-blue)', dash: false, points: [
            { year: 2021, value: 5 }, { year: 2022, value: 8 }, { year: 2023, value: 12 }
        ]},
        { label: 'Median', color: 'var(--chart-blue)', dash: true, points: [
            { year: 2021, value: 4 }, { year: 2022, value: 7 }, { year: 2023, value: 10 }
        ]}
    ];
    var svg = Chart.renderMultiSeriesChart(dashSeries, { title: 'Dash test' });
    var polys = svg.match(/<polyline[^>]*>/g) || [];
    assert.strictEqual(polys.length, 2, 'two polylines');
    assert.ok(polys[0].indexOf('stroke-dasharray') === -1, 'first series is solid');
    assert.ok(polys[1].indexOf('stroke-dasharray="4 3"') !== -1, 'dashed series carries stroke-dasharray="4 3"');
    assert.ok(svg.indexOf('chart-legend-swatch') !== -1, 'legend uses line swatches');
    assert.ok(svg.indexOf('chart-legend-swatch--dashed') !== -1, 'dashed legend swatch marked');
    assert.ok(svg.indexOf('chart-legend-dot') === -1, 'no round legend dots in multi-series charts');
    // Slimmer styling: dot radius 2.5, stroke width 1.25.
    assert.ok(/<circle[^>]*r="2.5"/.test(svg), 'dots are r=2.5');
    assert.ok(/stroke-width="1.25"/.test(svg), 'lines are 1.25 wide');
})();

// yClamp: y-axis bases on the data range (min-2 .. max+2), not 0..max —
// for age-style values where a zero baseline wastes the plot.
(function () {
    var series = [
        { label: 'Snitt', color: 'var(--chart-blue)', points: [
            { year: 2021, value: 44 }, { year: 2022, value: 48 }
        ]}
    ];
    var svg = Chart.renderMultiSeriesChart(series, { title: 'Clamp', yClamp: true });
    assert.ok(svg.indexOf('>42<') !== -1, 'y-axis bottom label is the clamped min (42)');
    assert.ok(svg.indexOf('>50<') !== -1, 'y-axis top label is the clamped max (50)');
    assert.ok(svg.indexOf('>0<') === -1, 'no zero label on a clamped axis');
    assert.ok(svg.indexOf('NaN') === -1, 'no NaN positions');
})();

// yClamp with flat data (all values equal): degenerate range must not
// produce NaN or divide-by-zero — the `range || 1` guard.
(function () {
    var series = [
        { label: 'Flat', color: 'var(--chart-blue)', points: [
            { year: 2021, value: 46 }, { year: 2022, value: 46 }, { year: 2023, value: 46 }
        ]}
    ];
    var svg = Chart.renderMultiSeriesChart(series, { title: 'Flat clamp', yClamp: true });
    assert.ok(svg.indexOf('NaN') === -1, 'flat clamped data renders without NaN');
    assert.ok(/<circle[^>]*cy="[0-9.]+"/.test(svg), 'flat clamped data still renders dots');
})();

// valueFormat: per-dot value labels go through the formatter.
(function () {
    var series = [
        { label: 'Alder', color: 'var(--chart-blue)', points: [
            { year: 2021, value: 47.25 }, { year: 2022, value: 48 }
        ]}
    ];
    var svg = Chart.renderMultiSeriesChart(series, {
        title: 'Fmt', yClamp: true,
        valueFormat: function (v) { return String(Math.round(v * 10) / 10); }
    });
    assert.ok(svg.indexOf('>47.3<') !== -1, 'value label is formatted (47.25 → 47.3)');
})();

// Label placement: the upper series labels ABOVE its dots, the lower
// series BELOW its dots; at a same-point collision the series that is
// mostly above (higher mean value) wins the above slot.
(function () {
    function parse(svg) {
        var dots = [], labels = [];
        (svg.match(/<circle[^>]*class="club-chart-dot"[^>]*>/g) || []).forEach(function (m) {
            dots.push({ x: Number(/cx="([0-9.]+)"/.exec(m)[1]), y: Number(/cy="([0-9.]+)"/.exec(m)[1]),
                       color: /fill="([^"]+)"/.exec(m)[1] });
        });
        (svg.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || []).forEach(function (m) {
            labels.push({ x: Number(/ x="([0-9.]+)"/.exec(m)[1]), y: Number(/ y="([0-9.]+)"/.exec(m)[1]),
                          color: /fill="([^"]+)"/.exec(m)[1] });
        });
        return { dots: dots, labels: labels };
    }
    function labelAt(parsed, x, color) {
        var l = parsed.labels.filter(function (t) { return Math.abs(t.x - x) < 0.05 && t.color === color; })[0];
        assert.ok(l, 'label found at x=' + x + ' for ' + color);
        return l.y;
    }
    function dotAt(parsed, x, color) {
        var d = parsed.dots.filter(function (c) { return Math.abs(c.x - x) < 0.05 && c.color === color; })[0];
        assert.ok(d, 'dot found at x=' + x + ' for ' + color);
        return d.y;
    }

    // Clear separation: Felt always above Bane → Felt labels above dots,
    // Bane labels below dots.
    var svg = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 50 }, { year: 2022, value: 52 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 40 }, { year: 2022, value: 42 }] }
    ], { title: 'Label placement' });
    var p = parse(svg);
    p.dots.forEach(function (d) {
        var ly = labelAt(p, d.x, d.color);
        if (d.color === 'var(--brand-accent)') {
            assert.ok(ly < d.y, 'upper series label sits above its dot (y ' + ly + ' vs ' + d.y + ')');
        } else {
            assert.ok(ly > d.y, 'lower series label sits below its dot (y ' + ly + ' vs ' + d.y + ')');
        }
    });

    // Same-point collision in 2022 (both 50): Felt's mean (52.5) is above
    // Bane's (47.5), so Felt takes the above slot, Bane below.
    var svg2 = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 55 }, { year: 2022, value: 50 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 45 }, { year: 2022, value: 50 }] }
    ], { title: 'Collision' });
    var p2 = parse(svg2);
    var colX = p2.dots[2].x; // 2022 position (second of four dots)
    var feltLy = labelAt(p2, colX, 'var(--brand-accent)');
    var baneLy = labelAt(p2, colX, 'var(--chart-blue)');
    var colY = dotAt(p2, colX, 'var(--brand-accent)');
    assert.ok(feltLy < colY, 'mostly-above series labels above the shared point');
    assert.ok(baneLy > colY, 'other series labels below the shared point');
})();

// Below-dot labels stay clear of the x-axis year ticks: the plot bottom
// is H − PB (132) and the year text sits ~12px lower, so a below-label
// must never pass H − PB − 2 (130) — a dot near the axis would otherwise
// put its label on top of the year text.
(function () {
    var svg = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 20 }, { year: 2022, value: 20 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 1 }, { year: 2022, value: 1 }] }
    ], { title: 'Axis clamp' });
    var belowLabels = [];
    (svg.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || []).forEach(function (m) {
        if (/fill="var\(--chart-blue\)"/.test(m)) {
            belowLabels.push(Number(/ y="([0-9.]+)"/.exec(m)[1]));
        }
    });
    assert.ok(belowLabels.length >= 2, 'lower series labels found');
    var H = 160, PB = 28;
    belowLabels.forEach(function (y) {
        assert.ok(y <= H - PB - 2, 'below-label stays above the axis (y ' + y + ' ≤ ' + (H - PB - 2) + ')');
    });
})();

// A below-label that the axis clamp pulls onto its own dot flips ABOVE the
// dot instead. Real-data shape (a felt-dominant club's Unike skyttere in
// "alle" view): felt ~40, bane ~3 on the 0-based scale puts the bane dots
// ~8px above the axis, and a label clamped to 2px above the axis lands on
// the dot — an 8px-font label needs ≥11px of clearance below its dot.
(function () {
    var svg = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 40 }, { year: 2022, value: 43 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 3 }, { year: 2022, value: 3 }] }
    ], { title: 'Squash' });
    var dots = [], labels = [];
    (svg.match(/<circle[^>]*class="club-chart-dot"[^>]*>/g) || []).forEach(function (m) {
        dots.push({ x: Number(/cx="([0-9.]+)"/.exec(m)[1]), y: Number(/cy="([0-9.]+)"/.exec(m)[1]),
                    color: /fill="([^"]+)"/.exec(m)[1] });
    });
    (svg.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || []).forEach(function (m) {
        labels.push({ x: Number(/ x="([0-9.]+)"/.exec(m)[1]), y: Number(/ y="([0-9.]+)"/.exec(m)[1]),
                     color: /fill="([^"]+)"/.exec(m)[1] });
    });
    dots.forEach(function (d) {
        var l = labels.filter(function (t) { return Math.abs(t.x - d.x) < 0.05 && t.color === d.color; })[0];
        assert.ok(l, 'label found for dot at x=' + d.x + ' (' + d.color + ')');
        var gap = l.y - d.y;
        assert.ok(gap <= -5 || gap >= 11,
            'label clears its dot: ' + gap.toFixed(1) + 'px from dot center (either ≥5 above or ≥11 below)');
    });
    // The flip must not over-trigger: a lower series whose below-label
    // fits (dot well off the axis) keeps it below the dot.
    var svg2 = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 50 }, { year: 2022, value: 52 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 40 }, { year: 2022, value: 42 }] }
    ], { title: 'Squash - fits below' });
    (svg2.match(/<circle[^>]*class="club-chart-dot"[^>]*>/g) || []).forEach(function (m) {
        if (!/fill="var\(--chart-blue\)"/.test(m)) { return; }
        var dx = Number(/cx="([0-9.]+)"/.exec(m)[1]), dy = Number(/cy="([0-9.]+)"/.exec(m)[1]);
        var l2 = (svg2.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || [])
            .filter(function (t) { return /fill="var\(--chart-blue\)"/.test(t) && Math.abs(Number(/ x="([0-9.]+)"/.exec(t)[1]) - dx) < 0.05; })[0];
        assert.ok(l2, 'fitting label found');
        var gap2 = Number(/ y="([0-9.]+)"/.exec(l2)[1]) - dy;
        assert.ok(gap2 >= 11, 'a below-label that fits stays below its dot (' + gap2.toFixed(1) + 'px)');
    });
})();

// The flipped label stacks clear of the group's above-label: a close
// felt/bane pair near the axis (the lower dot's below-label flipped
// above) must keep the two labels ≥10px apart — the same stack spacing
// the below-cascade uses — and ≥6px clear of its own dot, instead of
// crashing into either. Geometry: 2022's felt 13.75 sets the 0-based
// scale; 2021's felt 2.125 / bane 1 puts the dots 9px apart, ~8-10px
// above the axis, so the bane label flips.
(function () {
    function parse(svg) {
        var dots = [], labels = [];
        (svg.match(/<circle[^>]*class="club-chart-dot"[^>]*>/g) || []).forEach(function (m) {
            dots.push({ x: Number(/cx="([0-9.]+)"/.exec(m)[1]), y: Number(/cy="([0-9.]+)"/.exec(m)[1]),
                        color: /fill="([^"]+)"/.exec(m)[1] });
        });
        (svg.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || []).forEach(function (m) {
            labels.push({ x: Number(/ x="([0-9.]+)"/.exec(m)[1]), y: Number(/ y="([0-9.]+)"/.exec(m)[1]),
                         color: /fill="([^"]+)"/.exec(m)[1] });
        });
        return { dots: dots, labels: labels };
    }
    var svg = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 2.125 }, { year: 2022, value: 13.75 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 1 }, { year: 2022, value: 1 }] }
    ], { title: 'Close pair stack' });
    var p = parse(svg);
    // The 2021 group: felt label above the felt dot, bane label flipped.
    var feltDot = p.dots.filter(function (d) { return d.color === 'var(--brand-accent)'; })
        .sort(function (a, b) { return b.y - a.y; })[0]; // lowest felt dot = 2021
    var x = feltDot.x;
    var baneDot = p.dots.filter(function (d) { return Math.abs(d.x - x) < 0.05 && d.color === 'var(--chart-blue)'; })[0];
    var feltLbl = p.labels.filter(function (t) { return Math.abs(t.x - x) < 0.05 && t.color === 'var(--brand-accent)'; })[0];
    var baneLbl = p.labels.filter(function (t) { return Math.abs(t.x - x) < 0.05 && t.color === 'var(--chart-blue)'; })[0];
    assert.ok(feltDot && baneDot && feltLbl && baneLbl, 'both dots and labels found at the close pair');
    assert.ok(baneDot.y - baneLbl.y >= 5.95, 'flipped label stays ≥6px clear of its own dot');
    assert.ok(baneLbl.y >= feltLbl.y + 9.95,
        'flipped label stacks ≥10px below the above-label (' + baneLbl.y.toFixed(1) + ' vs ' + feltLbl.y.toFixed(1) + ')');
})();

// A near-coincident pair (dots < 8px apart) near the axis: the flipped
// label's 10px stack and its 6px dot-clearance cannot both fit between
// the two labels as placed — the group's above-label LIFTS to make
// room, so both constraints hold. Real-data shape: a club whose felt
// line runs to 24 while 2021 sat at felt 2 / bane 3 (dots ~4.6px apart
// near the axis).
(function () {
    function parse(svg) {
        var dots = [], labels = [];
        (svg.match(/<circle[^>]*class="club-chart-dot"[^>]*>/g) || []).forEach(function (m) {
            dots.push({ x: Number(/cx="([0-9.]+)"/.exec(m)[1]), y: Number(/cy="([0-9.]+)"/.exec(m)[1]),
                        color: /fill="([^"]+)"/.exec(m)[1] });
        });
        (svg.match(/<text[^>]*text-anchor="middle"[^>]*>[0-9.]+<\/text>/g) || []).forEach(function (m) {
            labels.push({ x: Number(/ x="([0-9.]+)"/.exec(m)[1]), y: Number(/ y="([0-9.]+)"/.exec(m)[1]),
                         color: /fill="([^"]+)"/.exec(m)[1] });
        });
        return { dots: dots, labels: labels };
    }
    var svg = Chart.renderMultiSeriesChart([
        { label: 'Felt', color: 'var(--brand-accent)', points: [{ year: 2021, value: 2 }, { year: 2022, value: 24 }] },
        { label: 'Bane', color: 'var(--chart-blue)', points: [{ year: 2021, value: 3 }, { year: 2022, value: 3 }] }
    ], { title: 'Near-coincident lift' });
    var p = parse(svg);
    // The 2021 group: bane (3) is the upper dot, felt (2) the lower.
    var x = p.dots.filter(function (d) { return d.color === 'var(--chart-blue)'; })
        .sort(function (a, b) { return a.x - b.x; })[0].x; // leftmost bane dot = 2021
    var baneDot = p.dots.filter(function (d) { return Math.abs(d.x - x) < 0.05 && d.color === 'var(--chart-blue)'; })[0];
    var feltDot = p.dots.filter(function (d) { return Math.abs(d.x - x) < 0.05 && d.color === 'var(--brand-accent)'; })[0];
    var baneLbl = p.labels.filter(function (t) { return Math.abs(t.x - x) < 0.05 && t.color === 'var(--chart-blue)'; })[0];
    var feltLbl = p.labels.filter(function (t) { return Math.abs(t.x - x) < 0.05 && t.color === 'var(--brand-accent)'; })[0];
    assert.ok(baneDot && feltDot && baneLbl && feltLbl, 'both dots and labels found at the near-coincident pair');
    assert.ok(feltDot.y - feltLbl.y >= 5.95, 'flipped label (the lower dot\'s) keeps ≥6px clear of its own dot');
    assert.ok(feltLbl.y - baneLbl.y >= 9.95,
        'labels stack ≥10px apart after the lift (' + feltLbl.y.toFixed(1) + ' vs ' + baneLbl.y.toFixed(1) + ')');
    assert.ok(baneLbl.y < baneDot.y, 'the lifted above-label stays above its own dot');
})();

// Single series with < 2 points → message
var shortSeries = [{ label: 'Felt', color: 'red', points: [{ year: 2025, value: 5 }] }];
assert.ok(Chart.renderMultiSeriesChart(shortSeries).indexOf('Ikke nok data') !== -1, 'short series → message');

// Empty series → message
assert.ok(Chart.renderMultiSeriesChart([]).indexOf('Ikke nok data') !== -1, 'empty series → message');

// ── Source-scan pins: the module extraction wiring ────────────────────
// renderMultiSeriesChart moved to chart.js (the ranking-band.js / data-
// table.js extraction precedent): club-stats-page.js must no longer
// define it and must call it through the StandplassChart global;
// klubbstatistikk.html must load chart.js BEFORE club-stats-page.js (the
// IIFE reads the global at call time, but the script order keeps the
// dependency explicit); embed.js's DEPENDENCY_PATHS must carry chart.js
// so embedded views can use it. All pinned by source text — the DOM
// half can't run under Node (the embed.js precedent).
(function () {
    var fs = require('node:fs');
    var path = require('node:path');
    var src = fs.readFileSync(
        path.resolve(__dirname, '../../public/js/club-stats-page.js'), 'utf8');
    assert.ok(src.indexOf('function renderMultiSeriesChart') === -1,
        'renderMultiSeriesChart is defined in chart.js, not club-stats-page.js');
    assert.ok(src.indexOf('StandplassChart.renderMultiSeriesChart') !== -1,
        'club-stats-page.js calls the chart through the StandplassChart global');
    assert.ok(src.indexOf('renderMultiSeriesChart: renderMultiSeriesChart') === -1,
        'the retired re-export is gone from club-stats-page.js');

    var html = fs.readFileSync(
        path.resolve(__dirname, '../../public/klubbstatistikk.html'), 'utf8');
    var chartIdx = html.indexOf('src="/js/chart.js"');
    var pageIdx = html.indexOf('src="/js/club-stats-page.js"');
    assert.ok(chartIdx !== -1, 'klubbstatistikk.html loads /js/chart.js');
    assert.ok(pageIdx !== -1, 'klubbstatistikk.html loads /js/club-stats-page.js');
    assert.ok(chartIdx < pageIdx, 'chart.js loads before club-stats-page.js');

    var embedSource = fs.readFileSync(
        path.resolve(__dirname, '../../public/embed.js'), 'utf8');
    assert.ok(embedSource.indexOf("'/js/chart.js'") !== -1,
        'embed.js DEPENDENCY_PATHS loads /js/chart.js');
})();

console.log('chart.test.js: all tests passed');
