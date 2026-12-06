'use strict';
var assert = require('node:assert');
var StandplassEmbed = require('../../public/embed.js');

assert.deepStrictEqual(Object.keys(StandplassEmbed.VIEWS).sort(), ['bane', 'felt', 'klubbkort', 'terminliste']);
assert.strictEqual(StandplassEmbed.VIEWS.felt.dataBase, '/data/felt');
assert.strictEqual(StandplassEmbed.VIEWS.bane.dataBase, '/data/bane');
assert.strictEqual(StandplassEmbed.VIEWS.terminliste.title, 'Terminliste');
assert.strictEqual(StandplassEmbed.VIEWS.terminliste.dataBase, undefined, 'terminliste has no static JSON, unlike felt/bane');
assert.strictEqual(StandplassEmbed.VIEWS.klubbkort.title, 'Klubbkort');
assert.strictEqual(StandplassEmbed.VIEWS.klubbkort.dataBase, '/data/sammendrag',
    'klubbkort reads the committed sammendrag artifacts');

var markup = StandplassEmbed.buildMarkup('felt', 'felt');
assert.ok(markup.indexOf('<h1 class="section-title">Feltskyting</h1>') !== -1);
assert.ok(markup.indexOf('id="felt-year"') !== -1, 'ids must be parameterized by idPrefix');
assert.ok(markup.indexOf('id="felt-rows"') !== -1);
assert.ok(markup.indexOf('id="felt-person-modal"') !== -1);
assert.ok(markup.indexOf('id="felt-embed-builder"') !== -1);

// The shared "Kolonner" picker button is NOT buildMarkup's to emit:
// it lives in the stats bar (stevner-page.js's overallStatsBar, next to
// "Fold alle") — emitted per render, after the dependencies load, and
// discovered by wirePicker through its data-dt-picker attribute. The
// embed markup must stay picker-free.
assert.ok(markup.indexOf('dt-picker') === -1, 'buildMarkup emits no picker markup (the stats bar owns it)');

var baneMarkup = StandplassEmbed.buildMarkup('bane', 'bane');
assert.ok(baneMarkup.indexOf('<h1 class="section-title">Baneskyting</h1>') !== -1);
assert.ok(baneMarkup.indexOf('id="bane-rows"') !== -1);
assert.ok(baneMarkup.indexOf('dt-picker') === -1, 'bane markup stays picker-free too');

// A second felt instance with a different idPrefix (multiple embeds of the
// same view on one host page) must not collide on element ids.
var secondInstance = StandplassEmbed.buildMarkup('felt-widget-2', 'felt');
assert.ok(secondInstance.indexOf('id="felt-widget-2-rows"') !== -1);

assert.strictEqual(StandplassEmbed.esc('<script>alert(1)</script>'), '&lt;script&gt;alert(1)&lt;/script&gt;');
assert.strictEqual(StandplassEmbed.esc('"quoted"'), '&quot;quoted&quot;');

assert.strictEqual(StandplassEmbed.safeIdPrefix('felt-widget-2', 'felt'), 'felt-widget-2', 'a safe id passes through unchanged');
assert.strictEqual(StandplassEmbed.safeIdPrefix('x" onmouseover="alert(1)', 'felt'), 'felt', 'an unsafe id falls back to the view name');
assert.strictEqual(StandplassEmbed.safeIdPrefix('', 'bane'), 'bane', 'an empty id falls back to the view name');

// The embed's dynamically loaded dependencies must include the shared
// base — and since the base no longer depends on any other table
// renderer, table-renderer.js must NOT be in the list (it was retired;
// loading it would 404 inside host pages). DEPENDENCY_PATHS is
// module-internal, so this reads the source text.
var fs = require('fs');
var path = require('path');
var embedSource = fs.readFileSync(path.resolve(__dirname, '../..', 'public', 'embed.js'), 'utf8');
var dtIdx = embedSource.indexOf("'/js/data-table.js'");
assert.ok(dtIdx !== -1, 'embed.js loads data-table.js');
assert.ok(embedSource.indexOf("'/js/resultfile-modal.js'") !== -1,
    'embed.js loads resultfile-modal.js (the stevne cards\' Resultatfil action)');
assert.ok(embedSource.indexOf("'/js/person-aliases.js'") !== -1,
    'embed.js loads person-aliases.js (merged-account ID resolution for the person modal)');
assert.ok(embedSource.indexOf("'/js/table-renderer.js'") === -1,
    'embed.js must not load the retired table-renderer.js');

// --- countPath: where an embed's usage beacon lands -------------------
// /embed/<hostname>/<view> in GoatCounter, or null when the host must
// not be counted: the site's own domain (its pages are already
// pageview-counted by site-chrome.js's script) and local dev hosts, so
// the localhost embed-check rig never pollutes real usage numbers.
assert.strictEqual(StandplassEmbed.countPath('example.com', 'felt'), '/embed/example.com/felt');
assert.strictEqual(StandplassEmbed.countPath('www.example.com', 'bane'), '/embed/www.example.com/bane',
    'a www-prefixed host is its own hostname');
