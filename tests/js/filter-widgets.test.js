'use strict';
var assert = require('node:assert');
var StandplassFilterWidgets = require('../../public/js/filter-widgets.js');

assert.strictEqual(StandplassFilterWidgets.esc('<script>'), '&lt;script&gt;');
assert.strictEqual(StandplassFilterWidgets.esc('O\'Brien & Co "Ltd"'), 'O&#39;Brien &amp; Co &quot;Ltd&quot;');
assert.strictEqual(StandplassFilterWidgets.esc(null), '');
assert.strictEqual(typeof StandplassFilterWidgets.makeComboHandlers, 'function');
assert.strictEqual(typeof StandplassFilterWidgets.makeTagComboHandlers, 'function');
assert.strictEqual(typeof StandplassFilterWidgets.makeCheckboxDropdown, 'function');

// wireClearAllFilters: resets run before widgets rebuild, before onDone --
// no DOM in this test environment, so a minimal addEventListener stand-in.
var clickHandler = null;
var fakeBtn = { addEventListener: function (evt, fn) { if (evt === 'click') { clickHandler = fn; } } };
var order = [];
var fakeWidget = { rebuild: function () { order.push('rebuild'); } };
StandplassFilterWidgets.wireClearAllFilters(
    fakeBtn,
    [function () { order.push('reset'); }],
    [fakeWidget],
    function () { order.push('done'); }
);
clickHandler();
assert.deepStrictEqual(order, ['reset', 'rebuild', 'done'], 'resets run, then widgets rebuild, then onDone');

// rowsToMaxHeight: the "Rader" select's row-count → CSS max-height math
// (~2.1rem per row + ~2rem thead; "Alle" uncaps entirely). DOM wiring
// (wireRowsSelect) is manual-QA per project convention.
assert.strictEqual(StandplassFilterWidgets.rowsToMaxHeight('15', 2.1, 2), '33.5rem');
assert.strictEqual(StandplassFilterWidgets.rowsToMaxHeight('30', 2.1, 2), '65.0rem');
assert.strictEqual(StandplassFilterWidgets.rowsToMaxHeight('50', 2.1, 2), '107.0rem');
assert.strictEqual(StandplassFilterWidgets.rowsToMaxHeight('all', 2.1, 2), 'none');
assert.strictEqual(StandplassFilterWidgets.rowsToMaxHeight('15'), '33.5rem', 'rowRem/headRem default to 2.1/2');
assert.strictEqual(typeof StandplassFilterWidgets.wireRowsSelect, 'function', 'wireRowsSelect exported');

// wireRowsSelect: applies the markup default on init and the select's
// value on change — and NEVER touches localStorage (owner ruling
// 2026-11-19: no persistence for now; each page opens at its own
// markup default, and a value left in storage by the pre-batch
// klubbstatistikk behavior must be ignored). Fake-DOM stand-in, same
// pattern as the wireClearAllFilters test above.
var rowsCalls = [];
var rowsSelect = {
    value: '30',
    options: [{ value: '15' }, { value: '30' }, { value: '50' }, { value: 'all' }],
    changeListener: null,
    addEventListener: function (evt, fn) { if (evt === 'change') { this.changeListener = fn; } }
};
var rowsStyle = {};
var rowsContent = { style: { setProperty: function (k, v) { rowsStyle[k] = v; } } };
var storageCalls = [];
global.localStorage = {
    getItem: function (k) { storageCalls.push('get:' + k); return '15'; },
    setItem: function (k, v) { storageCalls.push('set:' + k + '=' + v); }
};
StandplassFilterWidgets.wireRowsSelect({
    select: rowsSelect,
    contentEl: rowsContent,
    onChange: function (v) { rowsCalls.push(v); }
});
assert.deepStrictEqual(storageCalls, [], 'wireRowsSelect never reads or writes localStorage');
assert.strictEqual(rowsStyle['--club-stats-rows-max'], '65.0rem',
    'markup default (30) applied on init — stored 15 ignored');
assert.deepStrictEqual(rowsCalls, ['30'], 'onChange fired on initial apply');
rowsSelect.value = 'all';
rowsSelect.changeListener();
assert.strictEqual(rowsStyle['--club-stats-rows-max'], 'none', 'change applies the new value');
assert.deepStrictEqual(rowsCalls, ['30', 'all'], 'onChange fired on change');
assert.deepStrictEqual(storageCalls, [], 'still no storage writes after a change');
delete global.localStorage;

// labelForSelection: the closed button's label for a non-empty
// selection. ≤2 selected names the picks; >2 (or ANY selected id
// matching no listed item — a stale pick preserved across a year
// switch) falls back to the count label: one stale pick would blank
// the button and two would show a partial name list. Zero selected
// returns null — the empty state's labelEmpty/labelNone choice is
// the caller's (updateLabel), not the helper's.
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }, { id: 'b', name: 'Beta' }], ['a']), 'Alpha',
    'a single listed pick names it');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }, { id: 'b', name: 'Beta' }], ['b', 'a']), 'Alpha, Beta',
    'two listed picks join in item order');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }, { id: 'b', name: 'Beta' }, { id: 'c', name: 'Gamma' }],
    ['a', 'b', 'c']), '3 valgt',
    'three selected take the count label');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }], ['a', 'stale']), '2 valgt',
    'a stale id among two named picks falls back to the count label');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }], ['stale']), '1 valgt',
    'a lone stale pick shows the count, never a blank button');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }, { id: 'b', name: 'Beta' }], ['x', 'y']), '2 valgt',
    'two stale picks show the count, never a blank button');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [{ id: 'a', name: 'Alpha' }], []), null,
    'zero selected defers the empty label to the caller');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(
    [], []), null, 'no items and no selection defers to the caller');
