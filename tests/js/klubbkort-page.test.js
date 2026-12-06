'use strict';
var assert = require('node:assert');
var fs = require('node:fs');
var path = require('node:path');
// resolveClub matches through StandplassStevnerPage.normalizeClub (the
// existing exported folder) -- shim the browser global before
// requiring, the same way terminliste-page.test.js shims format.js.
global.StandplassStevnerPage = require('../../public/js/stevner-page.js');
var KP = require('../../public/js/klubbkort-page.js');

// A klubber.json-shaped map: real display-name keys, entry values.
var klubber = {
    'Sogndal Pistolklubb': { w12: { starter: 68 } },
    'Stavanger Skytterklubb': { w12: { starter: 1 } },
    'Stavanger Pistolklubb': { w12: { starter: 2 } },
    'Ås Skytterlag': { w12: { starter: 3 } }
};

// Exact artifact-key match wins, even when the same param would also
// substring-match other clubs (Stavanger is ambiguous as a substring).
var exact = KP.resolveClub(klubber, 'Stavanger Skytterklubb');
assert.strictEqual(exact.name, 'Stavanger Skytterklubb');
assert.strictEqual(exact.entry, klubber['Stavanger Skytterklubb'], 'the exact artifact entry is returned');

// Unique normalized-substring match: case-insensitive, æøå folded to
// plain letters (normalizeClub's rules).
var sub = KP.resolveClub(klubber, 'sogndal');
assert.strictEqual(sub.name, 'Sogndal Pistolklubb');
assert.strictEqual(sub.entry, klubber['Sogndal Pistolklubb']);
var folded = KP.resolveClub(klubber, 'ås skytterlag');
assert.strictEqual(folded.name, 'Ås Skytterlag', 'æøå must fold exactly like normalizeClub');

// No match at all -> null.
assert.strictEqual(KP.resolveClub(klubber, 'Bergen'), null, 'no match resolves to null');

// Ambiguous substring (2+ clubs) -> null, never a silent first pick.
assert.strictEqual(KP.resolveClub(klubber, 'stavanger'), null, 'an ambiguous substring match resolves to null');

// Empty/absent param -> null (no club at all shows the not-found state).
assert.strictEqual(KP.resolveClub(klubber, ''), null, 'empty-string param resolves to null');
assert.strictEqual(KP.resolveClub(klubber, null), null, 'absent param resolves to null');
assert.strictEqual(KP.resolveClub(klubber, undefined), null, 'undefined param resolves to null');
// A param that normalizes to the empty string substring-matches every
// club via indexOf('') -- that must stay ambiguous-null, not "first".
assert.strictEqual(KP.resolveClub(klubber, '!!!'), null, 'an empty-normalizing param never widens to a club');

// buildMarkup: the idPrefix-parameterized shape, including the
// -embed-builder div mountDirect's unconditional builder wiring
// requires from every view (the terminliste contract).
var markup = KP.buildMarkup('kk');
assert.ok(markup.indexOf('id="kk-summary"') !== -1, 'the summary mount div is parameterized by idPrefix');
assert.ok(markup.indexOf('id="kk-embed-builder"') !== -1,
    'the -embed-builder div is required by mountDirect\'s unconditional builder wiring');
var second = KP.buildMarkup('kk2');
assert.ok(second.indexOf('id="kk2-summary"') !== -1, 'a second instance must not collide on element ids');

// --- DOM wiring pins (source-scan) -------------------------------------
// The DOM half can't run under Node (no custom element, no fetch), so
// -- same precedent as embed.test.js's wiring pins -- the wiring is
// pinned by its source text.
var source = fs.readFileSync(path.resolve(__dirname, '../..', 'public', 'js', 'klubbkort-page.js'), 'utf8');

// The artifact fetch: klubber.json under the view's dataBase.
assert.ok(source.indexOf("dataBase + '/klubber.json'") !== -1,
    'init fetches {dataBase}/klubber.json');
// Module-level cached fetch, the Task 8 fetchClubSummaryArtifact
// pattern (one per page load, rejections cached with a no-op catch).
assert.ok(/var \w+Promise = null;/.test(source),
    'the artifact fetch is module-level cached');
assert.ok(/Promise\b[^;]*\n?[^']*\.catch\(function \(\) \{ \}\);/.test(source) || /\.catch\(function \(\) \{ \}\)/.test(source),
    'the cached promise carries the no-op rejection catch');

// Rendering: found -> clubSummaryMarkup, not found -> notFoundMarkup.
assert.ok(source.indexOf('StandplassClubSummary.clubSummaryMarkup(') !== -1,
    'a resolved club mounts clubSummaryMarkup');
assert.ok(source.indexOf('StandplassClubSummary.notFoundMarkup()') !== -1,
    'an unresolved club mounts notFoundMarkup');

// The link rewrite: clubSummaryMarkup bakes a relative
// /klubbstatistikk?klubb=… href, which on a 3rd-party host would
// resolve against the host page -- init must rewrite the
// a.club-summary-link href to the canonical absolute URL after mount.
assert.ok(source.indexOf('.club-summary-link') !== -1,
    'init finds the baked .club-summary-link');
var canonicalIdx = source.indexOf("'https://standplass.com/klubbstatistikk?klubb='");
assert.ok(canonicalIdx !== -1,
    'the rewritten href targets the canonical klubbstatistikk URL');
assert.ok(source.indexOf('encodeURIComponent(', canonicalIdx) !== -1,
    'the club name is URL-encoded into the rewritten href');

console.log('klubbkort-page.test.js: all assertions passed');