assert.strictEqual(StandplassEmbed.countPath('klubb.example.com', 'terminliste'), '/embed/klubb.example.com/terminliste',
    'ordinary subdomains are not special-cased');
assert.strictEqual(StandplassEmbed.countPath('', 'felt'), null, 'empty hostname (a file:// page) is skipped');
assert.strictEqual(StandplassEmbed.countPath('standplass.com', 'felt'), null, 'the site\'s own domain is never counted');
assert.strictEqual(StandplassEmbed.countPath('localhost', 'felt'), null);
assert.strictEqual(StandplassEmbed.countPath('app.localhost', 'felt'), null, '*.localhost subdomains are local dev');
assert.strictEqual(StandplassEmbed.countPath('127.0.0.1', 'felt'), null, 'IPv4 loopback');
assert.strictEqual(StandplassEmbed.countPath('127.42.0.9', 'felt'), null, 'the whole 127.* range is loopback');
assert.strictEqual(StandplassEmbed.countPath('::1', 'felt'), null, 'IPv6 loopback');
assert.strictEqual(StandplassEmbed.countPath('[::1]', 'felt'), null,
    'IPv6 loopback in its URL-serialized bracketed form -- what location.hostname actually reports');

// --- footerMarkup: the attribution link every embed appends -----------
// Known views deep-link to that view's standplass.com page. Anything
// else -- including a hostile attribute value -- links to the homepage,
// with the raw value never interpolated anywhere in the markup.
assert.strictEqual(StandplassEmbed.footerMarkup('felt'),
    '<a class="sp-embed-footer" href="https://standplass.com/felt" target="_blank" rel="noopener">Powered by standplass.com</a>');
assert.strictEqual(StandplassEmbed.footerMarkup('terminliste'),
    '<a class="sp-embed-footer" href="https://standplass.com/terminliste" target="_blank" rel="noopener">Powered by standplass.com</a>');
// klubbkort has no standalone page on standplass.com -- its footer
// deep-links to the klubbstatistikk page instead (the club card's
// home), the same hardcoded-canonical rationale as every footer href.
assert.strictEqual(StandplassEmbed.footerMarkup('klubbkort'),
    '<a class="sp-embed-footer" href="https://standplass.com/klubbstatistikk" target="_blank" rel="noopener">Powered by standplass.com</a>');
var hostileFooter = StandplassEmbed.footerMarkup('"><script>alert(1)</script>');
assert.strictEqual(hostileFooter,
    '<a class="sp-embed-footer" href="https://standplass.com" target="_blank" rel="noopener">Powered by standplass.com</a>',
    'an unknown view links to the homepage');
assert.strictEqual(hostileFooter.indexOf('alert(1)'), -1,
    'the raw attribute value never appears in the footer markup');
assert.strictEqual(StandplassEmbed.footerMarkup(),
    '<a class="sp-embed-footer" href="https://standplass.com" target="_blank" rel="noopener">Powered by standplass.com</a>',
    'an absent view attribute also links to the homepage');

// --- Wiring pins (source-scan) -----------------------------------------
// The DOM half of both features can't run under Node (no custom
// element, no location), so -- same precedent as the DEPENDENCY_PATHS
// pins above -- the wiring is pinned by its source text: the beacon
// is a fire-and-forget Image() to GoatCounter's count endpoint with
// referrerPolicy 'origin' (the referrer column stays hostname-only,
// matching the hostname-only path), and appendFooter carries the same
// own-domain skip countPath's skip list uses. appendFooter must be
// called from all three mount points (unknown-view, normal,
// load-failure) so the footer is present in every state.
assert.ok(embedSource.indexOf('countPath(window.location.hostname, view)') !== -1,
    'the beacon path comes from the tested countPath helper');
assert.ok(embedSource.indexOf('referrerPolicy = \'origin\'') !== -1,
    'the beacon sends its referrer origin-only');
assert.ok(embedSource.indexOf('https://standplass.goatcounter.com/count') !== -1,
    'the beacon targets the GoatCounter count endpoint');
assert.ok(embedSource.indexOf('new Image()') !== -1,
    'the beacon is an Image() fire-and-forget request');
assert.ok(embedSource.indexOf("'&r=' + encodeURIComponent(window.location.origin)") !== -1,
    'the beacon passes the embedding page\'s origin as r= — GoatCounter\'s /count reads the referrer from the r param only, never the Referer header');
var appendFooterIdx = embedSource.indexOf('function appendFooter');
assert.ok(appendFooterIdx !== -1, 'appendFooter exists (footer wiring)');
// --- Anchored own-domain predicate (source-scan) ------------------------
// Both own-domain checks in embed.js use the anchored regex
// site-chrome.js uses (/^standplass\.com$/.test(hostname)) instead of
// plain === equality — identical semantics, one idiom shared across
// the two files, which stay otherwise independent. Pinned at both
// sites: countPath's skip list and appendFooter's guard.
var OWN_DOMAIN_RE = '/^standplass\\.com$/';
var countPathIdx = embedSource.indexOf('function countPath');
assert.ok(countPathIdx !== -1, 'countPath exists');
assert.ok(embedSource.indexOf(OWN_DOMAIN_RE + '.test(hostname)', countPathIdx) !== -1,
    'countPath skips the own domain with the anchored predicate');
