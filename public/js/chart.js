// public/js/chart.js
//
// Shared multi-series line chart for standplass.com: one SVG with
// multiple lines (e.g. felt vs bane), value labels that split above/below
// their dots, and the line-swatches legend. Extracted from
// club-stats-page.js (the ranking-band.js / data-table.js precedent) so
// embeddable views can render it too — the markup is identical, moved
// verbatim.
//
// File pattern: mode-resolve.js — a pure global-IIFE with a Node require
// guard, no dependencies, loaded before its consumers.
var StandplassChart = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // Multi-series line chart: one SVG with multiple lines (e.g. felt vs bane).
    // series: [{ label, color, points: [{ year, value }] }]
    // title: chart title for aria-label
    // yLabel: label for the Y axis (e.g. "Skyttere" or "Starter")
    // Returns a <p> message if fewer than 2 data points across all series.
    function renderMultiSeriesChart(series, opts) {
        opts = opts || {};
        var title = opts.title || 'Aktivitet';

        // Collect all years and all values across series
        var yearSet = {};
        var maxVal = 0;
        var minVal = Infinity;
        series.forEach(function (s) {
            (s.points || []).forEach(function (p) {
                if (p.year != null) { yearSet[p.year] = true; }
                if (p.value != null) {
                    if (p.value > maxVal) { maxVal = p.value; }
                    if (p.value < minVal) { minVal = p.value; }
                }
            });
        });
        var years = Object.keys(yearSet).map(Number).sort(function (a, b) { return a - b; });

        if (years.length < 2) {
            return '<p class="ranking-status-msg">Ikke nok data for graf.</p>';
        }

        var W = 400, H = 160, PL = 44, PR = 12, PT = 22, PB = 28;
        // yClamp: base the axis on the data range (min-2 .. max+2) instead
        // of 0..max — for age-style values where a zero baseline wastes the
        // plot. Flat data (maxVal == minVal) must not divide by zero.
        var yMin = 0;
        var range = maxVal || 1;
        if (opts.yClamp) {
            yMin = Math.floor((minVal === Infinity ? 0 : minVal) - 2);
            range = (Math.ceil(maxVal + 2) - yMin) || 1;
        }

        function xPos(i) {
            if (years.length === 1) { return (PL + (W - PR)) / 2; }
            // Half-step inset: first/last points sit half an x-step inside
            // the plot area so labels above them clear the axis lines.
            var step = (W - PL - PR) / years.length;
            return PL + step * (i + 0.5);
        }
        function yPos(v) { return PT + (1 - (v - yMin) / range) * (H - PT - PB); }

        // Build all dots across all series, grouped by year for collision detection
        var allDots = [];
        series.forEach(function (s, si) {
            var valid = (s.points || []).filter(function (p) { return p.value != null; });
            valid.forEach(function (p) {
                var yi = years.indexOf(p.year);
                if (yi < 0) { return; }
                allDots.push({
                    x: xPos(yi), y: yPos(p.value), yi: yi,
                    value: p.value, year: p.year,
                    color: s.color, label: s.label, seriesIdx: si
                });
            });
        });

        // Build polylines and dots per series
        var lines = series.map(function (s) {
            var valid = (s.points || []).filter(function (p) { return p.value != null; });
            var indexed = valid.map(function (p) {
                var yi = years.indexOf(p.year);
                return { yi: yi, value: p.value };
            }).filter(function (p) { return p.yi >= 0; });
            if (indexed.length < 2) { return ''; }

            var polyPts = indexed.map(function (p) {
                return xPos(p.yi).toFixed(1) + ',' + yPos(p.value).toFixed(1);
            }).join(' ');
            var dots = indexed.map(function (p) {
                var x = xPos(p.yi).toFixed(1);
                var y = yPos(p.value).toFixed(1);
                return '<circle class="club-chart-dot" tabindex="0"'
                    + ' aria-label="' + esc(String(years[p.yi]) + ': ' + p.value + ' ' + s.label) + '"'
                    + ' cx="' + x + '" cy="' + y + '" r="2.5" fill="' + s.color + '"/>';
            }).join('');
            return '<polyline points="' + esc(polyPts) + '" fill="none" stroke="' + s.color + '" stroke-width="1.25" stroke-linejoin="round"'
                + (s.dash ? ' stroke-dasharray="4 3"' : '') + '/>'
                + dots;
        }).join('');

        // Value labels: the upper series labels ABOVE its dots, the lower
        // series BELOW its dots — close pairs split instead of stacking.
        // At a same-point collision the series that is mostly above
        // (higher mean value) wins the above slot.
        var fmtVal = opts.valueFormat || function (v) { return String(v); };
        var seriesMean = series.map(function (s) {
            var vals = (s.points || []).filter(function (p) { return p.value != null; });
            if (!vals.length) { return -Infinity; }
            return vals.reduce(function (a, p) { return a + p.value; }, 0) / vals.length;
        });
        var byYear = {};
        allDots.forEach(function (d) {
            if (!byYear[d.yi]) { byYear[d.yi] = []; }
            byYear[d.yi].push(d);
        });

        var labels = '';
        Object.keys(byYear).forEach(function (yi) {
            var group = byYear[yi].slice().sort(function (a, b) {
                if (Math.abs(a.y - b.y) > 3) { return a.y - b.y; }
                return (seriesMean[b.seriesIdx] || 0) - (seriesMean[a.seriesIdx] || 0);
            });
            var lastBelowY = Infinity;
            // Baseline of the lowest label placed ABOVE its dot in this
            // group — the stack anchor a flipped label must clear.
            var lastAboveLabelY = -Infinity;
            // Placements collect first (d + label y + above flag), the
            // group's text emits after — a later flip may need to LIFT
            // labels already placed above (below).
            var placed = [];
            group.forEach(function (d, i) {
                var labelY;
                var above = false;
                if (i === 0) {
                    labelY = d.y - 8;
                    above = true;
                } else {
                    labelY = d.y + 13;
                    if (lastBelowY !== Infinity && labelY < lastBelowY + 10) { labelY = lastBelowY + 10; }
                    // A dot near the axis would put its below-label on
                    // the year ticks (~12px below the plot
                    // bottom) — never lower than 2px above the axis.
                    labelY = Math.min(labelY, H - PB - 2);
                    // …but a dot at that clamp line leaves the clamped
                    // label on the dot itself (an 8px-font label needs
                    // ~11px of clearance below its dot). When below
                    // can't fit, the label flips above its dot —
                    // stacked at least 10px under any above-label the
                    // group already placed (the below-cascade's
                    // spacing) yet never closer than 6px to its own
                    // dot.
                    if (labelY - d.y < 11) {
                        labelY = Math.max(d.y - 8, lastAboveLabelY + 10);
                        if (labelY > d.y - 6) {
                            // Near-coincident pair: the 10px stack and
                            // the 6px dot-clearance cannot BOTH fit —
                            // lift the group's above-labels instead of
                            // printing this label on top of the last
                            // one. The lift is bounded (the dots are
                            // <8px apart, so <8px up), a lifted label
                            // stays above its own dot, and the flipped
                            // one keeps its clearance: both labels end
                            // stacked ≥10px apart with room to spare
                            // above a cluster that hugs the axis.
                            var lift = labelY - (d.y - 6);
                            placed.forEach(function (p) {
                                if (p.above) { p.y = Math.max(p.y - lift, PT); }
                            });
                            lastAboveLabelY = -Infinity;
                            placed.forEach(function (p) {
                                if (p.above) { lastAboveLabelY = Math.max(lastAboveLabelY, p.y); }
                            });
                            labelY = d.y - 6;
                        }
                        above = true;
                    }
                }
                if (above) {
                    lastAboveLabelY = Math.max(lastAboveLabelY, labelY);
                } else {
                    lastBelowY = labelY;
                }
                placed.push({ d: d, y: labelY, above: above });
            });
            placed.forEach(function (p) {
                labels += '<text x="' + p.d.x.toFixed(1) + '" y="' + p.y.toFixed(1)
                    + '" text-anchor="middle" font-size="8" font-weight="400" fill="' + p.d.color + '">'
                    + esc(fmtVal(p.d.value)) + '</text>';
            });
        });

        // Y-axis labels
        var yTop = opts.yClamp ? String(Math.round(yMin + range)) : String(Math.round(maxVal));
        var yMid = opts.yClamp ? String(Math.round(yMin + range / 2)) : String(Math.round(maxVal / 2));
        var yBot = opts.yClamp ? String(Math.round(yMin)) : '0';
        var yLabels =
              '<text x="' + (PL - 6) + '" y="' + (PT + 4) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yTop) + '</text>'
            + '<text x="' + (PL - 6) + '" y="' + (((PT + (H - PB)) / 2) + 3).toFixed(1) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yMid) + '</text>'
            + '<text x="' + (PL - 6) + '" y="' + (H - PB) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yBot) + '</text>';

        // X-axis labels (years)
        var xTicks = years.map(function (yr, i) {
            if (years.length > 6 && i % 2 !== 0) { return ''; }
            var px = xPos(i).toFixed(1);
            return '<text x="' + px + '" y="' + (H - PB + 12) + '" text-anchor="middle" font-size="8" fill="var(--text-muted)">' + esc(String(yr)) + '</text>';
        }).join('');

        // Legend
        var legend = '<div class="chart-legend">'
            + series.map(function (s) {
                return '<span class="chart-legend-item"><span class="chart-legend-swatch'
                    + (s.dash ? ' chart-legend-swatch--dashed' : '') + '" style="background:' + s.color + ';color:' + s.color + '"></span>' + esc(s.label) + '</span>';
            }).join('')
            + '</div>';

        var svg = '<div class="club-chart-wrap">'
            + '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="' + esc(title) + '" style="display:block;overflow:visible;">'
            + '<line x1="' + PL + '" y1="' + PT + '" x2="' + PL + '" y2="' + (H - PB) + '" stroke="var(--border)" stroke-width="1"/>'
            + '<line x1="' + PL + '" y1="' + (H - PB) + '" x2="' + (W - PR) + '" y2="' + (H - PB) + '" stroke="var(--border)" stroke-width="1"/>'
            + lines
            + labels
            + yLabels
            + xTicks
            + '</svg>'
            + legend
            + '</div>';

        return svg;
    }

    return { renderMultiSeriesChart: renderMultiSeriesChart };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassChart;
}
