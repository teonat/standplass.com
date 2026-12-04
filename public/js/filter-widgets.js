var StandplassFilterWidgets = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function hideList(listEl) {
        listEl.hidden = true;
        listEl.innerHTML = '';
    }

    // items: [{ id, name }] or [{ isGroup: true, name }]
    function renderList(listEl, items) {
        if (!items || !items.length) { hideList(listEl); return false; }
        listEl.innerHTML = '';
        items.forEach(function (item) {
            var li = document.createElement('li');
            if (item.isGroup) {
                li.className = 'autocomplete-group';
                li.setAttribute('aria-hidden', 'true');
                li.textContent = item.name;
            } else {
                li.setAttribute('data-id', item.id);
                li.setAttribute('data-name', item.name);
                li.setAttribute('role', 'option');
                li.setAttribute('aria-selected', 'false');
                li.textContent = item.name;
            }
            listEl.appendChild(li);
        });
        listEl.hidden = false;
        listEl.style.display = '';
        return true;
    }

    // Wires up a full ARIA combobox pattern (focus, input, keyboard, blur, click, clear).
    // cfg: { input, list, clear, getItems(query), restoreOnBlur(), onSelect(id, name), onClear(manual?) }
    function makeComboHandlers(cfg) {
        var activeIndex = -1;
        var idPrefix    = cfg.input.id + '-opt-';

        function getOpts() {
            return Array.prototype.slice.call(cfg.list.querySelectorAll('li[data-id]'));
        }

        function markActive(opts, idx) {
            activeIndex = idx;
            opts.forEach(function (li, i) {
                li.setAttribute('aria-selected', i === idx ? 'true' : 'false');
                if (i === idx) li.scrollIntoView({ block: 'nearest' });
            });
            if (idx >= 0 && opts[idx]) {
                cfg.input.setAttribute('aria-activedescendant', opts[idx].id);
            } else {
                cfg.input.removeAttribute('aria-activedescendant');
            }
        }

        function openList(query) {
            var shown = renderList(cfg.list, cfg.getItems(query));
            cfg.input.setAttribute('aria-expanded', shown ? 'true' : 'false');
            activeIndex = -1;
            cfg.input.removeAttribute('aria-activedescendant');
            // Assign stable IDs so aria-activedescendant can reference them
            getOpts().forEach(function (li, i) { li.id = idPrefix + i; });
        }

        function closeList() {
            hideList(cfg.list);
            cfg.input.setAttribute('aria-expanded', 'false');
            cfg.input.removeAttribute('aria-activedescendant');
            activeIndex = -1;
        }

        cfg.input.addEventListener('focus', function () {
            var q = cfg.input.value === cfg.restoreOnBlur() ? '' : cfg.input.value;
            openList(q);
        });

        cfg.input.addEventListener('input', function () {
            openList(cfg.input.value);
            if (!cfg.input.value.trim()) cfg.onClear();
        });

        cfg.input.addEventListener('keydown', function (e) {
            var opts, idx;
            if (e.key === 'Escape') {
                closeList();
                cfg.input.value = cfg.restoreOnBlur();
                return;
            }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                if (cfg.list.hidden) { openList(cfg.input.value); return; }
                opts = getOpts();
                if (!opts.length) return;
                if (e.key === 'ArrowDown') {
                    idx = activeIndex < opts.length - 1 ? activeIndex + 1 : opts.length - 1;
                } else {
                    idx = activeIndex > 0 ? activeIndex - 1 : (activeIndex === -1 ? opts.length - 1 : -1);
                }
                markActive(opts, idx);
                return;
            }
            if (e.key === 'Enter') {
                e.preventDefault();
                opts = getOpts();
                if (activeIndex >= 0 && opts[activeIndex]) {
                    var li = opts[activeIndex];
                    cfg.onSelect(li.getAttribute('data-id'), li.getAttribute('data-name'));
                    closeList();
                }
                return;
            }
        });

        cfg.input.addEventListener('blur', function () {
            setTimeout(function () {
                closeList();
                cfg.input.value = cfg.restoreOnBlur();
            }, 200);
        });

        cfg.list.addEventListener('mousedown', function (e) {
            if (e.target.closest('li[data-id]')) e.preventDefault();
        });

        cfg.list.addEventListener('click', function (e) {
            var li = e.target.closest('li[data-id]');
            if (!li) return;
            cfg.onSelect(li.getAttribute('data-id'), li.getAttribute('data-name'));
            closeList();
        });

        cfg.clear.addEventListener('mousedown', function (e) {
            e.preventDefault();
        });

        cfg.clear.addEventListener('click', function () {
            cfg.input.value = '';
            cfg.onClear(true);
            var input = cfg.input;
            setTimeout(function () {
                input.focus();
                openList('');
            }, 0);
        });
    }

    // The closed button's label for a non-empty selection: ≤2 named
    // picks join as a name list, >2 take the count label. A selected
    // id matching no listed item (a stale pick preserved across a
    // year switch) also falls back to the count label — it would
    // otherwise blank the button (one stale pick) or show a partial
    // name list (two). Zero selected returns null: the empty state's
    // labelEmpty/labelNone choice is the caller's.
    function labelForSelection(items, selected) {
        selected = selected || [];
        if (!selected.length) { return null; }
        if (selected.length > 2) { return selected.length + ' valgt'; }
        var names = [];
        (items || []).forEach(function (item) {
            if (selected.indexOf(item.id) >= 0) { names.push(item.name); }
        });
        if (names.length !== selected.length) {
            return selected.length + ' valgt';
        }
        return names.join(', ');
    }

    // Wires up a checkbox dropdown (click-outside, Escape, rebuild).
    // cfg: { btn, panel, list, clearAllBtn, getItems(), getSelected(), labelNone,
    //        labelEmpty?, onToggle(id, name, checked), onClearAll(), searchable?,
    //        selectAllBtn?, onSelectAll(ids)? }
    // selectAllBtn/onSelectAll and labelEmpty are opt-in additions:
    // a dropdown that offers a bulk tick-all action passes both, and
    // one whose zero-ticked state is meaningful passes labelEmpty so
    // the closed button doesn't claim the unfiltered label.
    // onSelectAll receives the normalized id array of the dropdown's
    // own items — the widget owns the extraction, so every consumer
    // stores the array directly (never a shape different from
    // onToggle's).
    // Returns: { rebuild(), destroy() } -- destroy() removes every
    // listener this wiring registered (btn click, panel Escape keydown,
    // clear-all click, and the root-node outside-click listener, which
    // outlives this dropdown's elements); a caller that remounts must
    // call it or those listeners leak per mount.
    function makeCheckboxDropdown(cfg) {
        var searchQuery   = '';
        var searchInputEl = null;

        function updateLabel() {
            var selected = cfg.getSelected();
            if (!selected.length) {
                // Zero ticked is a real state for dropdowns whose bulk
                // action unticks everything — without labelEmpty the
                // closed button would claim the unfiltered label while
                // the list shows nothing.
                cfg.btn.textContent = cfg.labelEmpty || cfg.labelNone;
                return;
            }
            cfg.btn.textContent = labelForSelection(cfg.getItems(), selected);
        }

        function buildList(query) {
            cfg.list.innerHTML = '';
            var q = (query || '').trim().toLowerCase();
            var items = cfg.getItems();
            var filtered = q ? items.filter(function (item) {
                return item.name.toLowerCase().indexOf(q) >= 0;
            }) : items;
            var selected = cfg.getSelected();

            if (!filtered.length) {
                var empty = document.createElement('li');
                empty.className = 'checkbox-dropdown-no-results';
                empty.textContent = q ? 'Ingen treff' : cfg.labelNone;
                cfg.list.appendChild(empty);
                return;
            }

            filtered.forEach(function (item) {
                var li = document.createElement('li');
                var label = document.createElement('label');
                var input = document.createElement('input');
                input.type = 'checkbox';
                input.checked = selected.indexOf(item.id) >= 0;
                input.setAttribute('data-id', item.id);
                input.addEventListener('change', function () {
                    var rootNode = input.getRootNode();
                    var hadFocus = rootNode.activeElement === input;
                    cfg.onToggle(item.id, item.name, input.checked);
                    // onToggle may rebuild() the list, destroying this
                    // checkbox mid-interaction -- restore focus to its
                    // replacement so keyboard users aren't dropped to
                    // <body> on every toggle.
                    if (hadFocus && !rootNode.contains(input)) {
                        focusCheckboxById(item.id);
                    }
                });
                var span = document.createElement('span');
                span.textContent = item.name;
                label.appendChild(input);
                label.appendChild(span);
                li.appendChild(label);
                cfg.list.appendChild(li);
            });
        }

        function focusCheckboxById(itemId) {
            var inputs = cfg.list.querySelectorAll('input[type="checkbox"]');
            for (var i = 0; i < inputs.length; i++) {
                if (inputs[i].getAttribute('data-id') === String(itemId)) {
                    inputs[i].focus();
                    return;
                }
            }
        }

        function openPanel() {
            searchQuery = '';
            if (searchInputEl) searchInputEl.value = '';
            buildList('');
            cfg.panel.removeAttribute('hidden');
            cfg.btn.setAttribute('aria-expanded', 'true');
            if (searchInputEl) setTimeout(function () { searchInputEl.focus(); }, 0);
        }

        function closePanel() {
            cfg.panel.setAttribute('hidden', '');
            cfg.btn.setAttribute('aria-expanded', 'false');
            searchQuery = '';
            if (searchInputEl) searchInputEl.value = '';
        }

        function rebuild() {
            var items = cfg.getItems();
            if (!items.length) {
                cfg.btn.disabled = true;
                cfg.btn.textContent = cfg.labelNone;
            } else {
                cfg.btn.disabled = false;
                updateLabel();
            }
            if (!cfg.panel.hasAttribute('hidden')) buildList(searchQuery);
        }

        // Optional search input at top of panel
        if (cfg.searchable) {
            searchInputEl = document.createElement('input');
            searchInputEl.type = 'text';
            searchInputEl.className = 'checkbox-dropdown-search';
            searchInputEl.setAttribute('placeholder', 'Filtrer…');
            searchInputEl.setAttribute('aria-label', 'Filtrer valg');
            searchInputEl.setAttribute('autocomplete', 'off');
            // Above the bulk-action row as a whole when the buttons sit
            // in one (.checkbox-dropdown-bulk), never inside it.
            cfg.panel.insertBefore(searchInputEl, cfg.clearAllBtn.closest('.checkbox-dropdown-bulk') || cfg.clearAllBtn);

            searchInputEl.addEventListener('input', function () {
                searchQuery = searchInputEl.value;
                buildList(searchQuery);
            });

            // Escape clears search if non-empty; otherwise falls through to panel handler (closes)
            searchInputEl.addEventListener('keydown', function (e) {
                if (e.key === 'Escape' && searchQuery) {
                    e.stopPropagation();
                    searchQuery = '';
                    searchInputEl.value = '';
                    buildList('');
                }
            });
        }

        function onBtnClick() {
            if (cfg.btn.disabled) return;
            if (cfg.panel.hasAttribute('hidden')) {
                openPanel();
            } else {
                closePanel();
                cfg.btn.focus();
            }
        }
        cfg.btn.addEventListener('click', onBtnClick);

        function onClearAllClick() {
            cfg.onClearAll();
        }
        cfg.clearAllBtn.addEventListener('click', onClearAllClick);

        function onSelectAllClick() {
            cfg.onSelectAll(cfg.getItems().map(function (item) { return item.id; }));
        }
        if (cfg.selectAllBtn && cfg.onSelectAll) {
            cfg.selectAllBtn.addEventListener('click', onSelectAllClick);
        }

        function onPanelKeydown(e) {
            if (e.key === 'Escape') {
                closePanel();
                cfg.btn.focus();
            }
        }
        cfg.panel.addEventListener('keydown', onPanelKeydown);

        var wrapper = cfg.btn.parentElement;
        // getRootNode(), not document: click is composed, so a document-level
        // listener sees e.target retargeted to the shadow host and
        // wrapper.contains() is then always false -- closing the panel on
        // every click, including the one that opened it. Inside a shadow tree
        // events aren't retargeted, and outside one this is document.
        // Captured now, while btn is attached: after the elements are
        // discarded getRootNode() would return the detached tree instead.
        var rootNode = cfg.btn.getRootNode();
        function onOutsideClick(e) {
            if (!wrapper.contains(e.target)) {
                closePanel();
            }
        }
        rootNode.addEventListener('click', onOutsideClick);

        // Removes EVERY listener registered above. destroy() is the
        // re-wire primitive: batch-2's shared stevner picker destroys and
        // re-wires a dropdown onto a long-lived STATIC button on every
        // render — anything left registered here would accumulate (and
        // retain this dropdown's now-detached panel subtree via the
        // listener closures) for the life of the page.
        function destroy() {
            rootNode.removeEventListener('click', onOutsideClick);
            cfg.btn.removeEventListener('click', onBtnClick);
            cfg.panel.removeEventListener('keydown', onPanelKeydown);
            cfg.clearAllBtn.removeEventListener('click', onClearAllClick);
            if (cfg.selectAllBtn) { cfg.selectAllBtn.removeEventListener('click', onSelectAllClick); }
        }

        return { rebuild: rebuild, destroy: destroy };
    }

    // Wires up a multi-select tag combobox (search → add chip, × to remove).
    // cfg: { input, list, tagsEl, clear, getItems(q), getSelected(), labelPlaceholder,
    //        onSelect(id, name), onRemove(id), onClearAll() }
    // Returns: { rebuild(), clearAll() }
    function makeTagComboHandlers(cfg) {
        var activeIndex = -1;
        var idPrefix    = cfg.input.id + '-opt-';

        function getOpts() {
            return Array.prototype.slice.call(cfg.list.querySelectorAll('li[data-id]'));
        }

        function markActive(opts, idx) {
            activeIndex = idx;
            opts.forEach(function (li, i) {
                li.setAttribute('aria-selected', i === idx ? 'true' : 'false');
                if (i === idx) li.scrollIntoView({ block: 'nearest' });
            });
            if (idx >= 0 && opts[idx]) {
                cfg.input.setAttribute('aria-activedescendant', opts[idx].id);
            } else {
                cfg.input.removeAttribute('aria-activedescendant');
            }
        }

        function openList(query) {
            var shown = renderList(cfg.list, cfg.getItems(query));
            cfg.input.setAttribute('aria-expanded', shown ? 'true' : 'false');
            activeIndex = -1;
            cfg.input.removeAttribute('aria-activedescendant');
            getOpts().forEach(function (li, i) { li.id = idPrefix + i; });
        }

        function closeList() {
            hideList(cfg.list);
            cfg.input.setAttribute('aria-expanded', 'false');
            cfg.input.removeAttribute('aria-activedescendant');
            activeIndex = -1;
        }

        function syncClearBtn() {
            var wrap = cfg.input.closest('.autocomplete-wrap');
            if (wrap) {
                var hasValue = cfg.getSelected().length > 0;
                wrap.classList.toggle('autocomplete-wrap--has-value', hasValue);
            }
        }

        function buildTags() {
            cfg.tagsEl.innerHTML = '';
            cfg.getSelected().forEach(function (item) {
                var li = document.createElement('li');
                li.className = 'tag-item';
                li.dataset.id = item.id;
                var span = document.createElement('span');
                span.textContent = item.name;
                li.appendChild(span);
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'tag-item-remove';
                btn.setAttribute('aria-label', 'Fjern ' + esc(item.name));
                btn.innerHTML = '&times;';
                li.appendChild(btn);
                cfg.tagsEl.appendChild(li);
            });
        }

        // After onRemove is called and rebuild() runs, we need to re-focus.
        // We do this by storing intent before removal.
        cfg.tagsEl.addEventListener('click', function (e) {
            var removeBtn = e.target.closest('.tag-item-remove');
            if (!removeBtn) return;
            var li = removeBtn.closest('.tag-item');
            var nextLi = li ? li.nextElementSibling : null;
            var prevLi = li ? li.previousElementSibling : null;
            cfg.onRemove(li.dataset.id);
            // Focus target after rebuild; use requestAnimationFrame so DOM updates first
            var focusTarget = (nextLi && nextLi.querySelector('.tag-item-remove')) ||
                              (prevLi && prevLi.querySelector('.tag-item-remove')) ||
                              cfg.input;
            // The actual element refs become stale after rebuild(), so query fresh
            var itemId = nextLi ? nextLi.dataset.id : (prevLi ? prevLi.dataset.id : null);
            setTimeout(function () {
                if (itemId) {
                    var freshLi = cfg.tagsEl.querySelector('[data-id="' + itemId + '"]');
                    if (freshLi) { freshLi.querySelector('.tag-item-remove').focus(); return; }
                }
                cfg.input.focus();
            }, 0);
        });

        function rebuild() {
            buildTags();
            syncClearBtn();
        }

        function clearAll() {
            cfg.onClearAll();
        }

        cfg.input.addEventListener('focus', function () {
            openList(cfg.input.value);
        });

        cfg.input.addEventListener('input', function () {
            openList(cfg.input.value);
        });

        cfg.input.addEventListener('keydown', function (e) {
            var opts, idx;
            if (e.key === 'Escape') {
                closeList();
                cfg.input.value = '';
                return;
            }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                if (cfg.list.hidden) { openList(cfg.input.value); return; }
                opts = getOpts();
                if (!opts.length) return;
                if (e.key === 'ArrowDown') {
                    idx = activeIndex < opts.length - 1 ? activeIndex + 1 : opts.length - 1;
                } else {
                    idx = activeIndex > 0 ? activeIndex - 1 : (activeIndex === -1 ? opts.length - 1 : -1);
                }
                markActive(opts, idx);
                return;
            }
            if (e.key === 'Enter') {
                e.preventDefault();
                opts = getOpts();
                if (activeIndex >= 0 && opts[activeIndex]) {
                    var li = opts[activeIndex];
                    cfg.onSelect(li.getAttribute('data-id'), li.getAttribute('data-name'));
                    cfg.input.value = '';
                    openList('');
                }
                return;
            }
        });

        cfg.input.addEventListener('blur', function () {
            setTimeout(function () {
                closeList();
                cfg.input.value = '';
            }, 200);
        });

        cfg.list.addEventListener('mousedown', function (e) {
            if (e.target.closest('li[data-id]')) e.preventDefault();
        });

        cfg.list.addEventListener('click', function (e) {
            var li = e.target.closest('li[data-id]');
            if (!li) return;
            cfg.onSelect(li.getAttribute('data-id'), li.getAttribute('data-name'));
            cfg.input.value = '';
            openList('');
        });

        if (cfg.clear) {
            cfg.clear.addEventListener('mousedown', function (e) { e.preventDefault(); });
            cfg.clear.addEventListener('click', function () {
                cfg.onClearAll();
                cfg.input.value = '';
                setTimeout(function () { cfg.input.focus(); openList(''); }, 0);
            });
        }

        return { rebuild: rebuild, clearAll: clearAll };
    }

    // A single "clear all" button for a page's whole filter bar. Each
    // individual filter widget above already has its own clear path (a
    // checkbox dropdown's "Fjern alle", a tag combo's clear ×) that resets
    // its own state *and* re-renders on its own -- calling all of those
    // independently would re-render once per filter. This instead resets
    // every filter's state via a page-supplied array of plain callbacks,
    // rebuilds every affected widget once, then re-renders exactly once via
    // onDone. Kept generic (plain callback/handle arrays, no felt/bane- or
    // filter-shape-specific knowledge) so any future view's filter bar --
    // not just this one -- can wire the same button instead of hand-writing
    // a bespoke per-page reset function.
    function wireClearAllFilters(btn, resets, widgets, onDone) {
        btn.addEventListener('click', function () {
            resets.forEach(function (fn) { fn(); });
            widgets.forEach(function (w) { w.rebuild(); });
            onDone();
        });
    }

    // "Rader" — how many rows a contained table shows before it scrolls.
    // Pure math: ~2.1rem per row + ~2rem thead; "all" uncaps entirely.
    // Shared by every page that hosts contained scroll tables; each
    // page opens at its own markup default (no persistence — owner
    // ruling 2026-11-19).
    function rowsToMaxHeight(v, rowRem, headRem) {
        if (v === 'all') { return 'none'; }
        if (rowRem == null) { rowRem = 2.1; }
        if (headRem == null) { headRem = 2; }
        return (Number(v) * rowRem + headRem).toFixed(1) + 'rem';
    }

    // Wires a "Rader" select: applies the select's (markup-default)
    // value as --club-stats-rows-max on contentEl and fires onChange(v)
    // after every apply — initial and change — so consumers can sync a
    // sibling select bound to the same setting. Owner ruling
    // 2026-11-19: NO persistence for now — localStorage is never read
    // or written, and each page opens at its own markup default (a
    // value left in storage by the pre-batch klubbstatistikk behavior
    // is ignored). A future "configure"-style button will own column
    // choice and row count together, per page applicability.
    function wireRowsSelect(cfg) {
        var select = cfg.select;
        function apply() {
            var v = select.value;
            cfg.contentEl.style.setProperty('--club-stats-rows-max', rowsToMaxHeight(v, cfg.rowRem, cfg.headRem));
            if (cfg.onChange) { cfg.onChange(v); }
        }
        select.addEventListener('change', apply);
        apply();
    }

    return {
        esc: esc,
        renderList: renderList,
        hideList: hideList,
        labelForSelection: labelForSelection,
        makeComboHandlers: makeComboHandlers,
        makeCheckboxDropdown: makeCheckboxDropdown,
        makeTagComboHandlers: makeTagComboHandlers,
        wireClearAllFilters: wireClearAllFilters,
        rowsToMaxHeight: rowsToMaxHeight,
        wireRowsSelect: wireRowsSelect
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassFilterWidgets;
}
