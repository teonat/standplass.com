'use strict';
var assert = require('node:assert');
var PA = require('../../public/js/person-aliases.js');

// ── buildResolver: pure lookup over the alias file shape ────────────────
// File data: {aliases: {oldId: canonicalId}, rejected: [[a, b]]}.
// Rejected pairs are generator-side review state — runtime ignores them.

var fileData = {
    aliases: {
        'old1': 'head',
        'old2': 'head',
        'x': 'y'
    },
    rejected: [['rejected-a', 'rejected-b']]
};
var frozen = JSON.parse(JSON.stringify(fileData));
var resolver = PA.buildResolver(fileData);

// An old id resolves to the canonical plus every sibling old id.
assert.deepStrictEqual(resolver.resolve('old1'),
    { canonical: 'head', ids: ['head', 'old1', 'old2'] },
    'old id -> canonical + all sibling olds');
// The canonical resolves to itself plus its olds.
assert.deepStrictEqual(resolver.resolve('head'),
    { canonical: 'head', ids: ['head', 'old1', 'old2'] },
    'canonical -> itself + olds');
// Independent clusters stay independent.
assert.deepStrictEqual(resolver.resolve('x'),
    { canonical: 'y', ids: ['x', 'y'] });
// Unknown ids resolve to themselves.
assert.deepStrictEqual(resolver.resolve('never-seen'),
    { canonical: 'never-seen', ids: ['never-seen'] },
    'unknown -> itself');
// Rejected pairs are not aliases at runtime.
assert.deepStrictEqual(resolver.resolve('rejected-a'),
    { canonical: 'rejected-a', ids: ['rejected-a'] },
    'rejected pairs ignored at runtime');
// buildResolver is pure: the input is not mutated.
assert.deepStrictEqual(fileData, frozen, 'input not mutated');

// Degraded shapes: null, missing keys, empty — everything identity.
[null, {}, { aliases: {} }, { rejected: [['a', 'b']] }].forEach(function (bad) {
    var r = PA.buildResolver(bad);
    assert.deepStrictEqual(r.resolve('anyone'),
        { canonical: 'anyone', ids: ['anyone'] },
        'identity resolver for ' + JSON.stringify(bad));
});

// A self-mapping entry (hand-edit slip) must not loop or lose ids.
var selfResolver = PA.buildResolver({ aliases: { 'a': 'a' } });
assert.deepStrictEqual(selfResolver.resolve('a'), { canonical: 'a', ids: ['a'] });

// canonicalOf: the bulk-canonicalization path club-stats rows take —
// a single lookup, no ID-set building.
var canonResolver = PA.buildResolver(fileData);
assert.strictEqual(canonResolver.canonicalOf('old1'), 'head',
    'old id -> canonical');
assert.strictEqual(canonResolver.canonicalOf('head'), 'head',
    'canonical -> itself');
assert.strictEqual(canonResolver.canonicalOf('never-seen'), 'never-seen',
    'unknown -> itself');
assert.strictEqual(canonResolver.canonicalOf(null), null,
    'null passes through untouched (rows without a personId)');

// ── load: one fetch, cached, URL shape, graceful degradation ────────────

var loadFetchCount = 0;
var loadData = { aliases: { 'load-old': 'load-head' }, rejected: [] };
function fakeLoadFetch(url) {
    loadFetchCount++;
    assert.strictEqual(url, 'https://embed.test/data/person-aliases.json',
        'load fetches {baseUrl}/data/person-aliases.json');
    return Promise.resolve({
        ok: true,
        json: function () { return Promise.resolve(loadData); }
    });
}

PA.load(fakeLoadFetch, 'https://embed.test')
    .then(function (r) {
        assert.deepStrictEqual(r.resolve('load-old'),
            { canonical: 'load-head', ids: ['load-head', 'load-old'] });
        // Module-level cache: a second load with a different fetch
        // impl still resolves without another request.
        var fetches = 0;
        return PA.load(function () {
            fetches++;
            return Promise.reject(new Error('must not be called'));
        }, 'https://embed.test').then(function (r2) {
            assert.strictEqual(r2, r, 'cached resolver instance reused');
            assert.strictEqual(fetches, 0, 'no refetch on cached load');
            assert.strictEqual(loadFetchCount, 1, 'exactly one fetch total');
        });
    })
    .then(function () {
        // A failing fetch degrades to the identity resolver, cached
        // (no retry storm) — the alias file is an enhancement, never a
        // page breaker.
        var failCount = 0;
        return PA.load(function failFetch() {
            failCount++;
            return Promise.reject(new Error('network down'));
        }, 'https://broken.test').then(function (r) {
            assert.deepStrictEqual(r.resolve('anyone'),
                { canonical: 'anyone', ids: ['anyone'] },
                'fetch failure -> identity resolver');
            return PA.load(function failFetch2() {
                failCount++;
                return Promise.reject(new Error('network still down'));
            }, 'https://broken.test').then(function (r2) {
                assert.strictEqual(failCount, 1,
                    'failed load is cached too — no retry storm');
            });
        });
    })
    .then(function () {
        // Non-OK responses degrade the same way.
        return PA.load(function notOkFetch() {
            return Promise.resolve({ ok: false, status: 404, json: function () {
                return Promise.reject(new Error('no body'));
            } });
        }, 'https://gone.test').then(function (r) {
            assert.deepStrictEqual(r.resolve('x'), { canonical: 'x', ids: ['x'] });
        });
    })
    .then(function () {
        console.log('person-aliases.test.js: all assertions passed');
    })
    .catch(function (err) {
        console.error(err);
        process.exit(1);
    });
