// public/js/klubbkort-page.js
//
// Page glue for the klubbkort embed view (view="klubbkort"): one
// club's summary card, rendered from the committed sammendrag
// artifacts (public/data/sammendrag/klubber.json — the same data the
// klubbstatistikk drilldown's Sammendrag tab mounts). The klubb is
// resolved from the ?klubb= URL param (the custom element syncs its
// klubb="…" attribute into urlState before initFor; mountDirect reads
// the page URL), and an unmatched club renders the card's
// not-found state rather than silently widening.
//
// There is no standalone /klubbkort page on standplass.com — this
// engine exists only for the embed (the footer and snippet fallback
// links therefore point at /klubbstatistikk).
var StandplassKlubbkortPage = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // Resolves a ?klubb= param against a klubber.json club map.
    // Exact artifact-key match first; then a UNIQUE normalized-
    // substring match (StandplassStevnerPage.normalizeClub's folding —
    // the same convention ?klubb= uses everywhere else). Null on no
    // match, on an ambiguous match (2+ clubs — never a silent first
    // pick), and on an empty/absent param. Pure: klubber maps and the
    // param both come from data/attributes, never the DOM.
    function resolveClub(klubber, klubbParam) {
        if (!klubber || klubbParam == null) { return null; }
        var param = String(klubbParam);
        if (!param) { return null; }
        if (Object.prototype.hasOwnProperty.call(klubber, param) && klubber[param] != null) {
            return { name: param, entry: klubber[param] };
        }
        var needle = StandplassStevnerPage.normalizeClub(param);
        if (!needle) { return null; }
        var matches = Object.keys(klubber).filter(function (name) {
            return StandplassStevnerPage.normalizeClub(name).indexOf(needle) !== -1;
        });
        if (matches.length !== 1) { return null; }
        return { name: matches[0], entry: klubber[matches[0]] };
    }

    // Module-level cached fetch of {dataBase}/klubber.json — the Task
    // 8 fetchClubSummaryArtifact pattern: one fetch per page load,
    // shared across every instance and re-render on the page.
    // Rejections cache too (the muted error message is the view's
    // honest state until the next page load); the no-op catch keeps a
    // rejection nobody observes yet from surfacing as an unhandled
    // rejection, while mounters attach their own handlers. dataBase
    // is captured from the first caller — every instance of this view
    // on one page passes the same string.
    var klubberArtifactPromise = null;
    function fetchKlubberArtifact(dataBase, fetchImpl) {
        if (!klubberArtifactPromise) {
            klubberArtifactPromise = fetchImpl(dataBase + '/klubber.json').then(function (res) {
                if (!res.ok) { throw new Error('Failed to fetch club summary artifact: ' + res.status); }
                return res.json();
            });
            klubberArtifactPromise.catch(function () { });
        }
        return klubberArtifactPromise;
    }

    // The view's markup. Same shape as terminliste-page.js's
    // buildMarkup (container, section chrome, the view's own mount
    // divs), parameterized by idPrefix so two instances on one host
    // page never collide on element ids. The header is an EMPTY h1 +
    // lead pair — init fills them after resolving the club (the embed
    // says WHICH club it is, not "Klubbkort"); while the artifact
    // loads the summary div's "Laster klubbort…" line shows and the
    // header stays empty. The -embed-builder div is required by
    // mountDirect's unconditional builder wiring in embed.js (the
    // terminliste contract) — without it, that call throws on a
    // direct-mounted page.
    function buildMarkup(idPrefix) {
        return '<div class="container">'
            + '<h1 class="section-title" id="' + idPrefix + '-title"></h1>'
            + '<p class="section-lead" id="' + idPrefix + '-lead"></p>'
            + '<div id="' + idPrefix + '-summary"><p class="ranking-status-msg">Laster klubbort…</p></div>'
            + '<div id="' + idPrefix + '-embed-builder"></div>'
            + '</div>';
    }

    // config: {view, dataBase, origin, idPrefix, root, urlState, …}
    // as both embed.js adapters pass it. Renders into
    // {idPrefix}-summary inside config.root; the chart renders inline
    // via StandplassChart (already a dependency), so mounting the
    // markup is all this does.
    function init(config) {
        var root = config.root || document;
        var id = function (suffix) { return root.getElementById(config.idPrefix + suffix); };
        var summaryEl = id('-summary');
        var titleEl = id('-title');
        var leadEl = id('-lead');
        var params = new URLSearchParams(config.urlState.getSearch());
        var klubbParam = params.get('klubb');

        function render(artifact) {
            var klubber = artifact && artifact.klubber ? artifact.klubber : {};
            var resolved = resolveClub(klubber, klubbParam);
            if (!resolved) {
                // Not found: the header carries the message, the lead
                // clears, and the body keeps the card's not-found
                // state.
                if (titleEl) { titleEl.textContent = 'Fant ikke klubben'; }
                if (leadEl) { leadEl.textContent = ''; }
                summaryEl.innerHTML = StandplassClubSummary.notFoundMarkup();
                return;
            }
            // Found: the header names the club (textContent — the
            // name lands escaped by construction), the lead states the
            // source.
            if (titleEl) { titleEl.textContent = resolved.name; }
            if (leadEl) {
                leadEl.textContent = 'Sammendrag for ' + resolved.name + '. Data er hentet fra skyting.no.';
            }
            summaryEl.innerHTML = StandplassClubSummary.clubSummaryMarkup(resolved.name, resolved.entry);
            // Patch the summary link: clubSummaryMarkup bakes a
            // relative /klubbstatistikk?klubb=… href, which on a
            // 3rd-party host resolves against the host page's own
            // domain — rewrite it to the canonical site, the same
            // hardcoded-canonical rationale as embed.js's footer.
            var link = summaryEl.querySelector('.club-summary-link');
            if (link) {
                link.setAttribute('href', 'https://standplass.com/klubbstatistikk?klubb=' + encodeURIComponent(resolved.name));
            }
        }

        fetchKlubberArtifact(config.dataBase, window.fetch.bind(window)).then(render, function () {
            summaryEl.innerHTML = '<p class="ranking-status-msg ranking-error">' + esc('Kunne ikke laste klubbkort.') + '</p>';
        });
    }

    return {
        resolveClub: resolveClub,
        buildMarkup: buildMarkup,
        init: init
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassKlubbkortPage;
}