assert.ok(embedSource.indexOf(OWN_DOMAIN_RE + '.test(window.location.hostname)', appendFooterIdx) !== -1,
    'appendFooter never renders the footer on the site\'s own domain (anchored predicate)');
assert.strictEqual(embedSource.split(OWN_DOMAIN_RE + '.test(').length - 1, 2,
    'exactly two own-domain checks in embed.js, both anchored');
assert.strictEqual((embedSource.match(/appendFooter\(/g) || []).length, 4,
    'appendFooter: one definition + three call sites (unknown-view, normal, load-failure)');
var unknownViewIdx = embedSource.indexOf('Ukjent visning for &lt;standplass-results&gt;');
assert.ok(unknownViewIdx !== -1, 'the unknown-view error path exists');
assert.ok(embedSource.indexOf('attachStyles(shadow, true)', unknownViewIdx) !== -1,
    'the unknown-view path attaches the stylesheets so the error-state footer is styled too');
// The unknown-view branch paints its error <p> and footer synchronously
// while attachStyles' <link>s load asynchronously — on a cold cache the
// host page's typography would flash first. The branch inlines a
// synchronous critical <style> into the shadow root (scoped there, so
// nothing leaks to the host page) covering exactly what that state
// needs: the :host surface/text/font for the <p> and the footer link's
// own rule. Pinned by source text, same as the wiring pins above.
var criticalStyleIdx = embedSource.indexOf('var CRITICAL_ERROR_STYLE = \'<style>\'');
assert.ok(criticalStyleIdx !== -1,
    'the critical style block for the unknown-view state exists');
var criticalStyleEnd = embedSource.indexOf('</style>\';', criticalStyleIdx);
assert.ok(criticalStyleEnd !== -1, 'the critical style block is a closed <style> string');
var criticalStyle = embedSource.slice(criticalStyleIdx, criticalStyleEnd);
assert.ok(criticalStyle.indexOf(':host{display:block;') !== -1,
    'the critical block carries the :host surface/text/font the error <p> renders in');
assert.ok(criticalStyle.indexOf('.sp-embed-footer{') !== -1,
    'the critical block styles the footer link');
assert.ok(criticalStyle.indexOf('.sp-embed-footer:hover{') !== -1,
    'the critical block carries the footer hover color');
assert.ok(criticalStyle.indexOf('.sp-embed-footer:focus-visible{') !== -1,
    'the critical block carries the footer focus ring');
assert.ok(criticalStyle.indexOf('var(--') === -1,
    'the critical block uses bare literals — var() would resolve host-page custom properties before the sheets load');
assert.ok(embedSource.indexOf('shadow.innerHTML = CRITICAL_ERROR_STYLE') !== -1,
    'the unknown-view branch inlines the critical style into its shadow root');

// --- klubbkort view wiring (source-scan) ------------------------------
// The fourth view's dispatch, mirroring the terminliste special-casing:
// buildMarkupFor routes klubbkort to StandplassKlubbkortPage.buildMarkup,
// initFor routes it to StandplassKlubbkortPage.init.
assert.ok(embedSource.indexOf('StandplassKlubbkortPage.buildMarkup') !== -1,
    'buildMarkupFor dispatches klubbkort to StandplassKlubbkortPage.buildMarkup');
assert.ok(embedSource.indexOf('StandplassKlubbkortPage.init') !== -1,
    'initFor dispatches klubbkort to StandplassKlubbkortPage.init');
// DEPENDENCY_PATHS gained exactly the klubbkort view's own scripts
// (/js/chart.js was added earlier in this same branch, by the chart
// extraction task, so only these two entries came from the klubbkort
// task) -- klubber.json markup comes from club-summary.js, the page
// glue from klubbkort-page.js.
assert.ok(embedSource.indexOf("'/js/club-summary.js'") !== -1,
    'embed.js loads club-summary.js (the klubbkort markup builders)');
assert.ok(embedSource.indexOf("'/js/klubbkort-page.js'") !== -1,
    'embed.js loads klubbkort-page.js (the klubbkort page glue)');
// The rig page exists and mounts the view, following the existing
// embed-check case pages.
var klubbkortRig = fs.readFileSync(path.resolve(__dirname, '../..', 'embed-check', 'klubbkort.html'), 'utf8');
assert.ok(klubbkortRig.indexOf('view="klubbkort"') !== -1,
    'embed-check/klubbkort.html mounts a view="klubbkort" element');
assert.ok(klubbkortRig.indexOf('klubb="Sogndal Pistolklubb"') !== -1,
    'the rig page covers a real club from the committed artifact');
assert.ok(klubbkortRig.indexOf('klubb="Finnes ikke"') !== -1,
    'the rig page covers the not-found state too');

console.log('embed.test.js: all assertions passed');
