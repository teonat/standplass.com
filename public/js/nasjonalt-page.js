// public/js/nasjonalt-page.js
//
// Page glue for /nasjonalt: full NSF national ranking search across all 4
// branches (Pistol, Rifle, Leirdue, Viltmål) -- unlike klubb (Pistol-only,
// fixed discipline set), nasjonalt is the general-purpose search this
// project's other views don't need to be. Ported from the source's
// resultatliste-nasjonalt.js, generalized nowhere (the source itself is
// already club-neutral) except in how shooter-name clickability is gated:
// this project's own klubb-discipline-groups.js resolution is used
// instead of the source's
// own STEVNERESULTATER_DISC_IDS/BANE_IDS sets (found overinclusive during
// design: it wrongly counts PPC-group disciplines as felt-covered, which
// the felt scraper never actually collects).
var StandplassNasjonaltPage = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // Class names carry a "Branch\" or "Branch/" prefix (e.g. "Pistol\A")
    // -- same stripping convention as comp-modal.js's ensureReferenceData.
    function cleanClassName(name) {
        return (name || '').replace(/^[^\\/]+[\\/]/, '');
    }

    // Deliberately independent of comp-modal.js's ensureReferenceData,
    // which is Pistol-branch-scoped on purpose (klubb/felt/bane's
    // competition modal only ever needs Pistol) -- nasjonalt needs every
    // branch, so it does its own fetch/processing rather than widen an
    // existing, already-reviewed Pistol-only contract. Pure: takes already-
    // fetched raw branchlist JSON, no fetch inside -- ensureBranchlist
    // below wraps this with the actual fetch + module-level cache.
    function processBranchlist(rawData) {
        var items = (rawData && rawData.items) || [];
        var branches = [];
        var disciplines = [];
        items.forEach(function (branch) {
            var sortedClasses = (branch.classes || [])
                .filter(function (c) { return !c.deleted; })
                .map(function (c) { return { id: c.id, name: cleanClassName(c.name), code: c.classCode }; });
            var seen = {};
            var branchDiscs = [];
            (branch.disciplineGroups || []).forEach(function (g) {
                (g.disciplines || []).forEach(function (d) {
                    if (!d.deleted && d.id && !seen[d.id]) {
                        seen[d.id] = true;
                        var disc = { id: d.id, name: d.name, branchId: d.branchId, classes: sortedClasses };
                        branchDiscs.push(disc);
                        disciplines.push(disc);
                    }
                });
            });
            if (branchDiscs.length) {
                branchDiscs.sort(function (a, b) { return (a.name || '').localeCompare(b.name || '', 'no'); });
                branches.push({ name: branch.name, disciplines: branchDiscs });
            }
        });
        return { branches: branches, disciplines: disciplines };
    }

    var branchlistPromise = null;
    var branchlistData = { branches: [], disciplines: [] };
    function ensureBranchlist(fetchFn) {
        if (branchlistPromise) { return branchlistPromise; }
        branchlistPromise = fetchFn('https://nsfapi.azurewebsites.net/query/branchlist')
            .then(function (r) { if (!r.ok) { throw new Error(String(r.status)); } return r.json(); })
            .then(function (data) { branchlistData = processBranchlist(data); return branchlistData; });
        return branchlistPromise;
    }

    // Clickability gate (see file header comment): a discipline is
    // clickable only if it's in klubb's own dynamically-resolved
    // Feltpistol+Spesialfelt or 5-bane-group membership -- computed once
    // whenever the branchlist is (re)loaded, not per-row.
    var clickableDiscIds = null;
    function computeClickableIds(groups) {
        var ids = {};
        StandplassKlubbDisciplineGroups.resolveFelt(groups).forEach(function (d) { ids[d.id] = true; });
        StandplassKlubbDisciplineGroups.resolveBane(groups).forEach(function (d) { ids[d.id] = true; });
        return ids;
    }
    function isClickable(disciplineId) {
        return !!(clickableDiscIds && clickableDiscIds[disciplineId]);
    }

    // Nasjonal ranking table spec (shared base). Rows flatten position
    // into a data-anchored rank so # travels with its row under
    // sorting. The Navn cell is raw: the exact person-button markup
    // when the discipline (via the isNameClickable predicate) allows
    // person-modal lookups — the table wrap's delegated listener
    // depends on those classes/attributes — else plain text.
    function rankingTableSpec(entries, isNameClickable) {
        entries = entries || [];
        return {
            columns: [
                { key: 'rank', label: '#', align: 'center' },
                { key: 'fullName', label: 'Navn', sortable: true, defaultDir: 'asc', raw: true,
                    cell: function (row) {
                        if (isNameClickable(row) && row.fullName) {
                            return '<button type="button" class="stevner-person-btn link-btn" data-person-id="' + esc(row.personId)
                                + '" data-person-name="' + esc(row.fullName) + '">' + esc(row.fullName) + '</button>';
                        }
                        return esc(row.fullName || '–');
                    } },
                { key: 'org', label: 'Klubb', sortable: true, defaultDir: 'asc',
                    cell: function (row) { return esc(row.org || ''); } },
                { key: 'totalScore', label: 'Poeng', align: 'right', sortable: true, defaultDir: 'desc',
                    cell: function (row) { return row.totalScore != null ? Number(row.totalScore).toFixed(2) : '–'; } }
            ],
            rows: entries.map(function (e, i) {
                return { rank: e.position || (i + 1), personId: e.personId, fullName: e.fullName,
                    org: e.personOrganizationName, totalScore: e.totalScore };
            }),
            // Page order is the ranking (position asc = Poeng desc; a
            // stable desc sort of a rank-ordered list reproduces it,
            // ties included) — Poeng desc is a true initial sort.
            defaultSort: { key: 'totalScore', dir: 'desc' },
            ariaLabel: 'Rangeringsliste'
        };
    }

    function yearFrom(y) { return (y - 1) + '-12-31T23:00:00.000Z'; }
    function yearTo(y) { return y + '-12-31T22:59:59.999Z'; }

    var ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
    function isValidIsoDate(s) {
        if (!s || !ISO_DATE_RE.test(s)) { return false; }
        var d = new Date(s + 'T00:00:00Z');
        return !isNaN(d) && d.toISOString().slice(0, 10) === s;
    }

    // ponytail: orderBy kept as a literal string, not via qs.set(), same
    // reason as klubb-page.js's own buildRankingUrl -- URLSearchParams
    // would percent-encode the colon, and this keeps the query string
    // byte-identical to what the source itself sends.
    function buildRankingUrl(opts) {
        var qs = new URLSearchParams();
        qs.set('pageIndex', '0');
        qs.set('pageSize', '500');
        qs.set('disciplineId', opts.disciplineId);
        qs.set('numberOfResults', String(opts.numberOfResults));
        qs.set('periodStart', opts.periodStart);
        qs.set('periodEnd', opts.periodEnd);
        if (opts.classId) { qs.set('classId', JSON.stringify([opts.classId])); }
        if (opts.kretsId) { qs.set('personRegionOrganizationId', JSON.stringify([opts.kretsId])); }
        if (opts.orgId) { qs.set('personOrganizationId', JSON.stringify([opts.orgId])); }
        return 'https://nsfapi.azurewebsites.net/ranking?orderBy=totalScore:desc&' + qs.toString();
    }

    function filterRankingEntries(items) {
        return (items || []).filter(function (e) { return (e.totalScore || 0) > 0; });
    }

    // Group header shown only when the CURRENT query matches disciplines
    // from more than one branch -- matches the source's own
    // `allBranches.length > 1` check (see the design spec's "Branchlist
    // processing" section). Bug found during Task 10 QA: this used to check
    // the total branch count in the whole dataset (always 4, so always
    // true) instead of how many branches matched *this* query, which showed
    // a stray single-branch group header on every unambiguous search (e.g.
    // "Finfelt", which only ever matches Pistol). Pure/exported so it's
    // unit-testable without a DOM.
    function buildDiscItems(branches, query) {
        var q = (query || '').trim().toLowerCase();
        var matched = (branches || [])
            .map(function (branch) {
                return { branch: branch, matching: branch.disciplines.filter(function (d) { return !q || d.name.toLowerCase().indexOf(q) !== -1; }) };
            })
            .filter(function (m) { return m.matching.length; });
        var items = [];
        matched.forEach(function (m) {
            if (matched.length > 1) { items.push({ isGroup: true, name: m.branch.name }); }
            m.matching.forEach(function (d) { items.push({ id: d.id, name: d.name }); });
        });
        return items;
    }

    function init(config) {
        var root = config.root || document;
        var id = function (suffix) { return root.getElementById(config.idPrefix + suffix); };
        var urlState = config.urlState;
        var CURRENT_YEAR = new Date().getUTCFullYear();

        var discInput = id('-disc-input'), discList = id('-disc-list'), discClear = id('-disc-clear');
        var classInput = id('-class-input'), classList = id('-class-list'), classClear = id('-class-clear');
        var kretsInput = id('-krets-input'), kretsList = id('-krets-list'), kretsClear = id('-krets-clear');
        var clubInput = id('-club-input'), clubList = id('-club-list'), clubClear = id('-club-clear');
        var numSelect = id('-num-select');
        var yearSelect = id('-year-select');
        var statusEl = id('-status');
        var tableWrapEl = id('-table-wrap');

        // "Rader" — how many rows the contained scroll table shows
        // before it scrolls. No persistence (owner ruling 2026-11-19):
        // the page always opens at its markup default (50). The var is
        // scoped to the table wrap — the page's only scroll region
        // lives inside it.
        StandplassFilterWidgets.wireRowsSelect({
            select: id('-rows'),
            contentEl: tableWrapEl
        });

        var params = new URLSearchParams(urlState.getSearch());
        var selectedDisciplineId = params.get('disc') || null;
        var selectedDisciplineName = '';
        var selectedClassId = params.get('class') || null;
        var selectedClassName = '';
        var selectedKretsId = params.get('krets') || null;
        var selectedKretsName = '';
        var selectedOrgId = params.get('org') || null;
        var selectedOrgName = '';
        var numParam = parseInt(params.get('num'), 10);
        var selectedNumResults = (numParam >= 1 && numParam <= 10) ? numParam : 1;
        // Own param name is 'periode', not 'mode' -- 'mode' is already the
        // project-wide light/dark theme override param (see url-state.js's
        // TRACKED_PARAMS comment); reusing it here made ?mode=periode force
        // the whole page dark via themes.css's :root:not([data-mode="light"])
        // selector, regardless of the user's actual theme preference.
        var selectedMode = params.get('periode') === 'periode' ? 'periode' : 'sesong';
        var yearParam = parseInt(params.get('year'), 10);
        var selectedYear = (yearParam >= CURRENT_YEAR - 5 && yearParam <= CURRENT_YEAR) ? yearParam : CURRENT_YEAR;
        var selectedFra = params.get('fra') || '';
        var selectedTil = params.get('til') || '';
        if (selectedMode === 'periode' && (!isValidIsoDate(selectedFra) || !isValidIsoDate(selectedTil) || selectedFra > selectedTil)) {
            selectedMode = 'sesong'; selectedFra = ''; selectedTil = '';
        }

        function setUrlParam(key, value) {
            var qs = new URLSearchParams(urlState.getSearch());
            if (value) { qs.set(key, value); } else { qs.delete(key); }
            urlState.setSearch('?' + qs.toString());
        }

        function buildClassItems(query) {
            var disc = branchlistData.disciplines.filter(function (d) { return d.id === selectedDisciplineId; })[0];
            if (!disc || !disc.classes.length) { return []; }
            var sorted = StandplassNasjonaltClassSort.sortClasses(disc.classes);
            var q = (query || '').trim().toLowerCase();
            return sorted.filter(function (c) { return !q || c.name.toLowerCase().indexOf(q) !== -1; })
                .map(function (c) { return { id: c.id, name: c.name }; });
        }

        StandplassFilterWidgets.makeComboHandlers({
            input: discInput, list: discList, clear: discClear,
            getItems: function (query) { return buildDiscItems(branchlistData.branches, query); },
            restoreOnBlur: function () { return selectedDisciplineName; },
            onSelect: function (discId, discName) {
                selectedDisciplineId = discId; selectedDisciplineName = discName;
                discInput.value = discName;
                discInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value');
                selectedClassId = null; selectedClassName = ''; classInput.value = '';
                classInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                setUrlParam('disc', discId); setUrlParam('class', null);
                personModal.reset({ initialMetric: stevneProgram() === 'bane' ? 'score' : 'rankingScore', defaultYear: selectedYear });
                fetchAndRender();
            },
            onClear: function () {
                selectedDisciplineId = null; selectedDisciplineName = ''; discInput.value = '';
                discInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                selectedClassId = null; selectedClassName = ''; classInput.value = '';
                classInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                setUrlParam('disc', null); setUrlParam('class', null);
                fetchAndRender();
            }
        });

        StandplassFilterWidgets.makeComboHandlers({
            input: classInput, list: classList, clear: classClear,
            getItems: buildClassItems,
            restoreOnBlur: function () { return selectedClassName; },
            onSelect: function (classId, className) {
                selectedClassId = classId; selectedClassName = className;
                classInput.value = className;
                classInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value');
                setUrlParam('class', classId);
                fetchAndRender();
            },
            onClear: function () {
                selectedClassId = null; selectedClassName = ''; classInput.value = '';
                classInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                setUrlParam('class', null);
                fetchAndRender();
            }
        });

        var allKretser = [], allClubs = [];

        StandplassFilterWidgets.makeComboHandlers({
            input: kretsInput, list: kretsList, clear: kretsClear,
            getItems: function (query) {
                var q = (query || '').trim().toLowerCase();
                var filtered = q ? allKretser.filter(function (k) { return k.name.toLowerCase().indexOf(q) !== -1; }) : allKretser;
                return filtered.slice(0, 50);
            },
            restoreOnBlur: function () { return selectedKretsName; },
            onSelect: function (kretsId, kretsName) {
                selectedKretsId = kretsId; selectedKretsName = kretsName;
                kretsInput.value = kretsName;
                kretsInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value');
                setUrlParam('krets', kretsId);
                fetchAndRender();
            },
            onClear: function () {
                selectedKretsId = null; selectedKretsName = ''; kretsInput.value = '';
                kretsInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                setUrlParam('krets', null);
                fetchAndRender();
            }
        });

        StandplassFilterWidgets.makeComboHandlers({
            input: clubInput, list: clubList, clear: clubClear,
            getItems: function (query) {
                var q = (query || '').trim().toLowerCase();
                var filtered = q ? allClubs.filter(function (c) { return c.name.toLowerCase().indexOf(q) !== -1; }) : allClubs;
                return filtered.slice(0, 50);
            },
            restoreOnBlur: function () { return selectedOrgName; },
            onSelect: function (orgId, orgName) {
                selectedOrgId = orgId; selectedOrgName = orgName;
                clubInput.value = orgName;
                clubInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value');
                setUrlParam('org', orgId);
                fetchAndRender();
            },
            onClear: function () {
                selectedOrgId = null; selectedOrgName = ''; clubInput.value = '';
                clubInput.closest('.autocomplete-wrap').classList.remove('autocomplete-wrap--has-value');
                setUrlParam('org', null);
                fetchAndRender();
            }
        });

        numSelect.value = String(selectedNumResults);
        numSelect.addEventListener('change', function () {
            selectedNumResults = parseInt(numSelect.value, 10) || 1;
            setUrlParam('num', selectedNumResults === 1 ? null : String(selectedNumResults));
            fetchAndRender();
        });

        var modeToggle = id('-mode-toggle');
        var modeError = id('-mode-error');
        var sesongPanel = root.querySelector('[data-period-mode="sesong"]');
        var periodePanel = root.querySelector('[data-period-mode="periode"]');
        var fraInput = id('-fra-input'), tilInput = id('-til-input');

        for (var y = CURRENT_YEAR; y >= CURRENT_YEAR - 5; y--) {
            var opt = document.createElement('option');
            opt.value = String(y); opt.textContent = String(y);
            yearSelect.appendChild(opt);
        }
        yearSelect.value = String(selectedYear);
        yearSelect.addEventListener('change', function () {
            selectedYear = parseInt(yearSelect.value, 10);
            setUrlParam('year', selectedYear === CURRENT_YEAR ? null : String(selectedYear));
            fetchAndRender();
        });

        function applyModeUI(mode) {
            sesongPanel.hidden = (mode !== 'sesong');
            periodePanel.hidden = (mode !== 'periode');
            modeToggle.setAttribute('aria-pressed', mode === 'periode' ? 'true' : 'false');
            modeToggle.textContent = (mode === 'periode') ? 'Sesong' : 'Egendefinert';
        }
        applyModeUI(selectedMode);
        if (selectedMode === 'periode') { fraInput.value = selectedFra; tilInput.value = selectedTil; }

        function setPeriodError(msg) {
            modeError.textContent = msg || '';
            modeError.hidden = !msg;
        }

        modeToggle.addEventListener('click', function () {
            selectedMode = (selectedMode === 'periode') ? 'sesong' : 'periode';
            applyModeUI(selectedMode);
            if (selectedMode === 'periode' && !selectedFra && !selectedTil) {
                selectedFra = selectedYear + '-01-01'; selectedTil = selectedYear + '-12-31';
                fraInput.value = selectedFra; tilInput.value = selectedTil;
            }
            if (selectedMode === 'periode') {
                setUrlParam('periode', 'periode'); setUrlParam('fra', selectedFra); setUrlParam('til', selectedTil); setUrlParam('year', null);
            } else {
                setUrlParam('periode', null); setUrlParam('fra', null); setUrlParam('til', null);
                setUrlParam('year', selectedYear === CURRENT_YEAR ? null : String(selectedYear));
            }
            fetchAndRender();
        });

        function handleDateChange() {
            selectedFra = fraInput.value; selectedTil = tilInput.value;
            if (selectedFra && selectedTil && selectedFra > selectedTil) {
                setPeriodError('Fra-dato kan ikke være etter til-dato.');
                return;
            }
            setPeriodError('');
            setUrlParam('fra', selectedFra); setUrlParam('til', selectedTil);
            if (selectedFra && selectedTil && selectedDisciplineId) { fetchAndRender(); }
        }
        fraInput.addEventListener('change', handleDateChange);
        tilInput.addEventListener('change', handleDateChange);

        var rankingEntries = [];
        var hasFetched = false;
        var currentAbort = null;
        // Sort state for the shared-base table (session-only). Survives
        // refetch re-renders — changing a filter re-sorts nothing.
        var rankingSort = null;
        var rankingSpec = null;

        function rankingTableState() {
            return { sort: rankingSort, hidden: {}, runtimeHidden: [], widthTier: null };
        }

        function wireRankingTable() {
            if (!rankingSpec) { return; }
            if (!tableWrapEl.querySelector('table[data-dt-id="nasjonal-ranking"]')) { return; }
            StandplassDataTable.wireTable(tableWrapEl, 'nasjonal-ranking', rankingSpec, {
                onSortChange: function (sort) {
                    rankingSort = sort;
                    // Surgical: replace only the bare table — never the
                    // wrap (the delegated person-modal listener lives on
                    // tableWrapEl) and never re-wrap (nested scroll
                    // regions). The old table's listeners die with it.
                    var tableEl = tableWrapEl.querySelector('table[data-dt-id="nasjonal-ranking"]');
                    if (tableEl) {
                        tableEl.outerHTML = StandplassDataTable.renderTable('nasjonal-ranking', rankingSpec, rankingTableState());
                        wireRankingTable();
                    }
                    var btn = tableWrapEl.querySelector('table[data-dt-id="nasjonal-ranking"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (btn) { btn.focus(); }
                }
            }, rankingTableState());
        }

        function renderTable() {
            if (!hasFetched) { return; }
            if (!rankingEntries.length) {
                tableWrapEl.innerHTML = '<div class="ranking-blank-state"><p>Ingen resultater funnet.</p></div>';
                return;
            }
            var clickable = isClickable(selectedDisciplineId);
            rankingSpec = rankingTableSpec(rankingEntries, function () { return clickable; });
            // club-stats-list-scroll is ADDED alongside ranking-full-table
            // (the shared rule is untouched) — the contained scroll
            // region caps height; every row stays real DOM (Ctrl+F).
            tableWrapEl.innerHTML = '<div class="ranking-full-table club-stats-list-scroll">'
                + StandplassDataTable.renderTable('nasjonal-ranking', rankingSpec, rankingTableState())
                + '</div>';
            wireRankingTable();
        }

        function fetchAndRender() {
            if (!selectedDisciplineId) {
                if (currentAbort) { currentAbort.abort(); currentAbort = null; }
                hasFetched = false; rankingEntries = [];
                statusEl.textContent = '';
                tableWrapEl.innerHTML = '<div class="ranking-blank-state"><p>Velg en øvelse for å se rangeringslisten.</p></div>';
                return;
            }
            if (selectedMode === 'periode' && (!selectedFra || !selectedTil || selectedFra > selectedTil)) { return; }
            if (currentAbort) { currentAbort.abort(); }
            currentAbort = new AbortController();
            statusEl.textContent = 'Laster…';
            tableWrapEl.innerHTML = '';
            hasFetched = false;

            var period = selectedMode === 'periode'
                ? { periodStart: selectedFra + 'T00:00:00.000Z', periodEnd: selectedTil + 'T23:59:59.999Z' }
                : { periodStart: yearFrom(selectedYear), periodEnd: yearTo(selectedYear) };
            var url = buildRankingUrl({
                disciplineId: selectedDisciplineId, classId: selectedClassId, kretsId: selectedKretsId, orgId: selectedOrgId,
                numberOfResults: selectedNumResults, periodStart: period.periodStart, periodEnd: period.periodEnd
            });
            var thisAbort = currentAbort;
            window.fetch(url, { signal: thisAbort.signal }).then(function (r) {
                if (!r.ok) { throw new Error(String(r.status)); }
                return r.json();
            }).then(function (data) {
                if (thisAbort !== currentAbort) { return; }
                rankingEntries = filterRankingEntries(data && data.items);
                hasFetched = true;
                statusEl.textContent = '';
                renderTable();
            }, function (err) {
                if (err.name === 'AbortError' || thisAbort !== currentAbort) { return; }
                statusEl.textContent = 'Kunne ikke hente data.';
                statusEl.classList.add('ranking-error');
            });
        }

        var localDataFetcher = StandplassData.createFetcher(window.fetch.bind(window));
        function stevneProgram() {
            var disc = branchlistData.disciplines.filter(function (d) { return d.id === selectedDisciplineId; })[0];
            // Bane-covered disciplines resolve via klubb-discipline-groups.js's
            // own resolveBane, same source of truth as the clickability gate --
            // anything clickable but not in the Bane set is Felt.
            var isBane = disc && StandplassKlubbDisciplineGroups.resolveBane(StandplassCompModal.getDisciplineGroups())
                .some(function (d) { return d.id === disc.id; });
            return isBane ? 'bane' : 'felt';
        }
        var personModal = StandplassPersonModalController.create({
            idPrefix: config.idPrefix,
            root: root,
            urlState: urlState,
            fetchEntriesForYear: function (personId, year) {
                var dataBase = stevneProgram() === 'bane' ? '/data/bane' : '/data/felt';
                return localDataFetcher.fetchYear(dataBase, year).then(function (yearData) {
                    return StandplassStevnerPage.flattenRows(yearData).filter(function (r) { return r.personId === personId; })
                        .map(function (r) {
                            return { personId: r.personId, date: r.date, discipline: r.discipline, class: r.class, competitionType: r.competitionType, club: r.club,
                                competition: r.competition, position: r.position, score: r.score, rankingScore: r.rankingScore, name: r.name };
                        });
                });
            },
            defaultYear: selectedYear,
            firstYear: 2021,
            currentYear: CURRENT_YEAR,
            initialMetric: 'rankingScore'
        });

        tableWrapEl.addEventListener('click', function (e) {
            var btn = e.target.closest('.stevner-person-btn');
            if (!btn) { return; }
            personModal.open(btn, { personId: btn.dataset.personId, personName: btn.dataset.personName, initialDisc: selectedDisciplineName || null });
        });

        Promise.all([
            ensureBranchlist(window.fetch.bind(window)),
            StandplassNsfOrgs.ensureOrgs(window.fetch.bind(window)),
            // computeClickableIds/stevneProgram both call
            // StandplassCompModal.getDisciplineGroups(), which returns []
            // until ensureReferenceData resolves at least once -- must be
            // triggered here, not assumed to already be running (this page
            // never otherwise touches comp-modal.js's own init path the way
            // klubb-page.js does at its very end).
            StandplassCompModal.ensureReferenceData(window.fetch.bind(window))
        ]).then(function (results) {
            branchlistData = results[0];
            clickableDiscIds = computeClickableIds(StandplassCompModal.getDisciplineGroups());
            var rawOrgs = results[1];
            allKretser = StandplassNsfOrgs.filterKretser(rawOrgs);
            allClubs = StandplassNsfOrgs.filterClubs(rawOrgs);
            // Both empty is nsf-orgs.js's own fail-open signal (it resolves
            // [] on a fetch failure rather than rejecting) -- same check
            // klubb-page.js already does after its own ensureOrgs() resolve.
            if (!allKretser.length && !allClubs.length) {
                statusEl.textContent = 'Kunne ikke laste kretser/klubber. Filtrering på krets/klubb er ikke tilgjengelig.';
                statusEl.classList.add('ranking-error');
            }
            discInput.disabled = false; discInput.placeholder = 'Søk øvelse…';
            if (selectedDisciplineId) {
                var disc = branchlistData.disciplines.filter(function (d) { return d.id === selectedDisciplineId; })[0];
                if (disc) {
                    selectedDisciplineName = disc.name; discInput.value = disc.name; discInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value');
                    // Class names only resolve off the matched discipline's
                    // own class list -- restore the same way disc itself
                    // just was, right above.
                    if (selectedClassId) {
                        var cls = disc.classes.filter(function (c) { return c.id === selectedClassId; })[0];
                        if (cls) { selectedClassName = cls.name; classInput.value = cls.name; classInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value'); }
                        else { selectedClassId = null; }
                    }
                } else {
                    selectedDisciplineId = null; selectedClassId = null;
                }
            }
            // Krets/klubb names resolve off the just-loaded org lists, same
            // pattern as disc/class just above.
            if (selectedKretsId) {
                var krets = allKretser.filter(function (k) { return k.id === selectedKretsId; })[0];
                if (krets) { selectedKretsName = krets.name; kretsInput.value = krets.name; kretsInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value'); }
                else { selectedKretsId = null; }
            }
            if (selectedOrgId) {
                var org = allClubs.filter(function (c) { return c.id === selectedOrgId; })[0];
                if (org) { selectedOrgName = org.name; clubInput.value = org.name; clubInput.closest('.autocomplete-wrap').classList.add('autocomplete-wrap--has-value'); }
                else { selectedOrgId = null; }
            }
            personModal.reset({ initialMetric: stevneProgram() === 'bane' ? 'score' : 'rankingScore', defaultYear: selectedYear });
            // Never dead-end a deep link into a modal for a non-clickable
            // (Rifle/Leirdue/Viltmål) discipline -- same isClickable gate
            // renderTable() uses for the name column itself.
            if (isClickable(selectedDisciplineId)) { personModal.openFromUrl(); }
            if (selectedDisciplineId) { fetchAndRender(); }
        }, function () {
            discInput.placeholder = 'Kunne ikke laste data';
            statusEl.textContent = 'Kunne ikke laste data fra NSF. Prøv å laste siden på nytt.';
            statusEl.classList.add('ranking-error');
        });
    }

    return {
        processBranchlist: processBranchlist,
        ensureBranchlist: ensureBranchlist,
        computeClickableIds: computeClickableIds,
        isClickable: isClickable,
        yearFrom: yearFrom,
        yearTo: yearTo,
        isValidIsoDate: isValidIsoDate,
        buildRankingUrl: buildRankingUrl,
        filterRankingEntries: filterRankingEntries,
        rankingTableSpec: rankingTableSpec,
        buildDiscItems: buildDiscItems,
        init: init
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassNasjonaltPage;
}
