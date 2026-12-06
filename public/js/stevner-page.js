// public/js/stevner-page.js
//
// One shared page engine for the felt and bane result lists, parameterized by
// { view, dataBase, idPrefix } — the same shape the source repo used with
// resultatliste-stevner.js + STEVNER_CONFIG. Field names and the default
// grouping rule are ported from there:
//   - result row fields: personId, name, club, discipline, class, position,
//     score, rankingScore
//   - default "Per klasse" grouping: rows ordered by discipline, then class,
//     then position ascending (missing position sorts last)
var StandplassStevnerPage = (function () {
    'use strict';

    // A tiny local esc() for the HTML we build ourselves (person-link
    // cell, person modal).
    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // The data's `club` holds full display names ("Eksempel Skytterlag"),
    // while ?klubb= carries a slug ("eksempel"). Compare both sides folded
    // down to bare lowercase letters/digits.
    function normalizeClub(s) {
        return String(s == null ? '' : s).toLowerCase()
            .replace(/æ/g, 'ae').replace(/ø/g, 'o').replace(/å/g, 'a')
            .replace(/[^a-z0-9]/g, '');
    }

    // ponytail: substring match, so ?klubb=eksempel also matches a
    // hypothetical "Eksempel Pistolklubb". Switch to an explicit
    // slug→club-name map if two clubs ever collide.
    function matchesClub(rowClub, slug) {
        return normalizeClub(rowClub).indexOf(normalizeClub(slug)) !== -1;
    }

    // Resolves slug-like elements against known club names. Matched elements
    // become club-name selections; unmatched elements are kept verbatim so a
    // crafted or stale URL never silently widens to an unfiltered view.
    // Empty-normalizing elements (normalizeClub === '') substring-match every
    // club via indexOf('') and are therefore kept verbatim as unmatched.
    // Duplicate resolutions are dropped preserving first occurrence — two
    // slugs can match the same club. `clubNames` must be an Array (both
    // callers pass Object.keys(masterClubs)); the exact-name fast path uses
    // indexOf because hasOwnProperty on an array matches indices, not values.
    function resolveSlugElements(elements, clubNames) {
        var clubs = [];
        var hasUnmatched = false;
        function pushUnique(name) {
            if (clubs.indexOf(name) < 0) { clubs.push(name); }
        }
        (elements || []).forEach(function (el) {
            if (!normalizeClub(el)) { pushUnique(el); hasUnmatched = true; return; }
            if (clubNames.indexOf(el) >= 0) { pushUnique(el); return; }
            var matched = clubNames.filter(function (c) { return matchesClub(c, el); });
            if (matched.length) { matched.forEach(pushUnique); }
            else { pushUnique(el); hasUnmatched = true; }
        });
        return { clubs: clubs, hasUnmatched: hasUnmatched };
    }

    // Resolves a (possibly comma-joined, per-element-encoded) ?klubb= value
    // against the known club names; the matching rules live in
    // resolveSlugElements.
    function resolveKlubbParam(raw, clubNames) {
        var elements = StandplassFormat.decodeIdList(raw);
        // A non-empty raw that decodes to zero elements (e.g. ",,,") must not
        // widen the view: keep the raw verbatim so it matches nothing and the
        // embed stays empty, like any other unmatched slug.
        if (raw && !elements.length) { return { clubs: [String(raw)], hasUnmatched: true }; }
        return resolveSlugElements(elements, clubNames);
    }

    function decorateRow(comp, r) {
        // Date-only, exactly like nsf-ui.js:2166 — the chart code keys "best result per
        // date" on this string and parses it as UTC midnight, both of which break on
        // a full datetime.
        var date = comp.startDate ? String(comp.startDate).slice(0, 10) : '';
        return {
            position: r.position,
            name: r.name,
            personId: r.personId,
            club: r.club,
            discipline: r.discipline,
            class: r.class,
            score: r.score,
            rankingScore: r.rankingScore,
            competitionType: comp.competitionTypeName || '',
            competition: comp.title,
            competitionId: comp.id,
            date: date,
            applicableForClassification: comp.applicableForClassification === true,
            // data-discipline lets a future click handler resolve initialDisc
            // for the person modal (Task 7) without a second data pass.
            // data-date/-comp-id/-class identify the exact entry, so opening
            // the modal from this row can activate it (dot + row highlight).
            nameHtml: '<button type="button" class="stevner-person-btn link-btn" data-person-id="'
                + esc(r.personId) + '" data-person-name="' + esc(r.name) + '"'
                + ' data-discipline="' + esc(r.discipline) + '"'
                + ' data-date="' + esc(date) + '"'
                + ' data-comp-id="' + esc(comp.id) + '"'
                + ' data-class="' + esc(r.class || '') + '">'
                + esc(r.name || '–') + '</button>'
        };
    }

    function flattenRows(yearData) {
        var rows = [];
        (yearData.competitions || []).forEach(function (comp) {
            (comp.results || []).forEach(function (r) { rows.push(decorateRow(comp, r)); });
        });
        return rows;
    }

    // Row-level filter predicate for the card view (buildCompetitionCards is
    // its only caller; the name autocomplete does its own inline filtering).
    function matchesFilters(row, filters) {
        if (filters.activeTab === 'klasse' && !row.applicableForClassification) { return false; }
        if (filters.activeTab === 'ikke' && row.applicableForClassification) { return false; }
        if (filters.activeDiscs.length && filters.activeDiscs.indexOf(row.discipline) < 0) { return false; }
        if (filters.activeClubs.length && filters.activeClubs.indexOf(row.club) < 0) { return false; }
        if (filters.nameQuery && !(row.name && row.name.toLowerCase().indexOf(filters.nameQuery) >= 0)) { return false; }
        return true;
    }

    function competitionStats(rows) {
        var byPerson = {};
        rows.forEach(function (r) { if (r.personId) { byPerson[r.personId] = true; } });
        var scores = rows.map(function (r) { return Number(r.score); }).filter(function (n) { return !isNaN(n); });
        var sorted = scores.slice().sort(function (a, b) { return a - b; });
        var snitt = scores.length ? scores.reduce(function (a, b) { return a + b; }, 0) / scores.length : null;
        var median = sorted.length
            ? (sorted.length % 2 ? sorted[(sorted.length - 1) / 2] : (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2)
            : null;
        return { skyttere: Object.keys(byPerson).length, startere: rows.length, snitt: snitt, median: median };
    }

    // Distinct shooters across a row set. Rows without personId can only
    // ever count in raw sums, never here.
    function countUniqueShooters(rows) {
        var seen = {};
        (rows || []).forEach(function (r) { if (r.personId) { seen[r.personId] = true; } });
        return Object.keys(seen).length;
    }

    // Mirrors resultatliste-stevner.js:794-850: 'klasse' groups by
    // discipline+class; any other mode groups by discipline only (its row
    // order within the group still comes from COMPARATORS[groupMode]).
    function groupCompetitionRows(rows, groupMode) {
        var comparator = COMPARATORS[groupMode] || compareByKlasse;
        var sorted = rows.slice().sort(comparator);
        var keyed = groupMode === 'klasse';
        var groups = [], byKey = {};
        sorted.forEach(function (r) {
            var key = keyed ? (r.discipline || '') + '|' + (r.class || '') : (r.discipline || '');
            if (!byKey[key]) {
                byKey[key] = { key: key, label: keyed ? (r.discipline || '–') + ' – ' + (r.class || '–') : (r.discipline || '–'), rows: [] };
                groups.push(byKey[key]);
            }
            byKey[key].rows.push(r);
        });
        return groups;
    }

    // Competition-level guard, separate from matchesFilters (which filters
    // individual rows): organizer/title narrow which competitions appear at
    // all, before any row-level filtering happens.
    function matchesCompetition(comp, filters) {
        if (filters.activeOrganizers && filters.activeOrganizers.length
            && filters.activeOrganizers.indexOf(comp.organizationName) < 0) { return false; }
        if (filters.compQuery && !(comp.title && comp.title.toLowerCase().indexOf(filters.compQuery) >= 0)) { return false; }
        return true;
    }

    function buildCompetitionCards(competitions, filters) {
        var withLowerQuery = { activeTab: filters.activeTab, activeDiscs: filters.activeDiscs, activeClubs: filters.activeClubs,
            nameQuery: (filters.nameQuery || '').toLowerCase(),
            activeOrganizers: filters.activeOrganizers || [], compQuery: (filters.compQuery || '').toLowerCase() };
        var cards = [];
        (competitions || []).forEach(function (comp) {
            if (!matchesCompetition(comp, withLowerQuery)) { return; }
            var rows = (comp.results || []).map(function (r) { return decorateRow(comp, r); })
                .filter(function (r) { return matchesFilters(r, withLowerQuery); });
            if (!rows.length) { return; }
            cards.push({
                id: comp.id, title: comp.title, status: comp.status, startDate: comp.startDate, endDate: comp.endDate,
                facilityName: comp.facilityName, organizationName: comp.organizationName,
                resultFileUrl: comp.resultFileUrl, deepLink: comp.deepLink,
                applicableForClassification: comp.applicableForClassification === true,
                groups: groupCompetitionRows(rows, filters.groupMode),
                stats: competitionStats(rows)
            });
        });
        return cards;
    }

    function comparePosition(a, b) {
        if (a.position == null) { return 1; }
        if (b.position == null) { return -1; }
        return a.position - b.position;
    }

    function compareByKlasse(a, b) {
        var d = (a.discipline || '').localeCompare(b.discipline || '', 'no');
        if (d !== 0) { return d; }
        var c = (a.class || '').localeCompare(b.class || '', 'no');
        if (c !== 0) { return c; }
        return comparePosition(a, b);
    }

    // The source groups each competition card by discipline and sorts within
    // the group (resultatliste-stevner.js:823-850); this view is one flat table,
    // so the same two modes become row comparators keyed on discipline first.
    function compareByOvelse(a, b) {
        var d = (a.discipline || '').localeCompare(b.discipline || '', 'no');
        return d !== 0 ? d : comparePosition(a, b);
    }

    function compareByPoeng(a, b) {
        var d = (a.discipline || '').localeCompare(b.discipline || '', 'no');
        if (d !== 0) { return d; }
        var sa = Number(a.score), sb = Number(b.score);
        if (isNaN(sa) && isNaN(sb)) { return 0; }
        if (isNaN(sa)) { return 1; }
        if (isNaN(sb)) { return -1; }
        return sb - sa;
    }

    var COMPARATORS = { klasse: compareByKlasse, ovelse: compareByOvelse, poeng: compareByPoeng };

    function num(v) { var n = Number(v); return isNaN(n) ? '–' : String(n); }

    // Competition card table spec (shared base). Øvelse is NOT sortable —
    // it is the group key in every mode, so it never varies within a
    // group; a sort button there would be a guaranteed no-op. Cells are
    // deliberately UNCLASSED (no align/rank/score styling — owner ruling:
    // the tables look exactly like today). The group row renders on
    // EVERY card, single-group included (owner QA round 7: the label is
    // where the discipline lives at phone width, where the Øvelse column
    // is tier-hidden — single-group cards never showed it pre-migration
    // either, same length > 1 condition there); the guard below is only
    // against a genuinely empty groups array, which would render an
    // empty body through the group path. The card's groups already
    // carry the group mode (built by buildCompetitionCards); the spec
    // takes the card as-is.
    // The card tables' column definitions — identical for every card, so
    // they live here once: competitionCardTableSpec hands every card
    // this array, and the page-level shared picker lists the same
    // columns (choices apply to every card at once).
    var CARD_COLUMNS = [
        { key: 'position', label: '#', sortable: true, defaultDir: 'asc', raw: true,
            cell: function (row) { return StandplassRankingBand.positionCellHtml(row.position); } },
        { key: 'name', label: 'Navn', sortable: true, defaultDir: 'asc', raw: true,
            cell: function (row) { return row.nameHtml; } },
        { key: 'club', label: 'Klubb', sortable: true, defaultDir: 'asc', hideBelow: 700 },
        // Øvelse, not Ranking, is the phone-width default sacrifice (owner
        // ruling, post-QA): on multi-group cards the group row already
        // names the discipline, so the column is the redundant one — and
        // it stays re-enablable through the picker like any default.
        { key: 'discipline', label: 'Øvelse', hideBelow: 700 },
        { key: 'class', label: 'Klasse', sortable: true, defaultDir: 'asc' },
        { key: 'score', label: 'Poeng', sortable: true, defaultDir: 'desc', format: num },
        { key: 'rankingScore', label: 'Ranking', sortable: true, defaultDir: 'desc', raw: true,
            cell: function (row) { return StandplassRankingBand.cellHtml(row.rankingScore, row.class); } }
    ];

    function competitionCardTableSpec(card) {
        var flat = [];
        (card.groups || []).forEach(function (g) {
            (g.rows || []).forEach(function (r) { flat.push(r); });
        });
        var spec = { columns: CARD_COLUMNS, rows: flat };
        if ((card.groups || []).length) {
            spec.groupRows = function () { return card.groups; };
        }
        return spec;
    }

    // Rounds for display only -- competitionStats keeps its raw numbers. The
    // extra Number() drops a trailing ".0" so whole numbers stay whole.
    function fmtNum(n) { return n == null ? '–' : String(Number(Number(n).toFixed(1))).replace('.', ','); }

    function statsLine(stats) {
        return stats.skyttere + ' skytter' + (stats.skyttere !== 1 ? 'e' : '') + ' · '
            + stats.startere + ' start' + (stats.startere !== 1 ? 'er' : '') + ' · '
            + 'snitt ' + fmtNum(stats.snitt) + ' · median ' + fmtNum(stats.median);
    }

    function pad2(n) { return n < 10 ? '0' + n : String(n); }
    function formatUpdated(iso) {
        var d = new Date(iso);
        if (isNaN(d.getTime())) { return ''; }
        return 'Oppdatert ' + pad2(d.getUTCDate()) + '.' + pad2(d.getUTCMonth() + 1) + '.' + d.getUTCFullYear()
            + ' kl. ' + pad2(d.getUTCHours()) + ':' + pad2(d.getUTCMinutes());
    }

    // Bar reflects the FULL filtered set (caller passes all filtered cards,
    // not the paginated slice), so the numbers are stable while "Last flere"
    // loads more cards. X (deltakelser) is the sum of per-competition unique
    // shooters — person-stevne pairs, not people; Y is the deduplicated
    // count. Rows without personId count in Z (startere) only.
    function overallStatsBar(cards, lastUpdated, idPrefix) {
        // Shared column picker (owner QA: next to "Fold alle", same
        // style). The anchor WRAPS the button — the dropdown panel is
        // absolutely positioned against the anchor's box (its right
        // edge to the anchor's right edge), so wrapping is what keeps
        // the panel aligned with the button. data-dt-picker is the
        // wiring hook, and the style comes from .stevner-picker-btn —
        // deliberately NOT .stevner-collapse-all-btn: the bulk-collapse
        // handler matches that class, and sharing it made one click
        // both open the picker and fold every card.
        var pickerHtml = ' <div class="dt-picker-anchor"><button type="button" class="stevner-picker-btn" data-dt-picker aria-haspopup="true" aria-expanded="false">Kolonner</button></div>';
        // The FULL bar renders at ANY card count ≥ 1 (owner QA round 3):
        // summary line, updated stamp, Kolonner and "Fold alle" — even a
        // single competition result keeps them all. Zero cards never
        // reaches this from render() (the empty state owns that path);
        // guarded anyway for the export.
        if (!cards.length) { return ''; }
        var totals = cards.reduce(function (acc, c) {
            acc.skyttere += c.stats.skyttere; acc.startere += c.stats.startere; return acc;
        }, { skyttere: 0, startere: 0 });
        var allRows = [];
        cards.forEach(function (c) {
            var groups = c.groups || [];
            for (var gi = 0; gi < groups.length; gi++) {
                var rows = groups[gi].rows || [];
                for (var ri = 0; ri < rows.length; ri++) { allRows.push(rows[ri]); }
            }
        });
        var unike = countUniqueShooters(allRows);
        // The stamp is information, not an action: it ends the summary
        // line instead of sitting with the buttons, so a wrapped narrow
        // layout reads "summary + stamp" / "buttons" instead of dropping
        // the stamp into the button row (owner QA round 6).
        var stamp = esc(formatUpdated(lastUpdated));
        return '<div class="stevner-overall-stats"><span>'
            + cards.length + ' stevne' + (cards.length !== 1 ? 'r' : '') + ' · '
            + totals.skyttere + ' deltakelse' + (totals.skyttere !== 1 ? 'r' : '') + ' · '
            + unike + ' unik' + (unike !== 1 ? 'e' : '') + ' skytter' + (unike !== 1 ? 'e' : '') + ' · '
            + totals.startere + ' start' + (totals.startere !== 1 ? 'er' : '')
            + (stamp ? ' · ' + stamp : '') + '</span>'
            + '<div class="stevner-stats-right">' + pickerHtml
            + ' <button type="button" class="stevner-collapse-all-btn" id="' + idPrefix + '-collapse-all">Fold alle</button></div></div>';
    }

    function statusBadge(applicableForClassification) {
        return applicableForClassification
            ? '<span class="comp-modal-badge comp-modal-badge--yes" title="Resultater teller for klasseopprykk og -nedrykk">Klasseførende</span>'
            : '<span class="comp-modal-badge comp-modal-badge--no">Ikke klasseførende</span>';
    }

    // The card's action row: the Resultatfil modal action (beta —
    // partial result-file coverage, same signal as the Mesterskap nav
    // tag), then the raw PDF, then the skyting.no deep link. Pure so
    // the markup (incl. the beta pill) stays test-pinned.
    function cardLinksHtml(card) {
        if (!card.resultFileUrl) {
            return card.deepLink
                ? '<a href="' + esc(card.deepLink) + '" target="_blank" rel="noopener">skyting.no</a>'
                : '';
        }
        return '<button type="button" class="stevner-resultfile-btn" data-comp-id="' + esc(card.id)
            + '" data-title="' + esc(card.title || '') + '" data-resultfile="' + esc(card.resultFileUrl) + '">'
            + 'Resultatfil<span class="nav-beta-tag" aria-hidden="true">beta</span></button>'
            + '<a href="' + esc(card.resultFileUrl) + '" target="_blank" rel="noopener">PDF</a> '
            + (card.deepLink
                ? '<a href="' + esc(card.deepLink) + '" target="_blank" rel="noopener">skyting.no</a>'
                : '');
    }

    // The per-card collapse button's aria-label flips its verb with the
    // collapse state ("Fold sammen <title>" ↔ "Åpne opp <title>") — the
    // aria twin of the Fold alle/Åpne alle text swap. The title suffix
    // rides along untouched; a label without either prefix (e.g. a
    // title-less card's bare "Fold sammen") passes through unchanged.
    function flipCollapseAriaLabel(label) {
        var s = String(label == null ? '' : label);
        if (s.indexOf('Fold sammen ') === 0) { return 'Åpne opp ' + s.slice('Fold sammen '.length); }
        if (s.indexOf('Åpne opp ') === 0) { return 'Fold sammen ' + s.slice('Åpne opp '.length); }
        return s;
    }

    function renderCard(card, showClassBadge, spec, state) {
        var titleHtml = esc(card.title || 'Ukjent stevne') + (card.status === 3 ? ' (Avlyst)' : '');
        var links = cardLinksHtml(card);
        var meta = [card.startDate ? String(card.startDate).slice(0, 10) : '', card.facilityName, card.organizationName]
            .filter(Boolean).map(esc).join(' · ');
        return '<div class="ranking-card" data-comp-id="' + esc(card.id) + '">'
            + '<div class="ranking-card-header">'
            + '<div class="stevner-card-info">'
            + '<div class="stevner-comp-title-row">'
            + '<button type="button" class="stevner-comp-btn" data-comp-id="' + esc(card.id) + '">' + titleHtml + '</button>'
            + (showClassBadge ? statusBadge(card.applicableForClassification) : '')
            + (links ? '<span class="stevner-comp-links">' + links + '</span>' : '')
            + '</div>'
            + '<span class="stevner-comp-meta">' + meta + '</span>'
            + '<span class="stevner-comp-stats">' + esc(statsLine(card.stats)) + '</span>'
            + '</div>'
            + '<button type="button" class="stevner-collapse-btn" data-comp-id="' + esc(card.id) + '" aria-expanded="true" aria-label="Fold sammen ' + esc(card.title || '') + '"><span class="stevner-collapse-icon">▾</span></button>'
            + '</div>'
            // Shared base: sortable headers within groups, responsive
            // defaults, runtime club hiding — state from the page wiring.
            // The wrap exists so a user forcing all columns visible on a
            // narrow screen gets horizontal scroll, not a broken layout.
            + '<div class="stevner-card-table-wrap">'
            + StandplassDataTable.renderTable('stevner-card-' + card.id, spec, state)
            + '</div>'
            + '</div>';
    }

    function init(config) {
        var dataBase = config.dataBase;
        var view = config.view;
        var root = config.root || document;
        var id = function (suffix) { return root.getElementById(config.idPrefix + suffix); };
        var CURRENT_YEAR = new Date().getUTCFullYear();

        var urlState = config.urlState;
        var params = new URLSearchParams(urlState.getSearch());
        var klubb = params.get('klubb');
        var yearParam = parseInt(params.get('year'), 10);
        var activeYear = isNaN(yearParam) ? CURRENT_YEAR : yearParam;

        // A single fetcher is shared by every init() call on the page (both
        // adapters), not created per-instance -- otherwise two instances of
        // the same view+year (e.g. two <standplass-results> on one host
        // page) would each fetch the identical data.json independently.
        var fetcher = config.fetcher;
        var FW = StandplassFilterWidgets;
        var FIRST_YEAR = 2021;

        // ── Filter state ──────────────────────────────────────────────────
        // Deliberate design choice: standplass is not affiliated with any
        // club, so the default is unfiltered (no club pre-selected); a
        // ?klubb= param pre-selects that club's chip instead.
        var activeClubs = [];
        var activeDiscs = [];
        var nameQuery = '';
        var activeOrganizers = [];
        var compQuery = '';
        var activeTab = 'alle';                    // 'alle' | 'klasse' | 'ikke'
        var activeGroupMode = 'klasse';            // key of COMPARATORS
        var tabParam = params.get('tab');
        if (tabParam && ['alle', 'klasse', 'ikke'].indexOf(tabParam) >= 0) { activeTab = tabParam; }
        var groupParam = params.get('group');
        if (groupParam && COMPARATORS[groupParam]) { activeGroupMode = groupParam; }
        var discParam = params.get('disc');
        if (discParam) { activeDiscs = StandplassFormat.decodeIdList(discParam); }
        var nameParamInit = params.get('name');
        if (nameParamInit) { nameQuery = nameParamInit; }
        var organizerParam = params.get('organizer');
        if (organizerParam) { activeOrganizers = StandplassFormat.decodeIdList(organizerParam); }
        var compParam = params.get('comp');
        if (compParam) { compQuery = compParam; }
        var masterClubs = {};                      // accumulates across loaded years (stevner.js:353-373)
        var masterDiscs = {};
        var masterOrganizers = {};
        var allRows = [];                          // every row of activeYear
        var currentCompetitions = [];               // raw competitions of activeYear, feeds card pagination
        var visibleCards = [];                      // after filters, built into cards
        var lastUpdated = null;                     // yearData.lastUpdated, for the overall stats bar
        // ?klubb= is a comma-joined, per-element-encoded list of slugs; each
        // element is resolved against real club names once data is loaded so
        // it shows as a removable chip. Elements that match nothing are kept
        // verbatim in the filter set, so an embed never silently widens to a
        // national list.
        var klubbResolved = false;
        var klubbUnmatched = false;
        // Same idea as personOpenSeq/comp-modal's open-sequence guard: year files are several
        // MB, so rapid year-switching can let a slow older response land after
        // a newer one and leave the page showing a year nothing else agrees on.
        var yearSeq = 0;

        var pagination = StandplassPagination.createController({
            pageSize: 20, // matches the source's competition-count-based paging (a later task's concern to tune further; 20 is the right value now)
            fetchPage: function (offset, limit) {
                return Promise.resolve(visibleCards.slice(offset, offset + limit));
            }
        });

        var rowsEl = id('-rows');
        var loadMoreBtn = id('-load-more');

        // ── Card table state (shared base) ────────────────────────────
        // Width tier computed ONCE per init for the starting render; the
        // page-level listener below keeps it current afterwards by
        // re-rendering the card tables when the 700px line is crossed.
        var currentWidthTier = window.matchMedia('(max-width: 700px)').matches ? 700 : null;
        // Per-card sort, keyed by competition id. Session-only by owner
        // ruling — view preferences are never persisted on standplass.
        var cardSort = {};
        // Rendered spec per competition id: render() rebuilds these
        // (cards regroup when filters change); wireCardTable consumes.
        var cardSpecs = {};
        // Shared column choices, applied to every card table at once
        // (session-only, same ruling). ONE map, and the wired picker
        // captured it by reference — onColumnsChange therefore syncs it
        // IN PLACE: replacing the object would leave the picker reading
        // a stale map on its next open (the panel rebuilds its checkbox
        // list from getSelected, which reads the captured state).
        var pickerHidden = {};
        var pickerWire = null;

        function cardTableState(cardId) {
            return {
                sort: cardSort[cardId] || null,
                hidden: pickerHidden,
                // Exactly one club filtered: every row would show the
                // same club, so the column is pure noise. Hidden at
                // runtime (excluded from any picker) — reversible by
                // widening the club filter.
                runtimeHidden: activeClubs.length === 1 ? ['club'] : [],
                widthTier: currentWidthTier
            };
        }

        function wireCardTable(cardId) {
            var tableId = 'stevner-card-' + cardId;
            var spec = cardSpecs[cardId];
            if (!spec) { return; }
            StandplassDataTable.wireTable(rowsEl, tableId, spec, {
                onSortChange: function (sort) {
                    cardSort[cardId] = sort;
                    // Surgical swap: replace only this card's table — a
                    // full render() would also reset every other card's
                    // collapsed/expanded state.
                    var tableEl = rowsEl.querySelector('table[data-dt-id="' + tableId + '"]');
                    if (tableEl) {
                        tableEl.outerHTML = StandplassDataTable.renderTable(tableId, spec, cardTableState(cardId));
                        // The swapped-in table has no listener yet —
                        // the old one died with the replaced element.
                        wireCardTable(cardId);
                    }
                    // The clicked sort button died with the swap; restore
                    // focus to its replacement.
                    var btn = rowsEl.querySelector('table[data-dt-id="' + tableId + '"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (btn) { btn.focus(); }
                }
            }, cardTableState(cardId));
        }

        // Re-render every rendered card's bare table in place — surgical
        // per card, so collapsed/expanded state and sort choices survive
        // (a full render() would flatten every card and reset collapse).
        // Driven by the page-level tier listener (and the shared column
        // picker later in this batch).
        function rerenderCardTables() {
            pagination.state.items.forEach(function (card) {
                var cardEl = rowsEl.querySelector('.ranking-card[data-comp-id="' + card.id + '"]');
                if (!cardEl) { return; }
                var tableId = 'stevner-card-' + card.id;
                var tableEl = cardEl.querySelector('table[data-dt-id="' + tableId + '"]');
                if (!tableEl) { return; }
                tableEl.outerHTML = StandplassDataTable.renderTable(tableId, cardSpecs[card.id], cardTableState(card.id));
                wireCardTable(card.id);
                // The fresh table lost the collapsed state's hidden flag
                // (the collapse handler only flips it on click) — re-apply.
                if (cardEl.classList.contains('ranking-card--collapsed')) {
                    cardEl.querySelector('table').hidden = true;
                }
            });
        }

        function wireSharedPicker() {
            // destroy-before-rewire (top3Wire precedent): the dropdown's
            // outside-click listener outlives its DOM, and the wiring
            // must pick up the CURRENT runtimeHidden list (single-club
            // filter) and width tier. The button lives in the stats bar
            // (overallStatsBar output, inside rowsEl) — re-created per
            // render and wired here right after. root is document for
            // direct-mount and the shadow root for embeds; pages without
            // the stats bar (< 2 cards, or klubb/nasjonalt which never
            // run this init) get null and no picker.
            if (pickerWire) { pickerWire.destroy(); pickerWire = null; }
            pickerWire = StandplassDataTable.wirePicker(root, { columns: CARD_COLUMNS }, {
                onColumnsChange: function (hidden) {
                    Object.keys(pickerHidden).forEach(function (k) { delete pickerHidden[k]; });
                    Object.keys(hidden).forEach(function (k) { pickerHidden[k] = hidden[k]; });
                    rerenderCardTables();
                }
            }, {
                hidden: pickerHidden,
                runtimeHidden: activeClubs.length === 1 ? ['club'] : [],
                widthTier: currentWidthTier
            });
        }

        function render() {
            if (!pagination.state.items.length) {
                rowsEl.innerHTML = '<p class="ranking-empty">Ingen stevner for valgt filter.</p>';
            } else {
                rowsEl.innerHTML = overallStatsBar(visibleCards, lastUpdated, config.idPrefix)
                    + pagination.state.items.map(function (card) {
                        var spec = competitionCardTableSpec(card);
                        cardSpecs[card.id] = spec;
                        return renderCard(card, activeTab === 'alle', spec, cardTableState(card.id));
                    }).join('');
                // Old table listeners die with the innerHTML replacement;
                // no destroy() bookkeeping needed (neither the picker nor
                // the tier listener lives on the card tables — both are
                // page-level).
                pagination.state.items.forEach(function (card) { wireCardTable(card.id); });
            }
            loadMoreBtn.textContent = 'Last flere (viser ' + pagination.state.items.length + ' av ' + visibleCards.length + ' stevner)';
            loadMoreBtn.hidden = pagination.state.done;
            // Also on the empty-filter path: the picker is page chrome,
            // independent of rendered cards — choices made while empty
            // must hold when cards appear.
            wireSharedPicker();
        }

        // ONE page-level tier listener: crossing the 700px line updates
        // currentWidthTier and surgically re-renders the card tables
        // (collapse-preserving). Fires on change only — the initial tier
        // was computed at init. No per-card listeners, nothing to
        // destroy: each swap's old table listener dies with its element.
        var tierMql = window.matchMedia('(max-width: 700px)');
        var onTierChange = function () {
            currentWidthTier = tierMql.matches ? 700 : null;
            rerenderCardTables();
            // The picker's checkbox defaults are tier-dependent (a
            // tier-hidden column shows unchecked so it can be re-enabled)
            // — its captured state must carry the new tier.
            wireSharedPicker();
        };
        if (typeof tierMql.addEventListener === 'function') {
            tierMql.addEventListener('change', onTierChange);
        } else if (typeof tierMql.addListener === 'function') {
            tierMql.addListener(onTierChange);
        }

        function setStatus(msg, isError) {
            var el = id('-status');
            el.textContent = msg || '';
            el.classList.toggle('ranking-error', !!isError);
        }

        function load() {
            setStatus('Laster…');
            return pagination.loadMore().then(function () {
                render();
                setStatus('');
            }, showLoadError);
        }

        // pagination.js only clears state.loading on the success path, so a
        // failed fetch would wedge "Last flere" forever — clear it here and
        // show the failure instead of leaving a dead button. err is only
        // present on the loadYear() -> fetchYear() failure path; load()'s
        // own fetchPage can't reject, so this also has to work called bare.
        function showLoadError(err) {
            pagination.state.loading = false;
            loadMoreBtn.hidden = true;
            var msg = (err && err.status === 404)
                ? 'Ingen data for ' + activeYear + '.'
                : 'Kunne ikke laste data. Prøv igjen senere.';
            rowsEl.innerHTML = '';
            setStatus(msg, true);
        }

        loadMoreBtn.addEventListener('click', load);

        function currentFilters() {
            return { activeTab: activeTab, activeDiscs: activeDiscs, activeClubs: activeClubs,
                nameQuery: nameQuery, groupMode: activeGroupMode,
                activeOrganizers: activeOrganizers, compQuery: compQuery };
        }

        // Every filter change re-builds cards from scratch and restarts
        // pagination, mirroring the source's render() resetting _shown to
        // PAGE_SIZE.
        function applyFilters() {
            visibleCards = buildCompetitionCards(currentCompetitions, currentFilters());
            pagination.reset();
            return load();
        }

        function loadYear(year) {
            var mySeq = ++yearSeq;
            setStatus('Laster…');
            return fetcher.fetchYear(dataBase, year).then(function (yearData) {
                if (mySeq !== yearSeq) { return; } // a newer year was picked since this fetch started
                allRows = flattenRows(yearData);
                currentCompetitions = yearData.competitions || [];
                currentCompetitions.forEach(function (c) {
                    if (c.organizationName) { masterOrganizers[c.organizationName] = true; }
                });
                lastUpdated = yearData.lastUpdated;
                allRows.forEach(function (r) {
                    if (r.club) { masterClubs[r.club] = true; }
                    if (r.discipline) { masterDiscs[r.discipline] = true; }
                });
                if (klubb && !klubbResolved) {
                    klubbResolved = true;
                    // klubb is passed exactly as read from the URL params —
                    // resolveKlubbParam decodes each comma-joined element
                    // itself, so it must not be pre-decoded here.
                    var resolved = resolveKlubbParam(klubb, Object.keys(masterClubs));
                    activeClubs = resolved.clubs;
                    klubbUnmatched = resolved.hasUnmatched;
                }
                // Re-resolve unmatched slug elements against this year's
                // clubs: a deep-linked slug that matched nothing in one year
                // can match in another. Only runs while unmatched elements
                // remain — already-real club names must pass through
                // untouched, since a club legitimately absent from this
                // year's data must stay as a chip.
                if (klubbUnmatched) {
                    var reResolved = resolveSlugElements(activeClubs, Object.keys(masterClubs));
                    activeClubs = reResolved.clubs;
                    klubbUnmatched = reResolved.hasUnmatched;
                }
                discDropdown.rebuild();
                clubCombo.rebuild();
                organizerCombo.rebuild();
                return applyFilters();
            }, function (err) { if (mySeq === yearSeq) { showLoadError(err); } });
        }

        // ── Year select (stevner.js:562-570 populate, 124-128 change) ─────
        var yearEl = id('-year');
        for (var y = CURRENT_YEAR; y >= FIRST_YEAR; y--) {
            var yearOpt = document.createElement('option');
            yearOpt.value = y;
            yearOpt.textContent = y;
            yearEl.appendChild(yearOpt);
        }
        yearEl.value = String(activeYear);
        yearEl.addEventListener('change', function () {
            activeYear = parseInt(yearEl.value, 10);
            var qs = new URLSearchParams(urlState.getSearch());
            qs.set('year', String(activeYear));
            urlState.setSearch('?' + qs.toString());
            // The person modal's fresh-open year follows the page's year —
            // its cfg.defaultYear is an init-time snapshot otherwise (the
            // klubb program-toggle's reset pattern).
            personModal.reset({ defaultYear: activeYear });
            loadYear(activeYear);
        });

        // ── Discipline checkbox dropdown (stevner.js:130-158) ─────────────
        // Same bulk pair as the person modal's filters, same convention:
        // nothing picked = everything shown. "Fjern alle" unticks every
        // box (the unfiltered reset), "Merk alle" ticks every box — the
        // view stays everything until an untick narrows it, which is the
        // shortcut for everything-EXCEPT filtering.
        function allDiscIds() {
            return Object.keys(masterDiscs).sort(function (a, b) { return a.localeCompare(b, 'no'); });
        }
        var discDropdown = FW.makeCheckboxDropdown({
            btn: id('-disc-btn'),
            panel: id('-disc-panel'),
            list: id('-disc-list'),
            clearAllBtn: id('-disc-clear'),
            selectAllBtn: id('-disc-select'),
            labelNone: 'Alle øvelser',
            searchable: true,
            getItems: function () {
                return allDiscIds().map(function (n) { return { id: n, name: n }; });
            },
            getSelected: function () { return activeDiscs; },
            onToggle: function (id_, name, checked) {
                if (checked) {
                    if (activeDiscs.indexOf(id_) < 0) { activeDiscs.push(id_); }
                } else {
                    activeDiscs = activeDiscs.filter(function (x) { return x !== id_; });
                }
                discDropdown.rebuild();
                setUrlParam('disc', activeDiscs.length ? StandplassFormat.encodeIdList(activeDiscs) : null);
                applyFilters();
            },
            onClearAll: function () {
                activeDiscs = [];
                discDropdown.rebuild();
                setUrlParam('disc', null);
                applyFilters();
            },
            onSelectAll: function () {
                activeDiscs = allDiscIds();
                discDropdown.rebuild();
                setUrlParam('disc', StandplassFormat.encodeIdList(activeDiscs));
                applyFilters();
            }
        });

        // ── Club tag combobox (stevner.js:160-194) ───────────────────────
        // The club selection has to be URL-synced, because embed-builder.js
        // builds its snippet from the current query string (its ALLOWED_PARAMS
        // whitelist is klubb/club/mode) — without this, "Opprett iframe" would
        // hand a club admin an unfiltered national embed. ?klubb= is
        // comma-joined multi-value (per-element encoded, like organizer/disc),
        // so N chips become N comma-joined elements and a multi-klubb embed
        // filters to any of the selected clubs. tab/group/disc/name/
        // organizer/comp are URL-synced too, via setUrlParam below.
        function setUrlParam(key, value) {
            var qs = new URLSearchParams(urlState.getSearch());
            if (value) { qs.set(key, value); } else { qs.delete(key); }
            urlState.setSearch('?' + qs.toString());
        }

        function syncKlubbParam() {
            // The flag truthfully reports whether any non-club element
            // remains in activeClubs — an explicit chip change no longer
            // supersedes it wholesale, so a slug that matched no club stays
            // as a chip and loadYear keeps retrying it against later years'
            // data. Removing that chip (or every chip) is what clears it.
            klubbUnmatched = activeClubs.some(function (el) {
                return !Object.prototype.hasOwnProperty.call(masterClubs, el);
            });
            setUrlParam('klubb', activeClubs.length ? StandplassFormat.encodeIdList(activeClubs) : null);
        }

        var clubCombo = FW.makeTagComboHandlers({
            input: id('-club-input'),
            list: id('-club-list'),
            tagsEl: id('-club-tags'),
            clear: id('-club-clear'),
            getItems: function (q) {
                var lower = (q || '').toLowerCase();
                return Object.keys(masterClubs)
                    .sort(function (a, b) { return a.localeCompare(b, 'no'); })
                    .filter(function (c) { return activeClubs.indexOf(c) < 0; })
                    .filter(function (c) { return !lower || c.toLowerCase().indexOf(lower) >= 0; })
                    .map(function (c) { return { id: c, name: c }; });
            },
            getSelected: function () {
                return activeClubs.map(function (c) { return { id: c, name: c }; });
            },
            onSelect: function (id_) {
                if (activeClubs.indexOf(id_) < 0) { activeClubs.push(id_); }
                clubCombo.rebuild();
                syncKlubbParam();
                applyFilters();
            },
            onRemove: function (id_) {
                activeClubs = activeClubs.filter(function (c) { return c !== id_; });
                clubCombo.rebuild();
                syncKlubbParam();
                applyFilters();
            },
            onClearAll: function () {
                activeClubs = [];
                clubCombo.rebuild();
                syncKlubbParam();
                applyFilters();
            }
        });

        // ── Organizer combo (competition-level filter, mirrors clubCombo) ─
        function syncOrganizerParam() {
            setUrlParam('organizer', activeOrganizers.length ? StandplassFormat.encodeIdList(activeOrganizers) : null);
        }

        var organizerCombo = FW.makeTagComboHandlers({
            input: id('-organizer-input'),
            list: id('-organizer-list'),
            tagsEl: id('-organizer-tags'),
            clear: id('-organizer-clear'),
            getItems: function (q) {
                var lower = (q || '').toLowerCase();
                return Object.keys(masterOrganizers)
                    .sort(function (a, b) { return a.localeCompare(b, 'no'); })
                    .filter(function (o) { return activeOrganizers.indexOf(o) < 0; })
                    .filter(function (o) { return !lower || o.toLowerCase().indexOf(lower) >= 0; })
                    .map(function (o) { return { id: o, name: o }; });
            },
            getSelected: function () {
                return activeOrganizers.map(function (o) { return { id: o, name: o }; });
            },
            onSelect: function (id_) {
                if (activeOrganizers.indexOf(id_) < 0) { activeOrganizers.push(id_); }
                organizerCombo.rebuild();
                syncOrganizerParam();
                applyFilters();
            },
            onRemove: function (id_) {
                activeOrganizers = activeOrganizers.filter(function (o) { return o !== id_; });
                organizerCombo.rebuild();
                syncOrganizerParam();
                applyFilters();
            },
            onClearAll: function () {
                activeOrganizers = [];
                organizerCombo.rebuild();
                syncOrganizerParam();
                applyFilters();
            }
        });

        // ── Name search autocomplete (stevner.js:232-292) ────────────────
        var nameEl = id('-name');
        if (nameQuery) { nameEl.value = nameQuery; }
        var nameWrap = id('-name-wrap');
        var nameTimer = null;
        var nameDirty = false;

        function commitName() {
            clearTimeout(nameTimer);
            nameDirty = false;
            applyFilters();
            nameWrap.classList.toggle('autocomplete-wrap--has-value', !!nameQuery);
            setUrlParam('name', nameQuery || null);
        }

        nameEl.addEventListener('input', function () {
            nameQuery = nameEl.value.trim();
            nameDirty = true;
            clearTimeout(nameTimer);
            nameTimer = setTimeout(commitName, 300);
        });
        nameEl.addEventListener('blur', function () {
            if (nameDirty) { commitName(); }
        });

        FW.makeComboHandlers({
            input: nameEl,
            list: id('-name-list'),
            clear: id('-name-clear'),
            getItems: function (q) {
                var lower = (q || '').toLowerCase();
                var names = {};
                allRows.forEach(function (r) {
                    if (activeDiscs.length && activeDiscs.indexOf(r.discipline) < 0) { return; }
                    if (activeClubs.length && activeClubs.indexOf(r.club) < 0) { return; }
                    if (r.name && (!lower || r.name.toLowerCase().indexOf(lower) >= 0)) {
                        names[r.name] = true;
                    }
                });
                return Object.keys(names)
                    .sort(function (a, b) { return a.localeCompare(b, 'no'); })
                    .slice(0, 50)
                    .map(function (n) { return { id: n, name: n }; });
            },
            restoreOnBlur: function () { return nameQuery; },
            onSelect: function (id_) {
                nameQuery = id_;
                nameEl.value = id_;
                commitName();
            },
            onClear: function () {
                nameQuery = '';
                commitName();
            }
        });

        // ── Competition-title search (competition-level filter, plain
        // substring, no autocomplete list -- mirrors the name search's
        // debounce pattern without its pick-from-suggestions dropdown) ────
        var compEl = id('-comp');
        if (compQuery) { compEl.value = compQuery; }
        var compWrap = id('-comp-wrap');
        var compTimer = null;

        function commitComp() {
            clearTimeout(compTimer);
            applyFilters();
            compWrap.classList.toggle('autocomplete-wrap--has-value', !!compQuery);
            setUrlParam('comp', compQuery || null);
        }

        compEl.addEventListener('input', function () {
            compQuery = compEl.value.trim();
            clearTimeout(compTimer);
            compTimer = setTimeout(commitComp, 300);
        });
        id('-comp-clear').addEventListener('click', function () {
            compEl.value = '';
            compQuery = '';
            commitComp();
            compEl.focus();
        });

        // ── Tab + group toggles (stevner.js:574-585 / 99-122) ────────────
        // Marks the button matching `value` active, mirrors the html's own
        // hardcoded default (alle/klasse) so a restored ?tab=/?group= from
        // the URL is reflected visually too, same as yearEl.value/nameEl.value
        // above.
        function setToggleActive(toggleEl, attr, value) {
            Array.prototype.forEach.call(toggleEl.querySelectorAll('button'), function (b) {
                var isActive = b.getAttribute('data-' + attr) === value;
                b.classList.toggle('program-btn--active', isActive);
                b.setAttribute('aria-pressed', String(isActive));
            });
        }

        function wireToggle(toggleEl, attr, onPick) {
            toggleEl.addEventListener('click', function (e) {
                var btn = e.target.closest('button[data-' + attr + ']');
                if (!btn) { return; }
                setToggleActive(toggleEl, attr, btn.getAttribute('data-' + attr));
                onPick(btn.getAttribute('data-' + attr));
            });
        }

        var tabToggleEl = id('-tab-toggle');
        var groupToggleEl = id('-group-toggle');
        setToggleActive(tabToggleEl, 'tab', activeTab);
        setToggleActive(groupToggleEl, 'group', activeGroupMode);
        wireToggle(tabToggleEl, 'tab', function (value) {
            activeTab = value;
            setUrlParam('tab', value);
            applyFilters();
        });
        wireToggle(groupToggleEl, 'group', function (value) {
            activeGroupMode = COMPARATORS[value] ? value : 'klasse';
            setUrlParam('group', activeGroupMode);
            applyFilters();
        });

        // ── Clear all filters ────────────────────────────────────────────
        // activeGroupMode (Per klasse/Per øvelse/Poengsum) is a display
        // preference, not a filter -- nothing is hidden by it -- so it's
        // deliberately left untouched here.
        FW.wireClearAllFilters(id('-clear-filters'), [
            function () { activeDiscs = []; },
            function () { activeClubs = []; klubbUnmatched = false; },
            function () { activeOrganizers = []; },
            function () { nameQuery = ''; nameEl.value = ''; nameWrap.classList.remove('autocomplete-wrap--has-value'); },
            function () { compQuery = ''; compEl.value = ''; compWrap.classList.remove('autocomplete-wrap--has-value'); },
            function () { activeTab = 'alle'; setToggleActive(tabToggleEl, 'tab', 'alle'); }
        ], [discDropdown, clubCombo, organizerCombo], function () {
            setUrlParam('disc', null); setUrlParam('klubb', null); setUrlParam('organizer', null);
            setUrlParam('name', null); setUrlParam('comp', null); setUrlParam('tab', null);
            applyFilters();
        });

        loadYear(activeYear);

        // Both branches' mestere bases for the person modal's Meritter
        // tab. Derived from this page's own data base so an embed's
        // absolute origin carries through, same as the resultfile
        // modal's detailBase; the felt/bane segment swaps for the
        // sibling branch.
        var mestereOrigin = String(config.dataBase || '').replace(/\/(felt|bane)$/, '');
        var ownBranch = view === 'bane' ? 'bane' : 'felt';
        var otherBranch = view === 'bane' ? 'felt' : 'bane';
        var personModalCfg = {
            idPrefix: config.idPrefix,
            root: root,
            urlState: urlState,
            // Merged-account ID resolution for the person modal: the
            // alias file lives at the data root, same origin
            // derivation as the mestere/utfall bases below — absolute
            // in embeds, site-relative on standplass.com.
            aliasesOrigin: mestereOrigin.replace(/\/data$/, ''),
            // The Sammendrag tab's persons artifact, same origin
            // derivation (absolute in embeds, site-relative on
            // standplass.com).
            sammendragOrigin: mestereOrigin.replace(/\/data$/, ''),
            // Cross-branch like the mesterskap page's gren=alle (owner
            // ruling 2026-11-27): resultfile links cross branches freely
            // (a felt page opens a bane comp's file via Skammekroken, and
            // vice versa), so Resultater shows the person's rows from
            // both branches, the page's own first. A branch that fails to
            // load degrades to the other's rows.
            fetchEntriesForYear: function (personId, year) {
                function fromBase(base) {
                    return fetcher.fetchYear(base, year).then(function (yearData) {
                        return flattenRows(yearData).filter(function (r) { return r.personId === personId; })
                            .map(function (r) {
                                return { personId: r.personId, date: r.date, discipline: r.discipline, class: r.class, competitionType: r.competitionType, club: r.club,
                                    competition: r.competition, competitionId: r.competitionId, position: r.position, score: r.score, rankingScore: r.rankingScore, name: r.name };
                            });
                    }).catch(function () { return []; });
                }
                var otherBase = dataBase.replace(/(felt|bane)$/, function (b) { return b === 'bane' ? 'felt' : 'bane'; });
                return Promise.all([fromBase(dataBase), fromBase(otherBase)])
                    .then(function (pair) { return pair[0].concat(pair[1]); });
            },
            defaultYear: activeYear,
            firstYear: FIRST_YEAR,
            currentYear: CURRENT_YEAR,
            initialMetric: view === 'bane' ? 'score' : 'rankingScore',
            mestereBases: [
                { branch: view === 'bane' ? 'bane' : 'felt',
                  base: mestereOrigin + '/' + (view === 'bane' ? 'bane' : 'felt') + '/mestere' },
                { branch: view === 'bane' ? 'felt' : 'bane',
                  base: mestereOrigin + '/' + (view === 'bane' ? 'felt' : 'bane') + '/mestere' }
            ],
            // The Skammekroken tab's data, same origin derivation as
            // the mestere bases (absolute in embeds, site-relative
            // on standplass.com).
            utfallBases: [
                { branch: ownBranch,
                  base: mestereOrigin + '/' + ownBranch + '/utfall' },
                { branch: otherBranch,
                  base: mestereOrigin + '/' + otherBranch + '/utfall' }
            ],
            // Both tabs' comp links open the resultfile modal (owner
            // ruling 2026-11-27 — the parsed file is the evidence for
            // merits and statuses alike); the row's branch rides along
            // as a per-comp detailBase so a cross-branch row resolves
            // its own detaljer base (the same override the unified
            // mesterskap page uses). Hosts without a resultfile modal
            // (klubb, nasjonalt, ...) pass no callback and get plain
            // text instead.
            onOpenResultfile: function (compId, year, title, branch, resultFileUrl) {
                resultfileHost.open({
                    id: compId,
                    year: Number(year),
                    title: title || '',
                    resultFileUrl: resultFileUrl || null,
                    detailBase: mestereOrigin + '/detaljer/' + branch
                });
            }
        };
        var personModal = StandplassPersonModalController.create(personModalCfg);

        // Competition-detail modal (native <dialog>, not the person modal's
        // activeModalCloser system -- <dialog> handles Escape/focus-trap on
        // its own). Appended onto `root` directly when `root` is a shadow
        // root (the <standplass-results> embed case), since a shadow root
        // has no `.body`; onto document.body for the direct-mount case.
        // The scaffold, tabs, Gren filter, and fetch-sequence guards live
        // in the shared host (comp-modal.js's createDialogHost — extracted
        // from this page's and terminliste's line-identical copies); this
        // page wires only its trigger below.
        var compModalHost = StandplassCompModal.createDialogHost({ idPrefix: config.idPrefix, root: root });

        // Resultatfil modal — the parsed result file in a dialog of
        // its own (the design kept it separate from the comp modal's
        // tabs). detailBase derives from the page's data base
        // ('/data/felt' → '/data/detaljer/felt'), which keeps the
        // embed's absolute SELF_ORIGIN bases working unchanged.
        // Person buttons inside the modal route through the page's
        // existing person modal via cfg, so the module stays
        // decoupled.
        // A member click in the resultfile modal opens the person modal
        // the way the main table's row buttons do — on the comp's year,
        // pre-filtered to the øvelse, with the entry activated (the
        // activation picks the chart metric per entry: ranked felt gets
        // the ranking graph, unranked and bane fall back to poeng). The
        // parsed øvelse names and the API's disciplines are different
        // vocabularies, so the entry resolves through the comp's own API
        // rows — the year JSON is cached by the page's fetcher, and the
        // comp's detailBase carries its branch so a cross-branch
        // resultfile resolves its own data. Nothing resolves (DNS/DNF/
        // DSQ, unmatched, fetch failed) → a plain open.
        var hostDetailBase = String(config.dataBase || '').replace(/\/[^/]*$/, '/detaljer$&');
        var resultfileHost = StandplassResultfileModal.ensureDialog({
            idPrefix: config.idPrefix,
            root: root,
            detailBase: hostDetailBase,
            onPerson: function (btn, comp) {
                var year = comp && comp.year ? Number(comp.year) : null;
                // The stevne's branch decides the opening chart (the
                // bane/unranked-vs-ranked-felt rule): a person clicked in
                // a banestevne's resultfile opens on poeng, even when
                // nothing resolves. The comp's detailBase carries its
                // branch; a main-table resultfile carries none and falls
                // back to the page's own.
                var compMetric = String(comp && comp.detailBase || hostDetailBase).indexOf('/bane') >= 0
                    ? 'score' : 'rankingScore';
                function plainOpen() {
                    // Unresolved clicks still open on the comp's year —
                    // the member's context; the page default only when the
                    // comp itself is unknown.
                    personModal.open(btn, {
                        personId: btn.dataset.personId,
                        personName: btn.dataset.personName,
                        year: year,
                        metric: compMetric
                    });
                }
                if (!comp || !comp.id || !year) { plainOpen(); return; }
                fetcher.fetchYear(String(comp.detailBase || hostDetailBase).replace('/detaljer', ''), year)
                    .then(function (yearData) {
                        var spec = StandplassPersonModal.resolveResultfileEntry(yearData,
                            comp.id, btn.dataset.personId,
                            btn.dataset.sum != null ? btn.dataset.sum : null);
                        personModal.open(btn, {
                            personId: btn.dataset.personId,
                            personName: btn.dataset.personName,
                            initialDisc: spec ? spec.discipline : null,
                            entry: spec,
                            year: year,
                            metric: compMetric
                        });
                    }, plainOpen);
            }
        });

        rowsEl.addEventListener('click', function (e) {
            var btn = e.target.closest('.stevner-resultfile-btn');
            if (!btn) { return; }
            resultfileHost.open({
                id: btn.dataset.compId,
                year: activeYear,
                title: btn.dataset.title || '',
                resultFileUrl: btn.dataset.resultfile || null
            });
        });

        rowsEl.addEventListener('click', function (e) {
            var btn = e.target.closest('.stevner-comp-btn');
            if (!btn) { return; }
            compModalHost.open(btn.dataset.compId, btn.textContent);
        });

        rowsEl.addEventListener('click', function (e) {
            var btn = e.target.closest('.stevner-person-btn');
            if (!btn) { return; }
            personModal.open(btn, {
                personId: btn.dataset.personId,
                personName: btn.dataset.personName,
                initialDisc: btn.dataset.discipline || null,
                entry: btn.dataset.date ? {
                    date: btn.dataset.date,
                    competitionId: btn.dataset.compId,
                    discipline: btn.dataset.discipline,
                    class: btn.dataset.class || null
                } : null
            });
        });

        rowsEl.addEventListener('click', function (e) {
            var btn = e.target.closest('.stevner-collapse-btn');
            if (btn) {
                var card = btn.closest('.ranking-card');
                var collapsed = card.classList.toggle('ranking-card--collapsed');
                card.querySelector('table').hidden = collapsed;
                btn.setAttribute('aria-expanded', String(!collapsed));
                btn.setAttribute('aria-label', flipCollapseAriaLabel(btn.getAttribute('aria-label')));
                return;
            }
            if (e.target.classList.contains('stevner-collapse-all-btn')) {
                var allCollapsed = rowsEl.querySelectorAll('.ranking-card:not(.ranking-card--collapsed)').length === 0;
                Array.prototype.forEach.call(rowsEl.querySelectorAll('.ranking-card'), function (c) {
                    c.classList.toggle('ranking-card--collapsed', !allCollapsed);
                    c.querySelector('table').hidden = !allCollapsed;
                    var cardBtn = c.querySelector('.stevner-collapse-btn');
                    cardBtn.setAttribute('aria-expanded', String(allCollapsed));
                    cardBtn.setAttribute('aria-label', flipCollapseAriaLabel(cardBtn.getAttribute('aria-label')));
                });
                e.target.textContent = allCollapsed ? 'Fold alle' : 'Åpne alle';
            }
        });

        personModal.openFromUrl();
    }

    return { init: init, normalizeClub: normalizeClub, matchesClub: matchesClub,
        resolveKlubbParam: resolveKlubbParam, resolveSlugElements: resolveSlugElements,
        flattenRows: flattenRows,
        buildCompetitionCards: buildCompetitionCards, matchesCompetition: matchesCompetition,
        groupCompetitionRows: groupCompetitionRows,
        competitionStats: competitionStats, countUniqueShooters: countUniqueShooters,
        competitionCardTableSpec: competitionCardTableSpec, overallStatsBar: overallStatsBar,
        statsLine: statsLine, formatUpdated: formatUpdated, cardLinksHtml: cardLinksHtml,
        flipCollapseAriaLabel: flipCollapseAriaLabel };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassStevnerPage;
}
