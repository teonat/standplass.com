'use strict';
// The person modal pair references globals from sibling scripts:
// StandplassRankingBand (rankingScore dot colors — the felt default
// metric), StandplassFilterWidgets (the modal's filter row),
// StandplassDataTable (the contests table). A host page that includes
// the controller but misses one of those dies mid-open: the
// rankingScore chart throws in dotColor, killing the chart AND the
// contests table rendered after it in the same open path, while the
// other metrics still draw (mesterskap Task-6 miss, owner QA
// 2026-11-22). This guards every host page against that class of
// miss. Embed-mounted pages (felt/bane) load their scripts through
// embed.js and carry no host tags — out of scope here.
var assert = require('node:assert');
var fs = require('node:fs');
var path = require('node:path');

var REQUIRED = [
    '/js/person-modal.js',
    '/js/person-aliases.js',
    '/js/person-modal-controller.js',
    '/js/ranking-band.js',
    '/js/data-table.js',
    '/js/filter-widgets.js',
    '/js/url-state.js',
    // The Sammendrag tab's markup builder — person-modal.js consumes
    // StandplassClubSummary.personSummaryMarkup at call time (the
    // renderChart→StandplassRankingBand precedent), so a host page
    // missing it dies on the first Sammendrag open.
    '/js/club-summary.js'
];

function hostPages(dir) {
    return fs.readdirSync(dir)
        .filter(function (f) { return f.slice(-5) === '.html'; })
        .map(function (f) { return path.join(dir, f); });
}

var pages = hostPages('public').concat(hostPages('public/mesterskap'));
var hosts = pages.filter(function (p) {
    return fs.readFileSync(p, 'utf8').indexOf('/js/person-modal-controller.js') !== -1;
});
assert.ok(hosts.length >= 4,
    'found the person-modal host pages (' + hosts.length + ') — update this test when a page stops hosting the modal');

hosts.forEach(function (p) {
    var html = fs.readFileSync(p, 'utf8');
    REQUIRED.forEach(function (script) {
        assert.ok(html.indexOf('src="' + script + '"') !== -1,
            p + ' hosts the person modal but does not load ' + script);
    });
});

// The Sammendrag tab's builder loads before person-modal.js on the
// pages that adopted it with the tab — the dependency-first convention
// every other REQUIRED entry follows. klubbstatistikk.html already
// loaded club-summary.js for its own drilldown Sammendrag panel (after
// the modal pair) and is deliberately out of this pin: the module
// consumes the global at call time, so tag order is convention, not a
// hard requirement there.
['klubb.html', 'mesterskap/index.html', 'nasjonalt.html'].forEach(function (rel) {
    var html = fs.readFileSync(path.join('public', rel), 'utf8');
    var summaryTag = html.indexOf('/js/club-summary.js');
    var modalTag = html.indexOf('/js/person-modal.js');
    assert.ok(summaryTag !== -1 && modalTag !== -1 && summaryTag < modalTag,
        'public/' + rel + ' loads /js/club-summary.js before /js/person-modal.js');
});

console.log('modal-host-scripts.test.js: all assertions passed');
