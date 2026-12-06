// public/js/club-summary.js
//
// Pure markup builders for the club-card summaries (klubbkort): the
// club card (stat cards, medal section, activity chart, most-active
// list, link) and the person summary (cards, level rows, club line),
// built from the precomputed summary artifacts (klubber.json /
// personer.json — the entry shapes are documented on each builder).
// Everything here is a pure string builder: no DOM, no fetch, no
// state — the host page renders and wires the markup (later tasks).
//
// File pattern: mode-resolve.js — a pure global-IIFE with a Node
// require guard, no dependencies of its own. The CLUB summary
// consumes StandplassChart at call time (public/js/chart.js, loaded
// by the pages that render it: klubbstatistikk and the embeds via
// DEPENDENCY_PATHS); the PERSON summary is chart-free, which is why
// the modal-host pages need no chart.js.
var StandplassClubSummary = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // Artifact numbers arrive as JSON ints; nulls and missing keys
    // read as 0 (a year without bane activity is a zero, not a gap).
    function num(v) {
        var n = Number(v);
        return isNaN(n) ? 0 : n;
    }

    // Every window label states its window — "siste 12 måneder" /
    // "siden 2021" — never a bare "i år". The artifact window starts
    // in 2021 (FIRST_YEAR in club-stats-page.js).
    var SINCE_LABEL = 'siden 2021';
    var W12_LABEL = 'siste 12 måneder';

    // kf season-suffix rule: a klasseføring earned in the current
    // season is the live one; an older one carries its season.
    var CURRENT_SEASON = new Date().getUTCFullYear();

    // Felt/bane chart colors — the same vars the klubbstatistikk
    // drilldown chart uses, so both read as one system.
    var SERIES_COLORS = {
        felt: 'var(--brand-accent)',
        bane: 'var(--chart-blue)'
    };

    // The artifact writes 'solv' (ASCII key); display is Norwegian.
    var MEDAL_KINDS = [
        { key: 'gull', label: 'Gull', cls: 'medal-box--gull' },
        { key: 'solv', label: 'Sølv', cls: 'medal-box--solv' },
        { key: 'bronse', label: 'Bronse', cls: 'medal-box--bronse' }
    ];
    var MEDAL_SCOPES = [
        { key: 'nm', label: 'NM' },
        { key: 'km', label: 'KM' },
        { key: 'dm', label: 'DM' }
    ];
    // Individual utfall statuses (the Skammekroken vocabulary);
    // anything else in the artifact stays uncounted.
    var UTFALL_STATUSES = [
        { key: 'dns', label: 'DNS' },
        { key: 'dnf', label: 'DNF' },
        { key: 'dsq', label: 'DSQ' }
    ];

    // ── Shared pieces ────────────────────────────────────────────

    function metalTotal(scopes) {
        scopes = scopes || {};
        return num(scopes.nm) + num(scopes.km) + num(scopes.dm);
    }
    function medalTotal(medaljer) {
        medaljer = medaljer || {};
        return MEDAL_KINDS.reduce(function (sum, k) {
            return sum + metalTotal(medaljer[k.key]);
        }, 0);
    }

    // One summary card: big value with its window stated on the card,
    // optional since-2021 comparison as the sub-text. prefix is
    // 'club-summary' | 'person-summary' (the CSS namespaces).
    function cardHtml(prefix, label, value, windowText, subText) {
        return '<div class="' + prefix + '-card">'
            + '<span class="' + prefix + '-card-label">' + esc(label) + '</span>'
            + '<span class="' + prefix + '-card-value">' + esc(value) + '</span>'
            + '<span class="' + prefix + '-card-window">' + esc(windowText) + '</span>'
            + (subText != null
                ? '<span class="' + prefix + '-card-sub">' + esc(subText) + '</span>'
                : '')
            + '</div>';
    }

    function sinceSub(v) { return SINCE_LABEL + ': ' + num(v); }

    function startsLabel(n) { return n === 1 ? '1 start' : n + ' starter'; }

    // Medals section: lead total with the felt/bane branch split
    // (v2 artifact; omitted when the keys are absent), gull/sølv/bronse
    // chips (the .medal class names are the contract — existing CSS
    // styles them), then the NM/DM/KM individuelt/lag breakdown as a
    // compact grid: header row individuelt | lag, one row per scope,
    // zero cells render –, scopes with no medals at all omitted.
    // Omitted entirely when gull+sølv+bronse = 0.
    // The medals section: "Mesterskapsmedaljer · siden 2021" over four
    // boxes — Totalt, then one per metal, each tinted with the
    // metal's colour — every box carrying its count and its
    // NM/KM/DM split (zero scopes omitted from the line; the Totalt
    // box's line carries the scope totals across metals). Omitted
    // entirely when the grand total is zero. No branch split: the
    // summary states what was won, not in which program (and luft
    // joins the data later without this section ever growing a
    // column).
    function scopesLine(scopes) {
        return MEDAL_SCOPES.filter(function (s) {
            return num(scopes[s.key]) > 0;
        }).map(function (s) {
            return s.label + ' ' + num(scopes[s.key]);
        }).join(' · ');
    }
    function medalBoxHtml(prefix, label, count, line, cls) {
        return '<div class="' + prefix + '-medal-box' + (cls ? ' ' + cls : '') + '">'
            + '<span class="' + prefix + '-medal-box-value">' + esc(count) + '</span>'
            + '<span class="' + prefix + '-medal-box-label">' + esc(label) + '</span>'
            + (line ? '<span class="' + prefix + '-medal-box-scopes">' + esc(line) + '</span>' : '')
            + '</div>';
    }
    function medalsSectionHtml(prefix, medaljer) {
        medaljer = medaljer || {};
        var total = medalTotal(medaljer);
        if (total <= 0) { return ''; }
        var scopeTotals = { nm: 0, km: 0, dm: 0 };
        MEDAL_KINDS.forEach(function (k) {
            MEDAL_SCOPES.forEach(function (s) {
                scopeTotals[s.key] += num((medaljer[k.key] || {})[s.key]);
            });
        });
        return '<div class="' + prefix + '-medals">'
            + '<h3 class="' + prefix + '-medals-title">Mesterskapsmedaljer · ' + SINCE_LABEL + '</h3>'
            + '<div class="' + prefix + '-medal-boxes">'
            + medalBoxHtml(prefix, 'Totalt', total, scopesLine(scopeTotals))
            + MEDAL_KINDS.map(function (k) {
                return medalBoxHtml(prefix, k.label,
                    metalTotal(medaljer[k.key]),
                    scopesLine(medaljer[k.key]), prefix + '-' + k.cls);
            }).join('')
            + '</div>'
            + '</div>';
    }

    // aar: { '2021': { felt: n, bane: n }, ... } → the two-series
    // chart shape. Years sort numerically; a year present without one
    // branch counts as 0 for that branch, and every year absent
    // between the first and the last fills with 0 on both branches —
    // the chart's x positions are index-based, so a gap would plot
    // its neighbouring years as adjacent.
    function chartSeriesFor(aar) {
        aar = aar || {};
        var present = Object.keys(aar).map(Number).sort(function (a, b) { return a - b; });
        var years = [];
        if (present.length) {
            for (var y = present[0]; y <= present[present.length - 1]; y++) {
                years.push(y);
            }
        }
        function pointsFor(branch) {
            return years.map(function (y) {
                var byYear = aar[String(y)] || {};
                return { year: y, value: num(byYear[branch]) };
            });
        }
        return [
            { id: 'felt', label: 'Felt', points: pointsFor('felt') },
            { id: 'bane', label: 'Bane', points: pointsFor('bane') }
        ];
    }

    // The chart slot: a small heading naming the metric, then the
    // series handed to the shared multi-series chart (its <2-point
    // guard renders the "ikke nok data" message itself). The CSS on
    // .club-summary-chart constrains the rendered height to roughly
    // half the full-width footprint. With aarUnike (v2 artifacts) a
    // second chart — unique shooters per year, the drilldown chart's
    // per-branch uniques — renders side by side in one grid; a v1
    // artifact omits it entirely rather than zero-filling.
    function chartHtml(clubName, title, map) {
        var series = chartSeriesFor(map).map(function (s) {
            return {
                id: s.id,
                label: s.label,
                color: SERIES_COLORS[s.id] || 'var(--brand-accent)',
                points: s.points
            };
        });
        return '<div class="club-summary-chart">'
            + '<h3 class="club-summary-chart-title">' + esc(title) + '</h3>'
            + StandplassChart.renderMultiSeriesChart(series, {
                title: title + ': ' + (clubName == null ? '' : String(clubName))
            })
            + '</div>';
    }
    function chartSectionHtml(clubName, aar, aarUnike) {
        if (aarUnike == null) {
            return chartHtml(clubName, 'Starter per år', aar);
        }
        return '<div class="club-summary-charts">'
            + chartHtml(clubName, 'Starter per år', aar)
            + chartHtml(clubName, 'Unike skyttere per år', aarUnike)
            + '</div>';
    }

    // One most-active list (title states its window); same row grammar
    // for both windows.
    function top3ListHtml(title, rows) {
        return '<div class="club-summary-top3">'
            + '<h3 class="club-summary-top3-title">' + esc(title) + '</h3>'
            + '<ol class="club-summary-top3-list">' + rows.map(function (p) {
                return '<li class="club-summary-top3-row">'
                    + '<span class="club-summary-top3-name">' + esc(p.navn) + '</span>'
                    + '<span class="club-summary-top3-starts">' + esc(startsLabel(num(p.starter))) + '</span>'
                    + '</li>';
            }).join('') + '</ol>'
            + '</div>';
    }

    // The club's most active shooters: the w12 list side by side with
    // the since-2021 one (topp3aktiveTot, same rules as topp3aktive).
    // Each list is omitted when its artifact list is empty; the whole
    // section when both are.
    function top3SectionHtml(topp3aktive, topp3aktiveTot) {
        function rows(list) {
            return (list || []).filter(function (p) {
                return p != null && p.navn != null;
            });
        }
        var w12 = rows(topp3aktive);
        var tot = rows(topp3aktiveTot);
        if (!w12.length && !tot.length) { return ''; }
        return '<div class="club-summary-top3-grid">'
            + (w12.length ? top3ListHtml('Mest aktive utøvere · ' + W12_LABEL, w12) : '')
            + (tot.length ? top3ListHtml('Mest aktive utøvere · ' + SINCE_LABEL, tot) : '')
            + '</div>';
    }

    function statsLinkHtml(clubName) {
        var href = '/klubbstatistikk?klubb='
            + encodeURIComponent(clubName == null ? '' : String(clubName));
        return '<a class="club-summary-link" href="' + esc(href) + '">Se hele klubbstatistikken →</a>';
    }

    // ── Club card ────────────────────────────────────────────────
    // entry: { w12: {aktive, starter, topp3}, tot: {same},
    // arrangert: {w12, tot}, aar: {'YYYY': {felt, bane}},
    // medaljer: {…, felt, bane}, topp3aktive: [{navn, starter}],
    // topp3aktiveTot: [{navn, starter}] } (a klubber.json value — v2
    // shape; missing v2 keys read as 0/empty per the num() rule).

    function clubSummaryMarkup(clubName, entry) {
        entry = entry || {};
        var w12 = entry.w12 || {};
        var tot = entry.tot || {};
        var arrangert = entry.arrangert || {};
        return '<section class="club-summary" data-club-summary>'
            + '<div class="club-summary-cards">'
            + cardHtml('club-summary', 'Aktive skyttere', num(w12.aktive), W12_LABEL, sinceSub(tot.aktive))
            + cardHtml('club-summary', 'Starter', num(w12.starter), W12_LABEL, sinceSub(tot.starter))
            + cardHtml('club-summary', 'Topp-3 plasseringer', num(w12.topp3), W12_LABEL, sinceSub(tot.topp3))
            + cardHtml('club-summary', 'Arrangerte stevner', num(arrangert.w12), W12_LABEL, sinceSub(arrangert.tot))
            + '</div>'
            + medalsSectionHtml('club-summary', entry.medaljer)
            + chartSectionHtml(clubName, entry.aar, entry.aarUnike)
            + top3SectionHtml(entry.topp3aktive, entry.topp3aktiveTot)
            + statsLinkHtml(clubName)
            + '</section>';
    }

    // ── Person summary ───────────────────────────────────────────
    // entry: { w12: {starter, seiere}, tot: {same},
    // pb: {discipline: {score, aar}}, kf: {øvelse: {klasse, sesong}},
    // klubber: [current, past…], medaljer: {…} } (a personer.json
    // value).

    var KF_FOOTNOTE = 'Klasseføring er utledet fra resultater — kan avvike fra offisiell klasseføring';
    // Owner note round 2: the PBs are best-since-2021, not lifetime
    // records — the summary must say so.
    var PB_FOOTNOTE = 'Rekordene gjelder resultater siden 2021 — faktiske personlige rekorder kan være bedre';

    // `Finfelt: A` — the season suffix appears only when the sesong
    // is older than the current season.
    // The Startkort section: one row per class-tracked øvelse (felt
    // ladders by percentage, bane 25m ladders by points — the
    // artifact's kf), alphabetical — with the inference footnote
    // inside the section, omitted without kf rows.
    function kfRowHtml(ovelse, kf) {
        var text = ovelse + ': ' + kf.klasse;
        var sesong = kf.sesong != null ? Number(kf.sesong) : null;
        if (sesong != null && !isNaN(sesong) && sesong < CURRENT_SEASON) {
            text += ' (' + sesong + ')';
        }
        return '<li class="person-summary-level">' + esc(text) + '</li>';
    }
    function startkortSectionHtml(entry) {
        var kf = entry.kf || {};
        var kfRows = Object.keys(kf).filter(function (k) {
            return kf[k] != null && kf[k].klasse != null;
        }).sort(function (a, b) { return a.localeCompare(b, 'no'); })
            .map(function (k) { return kfRowHtml(k, kf[k]); });
        if (!kfRows.length) { return ''; }
        return '<div class="person-summary-section">'
            + '<h3 class="person-summary-section-title">Startkort</h3>'
            + '<ul class="person-summary-levels-list">' + kfRows.join('') + '</ul>'
            + '<p class="person-summary-footnote">' + esc(KF_FOOTNOTE) + '</p>'
            + '</div>';
    }

    // Personlige rekorder: one row per pb discipline (score + year),
    // alphabetical — `25m finpistol: 577 (2024)`.
    function pbRowHtml(discipline, pb) {
        var text = discipline + ': ' + num(pb.score);
        if (pb.aar != null) { text += ' (' + num(pb.aar) + ')'; }
        return '<li class="person-summary-level">' + esc(text) + '</li>';
    }
    function personligeRekorderSectionHtml(entry) {
        var pb = entry.pb || {};
        var pbRows = Object.keys(pb).filter(function (d) {
            return pb[d] != null && pb[d].score != null;
        }).sort(function (a, b) { return a.localeCompare(b, 'no'); })
            .map(function (d) { return pbRowHtml(d, pb[d]); });
        if (!pbRows.length) { return ''; }
        return '<div class="person-summary-section">'
            + '<h3 class="person-summary-section-title">Personlige rekorder</h3>'
            + '<ul class="person-summary-levels-list">' + pbRows.join('') + '</ul>'
            + '<p class="person-summary-footnote">' + esc(PB_FOOTNOTE) + '</p>'
            + '</div>';
    }

    // Utfall: individual DNS/DNF/DSQ counts (siden 2021), one
    // muted line naming only the statuses present — omitted without
    // any. The Skammekroken tab expands the same statuses row by row.
    function utfallLineHtml(entry) {
        var utfall = entry.utfall || {};
        var parts = UTFALL_STATUSES.filter(function (s) {
            return num(utfall[s.key]) > 0;
        }).map(function (s) {
            return s.label + ' ' + num(utfall[s.key]);
        });
        if (!parts.length) { return ''; }
        return '<p class="person-summary-utfall">'
            + '<span class="person-summary-utfall-label">Utfall:</span> '
            + esc(parts.join(' · ')) + '</p>';
    }

    // Tidligere klubber: the clubs after the current one (the
    // current club rides in the modal header, owner QA round 2);
    // omitted with fewer than two clubs, and the current club is
    // never repeated in the body.
    function tidligereKlubberHtml(klubber) {
        var clubs = (klubber || []).filter(function (c) {
            return c != null && String(c) !== '';
        });
        if (clubs.length < 2) { return ''; }
        return '<p class="person-summary-club">Tidligere klubber: '
            + esc(clubs.slice(1).join(', ')) + '</p>';
    }

    function personSummaryMarkup(entry) {
        entry = entry || {};
        var w12 = entry.w12 || {};
        var tot = entry.tot || {};
        return '<section class="person-summary" data-person-summary>'
            + '<div class="person-summary-cards">'
            + cardHtml('person-summary', 'Starter', num(w12.starter), W12_LABEL, sinceSub(tot.starter))
            + cardHtml('person-summary', '1.-plasser', num(w12.seiere), W12_LABEL, sinceSub(tot.seiere))
            + '</div>'
            + medalsSectionHtml('person-summary', entry.medaljer)
            + startkortSectionHtml(entry)
            + personligeRekorderSectionHtml(entry)
            + utfallLineHtml(entry)
            + tidligereKlubberHtml(entry.klubber)
            + '</section>';
    }

    // ── Not-found state ──────────────────────────────────────────

    function notFoundMarkup() {
        return '<section class="club-summary club-summary--not-found">'
            + '<p class="ranking-status-msg">Fant ikke klubben.</p>'
            + '</section>';
    }

    return {
        clubSummaryMarkup: clubSummaryMarkup,
        chartSeriesFor: chartSeriesFor,
        personSummaryMarkup: personSummaryMarkup,
        notFoundMarkup: notFoundMarkup
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassClubSummary;
}