assert.strictEqual(StandplassFilterWidgets.labelForSelection(null, ['a']), '1 valgt',
    'no listed items with a selection still counts');

// makeCheckboxDropdown's destroy contract: it removes EVERY listener it
// registered, not just the root outside-click. Batch-2's shared stevner
// picker re-wires a dropdown onto a long-lived STATIC button on every
// render (destroy-before-rewire) — a destroy that leaves the button's
// click listener behind accumulates one listener (plus one retained
// detached panel subtree, captured by the listener's closure) per
// re-wire, for the life of the page.
function countListeners(el, evt) {
    return el.listeners[evt] ? el.listeners[evt].length : 0;
}
function fakeDropdownEl() {
    return {
        listeners: {},
        addEventListener: function (evt, fn) {
            (this.listeners[evt] = this.listeners[evt] || []).push(fn);
        },
        removeEventListener: function (evt, fn) {
            var arr = this.listeners[evt] || [];
            var i = arr.indexOf(fn);
            if (i !== -1) { arr.splice(i, 1); }
        },
        // Panel reports hidden so rebuild() skips buildList — this test
        // pins listener bookkeeping, not list building.
        hasAttribute: function () { return true; },
        setAttribute: function () {},
        removeAttribute: function () {}
    };
}
var ddRoot = fakeDropdownEl();
var ddBtn = fakeDropdownEl();
ddBtn.getRootNode = function () { return ddRoot; };
ddBtn.parentElement = { contains: function () { return false; } };
var ddPanel = fakeDropdownEl();
var ddList = fakeDropdownEl();
var ddClearAll = fakeDropdownEl();
function makeTestDropdown() {
    return StandplassFilterWidgets.makeCheckboxDropdown({
        btn: ddBtn, panel: ddPanel, list: ddList, clearAllBtn: ddClearAll,
        labelNone: 'Ingen',
        getItems: function () { return [{ id: 'a', name: 'A' }]; },
        getSelected: function () { return ['a']; },
        onToggle: function () {},
        onClearAll: function () {}
    });
}
var dd1 = makeTestDropdown();
dd1.rebuild();
assert.strictEqual(countListeners(ddBtn, 'click'), 1, 'one button listener after wiring');
assert.strictEqual(countListeners(ddRoot, 'click'), 1, 'one root outside-click listener after wiring');
assert.strictEqual(countListeners(ddPanel, 'keydown'), 1, 'one panel keydown listener after wiring');
assert.strictEqual(countListeners(ddClearAll, 'click'), 1, 'one clear-all listener after wiring');
dd1.destroy();
assert.strictEqual(countListeners(ddBtn, 'click'), 0, 'destroy removes the button click listener');
assert.strictEqual(countListeners(ddRoot, 'click'), 0, 'destroy removes the root outside-click listener');
assert.strictEqual(countListeners(ddPanel, 'keydown'), 0, 'destroy removes the panel keydown listener');
assert.strictEqual(countListeners(ddClearAll, 'click'), 0, 'destroy removes the clear-all listener');
// The re-wire cycle the stevner picker does per render: net zero growth.
var dd2 = makeTestDropdown();
assert.strictEqual(countListeners(ddBtn, 'click'), 1, 're-wiring after destroy adds exactly one listener again');
dd2.destroy();

// makeCheckboxDropdown's select-all passes the normalized id array
// of its items to onSelectAll — the widget owns the extraction, so a
// future label-object dropdown can't store a shape different from
// onToggle's (contract change: every consumer takes the array
// directly).
var saRoot = fakeDropdownEl();
var saBtn = fakeDropdownEl();
saBtn.getRootNode = function () { return saRoot; };
saBtn.parentElement = { contains: function () { return false; } };
var saPanel = fakeDropdownEl();
var saList = fakeDropdownEl();
var saClearAll = fakeDropdownEl();
var saSelectAll = fakeDropdownEl();
var saGotIds = 'not called';
StandplassFilterWidgets.makeCheckboxDropdown({
    btn: saBtn, panel: saPanel, list: saList, clearAllBtn: saClearAll,
    selectAllBtn: saSelectAll,
    labelNone: 'Ingen',
    getItems: function () {
        return [{ id: 'nm', name: 'NM' }, { id: 'dm', name: 'DM' }, { id: 'km', name: 'KM' }];
    },
    getSelected: function () { return []; },
    onToggle: function () {},
    onClearAll: function () {},
    onSelectAll: function (ids) { saGotIds = ids; }
});
saSelectAll.listeners.click[0]();
assert.deepStrictEqual(saGotIds, ['nm', 'dm', 'km'],
    'select-all passes the items\' id array to onSelectAll');

console.log('filter-widgets.test.js: all assertions passed');
