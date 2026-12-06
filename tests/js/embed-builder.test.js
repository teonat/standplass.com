'use strict';
var assert = require('node:assert');
var StandplassEmbedBuilder = require('../../public/js/embed-builder.js');

var snippet = StandplassEmbedBuilder.buildSnippet('felt', '?klubb=eksempel&club=eksempelklubb');
assert.ok(snippet.indexOf('<standplass-results') !== -1, 'should emit a <standplass-results> element');
assert.ok(snippet.indexOf('view="felt"') !== -1);
assert.ok(snippet.indexOf('klubb="eksempel"') !== -1);
assert.ok(snippet.indexOf('club="eksempelklubb"') !== -1);
assert.ok(snippet.indexOf('<script src="https://standplass.com/embed.js"></script>') !== -1);

// Transient URL state must not be baked into the snippet.
var modalSnippet = StandplassEmbedBuilder.buildSnippet('felt', '?person=42&year=2025&klubb=eksempel');
assert.ok(modalSnippet.indexOf('person') === -1, 'should not carry ?person into the snippet');
assert.ok(modalSnippet.indexOf('year') === -1, 'should not carry ?year into the snippet');
assert.ok(modalSnippet.indexOf('klubb="eksempel"') !== -1);

// A hostile param key must not become an attribute.
var injected = StandplassEmbedBuilder.buildSnippet('felt', '?" onmouseover="alert(1)=1');
assert.ok(injected.indexOf('onmouseover') === -1, 'should not emit attributes for unknown/unsafe keys');

var emptySnippet = StandplassEmbedBuilder.buildSnippet('bane', '');
assert.ok(emptySnippet.indexOf('view="bane"') !== -1);
assert.ok(emptySnippet.indexOf('sync-url') === -1, 'sync-url is opt-in, never emitted by default');

// klubbkort: the snippet carries the club as an HTML-escaped attribute
// (the established convention for every view -- never URL-encoded),
// transient params stay excluded, and the fallback link points at
// klubbstatistikk (there is no standalone /klubbkort page).
var klubbkortSnippet = StandplassEmbedBuilder.buildSnippet('klubbkort', '?klubb=Some Club&person=42&year=2025');
assert.ok(klubbkortSnippet.indexOf('view="klubbkort"') !== -1);
assert.ok(klubbkortSnippet.indexOf('klubb="Some Club"') !== -1);
assert.ok(klubbkortSnippet.indexOf('person') === -1, 'should not carry ?person into the snippet');
assert.ok(klubbkortSnippet.indexOf('year') === -1, 'should not carry ?year into the snippet');
assert.ok(klubbkortSnippet.indexOf('https://standplass.com/klubbstatistikk') !== -1,
    'the klubbkort fallback link points at klubbstatistikk');
assert.ok(klubbkortSnippet.indexOf('https://standplass.com/klubbkort') === -1,
    'there is no /klubbkort page for the fallback link to point at');

// A club value with attribute-significant characters is HTML-escaped
// (escapeAttr), same convention as every other view. The & and " are
// percent-encoded in the input search string — a raw & would split
// the query param.
var escapedSnippet = StandplassEmbedBuilder.buildSnippet('klubbkort', '?klubb=A%20%26%20B%20%22C%22');
assert.ok(escapedSnippet.indexOf('klubb="A &amp; B &quot;C&quot;"') !== -1,
    'the klubb attribute value is HTML-escaped, not URL-encoded');

console.log('embed-builder.test.js: all assertions passed');
