// public/js/club-stats-page.js
//
// Club statistics for standplass.com: toplists ranking clubs across multiple
// metrics, and a drilldown view with in-depth stats per club. Uses the same
// data/felt + data/bane JSON the felt/bane results views already use.
//
// Pure stats functions (computeClubStats, rankClubs,
// renderLineChart) are exported for node:assert testing. init() handles DOM
// wiring and is manual-QA'd per project convention.
var StandplassClubStats = (function () {
    'use strict';

    function esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // ── Stats computation ──────────────────────────────────────────────

    // ── Age series computation ─────────────────────────────────────────

    // The only luft (air gun) disciplines in the data are the 10m
    // luftpistol/luftsprint ones — identified by name; no powder
    // discipline contains "luft".
    function isLuftDiscipline(discipline) {
        return String(discipline || '').indexOf('luft') >= 0;
    }

    // Luft-only shooters are plausible from age 9; any shooter with at
    // least one powder result is plausible only from age 11. The
    // classification is a property of the SHOOTER across the whole
    // family (all clubs, all years) — the view scope never changes it.
    var AGE_FLOOR_LUFT = 9;
    var AGE_FLOOR_POWDER = 11;

    // familyRows: ALL rows of one family. Returns { personId: true } for
    // shooters whose every row is a luft discipline.
    function computeLuftOnlyShooters(familyRows) {
        var luftOnly = {};
        var seenPowder = {};
        (familyRows || []).forEach(function (r) {
            if (!r.personId) { return; }
            if (isLuftDiscipline(r.discipline)) {
                if (!seenPowder[r.personId]) { luftOnly[r.personId] = true; }
            } else {
                seenPowder[r.personId] = true;
                delete luftOnly[r.personId];
            }
        });
        return luftOnly;
    }

    // A placeholder row is the result system's entry for a DNS/DNF
    // (87% correlate with a utfall sidecar entry for the same
    // person+comp): a non-positive score with junk siblings (the
    // "position 1" of a shooter who never fired). Not activity —
    // no start, no shooter, no placement, no attendance — anywhere
    // the Sammendrag artifacts count (owner ruling 2026-12-06, the
    // PB-of-0 find). A null score passes through: the year files
    // always carry a numeric score, and tests use null as
    // don't-care. Applied to every aggregate (charts, toplists,
    // top-3 lists, age series) so the drilldown agrees with the
    // Sammendrag's numbers; the row tables still show the submitted
    // rows as-is.
    function isPlaceholderResultRow(row) {
        return row && row.score != null && row.score <= 0;
    }

    // rowsByYear: [{ year, rows }] — rows in scope (national or one
    // club). Per year: unique personIds, age = year − birthYear, null or
    // absent birth year excluded, ages below the shooter's floor
    // excluded. idSet (optional): personId → the person's alias ids
    // (merged skyting.no accounts — the age walk's rows are
    // canonicalized while the birthyears files key on whatever id the
    // scraped rows carried). The row's own id's birthyear wins; the
    // first sibling id with one is the fallback; no birthyear anywhere
    // → the shooter stays excluded, never invented. Returns
    // [{ year, count, avg, median }] — avg rounded to
    // 1 decimal, median the middle value or the mean of the two middle
    // values (can be .5). Years where nobody survives are omitted.
    function computeAgeSeries(rowsByYear, luftOnly, birthyears, idSet) {
        luftOnly = luftOnly || {};
        birthyears = birthyears || {};
        idSet = idSet || {};
        function birthyearFor(pid) {
            if (birthyears[pid] != null) { return birthyears[pid]; }
            var sibs = idSet[pid];
            if (sibs) {
                for (var i = 0; i < sibs.length; i++) {
                    if (sibs[i] !== pid && birthyears[sibs[i]] != null) { return birthyears[sibs[i]]; }
                }
            }
            return null;
        }
        var out = [];
        (rowsByYear || []).forEach(function (ye) {
            var seen = {};
            var ages = [];
            (ye.rows || []).forEach(function (r) {
                var pid = r.personId;
                if (!pid || seen[pid]) { return; }
                if (isPlaceholderResultRow(r)) { return; }
                seen[pid] = true;
                var by = birthyearFor(pid);
                if (by == null) { return; } // not collected or API has none
                var age = ye.year - by;
                var floor = luftOnly[pid] ? AGE_FLOOR_LUFT : AGE_FLOOR_POWDER;
                if (age < floor) { return; } // implausible birth year
                ages.push(age);
            });
            if (!ages.length) { return; }
            ages.sort(function (a, b) { return a - b; });
            var mid = Math.floor(ages.length / 2);
            var median = ages.length % 2 ? ages[mid] : (ages[mid - 1] + ages[mid]) / 2;
            var sum = ages.reduce(function (a, b) { return a + b; }, 0);
            out.push({
                year: ye.year,
                count: ages.length,
                avg: Math.round((sum / ages.length) * 10) / 10,
                median: median
            });
        });
        return out;
    }

    // Age values for chart labels: 1 decimal, trailing .0 trimmed.
    function formatAgeValue(v) {
        var rounded = Math.round(Number(v) * 10) / 10;
        return String(rounded).replace(/\.0$/, '');
    }

    // ── Club chart metric switcher ────────────────────────────────────

    // One visible chart behind a toggle (person-modal "Vis i graf"
    // pattern) instead of stacked charts.
    var CLUB_CHART_METRICS = [
        { key: 'shooters', label: 'Skyttere' },
        { key: 'starts', label: 'Starter' },
        { key: 'avgAge', label: 'Snittalder' },
        { key: 'medianAge', label: 'Medianalder' }
    ];

    function normalizeClubChartMetric(v) {
        for (var i = 0; i < CLUB_CHART_METRICS.length; i++) {
            if (CLUB_CHART_METRICS[i].key === v) { return v; }
        }
        return 'shooters';
    }

    // The chart titles' program suffix: 'alle' covers both families,
    // a felt/bane filter names just that program.
    function chartProgramLabel(program) {
        if (program === 'felt' || program === 'bane') { return program; }
        return 'felt og bane';
    }

    // Chart series selection: each series object carries a branch tag
    // ('felt' | 'bane'); the program filter picks its family — 'alle'
    // keeps both. Selecting by tag (not array position) keeps the
    // choice independent of series order.
    function seriesForProgram(series, program) {
        series = series || [];
        if (program === 'felt' || program === 'bane') {
            return series.filter(function (s) { return s.branch === program; });
        }
        return series;
    }

    // Teardown for a wire-handle map (toplistWires/drilldownWires). A
    // card absent from the last render leaves its key null (nothing
    // re-wired it), and Object.keys() still returns null-valued keys —
    // an unguarded destroy() on a stale null throws mid-render, which
    // kills the re-render after the URL/buttons already updated (the
    // program-switch freeze). Handles are destroyed, nulls skipped,
    // keys DELETED so every pass over a torn-down map is a no-op.
    function destroyWires(map) {
        Object.keys(map || {}).forEach(function (wid) {
            if (map[wid]) { map[wid].destroy(); }
            delete map[wid];
        });
    }

    function renderMetricToggleHtml(activeMetric) {
        return '<div class="program-toggle" role="group" aria-label="Vis i graf">'
            + CLUB_CHART_METRICS.map(function (m) {
                return '<button type="button" class="program-btn club-metric-toggle'
                    + (m.key === activeMetric ? ' program-btn--active' : '') + '"'
                    + ' data-metric="' + m.key + '" aria-pressed="' + (m.key === activeMetric) + '">'
                    + esc(m.label) + '</button>';
            }).join('')
            + '</div>';
    }

    // Memoizes an expensive, immutable-input computation per scope key.
    // Used for the age-series walk (a full flatten of both families,
    // ~225k rows) so it runs once per scope — never per toggle click or
    // filter change. Valid because yearData/birthyears/luftOnlyMaps are
    // immutable after load, the same assumption statsCache already makes.
    function createAgeSeriesCache(compute) {
        var cache = {};
        return function (scopeClub) {
            var key = scopeClub == null ? '\u0000national' : scopeClub;
            if (!Object.prototype.hasOwnProperty.call(cache, key)) {
                cache[key] = compute(scopeClub);
            }
            return cache[key];
        };
    }

    // Groups flattened rows by exact club name string. Each row comes from
    // StandplassStevnerPage.flattenRows — fields: personId, name, club,
    // discipline, class, position, score, rankingScore, competition, date.
    // compOrganizerById (competitionId → normalized organizer, from
    // buildCompOrganizerIndex) splits each club's starts and attended
    // stevner into stevner the club hosted itself and external ones —
    // the overview toplists' klubb/andre columns. A start without a
    // competitionId is external by definition (a club's own comps always
    // carry ids), so the splits always sum to the totals.
    // Returns { "ClubName": { uniqueShooters, totalStarts, ... }, ... }.
    function computeClubStats(rows, compOrganizerById) {
        var clubs = {};
        (rows || []).forEach(function (r) {
            if (isPlaceholderResultRow(r)) { return; }
            var name = r.club || 'Ukjent';
            if (!clubs[name]) {
                clubs[name] = {
                    shooters: {},
                    starts: 0,
                    competitions: {},
                    clubStarts: 0,
                    otherStarts: 0,
                    clubCompetitions: {},
                    otherCompetitions: {},
                    topThree: 0,
                    disciplines: {},
                    classes: {}
                };
            }
            var c = clubs[name];
            c.starts++;
            var hosted = !!(r.competitionId && compOrganizerById
                && compOrganizerById[r.competitionId] === StandplassStevnerPage.normalizeClub(name));
            if (hosted) {
                c.clubStarts++;
                c.clubCompetitions[r.competitionId] = true;
            } else {
                c.otherStarts++;
                if (r.competitionId) { c.otherCompetitions[r.competitionId] = true; }
            }
            if (r.personId) { c.shooters[r.personId] = true; }
            if (r.competitionId) { c.competitions[r.competitionId] = true; }
            var pos = Number(r.position);
            if (!isNaN(pos) && pos >= 1 && pos <= 3) { c.topThree++; }
            if (r.discipline) { c.disciplines[r.discipline] = true; }
            if (r.class) { c.classes[r.class] = true; }
        });

        // Collapse sets to counts
        Object.keys(clubs).forEach(function (name) {
            var c = clubs[name];
            c.uniqueShooters = Object.keys(c.shooters).length;
            c.totalStarts = c.starts;
            c.competitionsAttended = Object.keys(c.competitions).length;
            c.clubStevner = Object.keys(c.clubCompetitions).length;
            c.otherStevner = Object.keys(c.otherCompetitions).length;
            c.disciplinesRepresented = Object.keys(c.disciplines).length;
            c.classesRepresented = Object.keys(c.classes).length;
            delete c.shooters;
            delete c.starts;
            delete c.competitions;
            delete c.clubCompetitions;
            delete c.otherCompetitions;
            delete c.disciplines;
            delete c.classes;
        });

        return clubs;
    }

    // Converts stats object to a sorted array. options:
    //   metric: 'uniqueShooters' | 'totalStarts' | 'competitionsAttended' |
    //           'topThree' | 'disciplinesRepresented'
    //   minShooters: default 3 — clubs with fewer are excluded
    //   minStarts: default 5 — clubs with fewer are excluded
    // A club appears if it meets EITHER threshold.
    // Ties broken alphabetically by club name (localeCompare, 'no').
    function rankClubs(stats, metric, options) {
        options = options || {};
        var minShooters = options.minShooters != null ? options.minShooters : 3;
        var minStarts = options.minStarts != null ? options.minStarts : 5;

        return Object.keys(stats)
            .map(function (name) {
                var s = stats[name];
                return {
                    club: name,
                    uniqueShooters: s.uniqueShooters,
                    totalStarts: s.totalStarts,
                    competitionsAttended: s.competitionsAttended,
                    clubStarts: s.clubStarts,
                    otherStarts: s.otherStarts,
                    clubStevner: s.clubStevner,
                    otherStevner: s.otherStevner,
                    topThree: s.topThree,
                    disciplinesRepresented: s.disciplinesRepresented,
                    classesRepresented: s.classesRepresented
                };
            })
            .filter(function (entry) {
                return entry.uniqueShooters >= minShooters || entry.totalStarts >= minStarts;
            })
            .sort(function (a, b) {
                var diff = (b[metric] || 0) - (a[metric] || 0);
                if (diff !== 0) { return diff; }
                return a.club.localeCompare(b.club, 'no');
            });
    }

    // competitionId → normalized organizer name for one year/program —
    // the same yearData walk the drilldown's clubCompIds uses, kept as
    // a lookup so computeClubStats can split each club's activity into
    // stevner the club hosted itself and external ones. Competitions
    // without an organizer are left out (they can never be a club's
    // own).
    function buildCompOrganizerIndex(yearData, year, program) {
        var byId = {};
        Object.keys(yearData || {}).forEach(function (key) {
            if (key.indexOf('|' + year) === -1) { return; }
            var base = key.split('|')[0];
            if (program === 'felt' && base !== '/data/felt') { return; }
            if (program === 'bane' && base !== '/data/bane') { return; }
            (yearData[key].competitions || []).forEach(function (comp) {
                if (comp && comp.id != null && comp.organizationName) {
                    byId[comp.id] = StandplassStevnerPage.normalizeClub(comp.organizationName);
                }
            });
        });
        return byId;
    }

    // Signed display for the økning/endring values now lives in the
    // shared result-coloring module (ranking-band.js's deltaCellHtml:
    // positive green, negative red, zero bare — sign is the a11y
    // signal, color is reinforcement). Sorting stays on the raw number.

    // ── Klasse semantics (Klassefordeling / topp-3) ────────────────────
    // Skill classes are exactly A–D, single letters. Age/gender classes
    // (Menn, Kvinner, Ungdom 14, Veteran 55, SH Åpen, Åpen2, …) are
    // fact-based, not klassering-based, and pass through untouched.

    var SKILL_CLASSES = ['A', 'B', 'C', 'D'];

    // Øvelser without ferdighetsklasser: any A–D entry there is a
    // mis-entry and remaps to "Åpen" regardless of stevne status.
    // Exact data strings (verified against public/data/felt + bane);
    // cross-check against NSF vedlegg 1 when touching this list.
    var ALWAYS_OPEN_DISCIPLINES = [
        'Spesialpistol', 'Spesialrevolver', 'Magnumfelt 1', 'Magnumfelt 2',
        'Militærfelt-Rødpunkt', 'Revolverfelt-Rødpunkt',
        'T96 fin', 'T96 grov', 'T96 militær', 'T96 revolver',
        'T96 spesialpistol', 'T96 spesialrevolver',
        'T96 spesial Magnum 1', 'T96 spesial Magnum 2',
        '25m NAIS fin', '25m NAIS grov', '10m luftsprint, pistol'
    ];

    // Pure: returns the row's effective class without mutating the row.
    function effectiveClass(row) {
        var cls = row.class;
        if (!cls || SKILL_CLASSES.indexOf(cls) < 0) { return cls; }
        if (!row.applicableForClassification) { return 'Åpen'; }
        if (ALWAYS_OPEN_DISCIPLINES.indexOf(row.discipline) >= 0) { return 'Åpen'; }
        return cls;
    }

    // Per-øvelse class distribution for one club.
    // - A–D rows: emitted only for classes where ≥1 shooter's modal class
    //   (most starts; tie-break lowest: D < C < B < A) equals that class.
    //   A shooter counts ONLY in their modal class — their skill-class
    //   starts are attributed to that class too, and a class whose
    //   shooters were all deduped elsewhere is not displayed at all.
    // - "Åpen" counts additively: any shooter with Åpen participation
    //   (literal Åpen, remapped A–D) counts once more in Åpen.
    // - All other class values (age/gender, Åpen2, …) pass through with
    //   their own unique-shooter counts.
    // - Pass-through rows use raw row counts; rows without a class value
    //   are skipped (unchanged behavior).
    function computeClassDistribution(rows, clubName) {
        var target = StandplassStevnerPage.normalizeClub(clubName);
        var cells = {};               // disc -> class -> { shooters: {pid: true}, starts: n }
        var shooterClassStarts = {};  // disc -> pid -> class -> startCount
        (rows || []).forEach(function (r) {
            if (isPlaceholderResultRow(r)) { return; }
            if (!r.club || StandplassStevnerPage.normalizeClub(r.club) !== target) { return; }
            if (!r.discipline || !r.class) { return; }
            var cls = effectiveClass(r);
            var d = cells[r.discipline] || (cells[r.discipline] = {});
            var cell = d[cls] || (d[cls] = { shooters: {}, starts: 0 });
            cell.starts++;
            if (r.personId) {
                cell.shooters[r.personId] = true;
                if (SKILL_CLASSES.indexOf(cls) >= 0) {
                    var byClass = shooterClassStarts[r.discipline] || (shooterClassStarts[r.discipline] = {});
                    var sc = byClass[r.personId] || (byClass[r.personId] = {});
                    sc[cls] = (sc[cls] || 0) + 1;
                }
            }
        });

        var out = [];
        Object.keys(cells).forEach(function (disc) {
            var d = cells[disc];
            var byClass = shooterClassStarts[disc] || {};
            var modal = {};
            Object.keys(byClass).forEach(function (pid) {
                var sc = byClass[pid];
                var best = null, bestN = -1;
                ['D', 'C', 'B', 'A'].forEach(function (cls) {
                    if (sc[cls] && sc[cls] > bestN) { best = cls; bestN = sc[cls]; }
                });
                if (best) { modal[pid] = best; }
            });
            SKILL_CLASSES.forEach(function (cls) {
                var pids = Object.keys(byClass).filter(function (pid) { return modal[pid] === cls; });
                if (!pids.length) { return; }
                var starts = 0;
                pids.forEach(function (pid) {
                    var sc = byClass[pid];
                    Object.keys(sc).forEach(function (c) { starts += sc[c]; });
                });
                out.push({ discipline: disc, class: cls, shooters: pids.length, starts: starts });
            });
            Object.keys(d).forEach(function (cls) {
                if (SKILL_CLASSES.indexOf(cls) >= 0) { return; }
                var cell = d[cls];
                out.push({ discipline: disc, class: cls, shooters: Object.keys(cell.shooters).length, starts: cell.starts });
            });
        });
        out.sort(function (a, b) { return b.starts - a.starts; });
        return out;
    }

    // ── Drilldown activity data ─────────────────────────────────────
    // Pure row builders for the mest aktive and arrangerte stevner
    // tables' counting columns.

    // Narrow-screen tier for the drilldown split columns (mest aktive's
    // klubb/andre stevner and starter splits, arrangerte's member/
    // external participant columns): hidden below 900px so the totals
    // carry the story on small screens. The Kolonner picker can
    // re-enable any of them — the card's scroll region then scrolls
    // horizontally (.ranking-card-table-wrap) instead of crushing.
    var DRILLDOWN_SPLIT_TIER = 900;

    // Mest aktive skyttere rows: per shooter of ONE club — unique
    // stevner and starts, each split into the club's own stevner
    // (klubbstevner: ids present in clubCompIds, built from the same
    // competitions the Arrangerte stevner table lists) and the rest
    // (andre). The splits always sum to their totals. Rows without a
    // personId don't count (site convention). Starts without a
    // competitionId still count toward starter (but no stevne).
    function computeShooterActivity(rows, clubName, clubCompIds) {
        var target = StandplassStevnerPage.normalizeClub(clubName);
        var shooters = {};
        (rows || []).forEach(function (r) {
            if (isPlaceholderResultRow(r)) { return; }
            if (StandplassStevnerPage.normalizeClub(r.club) !== target) { return; }
            if (!r.personId) { return; }
            var s = shooters[r.personId];
            if (!s) {
                s = shooters[r.personId] = { name: r.name || 'Ukjent', starts: 0, clubStarts: 0, comps: {}, clubComps: {} };
            }
            s.starts++;
            var isClubComp = !!(r.competitionId && clubCompIds[r.competitionId]);
            if (isClubComp) { s.clubStarts++; }
            if (r.competitionId) {
                s.comps[r.competitionId] = true;
                if (isClubComp) { s.clubComps[r.competitionId] = true; }
            }
        });
        return Object.keys(shooters).map(function (pid) {
            var s = shooters[pid];
            var stevner = Object.keys(s.comps).length;
            var clubStevner = Object.keys(s.clubComps).length;
            return {
                personId: pid,
                name: s.name,
                stevner: stevner,
                clubStevner: clubStevner,
                otherStevner: stevner - clubStevner,
                starts: s.starts,
                clubStarts: s.clubStarts,
                otherStarts: s.starts - s.clubStarts
            };
        }).sort(function (a, b) { return b.starts - a.starts; });
    }

    // One Arrangerte stevner row: the competition's own fields plus its
    // unique participants AND its starts, each split into the club's
    // members and everyone else. Deltakere are personId-keyed (results
    // without one don't count); starter count every result row — a
    // start happened even when the person can't be identified — so a
    // personId-less result is a start but not a deltaker. Totalt is
    // the union of participants, not the sum of the splits — a person
    // with starts under both clubs (a data anomaly) counts in each
    // split but once in the total.
    function organizedCompRow(comp, clubName) {
        var target = StandplassStevnerPage.normalizeClub(clubName);
        var members = {}, external = {}, all = {};
        var memberStarts = 0, externalStarts = 0, totalStarts = 0;
        (comp.results || []).forEach(function (r) {
            if (isPlaceholderResultRow(r)) { return; }
            totalStarts++;
            var isMember = StandplassStevnerPage.normalizeClub(r.club) === target;
            if (isMember) { memberStarts++; } else { externalStarts++; }
            if (!r.personId) { return; }
            all[r.personId] = true;
            if (isMember) {
                members[r.personId] = true;
            } else {
                external[r.personId] = true;
            }
        });
        return {
            compId: comp.id,
            title: comp.title,
            startDate: comp.startDate,
            facilityName: comp.facilityName,
            memberParticipants: Object.keys(members).length,
            externalParticipants: Object.keys(external).length,
            totalParticipants: Object.keys(all).length,
            memberStarts: memberStarts,
            externalStarts: externalStarts,
            totalStarts: totalStarts
        };
    }

    // ── Drilldown table specs (shared base) ──────────────────────────
    // Pure {columns, rows, ariaLabel} builders for the drilldown's four
    // non-top-3 tables. Rows are flattened so every sortable column is
    // row[key]-backed (cell fns are invisible to sorting); aria-labels
    // match the cards' existing wording, escaped once by renderTable.

    function mostActiveTableSpec(topShooters, clubName) {
        return {
            columns: [
                { key: 'rank', label: '#', align: 'center' },
                // Name opens the person modal (delegated on contentEl —
                // the markup must stay byte-exact with klubb-page's
                // leaderboard buttons). No data-discipline: a mest
                // aktiv shooter spans disciplines, so the modal opens
                // without an initial-disc context.
                { key: 'name', label: 'Navn', sortable: true, defaultDir: 'asc', raw: true,
                    cell: function (row) {
                        return '<button type="button" class="stevner-person-btn link-btn" data-person-id="' + esc(row.personId)
                            + '" data-person-name="' + esc(row.name) + '">' + esc(row.name) + '</button>';
                    } },
                { key: 'clubStevner', label: 'Klubbstevner', align: 'right', hideBelow: DRILLDOWN_SPLIT_TIER, sortable: true, defaultDir: 'desc' },
                { key: 'otherStevner', label: 'Andre stevner', align: 'right', hideBelow: DRILLDOWN_SPLIT_TIER, sortable: true, defaultDir: 'desc' },
                { key: 'stevner', label: 'Stevner', align: 'right', sortable: true, defaultDir: 'desc' },
                { key: 'clubStarts', label: 'Klubbstarter', align: 'right', hideBelow: DRILLDOWN_SPLIT_TIER, sortable: true, defaultDir: 'desc' },
                { key: 'otherStarts', label: 'Andre starter', align: 'right', hideBelow: DRILLDOWN_SPLIT_TIER, sortable: true, defaultDir: 'desc' },
                { key: 'starts', label: 'Starter', align: 'right', sortable: true, defaultDir: 'desc' }
            ],
            // Page order is starts-desc (topShooters is sorted that way
            // upstream) — Starter desc is a true initial sort.
            defaultSort: { key: 'starts', dir: 'desc' },
            rows: (topShooters || []).map(function (s, i) {
                return {
                    rank: i + 1, personId: s.personId, name: s.name,
                    stevner: s.stevner, clubStevner: s.clubStevner, otherStevner: s.otherStevner,
                    starts: s.starts, clubStarts: s.clubStarts, otherStarts: s.otherStarts
                };
            }),
            ariaLabel: 'Mest aktive skyttere for ' + clubName,
            // The Kolonner button is hosted by buildTableCard in the
            // card header (outside the scroll wrap) — renderTable must
            // not emit its own toolbar.
            picker: { buttonLabel: 'Kolonner', toolbar: false }
        };
    }

    function disciplineTableSpec(discRows, discData, clubName) {
        return {
            columns: [
                { key: 'discipline', label: 'Øvelse', sortable: true, defaultDir: 'asc' },
                { key: 'shooters', label: 'Skyttere', align: 'right', sortable: true, defaultDir: 'desc' },
                { key: 'starts', label: 'Starter', align: 'right', sortable: true, defaultDir: 'desc' }
            ],
            // Page order is starts-desc (discRows sorted that way
            // upstream) — Starter desc is a true initial sort.
            defaultSort: { key: 'starts', dir: 'desc' },
            rows: (discRows || []).map(function (d) {
                return { discipline: d, shooters: Object.keys(discData[d].shooters).length, starts: discData[d].starts };
            }),
            ariaLabel: 'Øvelsesfordeling for ' + clubName
        };
    }

    // Deterministic two-line header for a counting column: the
    // parenthetical drops to its own line (labelRaw = pre-built HTML;
    // pickerLabel keeps the Kolonner dropdown's plain-text name). The
    // <br> inside ONE span pins the header cell's min-content to its
    // widest line — a space-separated label leaves the cell's
    // min-content at the whole phrase, so the table overflows its
    // scroll wrap instead of wrapping (measured live; the sort
    // button's flex-wrap can't lower the intrinsic width engines
    // report for the flex line).
    function twoLineHeader(plain) {
        var words = String(plain).split(' ');
        return {
            label: '<span>' + words[0] + '<br>' + words.slice(1).join(' ') + '</span>',
            labelRaw: true,
            pickerLabel: plain
        };
    }

    function countingCol(key, plain, extra) {
        var col = twoLineHeader(plain);
        col.key = key;
        col.align = 'right';
        col.sortable = true;
        col.defaultDir = 'desc';
        (extra ? Object.keys(extra) : []).forEach(function (k) { col[k] = extra[k]; });
        return col;
    }

    function organizedCompsTableSpec(organizedComps, clubName) {
        return {
            columns: [
                // Stevne opens the comp modal (delegated on contentEl;
                // the button carries the competition id — the modal
                // resolves everything else from its own detail fetch).
                // Sorting stays row.title-backed; the button is
                // invisible to it.
                { key: 'title', label: 'Stevne', sortable: true, defaultDir: 'asc', raw: true,
                    cell: function (row) {
                        return row.compId
                            ? '<button type="button" class="stevner-comp-btn" data-comp-id="' + esc(row.compId) + '">' + esc(row.title || '–') + '</button>'
                            : (row.title || '–');
                    } },
                { key: 'startDate', label: 'Dato', sortable: true, defaultDir: 'asc',
                    cell: function (row) { return row.startDate ? String(row.startDate).slice(0, 10) : '–'; } },
                { key: 'facilityName', label: 'Anlegg', sortable: true, defaultDir: 'asc',
                    cell: function (row) { return row.facilityName || '–'; } },
                // Counting columns: two-line headers keep the columns
                // at their widest line; the splits hide below 900px and
                // the totals stay. Starter columns behave exactly like
                // the participant ones (shown by default).
                countingCol('memberParticipants', 'Deltakere (medlemmer)', { hideBelow: DRILLDOWN_SPLIT_TIER }),
                countingCol('externalParticipants', 'Deltakere (eksterne)', { hideBelow: DRILLDOWN_SPLIT_TIER }),
                countingCol('totalParticipants', 'Deltakere (totalt)'),
                countingCol('memberStarts', 'Starter (medlemmer)', { hideBelow: DRILLDOWN_SPLIT_TIER }),
                countingCol('externalStarts', 'Starter (eksterne)', { hideBelow: DRILLDOWN_SPLIT_TIER }),
                countingCol('totalStarts', 'Starter (totalt)')
            ],
            // Page order is date-desc (organizedComps sorted by
            // startDate desc upstream; the column sorts ISO date
            // strings, which order chronologically) — Dato desc is a
            // true initial sort.
            defaultSort: { key: 'startDate', dir: 'desc' },
            rows: organizedComps || [],
            ariaLabel: 'Arrangerte stevner for ' + clubName,
            // The Kolonner button is hosted by buildTableCard in the
            // card header (outside the scroll wrap) — renderTable must
            // not emit its own toolbar.
            picker: { buttonLabel: 'Kolonner', toolbar: false }
        };
    }

    function classDistTableSpec(dist, clubName) {
        return {
            columns: [
                // Øvelse ties resolve by Klasse (secondary sort key):
                // sorting by øvelse shows each øvelse's classes
                // alphabetically instead of carrying the default
                // starts-desc order into the tie groups.
                { key: 'discipline', label: 'Øvelse', sortable: true, defaultDir: 'asc', secondaryKey: 'class' },
                { key: 'class', label: 'Klasse', sortable: true, defaultDir: 'asc' },
                { key: 'shooters', label: 'Skyttere', align: 'right', sortable: true, defaultDir: 'desc' },
                { key: 'starts', label: 'Starter', align: 'right', sortable: true, defaultDir: 'desc' }
            ],
            // Page order is starts-desc globally (computeClassDistribution
            // sorts that way) — Starter desc is a true initial sort.
            defaultSort: { key: 'starts', dir: 'desc' },
            rows: dist || [],
            ariaLabel: 'Klassefordeling for ' + clubName
        };
    }

    // The drilldown chart's "Vis data som tabell" details table. Points
    // are the active metric's year-value series ({year, value}); a year
    // lacking a point in a series renders '–' and sorts last. Age
    // metrics format via formatAgeValue, exactly as the hand-rolled
    // table did.
    function chartTableSpec(activeMetric, feltPoints, banePoints) {
        feltPoints = feltPoints || [];
        banePoints = banePoints || [];
        var isAge = activeMetric === 'avgAge' || activeMetric === 'medianAge';
        var label = isAge
            ? (activeMetric === 'avgAge' ? 'snittalder' : 'medianalder')
            : (activeMetric === 'starts' ? 'starter' : 'skyttere');
        var yearSet = {};
        feltPoints.concat(banePoints).forEach(function (p) { yearSet[p.year] = true; });
        var years = Object.keys(yearSet).map(Number).sort(function (a, b) { return a - b; });
        function byYear(arr, yr) { return arr.filter(function (p) { return p.year === yr; })[0]; }
        function ageOrRaw(v) { return isAge ? formatAgeValue(v) : v; }
        return {
            columns: [
                { key: 'year', label: 'År', sortable: true, defaultDir: 'asc' },
                { key: 'felt', label: 'Felt ' + label, align: 'right', sortable: true, defaultDir: 'desc',
                    cell: function (row) { return row.felt != null ? ageOrRaw(row.felt) : '–'; } },
                { key: 'bane', label: 'Bane ' + label, align: 'right', sortable: true, defaultDir: 'desc',
                    cell: function (row) { return row.bane != null ? ageOrRaw(row.bane) : '–'; } }
            ],
            rows: years.map(function (yr) {
                var f = byYear(feltPoints, yr), b = byYear(banePoints, yr);
                return { year: yr, felt: f ? f.value : null, bane: b ? b.value : null };
            }),
            ariaLabel: 'Aktivitet per år'
        };
    }

    // Pure HTML builder for the Klassefordeling card. The disclaimer's
    // øvelse list is generated from ALWAYS_OPEN_DISCIPLINES so text and
    // behavior cannot drift apart. The table renders through the shared
    // base (classDistTableSpec); `state` is the page's sort state for it
    // (optional — omitted in tests, page order stands).
    function renderClassDistributionHtml(dist, clubName, state) {
        if (!dist || !dist.length) { return ''; }
        return '<section class="ranking-card club-stats-section"><div class="ranking-card-header"><h2 class="ranking-card-title">Klassefordeling</h2></div>'
            + '<div class="club-stats-list-scroll">'
            + StandplassDataTable.renderTable('klassefordeling', classDistTableSpec(dist, clubName), state || {})
            + '</div>'
            + '<details class="club-stats-note"><summary>Om klassene</summary>'
            + '<p>Klassene A–D gjelder per kalenderår, med opprykk og nedrykk kun ved årsskiftet '
            + '(jf. NSF Fellesreglementet pkt 2.3.1.4). I ikke-klasseførende stevner, og i øvelsene '
            + 'merket nedenfor, vises klassene A–D som «Åpen».</p>'
            + '<div class="apen-disc-tags">' + ALWAYS_OPEN_DISCIPLINES.map(function (d) {
                return '<span class="apen-disc-tag">' + esc(d) + '</span>';
            }).join('') + '</div>'
            + '<p>Skyttere telles én gang per øvelse, '
            + 'i klassen med flest starter (laveste klasse ved likt) — starter deres føres til '
            + 'samme klasse, og klasser uten tildelte skyttere vises ikke; deltakelse uten '
            + 'ferdighetsklasse telles i tillegg som «Åpen». Alders- og kjønnsklasser vises som egne rader. '
            + 'Klasseringen føres per øvelse, og kildedata kan inneholde registreringsfeil — '
            + 'fordelingen er et beste-estimat.</p>'
            + '</details></section>';
    }

    // Shooter top-list of most top-3 placements. Podiums are NOT deduped:
    // every top-3 result row counts in its own øvelse–klasse column
    // (positions are class-relative facts of the result lists). Tied
    // positions ("delt 2. plass") count for both shooters. Combo keys use
    // the effective (post-remap) class so columns match Klassefordeling.
    // position: null/undefined counts all top-3 rows; 1, 2, or 3 counts only
    // rows with that exact placement.
    function computeTopThreeRanking(rows, clubName, position) {
        var target = StandplassStevnerPage.normalizeClub(clubName);
        var shooters = {};
        (rows || []).forEach(function (r) {
            if (isPlaceholderResultRow(r)) { return; }
            if (!r.club || StandplassStevnerPage.normalizeClub(r.club) !== target) { return; }
            if (r.position == null) { return; }
            var pos = Number(r.position);
            if (isNaN(pos) || pos < 1 || pos > 3) { return; }
            if (position != null && pos !== position) { return; }
            if (!r.personId) { return; }
            var s = shooters[r.personId];
            if (!s) { s = shooters[r.personId] = { personId: r.personId, name: r.name || 'Ukjent', total: 0, combos: {} }; }
            if (r.name) { s.name = r.name; }
            var key = (r.discipline || '–') + '|' + (effectiveClass(r) || '–');
            s.combos[key] = (s.combos[key] || 0) + 1;
            s.total++;
        });
        return Object.keys(shooters).map(function (pid) { return shooters[pid]; })
            .sort(function (a, b) { return b.total - a.total || a.name.localeCompare(b.name, 'no'); });
    }

    function modePosition(mode) {
        if (mode === 'p1') { return 1; }
        if (mode === 'p2') { return 2; }
        if (mode === 'p3') { return 3; }
        return null;
    }

    function top3ModeLabel(mode) {
        if (mode === 'p1') { return '1. plasser'; }
        if (mode === 'p2') { return '2. plasser'; }
        if (mode === 'p3') { return '3. plasser'; }
        return 'topp-3 plasseringer';
    }

    // Pure HTML builder for the shooter top-3 card. Wide tables MUST sit in
    // .ranking-card-table-wrap (overflow-x: auto) — .ranking-card itself is
    // overflow: hidden and would silently clip columns.
    // opts: { mode, hidden: {colKey: bool}, sort: {key, dir} } — the page
    // persists this object across re-renders (the mode-toggle
    // state→render→wire loop). The column picker ("Kolonner") replaces the
    // old "Vis øvelser" toggle: øvelse columns are defaultHidden and shown
    // via false entries in the hidden map.
    // Side effect: sets top3Spec (columns/rows/aria-label/defaultSort) for
    // the page's wiring — the spec is data-derived (comboOrder), so it is
    // rebuilt on every render and consumed right after.
    var top3Spec = null;

    function renderTopThreeHtml(ranking, clubName, year, opts) {
        opts = opts || {};
        var mode = opts.mode || 'top3';
        var empty = !ranking || !ranking.length;
        // Initial render only: no ranking in the default view means the card
        // has never shown anything — omit it entirely. In every other empty
        // state the shell MUST stay so the mode buttons remain reachable
        // in-card; a made column choice counts as interaction too.
        var hasColumnChoices = opts.hidden != null && Object.keys(opts.hidden).length > 0;
        if (empty && mode === 'top3' && !hasColumnChoices) { return ''; }
        var MODES = [
            { key: 'top3', label: 'Topp-3' },
            { key: 'p1', label: '1. plass' },
            { key: 'p2', label: '2. plass' },
            { key: 'p3', label: '3. plass' }
        ];
        var modeButtons = MODES.map(function (m) {
            return '<button type="button" class="top3-mode-btn" data-mode="' + m.key + '"'
                + ' aria-pressed="' + (mode === m.key ? 'true' : 'false') + '">' + m.label + '</button>';
        }).join('');
        if (empty) {
            return '<section class="ranking-card club-stats-section" data-card="top3"><div class="ranking-card-header"><h2 class="ranking-card-title">Flest topp-3 plasseringer</h2></div>'
                + '<div class="top3-mode" id="top3-mode" role="group" aria-label="Plasseringstype">' + modeButtons + '</div>'
                + '<p class="ranking-status-msg">Ingen ' + esc(top3ModeLabel(mode)) + ' for denne klubben i ' + esc(String(year)) + '.</p>'
                + '</section>';
        }
        var comboTotals = {};
        ranking.forEach(function (s) {
            Object.keys(s.combos).forEach(function (k) { comboTotals[k] = (comboTotals[k] || 0) + s.combos[k]; });
        });
        var comboOrder = Object.keys(comboTotals)
            .sort(function (a, b) { return comboTotals[b] - comboTotals[a] || a.localeCompare(b, 'no'); });

        // Flattened rows for the base: rank and per-combo counts become
        // plain row[key] data. Sortable columns MUST be data-backed — a
        // cell fn is invisible to sorting — so the øvelse columns read
        // these flattened keys. The rank is each shooter's placement in
        // the page order and TRAVELS with the row under sorting; # does
        // not renumber (renumbering would make the rank lie under a
        // Navn sort). Combos a shooter lacks stay undefined: they render
        // empty (esc maps undefined to '') and sort last, matching the
        // hand-rolled table's zero-count cells.
        var rows = ranking.map(function (s, i) {
            var r = { rank: i + 1, name: s.name, total: s.total, personId: s.personId };
            Object.keys(s.combos).forEach(function (k) { r['combo|' + k] = s.combos[k]; });
            return r;
        });

        var columns = [
            { key: 'rank', label: '#', align: 'center' },
            // Byte-exact with the drilldown's mest-aktive buttons (klubb-
            // page's leaderboard markup) plus data-metric: this table
            // counts placements, so the person modal opens on its
            // Plassering chart. computeTopThreeRanking skips rows
            // without a personId, so every row can carry the button.
            { key: 'name', label: 'Navn', sortable: true, defaultDir: 'asc', raw: true,
                cell: function (row) {
                    return '<button type="button" class="stevner-person-btn link-btn" data-person-id="' + esc(row.personId)
                        + '" data-person-name="' + esc(row.name) + '" data-metric="position">' + esc(row.name) + '</button>';
                } }
        ];
        comboOrder.forEach(function (k) {
            var parts = k.split('|');
            columns.push({
                key: 'combo|' + k,
                label: parts[0] + ' ' + parts[1],
                cellClass: 'ranking-score',
                // Shading alternates over the VISIBLE combo columns
                // (computed in renderTable): picker subsets must keep the
                // every-other-column accent readable, which baked
                // ci % 2 positions could not.
                zebraClass: 'top3-col-alt',
                defaultHidden: true,
                sortable: true,
                defaultDir: 'desc'
            });
        });
        columns.push({ key: 'total', label: 'Totalt', align: 'right', sortable: true, defaultDir: 'desc' });

        top3Spec = {
            columns: columns,
            rows: rows,
            ariaLabel: 'Flest topp-3 plasseringer i ' + String(year) + ' for ' + clubName,
            wrapClass: 'ranking-card-table-wrap club-stats-list-scroll',
            defaultSort: { key: 'total', dir: 'desc' },
            // toolbar: false — the page hosts the picker button in the
            // mode row itself (see below); renderTable must not emit its
            // own toolbar.
            picker: { buttonLabel: 'Kolonner', toolbar: false }
        };

        // All shooters render at once (row paging removed) — the wrap's
        // scroll cap (from the user's "Rader" setting) confines the height
        // instead. overflow-x: auto stays for wide øvelser tables.
        // The picker button sits in the mode row where the old "Vis
        // øvelser" toggle sat — outside the table's scroll wrap, so its
        // dropdown panel overlays the table instead of becoming
        // scrollable content beside it.
        return '<section class="ranking-card club-stats-section" data-card="top3"><div class="ranking-card-header"><h2 class="ranking-card-title">Flest topp-3 plasseringer</h2></div>'
            + '<div class="top3-mode" id="top3-mode" role="group" aria-label="Plasseringstype">'
            + modeButtons
            + StandplassDataTable.renderPickerButton({ buttonLabel: 'Kolonner' })
            + '</div>'
            + StandplassDataTable.renderTable('top3', top3Spec, {
                sort: opts.sort || null,
                hidden: opts.hidden || {},
                runtimeHidden: [],
                widthTier: null
            })
            + '</section>';
    }

    // ── Scroll-confined table cards ───────────────────────────────────
    // Every klubbstatistikk table renders all rows (no paging, no expand
    // toggle) inside .club-stats-list-scroll, whose max-height comes from
    // the user's "Rader" setting (--club-stats-rows-max). All rows stay
    // real DOM inside an overflow-y: auto region so browser find-in-page
    // (Ctrl+F) can scroll to matches — the reason paging was removed.
    // opts.tableHtml is the fully-built <table> (data-table base); empty
    // rows render no card at all.
    // opts.picker: the table has a column picker (spec carries
    // picker: {toolbar: false}). The Kolonner button sits in the card
    // header — OUTSIDE the scroll wrap, like the top-3 mode row — so it
    // stays put while the table scrolls vertically and its dropdown
    // panel overlays the table instead of being clipped by the wrap's
    // overflow. The wrap also gains ranking-card-table-wrap
    // (overflow-x: auto + a min-width floor): re-enabled columns scroll
    // horizontally instead of crushing the table.
    function buildTableCard(opts) {
        var rows = opts.rows || [];
        if (!rows.length) { return ''; }
        return '<section class="ranking-card ' + esc(opts.cardClass || 'club-stats-section') + '">'
            + '<div class="ranking-card-header"><h2 class="ranking-card-title">' + esc(opts.title) + '</h2>'
            + (opts.picker ? StandplassDataTable.renderPickerButton({ buttonLabel: 'Kolonner' }) : '')
            + '</div>'
            + '<div class="club-stats-list-scroll' + (opts.picker ? ' ranking-card-table-wrap' : '') + '">'
            // tableHtml: the fully-built <table> (data-table base) — the
            // only table source since batch 1 (the old headHtml/renderRow
            // assembly is deleted); the scroll wrap stays exactly once.
            + opts.tableHtml
            + '</div></section>';
    }

    // ── SVG line chart ─────────────────────────────────────────────────

    // Pure function: returns an SVG string. data: [{ year, shooters, starts }, ...].
    // opts.showStarts: if true, render a second line for starts.
    // Returns a <p> message (not an SVG) if fewer than 2 data points.
    function renderLineChart(data, opts) {
        opts = opts || {};
        var pts = (data || []).filter(function (d) {
            return d.year != null && (d.shooters != null || d.starts != null);
        }).slice().sort(function (a, b) {
            return a.year - b.year;
        });

        if (pts.length < 2) {
            return '<p class="ranking-status-msg">Ikke nok data for graf.</p>';
        }

        var W = 400, H = 140, PL = 44, PR = 12, PT = 10, PB = 28;

        var maxVal = 0;
        pts.forEach(function (d) {
            if (d.shooters != null) { maxVal = Math.max(maxVal, d.shooters); }
            if (opts.showStarts && d.starts != null) { maxVal = Math.max(maxVal, d.starts); }
        });
        if (maxVal === 0) { maxVal = 1; }
        var range = maxVal || 1;

        function xPos(i) {
            if (pts.length === 1) { return (PL + (W - PR)) / 2; }
            // Half-step inset: first/last points sit half an x-step inside
            // the plot area so labels above them clear the axis lines.
            var step = (W - PL - PR) / pts.length;
            return PL + step * (i + 0.5);
        }
        function yPos(v) { return PT + (1 - v / range) * (H - PT - PB); }

        function buildLine(key, color, label) {
            var valid = pts.filter(function (d) { return d[key] != null; });
            if (valid.length < 2) { return ''; }
            var polyPts = valid.map(function (d) {
                var i = pts.indexOf(d);
                return xPos(i).toFixed(1) + ',' + yPos(d[key]).toFixed(1);
            }).join(' ');
            var dots = valid.map(function (d) {
                var i = pts.indexOf(d);
                var x = xPos(i).toFixed(1);
                var y = yPos(d[key]).toFixed(1);
                return '<circle class="club-chart-dot" tabindex="0"'
                    + ' aria-label="' + esc(String(d.year) + ': ' + d[key] + ' ' + label) + '"'
                    + ' cx="' + x + '" cy="' + y + '" r="2.5" fill="' + color + '"/>';
            }).join('');
            return '<polyline points="' + esc(polyPts) + '" fill="none" stroke="' + color + '" stroke-width="1.25" stroke-linejoin="round"/>'
                + dots;
        }

        var shootersLine = buildLine('shooters', 'var(--brand-accent)', 'skyttere');
        var startsLine = opts.showStarts ? buildLine('starts', 'var(--chart-blue)', 'starter') : '';

        // Y-axis labels (top, middle, bottom)
        var yTop = String(Math.round(maxVal));
        var yMid = String(Math.round(maxVal / 2));
        var yBot = '0';
        var yLabels =
              '<text x="' + (PL - 6) + '" y="' + (PT + 4) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yTop) + '</text>'
            + '<text x="' + (PL - 6) + '" y="' + (((PT + (H - PB)) / 2) + 3).toFixed(1) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yMid) + '</text>'
            + '<text x="' + (PL - 6) + '" y="' + (H - PB) + '" text-anchor="end" font-size="9" fill="var(--text-muted)">' + esc(yBot) + '</text>';

        // X-axis labels (years) — show all if ≤6, otherwise every other
        var xTicks = pts.map(function (d, i) {
            if (pts.length > 6 && i % 2 !== 0) { return ''; }
            var px = xPos(i).toFixed(1);
            return '<text x="' + px + '" y="' + (H - PB + 12) + '" text-anchor="middle" font-size="8" fill="var(--text-muted)">' + esc(String(d.year)) + '</text>';
        }).join('');

        // Legend
        var legend = '<div class="chart-legend">'
            + '<span class="chart-legend-item"><span class="chart-legend-swatch" style="background:var(--brand-accent)"></span>Skyttere</span>'
            + (opts.showStarts ? '<span class="chart-legend-item"><span class="chart-legend-swatch" style="background:var(--chart-blue)"></span>Starter</span>' : '')
            + '</div>';

        var ariaLabel = 'Aktivitet per år' + (opts.showStarts ? ': skyttere og starter' : ': skyttere');
        var svg = '<div class="club-chart-wrap">'
            + '<svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="' + esc(ariaLabel) + '" style="display:block;overflow:visible;">'
            + '<line x1="' + PL + '" y1="' + PT + '" x2="' + PL + '" y2="' + (H - PB) + '" stroke="var(--border)" stroke-width="1"/>'
            + '<line x1="' + PL + '" y1="' + (H - PB) + '" x2="' + (W - PR) + '" y2="' + (H - PB) + '" stroke="var(--border)" stroke-width="1"/>'
            + shootersLine
            + startsLine
            + yLabels
            + xTicks
            + '</svg>'
            + legend
            + '</div>';

        return svg;
    }

    // ── Mestere load-failure scope (the gold card's empty branch) ──────
    // failedKeys: the rejected year:branch pairs (an array of keys or an
    // object keyed by them — loadMestereIndexes records an object).
    // True iff EVERY year + ':' + branch combination is in the failed
    // set: only a total-scope failure (activeYear × the active
    // program's branches) reads as "couldn't load"; a partial failure
    // with zero golds still means no golds.
    function allFetchesFailed(failedKeys, year, branches) {
        var failed = {};
        var keys = Array.isArray(failedKeys) ? failedKeys : Object.keys(failedKeys || {});
        keys.forEach(function (k) { if (k) { failed[k] = true; } });
        var all = true;
        (branches || []).forEach(function (branch) {
            if (!failed[year + ':' + branch]) { all = false; }
        });
        return all;
    }

    // ── Club summary artifact (the drilldown's Sammendrag tab) ───────
    // Module-level cached fetch of /data/sammendrag/klubber.json: one
    // fetch per page load, shared across every drilldown re-render
    // (year/program changes, club switches — each mounts the panel
    // again from this same promise). Rejections cache too — the muted
    // fallback message is the panel's honest state until the next
    // page load. The no-op catch keeps a rejection nobody observes
    // yet (fetch settles before any panel mounts) from surfacing as
    // an unhandled rejection; mounters attach their own handlers.
    var clubSummaryArtifactPromise = null;
    function fetchClubSummaryArtifact(fetchImpl) {
        if (!clubSummaryArtifactPromise) {
            clubSummaryArtifactPromise = fetchImpl('/data/sammendrag/klubber.json').then(function (res) {
                if (!res.ok) { throw new Error('Failed to fetch club summary artifact: ' + res.status); }
                return res.json();
            });
            clubSummaryArtifactPromise.catch(function () { });
        }
        return clubSummaryArtifactPromise;
    }

    // ── init / DOM wiring ──────────────────────────────────────────────

    var MIN_SHOOTERS = 3;
    var MIN_STARTS = 5;
    var FIRST_YEAR = 2021;
    var EXCLUDED_ORGANIZERS = ['Norges Sportsskytterforbund'];

    function init(config) {
        var root = config.root || document;
        var id = function (suffix) { return root.getElementById(config.idPrefix + suffix); };
        var urlState = config.urlState;
        var CURRENT_YEAR = new Date().getUTCFullYear();

        var params = new URLSearchParams(urlState.getSearch());
        var klubbParam = params.get('klubb');
        var programParam = params.get('program');
        var activeProgram = (programParam === 'felt' || programParam === 'bane') ? programParam : 'alle';
        var yearParam = parseInt(params.get('year'), 10);
        var activeMetric = normalizeClubChartMetric(params.get('metric'));
        // The drilldown's Sammendrag/Detaljert tab (URL param `tab`).
        // Read only when a klubb param is present — the toplists view
        // never reads or writes it — and defaulted to sammendrag:
        // anything but an explicit detaljert reads as the default.
        var activeTab = (klubbParam && params.get('tab') === 'detaljert') ? 'detaljert' : 'sammendrag';
        // The drilldown's data-derived club name (set by renderDrilldown);
        // the metric-toggle handler re-renders the chart section with it.
        var resolvedClub = null;

        // ── Alder metric data ───────────────────────────────────────────
        var birthyears = { felt: null, bane: null };      // personId → year|null
        var luftOnlyMaps = { felt: null, bane: null };    // personId → true

        // ── Merged-account canonicalization ────────────────────────────
        // A merged skyting.no account keeps old results under the old
        // ID; the alias file (loaded with the year data below) maps
        // old → canonical. Rows are canonicalized at flatten time so
        // every personId-keyed grouping (unique shooters, deltakere,
        // luft-only classification) counts one row per human. Rows are
        // fresh objects per flattenRows call, so rewriting personId
        // here mutates no shared year data. Before the resolver lands
        // (a modal opened from the URL during initial load), rows pass
        // through raw — the modal fetches per-id against raw rows and
        // unions there, so both paths yield the same entries.
        var aliasResolver = null;
        function flattenCanonicalRows(yearData) {
            var rows = StandplassStevnerPage.flattenRows(yearData);
            if (aliasResolver) {
                rows.forEach(function (r) {
                    if (r.personId) {
                        r.personId = aliasResolver.canonicalOf(r.personId);
                    }
                });
            }
            return rows;
        }

        // organizedCompRow reads raw comp rows (a different vocabulary
        // than flattenRows), so its comps get a canonicalized copy —
        // full key copy, results' personIds mapped, shared data
        // untouched.
        function canonicalComp(comp) {
            if (!aliasResolver || !comp || !comp.results) { return comp; }
            var copy = {};
            Object.keys(comp).forEach(function (k) { copy[k] = comp[k]; });
            copy.results = comp.results.map(function (r) {
                if (!r || !r.personId) { return r; }
                var rowCopy = {};
                Object.keys(r).forEach(function (k) { rowCopy[k] = r[k]; });
                rowCopy.personId = aliasResolver.canonicalOf(r.personId);
                return rowCopy;
            });
            return copy;
        }

        function ageRowsByYear(base, scopeClub) {
            var out = [];
            for (var y = FIRST_YEAR; y <= CURRENT_YEAR; y++) {
                var key = base + '|' + y;
                if (!yearData[key]) { continue; }
                var rows = flattenCanonicalRows(yearData[key]);
                if (scopeClub) {
                    rows = rows.filter(function (r) {
                        return r.club && StandplassStevnerPage.normalizeClub(r.club) === StandplassStevnerPage.normalizeClub(scopeClub);
                    });
                }
                out.push({ year: y, rows: rows });
            }
            return out;
        }

        // Id-sets for computeAgeSeries's birthyear fallback: the age
        // walk's rows are canonicalized (a merged account collapses to
        // one id), but the birthyears files key on whatever id the
        // scraped rows carried — a person's birthyear can sit under an
        // old id. Built from the same resolver the row canonicalization
        // uses; own id wins, siblings are the fallback (see
        // computeAgeSeries). Per scope, inside the memoized walk.
        function aliasIdSetsFor(rowsByYear) {
            var sets = {};
            (rowsByYear || []).forEach(function (ye) {
                (ye.rows || []).forEach(function (r) {
                    var pid = r.personId;
                    if (!pid || sets[pid]) { return; }
                    sets[pid] = aliasResolver ? aliasResolver.resolve(pid).ids : [pid];
                });
            });
            return sets;
        }

        // The age-series walk flattens both families (~225k rows) — it is
        // memoized per scope (national / per club) so it runs once, never
        // on toggle clicks or filter changes.
        var getAgeSeriesData = createAgeSeriesCache(function (scopeClub) {
            var out = {};
            ['felt', 'bane'].forEach(function (fam) {
                var rowsByYear = ageRowsByYear('/data/' + fam, scopeClub);
                var perYear = computeAgeSeries(
                    rowsByYear,
                    luftOnlyMaps[fam] || {},
                    birthyears[fam] || {},
                    aliasIdSetsFor(rowsByYear));
                out[fam] = {
                    avg: perYear.map(function (s) { return { year: s.year, value: s.avg }; }),
                    median: perYear.map(function (s) { return { year: s.year, value: s.median }; })
                };
            });
            return out;
        });

        function ageChartSeries(scopeClub) {
            // After the avg/median split: two single-metric charts, one
            // series per family — solid lines, family colors.
            var data = getAgeSeriesData(scopeClub);
            return {
                avg: [
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: data.felt.avg },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: data.bane.avg }
                ],
                median: [
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: data.felt.median },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: data.bane.median }
                ]
            };
        }

        // The charts react to the alle/felt/bane program filter like every
        // other section on the page: 'alle' shows both family series.
        function visibleSeries(series) {
            return seriesForProgram(series, activeProgram);
        }
        var activeYear = isNaN(yearParam) ? CURRENT_YEAR : yearParam;

        var fetcher = StandplassData.createFetcher(window.fetch.bind(window));
        var FW = StandplassFilterWidgets;

        // yearData cache: { "felt|2025": yearData, "bane|2025": yearData, ... }
        var yearData = {};
        // stats cache: { "alle|2025": statsObj, "felt|2025": statsObj, ... }
        var statsCache = {};
        // allClubNames accumulated across all loaded years
        var allClubNames = {};
        var dataLoaded = false;
        var top3State = { mode: 'top3', hidden: {} };
        var top3Rows = [];
        var top3Club = '';
        // Live wire handle for the top-3 card's picker + sort wiring; the
        // dropdown's outside-click listener outlives its DOM, so this must
        // be destroyed before every replacement of the section.
        var top3Wire = null;
        // Toplist interactivity state (session-only, survives filter
        // changes): sort per toplist id, column-visibility per toplist id,
        // and the column spec + designated default sort each toplist last
        // rendered with (rebuilt every renderToplists, consumed by wiring).
        var toplistSort = {};
        var toplistHidden = {};
        var toplistSpecs = {};
        // The live state object per toplist table — drilldownState's
        // pattern: wirePicker captures the state OBJECT at wire time
        // and reads it on every interaction (checkbox states, the
        // onToggle merge base), so the column-toggle path must refresh
        // its properties in place, never hand wiring a fresh snapshot
        // (an open panel would toggle against stale values).
        var toplistLiveStates = {};
        // Destroy handles for the toplist pickers' initial wirings — the
        // sort listener dies with the innerHTML replacement, but the
        // picker's document-level outside-click listener does not (the
        // top3Wire/drilldownWires rule). The surgical re-wire path
        // tracks nothing: its only listener dies with the table element.
        var toplistWires = {};
        // Drilldown table interactivity (session-only): sort and
        // column-picker choices per table id plus the spec each table
        // last rendered with (rebuilt every renderDrilldown, consumed by
        // wiring). drilldownWires holds the live wireTable handles —
        // their pickers attach listeners beyond the table DOM (the
        // dropdown's outside-click), so full re-renders must destroy
        // them. Reset when the club changes, kept across year/program
        // re-renders — same policy as top3State.
        var drilldownSort = {};
        var drilldownHidden = {};
        var drilldownWires = {};
        var drilldownSpecs = {};
        // The live state object per drilldown table. wirePicker captures
        // the state OBJECT at wire time and reads it on every
        // interaction (checkbox states, the onToggle merge base), so
        // handlers must keep it current — drilldownState() refreshes
        // this object's properties in place rather than building a
        // fresh snapshot (top3State's pattern; a fresh object would
        // leave an open panel toggling against stale values).
        var drilldownLiveStates = {};
        // Viewport tier for the drilldown split columns
        // (DRILLDOWN_SPLIT_TIER): computed at first drilldown render,
        // then kept current by one page-owned matchMedia listener — the
        // norgesfelt/terminliste pattern (wireTable's tier support is
        // opt-in via handlers, unused here).
        var drilldownWidthTier = null;
        var drilldownTierWired = false;
        // Chart details table ("Vis data som tabell"): sort state + the
        // spec the section last rendered with. Survives the metric
        // toggle's section re-renders; reset only with the club (below).
        var chartSort = null;
        var chartSpec = null;

        var filtersEl = id('-filters');
        var contentEl = id('-content');
        var statusEl = id('-status');
        var titleEl = id('-title');
        var leadEl = id('-lead');
        // The drilldown's tab shell lives here — a fixed home between
        // the title/lead block and the filter bar, so switching tabs
        // (which toggles the filter bar) never moves it. renderDrilldown
        // fills/unhides it; renderToplists (and the not-found fallback
        // through it) clears/hides it. The element itself is never
        // replaced, so the delegated tab-click listener on it survives
        // every re-render.
        var tabsEl = id('-tabs');

        // ── Modals ─────────────────────────────────────────────────────
        // Competition detail: the shared dialog host (same one stevner
        // and terminliste use). Person: the shared controller — its
        // entries come from the year files of the ACTIVE program (alle
        // spans both), so a shooter's modal matches the drilldown's own
        // scope. Both open via delegated clicks on contentEl, which is
        // never itself replaced (only its innerHTML), so the wiring
        // survives every drilldown re-render.
        var compModalHost = StandplassCompModal.createDialogHost({ idPrefix: config.idPrefix, root: root });
        // The page's default person chart, read LIVE: the program filter
        // can switch after init, and each table's person buttons reset
        // the modal to its own default on every open (top-3 → Plassering,
        // everything else → this).
        function personDefaultMetric() {
            return activeProgram === 'bane' ? 'score' : 'rankingScore';
        }
        var personModal = StandplassPersonModalController.create({
            idPrefix: config.idPrefix,
            root: root,
            urlState: urlState,
            fetchEntriesForYear: function (personId, year) {
                var bases = activeProgram === 'alle' ? ['/data/felt', '/data/bane']
                    : activeProgram === 'felt' ? ['/data/felt'] : ['/data/bane'];
                return Promise.all(bases.map(function (base) {
                    return fetcher.fetchYear(base, year).then(function (yd) {
                        return flattenCanonicalRows(yd);
                    });
                })).then(function (rowSets) {
                    var rows = [];
                    rowSets.forEach(function (set) { rows = rows.concat(set); });
                    return rows.filter(function (r) { return r.personId === personId; }).map(function (r) {
                        return { personId: r.personId, date: r.date, discipline: r.discipline, class: r.class, competitionType: r.competitionType, club: r.club,
                            competition: r.competition, position: r.position, score: r.score, rankingScore: r.rankingScore, name: r.name };
                    });
                });
            },
            defaultYear: activeYear,
            firstYear: FIRST_YEAR,
            currentYear: CURRENT_YEAR,
            initialMetric: personDefaultMetric()
        });
        contentEl.addEventListener('click', function (e) {
            var compBtn = e.target.closest('.stevner-comp-btn');
            if (compBtn) {
                compModalHost.open(compBtn.dataset.compId, compBtn.textContent);
                return;
            }
            var personBtn = e.target.closest('.stevner-person-btn');
            if (personBtn) {
                personModal.open(personBtn, {
                    personId: personBtn.dataset.personId,
                    personName: personBtn.dataset.personName,
                    initialDisc: personBtn.dataset.discipline || null,
                    // Each table resets the modal to its own chart on
                    // every open: the top-3 buttons carry data-metric
                    // ("position" — that table counts placements), every
                    // other person button on this page opens the page
                    // default. No stickiness between opens.
                    metric: personBtn.dataset.metric || personDefaultMetric()
                });
            }
        });
        personModal.openFromUrl();

        function setUrlParam(key, value) {
            var qs = new URLSearchParams(urlState.getSearch());
            if (value) { qs.set(key, value); } else { qs.delete(key); }
            urlState.setSearch('?' + qs.toString());
        }

        function clubHref(clubName) {
            var qs = new URLSearchParams(urlState.getSearch());
            qs.set('klubb', clubName);
            return '?' + qs.toString();
        }

        // ── Filter UI ──────────────────────────────────────────────────

        function buildFilters() {
            filtersEl.innerHTML = '<div class="ranking-filters">'
                + '<div class="filter-group">'
                + '<label for="' + config.idPrefix + '-year">År</label>'
                + '<select id="' + config.idPrefix + '-year"></select>'
                + '</div>'
                + '<div class="program-toggle" role="group" aria-label="Program">'
                + '<button type="button" class="program-btn' + (activeProgram === 'alle' ? ' program-btn--active' : '') + '" data-program="alle" aria-pressed="' + (activeProgram === 'alle') + '">Alle</button>'
                + '<button type="button" class="program-btn' + (activeProgram === 'felt' ? ' program-btn--active' : '') + '" data-program="felt" aria-pressed="' + (activeProgram === 'felt') + '">Felt</button>'
                + '<button type="button" class="program-btn' + (activeProgram === 'bane' ? ' program-btn--active' : '') + '" data-program="bane" aria-pressed="' + (activeProgram === 'bane') + '">Bane</button>'
                + '</div>'
                + '<div class="filter-group">'
                + '<label for="' + config.idPrefix + '-rows">Rader</label>'
                + '<select id="' + config.idPrefix + '-rows">'
                + '<option value="15">15</option>'
                + '<option value="30">30</option>'
                + '<option value="50">50</option>'
                + '<option value="all">Alle</option>'
                + '</select>'
                + '</div>'
                + '<div class="filter-group" id="' + config.idPrefix + '-club-search-group">'
                + '<label for="' + config.idPrefix + '-club-input">Søk klubb</label>'
                + '<div class="autocomplete-wrap" id="' + config.idPrefix + '-club-wrap">'
                + '<input type="text" id="' + config.idPrefix + '-club-input" class="filter-input" autocomplete="off"'
                + ' aria-autocomplete="list" aria-controls="' + config.idPrefix + '-club-list" aria-expanded="false"'
                + ' placeholder="Søk klubb…">'
                + '<button type="button" class="combo-clear" id="' + config.idPrefix + '-club-clear" aria-label="Fjern">×</button>'
                + '<ul class="autocomplete-list" id="' + config.idPrefix + '-club-list" role="listbox" aria-label="Klubber" hidden></ul>'
                + '</div></div>'
                + '</div>';

            // Year select
            var yearEl = id('-year');
            for (var y = CURRENT_YEAR; y >= FIRST_YEAR; y--) {
                var opt = document.createElement('option');
                opt.value = y;
                opt.textContent = y;
                yearEl.appendChild(opt);
            }
            yearEl.value = String(activeYear);
            yearEl.addEventListener('change', function () {
                activeYear = parseInt(yearEl.value, 10);
                setUrlParam('year', activeYear === CURRENT_YEAR ? null : String(activeYear));
                render();
            });

            // Program toggle
            var toggleEl = filtersEl.querySelector('.program-toggle');
            toggleEl.addEventListener('click', function (e) {
                var btn = e.target.closest('button[data-program]');
                if (!btn) { return; }
                activeProgram = btn.getAttribute('data-program');
                Array.prototype.forEach.call(toggleEl.querySelectorAll('button'), function (b) {
                    var isActive = b === btn;
                    b.classList.toggle('program-btn--active', isActive);
                    b.setAttribute('aria-pressed', String(isActive));
                });
                setUrlParam('program', activeProgram === 'alle' ? null : activeProgram);
                render();
            });

            // "Rader" — how many rows each table card shows before it
            // scrolls. Cosmetic view preference, never a URL param and
            // never persisted (owner ruling 2026-11-19) — the page
            // always opens at its markup default. Shared helper: every
            // contained-table page wires the same select shape.
            StandplassFilterWidgets.wireRowsSelect({
                select: id('-rows'),
                contentEl: contentEl
            });

            // Club search (only visible in toplist view)
            var clubInput = id('-club-input');
            var clubList = id('-club-list');
            var clubClear = id('-club-clear');
            FW.makeComboHandlers({
                input: clubInput, list: clubList, clear: clubClear,
                getItems: function (query) {
                    var q = (query || '').trim().toLowerCase();
                    return Object.keys(allClubNames)
                        .sort(function (a, b) { return a.localeCompare(b, 'no'); })
                        .filter(function (c) { return !q || c.toLowerCase().indexOf(q) !== -1; })
                        .slice(0, 50)
                        .map(function (c) { return { id: c, name: c }; });
                },
                restoreOnBlur: function () { return ''; },
                onSelect: function (clubId) {
                    var qs = new URLSearchParams(urlState.getSearch());
                    qs.set('klubb', clubId);
                    window.location.href = '?' + qs.toString();
                },
                onClear: function () { clubInput.value = ''; }
            });
        }

        // ── Data loading ───────────────────────────────────────────────

        function loadDataBasesForYear(year) {
            var bases = activeProgram === 'alle' ? ['/data/felt', '/data/bane']
                : activeProgram === 'felt' ? ['/data/felt'] : ['/data/bane'];
            return Promise.all(bases.map(function (base) {
                var key = base + '|' + year;
                if (yearData[key]) { return Promise.resolve(yearData[key]); }
                return fetcher.fetchYear(base, year).then(function (data) {
                    yearData[key] = data;
                    return data;
                });
            }));
        }

        function loadAllYears() {
            var promises = [];
            for (var y = FIRST_YEAR; y <= CURRENT_YEAR; y++) {
                ['/data/felt', '/data/bane'].forEach(function (base) {
                    var key = base + '|' + y;
                    if (!yearData[key]) {
                        promises.push(fetcher.fetchYear(base, y).then(function (data) {
                            yearData[key] = data;
                            return data;
                        }));
                    }
                });
            }
            return Promise.all(promises);
        }

        function getRowsForYear(year, program) {
            program = program || activeProgram;
            var bases = program === 'alle' ? ['/data/felt', '/data/bane']
                : program === 'felt' ? ['/data/felt'] : ['/data/bane'];
            var rows = [];
            bases.forEach(function (base) {
                var key = base + '|' + year;
                if (yearData[key]) {
                    rows = rows.concat(flattenCanonicalRows(yearData[key]));
                }
            });
            return rows;
        }

        function getStatsForYear(year, program) {
            program = program || activeProgram;
            var cacheKey = program + '|' + year;
            if (statsCache[cacheKey]) { return statsCache[cacheKey]; }
            var rows = getRowsForYear(year, program);
            // The organizer index is built once per cache entry — the
            // toplists' split columns come straight from the cached
            // stats, so a sort's full re-render never re-walks the data.
            var stats = computeClubStats(rows, buildCompOrganizerIndex(yearData, year, program));
            statsCache[cacheKey] = stats;
            return stats;
        }

        // ── Toplist rendering ──────────────────────────────────────────

        // Club-row toplist on the generic table-card builder. The
        // stable metric key (not the displayed title) drives data lookup
        // and the value column — titles stay freely editable without
        // breaking rendering (the old title-string dispatch was one
        // rename away from silently rendering one toplist's data under
        // another's header).
        function toplistCard(id, title, ranked, valueKey, valueLabel, ariaLabel, extraColumns, valueFormat, valueCell) {
            extraColumns = extraColumns || [];
            // Flattened rows: rank is each club's placement in the page
            // order, data-backed so # travels with the row under sorting
            // instead of renumbering (a Klubb sort must not relabel the
            // ranks). The value column reads the metric key directly.
            var rows = ranked.map(function (entry, i) {
                var r = { club: entry.club, rank: i + 1 };
                extraColumns.forEach(function (col) { r[col.key] = entry[col.key]; });
                r[valueKey] = entry[valueKey];
                return r;
            });
            // extraColumns sit between Klubb and the value column — the
            // drilldown's splits-before-total order — so every toplist
            // keeps its ranking value at the right edge. format is
            // display only; sorting reads the raw row value.
            var columns = [
                { key: 'rank', label: '#', align: 'center' },
                { key: 'club', label: 'Klubb', sortable: true, defaultDir: 'asc', raw: true,
                    cell: function (entry) { return '<a href="' + esc(clubHref(entry.club)) + '">' + esc(entry.club) + '</a>'; } }
            ].concat(extraColumns.map(function (col) {
                // extraColumns sit between Klubb and the value column — the
                // drilldown's splits-before-total order — so every toplist
                // keeps its ranking value at the right edge. format (e.g.
                // plain numbers) is display only and gets escaped; a cell
                // (e.g. deltaCellHtml's colored signed values) is raw HTML;
                // sorting always reads the raw row value either way.
                var spec = { key: col.key, label: col.label, align: 'right', sortable: true, defaultDir: 'desc' };
                if (col.cell) { spec.raw = true; spec.cell = col.cell; }
                else { spec.format = col.format; }
                return spec;
            })).concat([
                (function () {
                    var spec = { key: valueKey, label: valueLabel, align: 'right', sortable: true, defaultDir: 'desc' };
                    if (valueCell) { spec.raw = true; spec.cell = valueCell; }
                    else { spec.format = valueFormat; }
                    return spec;
                })()
            ]);
            var aria = ariaLabel || (title + ' ' + activeYear);
            // The spec carries rows + ariaLabel too: the column-toggle
            // path re-renders the card's table surgically from this
            // spec (rerenderToplistTable), which needs the same inputs
            // renderTable got here.
            toplistSpecs[id] = {
                columns: columns,
                rows: rows,
                ariaLabel: aria,
                defaultSort: { key: valueKey, dir: 'desc' },
                picker: { buttonLabel: 'Kolonner', toolbar: false }
            };
            return buildTableCard({
                title: title,
                rows: rows,
                picker: true,
                tableHtml: StandplassDataTable.renderTable(id, toplistSpecs[id], toplistState(id)),
                cardClass: 'club-stats-toplist'
            });
        }

        // Overview charts: one chart behind the metric switcher — the
        // series and title follow the page's program filter ('alle'
        // shows both programs). Defined at init level so the toggle's
        // click handler can re-render just this section.
        function renderOverviewChartSection() {
            var feltShooters = [], feltStarts = [], baneShooters = [], baneStarts = [];
            for (var oy = FIRST_YEAR; oy <= CURRENT_YEAR; oy++) {
                var ofs = getStatsForYear(oy, 'felt');
                var obs = getStatsForYear(oy, 'bane');
                var fsCount = 0, fsStarts = 0, bsCount = 0, bsStarts = 0;
                Object.keys(ofs).forEach(function (c) { fsCount += ofs[c].uniqueShooters; fsStarts += ofs[c].totalStarts; });
                Object.keys(obs).forEach(function (c) { bsCount += obs[c].uniqueShooters; bsStarts += obs[c].totalStarts; });
                if (Object.keys(ofs).length) {
                    feltShooters.push({ year: oy, value: fsCount });
                    feltStarts.push({ year: oy, value: fsStarts });
                }
                if (Object.keys(obs).length) {
                    baneShooters.push({ year: oy, value: bsCount });
                    baneStarts.push({ year: oy, value: bsStarts });
                }
            }
            if (feltShooters.length < 2 && baneShooters.length < 2) { return ''; }
            var chart;
            if (activeMetric === 'avgAge' || activeMetric === 'medianAge') {
                var ageSeries = activeMetric === 'avgAge' ? ageChartSeries(null).avg : ageChartSeries(null).median;
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries(ageSeries),
                    { title: 'Alder per år: ' + (activeMetric === 'avgAge' ? 'gjennomsnitt' : 'median') + ', ' + chartProgramLabel(activeProgram), yClamp: true, valueFormat: formatAgeValue })
                    + '<p class="club-stats-note">Skyttere uten kjent fødselsår er ikke med i beregningen.</p>';
            } else if (activeMetric === 'starts') {
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries([
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: feltStarts },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: baneStarts }]),
                    { title: 'Totalt antall starter per år: ' + chartProgramLabel(activeProgram) });
            } else {
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries([
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: feltShooters },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: baneShooters }]),
                    { title: 'Totalt antall skyttere per år: ' + chartProgramLabel(activeProgram) });
            }
            return '<section class="ranking-card club-stats-section club-stats-overview" data-club-chart-section>'
                + '<div class="ranking-card-header"><h2 class="ranking-card-title">Aktivitet i hele Norge</h2></div>'
                + '<div class="club-stats-chart-toggle">' + renderMetricToggleHtml(activeMetric) + '</div>'
                + chart
                + '</section>';
        }

        // Drilldown charts: same metric switcher, per club. Series are
        // computed per call (getStatsForYear caches underneath), so the
        // toggle's click handler can re-render just this section.
        function renderDrilldownChartSection(resolved) {
            var feltShooters = [], feltStarts = [], baneShooters = [], baneStarts = [];
            for (var y = FIRST_YEAR; y <= CURRENT_YEAR; y++) {
                var fStats = getStatsForYear(y, 'felt');
                var bStats = getStatsForYear(y, 'bane');
                if (fStats[resolved]) {
                    feltShooters.push({ year: y, value: fStats[resolved].uniqueShooters });
                    feltStarts.push({ year: y, value: fStats[resolved].totalStarts });
                }
                if (bStats[resolved]) {
                    baneShooters.push({ year: y, value: bStats[resolved].uniqueShooters });
                    baneStarts.push({ year: y, value: bStats[resolved].totalStarts });
                }
            }
            if (feltShooters.length < 2 && baneShooters.length < 2) { return ''; }
            var chart;
            if (activeMetric === 'avgAge' || activeMetric === 'medianAge') {
                var ageSeries = activeMetric === 'avgAge' ? ageChartSeries(resolved).avg : ageChartSeries(resolved).median;
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries(ageSeries),
                    { title: 'Alder per år: ' + (activeMetric === 'avgAge' ? 'gjennomsnitt' : 'median') + ', ' + chartProgramLabel(activeProgram), yClamp: true, valueFormat: formatAgeValue })
                    + '<p class="club-stats-note">Skyttere uten kjent fødselsår er ikke med i beregningen.</p>';
            } else if (activeMetric === 'starts') {
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries([
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: feltStarts },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: baneStarts }]),
                    { title: 'Starter per år: ' + chartProgramLabel(activeProgram) });
            } else {
                chart = StandplassChart.renderMultiSeriesChart(visibleSeries([
                    { label: 'Felt', branch: 'felt', color: 'var(--brand-accent)', points: feltShooters },
                    { label: 'Bane', branch: 'bane', color: 'var(--chart-blue)', points: baneShooters }]),
                    { title: 'Unike skyttere per år: ' + chartProgramLabel(activeProgram) });
            }

            // Details table follows the active metric (shared base; the
            // spec is registered for wiring — sort state survives the
            // metric toggle's section re-render).
            var feltPoints, banePoints;
            if (activeMetric === 'avgAge' || activeMetric === 'medianAge') {
                var ageData = getAgeSeriesData(resolved);
                feltPoints = activeMetric === 'avgAge' ? ageData.felt.avg : ageData.felt.median;
                banePoints = activeMetric === 'avgAge' ? ageData.bane.avg : ageData.bane.median;
            } else if (activeMetric === 'starts') {
                feltPoints = feltStarts;
                banePoints = baneStarts;
            } else {
                feltPoints = feltShooters;
                banePoints = baneShooters;
            }
            chartSpec = chartTableSpec(activeMetric, feltPoints, banePoints);

            return '<section class="ranking-card club-stats-section" data-club-chart-section>'
                + '<div class="ranking-card-header"><h2 class="ranking-card-title">Aktivitet over tid</h2></div>'
                + '<div class="club-stats-chart-toggle">' + renderMetricToggleHtml(activeMetric) + '</div>'
                + chart
                + '<details><summary>Vis data som tabell</summary><div class="club-stats-list-scroll">'
                + StandplassDataTable.renderTable('chart-data', chartSpec, chartTableState())
                + '</div></details></section>';
        }

        function renderToplists() {
            resolvedClub = null;
            // Leaving the drilldown: the top-3 wire (if any) dies with its
            // DOM except the picker's outside-click listener — destroy it.
            if (top3Wire) { top3Wire.destroy(); top3Wire = null; }
            destroyWires(drilldownWires);
            destroyWires(toplistWires);
            titleEl.textContent = 'Klubbstatistikk';
            leadEl.innerHTML = 'Topplister og statistikk for skytteklubber. '
                + 'Data fra skyting.no – kun pistol og revolver (feltskyting og baneskyting).';
            id('-club-search-group').style.display = '';
            // The drilldown's Sammendrag tab hides the filter bar
            // (Detaljert-only controls); every path back to the
            // toplists — the not-found fallback — must restore it.
            filtersEl.style.display = '';
            // Leaving the drilldown also empties and hides the tab
            // shell's fixed home (the same not-found-fallback rule).
            tabsEl.innerHTML = '';
            tabsEl.hidden = true;

            var stats = getStatsForYear(activeYear, activeProgram);
            var prevYear = activeYear - 1;
            var prevStats = getStatsForYear(prevYear, activeProgram);
            // No previous-year data (the first data year) means no
            // Endring column at all.
            var hasPrevStats = !!(prevStats && Object.keys(prevStats).length);

            var byShooters = rankClubs(stats, 'uniqueShooters', { minShooters: 0, minStarts: 0 });
            if (hasPrevStats) {
                byShooters.forEach(function (e) {
                    var prev = prevStats[e.club];
                    // A club absent from the previous year changed by its
                    // full count (all its shooters are new); the Endring
                    // column just reports the arithmetic — it does not
                    // filter such clubs out for ranking fairness.
                    e.shooterDelta = e.uniqueShooters - (prev ? prev.uniqueShooters : 0);
                });
            }
            var byStarts = rankClubs(stats, 'totalStarts', { minShooters: 0, minStarts: 0 });
            var byCompetitions = rankClubs(stats, 'competitionsAttended', { minShooters: 0, minStarts: 0 });
            var byTopThree = rankClubs(stats, 'topThree', { minShooters: 0, minStarts: 0 });

            // Mesterskap gold card (owner ruling 2026-11-29: gold only).
            // Replaces the obsolete størst-økning card — the Endring
            // column carries that story now, without the old card's
            // small-club guard. Follows the page's year + program
            // filters like every other card; no threshold — every club
            // with a gold shows.
            var goldBranches = activeProgram === 'alle'
                ? ['felt', 'bane'] : [activeProgram];
            var goldIndexes = mestereIndexes.filter(function (e) {
                return e.year === activeYear
                    && goldBranches.indexOf(e.branch) >= 0;
            }).map(function (e) { return e.index; });
            var goldRows = StandplassMestereData.goldRowsByClub(goldIndexes);
            // Empty gold card: a total-scope load failure (the whole
            // activeYear × goldBranches set failed to fetch) renders the
            // person modal's load-failure wording — only an honest
            // zero-gold scope claims no golds.
            var mesterskapHtml = goldRows.length
                ? toplistCard('toplist-mesterskap', 'Flest mesterskapsgull (individuelt + lag)',
                    goldRows, 'total', 'Gull', 'Flest mesterskapsgull, individuelt + lag, per klubb',
                    [{ key: 'km', label: 'km' }, { key: 'dm', label: 'dm' },
                     { key: 'nm', label: 'nm' }])
                : '<section class="ranking-card club-stats-section">'
                    + '<div class="ranking-card-header">'
                    + '<h2 class="ranking-card-title">Flest mesterskapsgull (individuelt + lag)</h2>'
                    + '</div>'
                    + '<p class="ranking-status-msg">' + (allFetchesFailed(mestereFailed, activeYear, goldBranches)
                        ? 'Kunne ikke laste mesterskapsdata.'
                        : 'Ingen mesterskapsgull i ' + activeYear + ' for ' + activeProgram + '.')
                    + '</p>'
                    + '</section>';

            // Flest stevner arrangert (competition-level organizationName)
            var organizerCounts = {};
            Object.keys(yearData).forEach(function (key) {
                if (key.indexOf('|' + activeYear) === -1) { return; }
                var base = key.split('|')[0];
                if (activeProgram === 'felt' && base !== '/data/felt') { return; }
                if (activeProgram === 'bane' && base !== '/data/bane') { return; }
                var comps = yearData[key].competitions || [];
                comps.forEach(function (comp) {
                    var org = comp.organizationName;
                    if (!org || EXCLUDED_ORGANIZERS.indexOf(org) >= 0) { return; }
                    organizerCounts[org] = (organizerCounts[org] || 0) + 1;
                });
            });
            var rankedOrganizers = Object.keys(organizerCounts)
                .map(function (name) { return { club: name, delta: organizerCounts[name] }; })
                .sort(function (a, b) { return b.delta - a.delta; });
            var organizerHtml = rankedOrganizers.length
                ? toplistCard('toplist-arranged', 'Flest stevner arrangert', rankedOrganizers, 'delta', 'Stevner')
                : '';

            var yearNote = activeYear === CURRENT_YEAR
                ? '<p class="club-stats-note">' + activeYear + ': foreløpig, oppdateres jevnlig.</p>'
                : '';

            // Summary cards: true national totals for the selected
            // year/program. Placeholder rows (score-0 DNS/DNF) are
            // not activity — skipped so the cards agree with the
            // artifacts' semantics.
            var allRows = getRowsForYear(activeYear, activeProgram);
            var nationalShooters = {};
            var nationalComps = {};
            var nationalClubs = {};
            var nationalStarts = 0;
            allRows.forEach(function (r) {
                if (isPlaceholderResultRow(r)) { return; }
                nationalStarts++;
                if (r.personId) { nationalShooters[r.personId] = true; }
                if (r.competitionId) { nationalComps[r.competitionId] = true; }
                if (r.club) { nationalClubs[r.club] = true; }
            });
            var summaryHtml = '<div class="club-stats-summary">'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + Object.keys(nationalShooters).length + '</span><span class="club-stats-summary-label">Unike skyttere</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + nationalStarts + '</span><span class="club-stats-summary-label">Starter</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + Object.keys(nationalComps).length + '</span><span class="club-stats-summary-label">Stevner</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + Object.keys(nationalClubs).length + '</span><span class="club-stats-summary-label">Aktive klubber</span></div>'
                + '</div>';

            // Overview charts: one chart behind the metric switcher —
            // the series and title follow the page's program filter
            // ('alle' shows both programs).
            var overviewHtml = renderOverviewChartSection();

            contentEl.innerHTML = summaryHtml + overviewHtml
                + '<div class="club-stats-grid">'
                + toplistCard('toplist-shooters', 'Flest aktive skyttere', byShooters, 'uniqueShooters', 'Skyttere', null,
                    hasPrevStats ? [{ key: 'shooterDelta', label: 'Endring',
                        cell: function (entry) { return StandplassRankingBand.deltaCellHtml(entry.shooterDelta); } }] : null)
                + toplistCard('toplist-starts', 'Flest starter', byStarts, 'totalStarts', 'Starter', null,
                    [{ key: 'clubStarts', label: 'Klubbstarter' }, { key: 'otherStarts', label: 'Andre starter' }])
                + toplistCard('toplist-attended', 'Flest stevnedeltakelser', byCompetitions, 'competitionsAttended', 'Stevner', null,
                    [{ key: 'clubStevner', label: 'Klubbstevner' }, { key: 'otherStevner', label: 'Andre stevner' }])
                + toplistCard('toplist-top3', 'Flest topp-3 plasseringer', byTopThree, 'topThree', 'Plasseringer')
                + mesterskapHtml
                + organizerHtml
                + '</div>'
                + yearNote
                + '<p class="club-stats-note">Aktiv skytter = minst én registrert start i perioden. '
                + 'Klubbtilhørighet er fra stevne-registrering, ikke bekreftet medlemskap.</p>';
            wireToplists();
        }

        function toplistState(tid) {
            var s = toplistLiveStates[tid];
            if (!s) {
                s = toplistLiveStates[tid] = { sort: null, hidden: {}, runtimeHidden: [], widthTier: null };
            }
            s.sort = toplistSort[tid] || null;
            s.hidden = toplistHidden[tid] || {};
            s.runtimeHidden = [];
            s.widthTier = null;
            return s;
        }

        function rerenderToplistTable(tid) {
            // Surgical: replace only the toggled card's table element
            // with a BARE table (columns/rows/ariaLabel/defaultSort
            // only — no picker, no wrapClass) — re-wrapping would nest
            // scroll regions (rung-1 lesson) and re-emitting a toolbar
            // would duplicate the card header's Kolonner button. The
            // reduced re-wire leaves the header button's live wiring
            // (and an open dropdown panel) untouched — the drilldown's
            // rerenderDrilldownTable pattern; the panel stays correct
            // because toplistState() refreshes the state object that
            // wiring captured.
            var tableEl = contentEl.querySelector('table[data-dt-id="' + tid + '"]');
            if (!tableEl || !toplistSpecs[tid]) { return; }
            var spec = toplistSpecs[tid];
            tableEl.outerHTML = StandplassDataTable.renderTable(tid, {
                columns: spec.columns,
                rows: spec.rows,
                ariaLabel: spec.ariaLabel,
                defaultSort: spec.defaultSort
            }, toplistState(tid));
            wireToplistTable(tid, false);
        }

        function wireToplistTable(tid, initialWire) {
            var tableEl = contentEl.querySelector('table[data-dt-id="' + tid + '"]');
            if (!tableEl || !toplistSpecs[tid]) { return; }
            var spec = toplistSpecs[tid];
            // The reduced re-wire carries only what the sort path reads
            // (columns for defaultDir, defaultSort for flip state) — no
            // picker, so the header button's existing wiring stays
            // untouched (wireDrilldownTable's rule).
            var wireSpec = initialWire ? spec : { columns: spec.columns, defaultSort: spec.defaultSort };
            var root = tableEl.closest('.ranking-card') || contentEl;
            // An initial wire replaces any previous one's document-level
            // outside-click listener (the drilldown rule); the surgical
            // re-wire's only listener sits on the table element it
            // replaces, so it tracks nothing.
            if (initialWire && toplistWires[tid]) {
                toplistWires[tid].destroy();
                delete toplistWires[tid];
            }
            var wire = StandplassDataTable.wireTable(root, tid, wireSpec, {
                onSortChange: function (sort) {
                    toplistSort[tid] = sort;
                    renderToplists();
                    // Same focus-restoration convention as the top-3
                    // mode buttons: the clicked button was destroyed
                    // with the re-render.
                    var btn = contentEl.querySelector('table[data-dt-id="' + tid + '"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (btn) { btn.focus(); }
                },
                onColumnsChange: function (hidden) {
                    toplistHidden[tid] = hidden;
                    rerenderToplistTable(tid);
                }
            }, toplistState(tid));
            if (initialWire) { toplistWires[tid] = wire; }
        }

        function wireToplists() {
            // Wire each rendered toplist for sorting + the column picker.
            // The sort listener dies with the innerHTML replacement; the
            // picker's document-level outside-click listener does not, so
            // renderToplists destroys the tracked handles at its head (no
            // matchMedia tiers on toplists). Root is each table's
            // own card — the drilldown rule: with several pickered
            // cards under contentEl, only the card scope keeps each
            // table on its own Kolonner button.
            Object.keys(toplistSpecs).forEach(function (tid) {
                if (!contentEl.querySelector('table[data-dt-id="' + tid + '"]')) { return; }
                wireToplistTable(tid, true);
            });
        }

        // ── Drilldown rendering ────────────────────────────────────────

        // The drilldown's tab shell — the person modal's exact
        // pattern (personModalTabsMarkup): a labeled role="group" of
        // program-toggle pills, the active state carried by
        // aria-pressed plus the active class, panels toggled via
        // hidden, focus moves to the newly selected tab on switch.
        function renderDrilldownTabsHtml() {
            return '<div class="program-toggle club-stats-tabs" role="group" aria-label="Visning">'
                + '<button type="button" class="program-btn club-stats-tab-btn'
                + (activeTab === 'sammendrag' ? ' program-btn--active' : '')
                + '" data-tab="sammendrag" aria-pressed="' + (activeTab === 'sammendrag') + '">Sammendrag</button>'
                + '<button type="button" class="program-btn club-stats-tab-btn'
                + (activeTab === 'detaljert' ? ' program-btn--active' : '')
                + '" data-tab="detaljert" aria-pressed="' + (activeTab === 'detaljert') + '">Detaljert</button>'
                + '</div>';
        }

        // The Sammendrag panel's muted fallback — a failed fetch or an
        // absent artifact key. The tab still works; Detaljert is
        // unaffected.
        function clubSummaryUnavailableHtml() {
            return '<p class="ranking-status-msg">Sammendrag er ikke tilgjengelig ennå</p>';
        }

        // Sammendrag panel mount: fetchClubSummaryArtifact is the
        // module-level cached fetch (one fetch per page load), the
        // club resolves by EXACT artifact key (this resolved,
        // data-derived name — the artifact keys are the data's own
        // club strings), and the panel mounts the summary markup
        // as-is: its chart renders inline via StandplassChart, so
        // mounting the markup is all this does. A re-render while the
        // fetch is in flight leaves this captured panelEl detached —
        // writing into detached DOM is a no-op, and the fresh render
        // mounts its own copy from the same cached promise.
        function mountClubSummaryPanel(panelEl, clubName) {
            panelEl.innerHTML = '<p class="ranking-status-msg">Laster klubbkort…</p>';
            fetchClubSummaryArtifact(window.fetch.bind(window)).then(function (artifact) {
                var entry = artifact && artifact.klubber ? artifact.klubber[clubName] : null;
                panelEl.innerHTML = entry
                    ? StandplassClubSummary.clubSummaryMarkup(clubName, entry)
                    : clubSummaryUnavailableHtml();
            }).catch(function () {
                panelEl.innerHTML = clubSummaryUnavailableHtml();
            });
        }

        // Tab switching — the person modal's switchTab pattern: button
        // classes + aria-pressed, panels via hidden, plus the URL
        // sync through the page's param machinery (non-default only:
        // tab=detaljert; back to sammendrag deletes the param). Focus
        // moves to the newly selected tab (the summary-link
        // interception path needs it — its own panel hides under the
        // switch), and Detaljert's controls follow the tab. The buttons
        // live in tabsEl (the fixed home above the filter bar); the
        // panels stay in contentEl.
        function switchDrilldownTab(tab) {
            activeTab = tab === 'detaljert' ? 'detaljert' : 'sammendrag';
            setUrlParam('tab', activeTab === 'detaljert' ? 'detaljert' : null);
            Array.prototype.forEach.call(tabsEl.querySelectorAll('.club-stats-tab-btn'), function (b) {
                var selected = b.getAttribute('data-tab') === activeTab;
                b.classList.toggle('program-btn--active', selected);
                b.setAttribute('aria-pressed', String(selected));
            });
            Array.prototype.forEach.call(contentEl.querySelectorAll('[data-club-tab-panel]'), function (p) {
                p.hidden = p.getAttribute('data-club-tab-panel') !== activeTab;
            });
            filtersEl.style.display = activeTab === 'detaljert' ? '' : 'none';
            var focusBtn = tabsEl.querySelector('.club-stats-tab-btn[data-tab="' + activeTab + '"]');
            if (focusBtn) { focusBtn.focus(); }
        }

        function renderDrilldown(clubName) {
            // Resolve against data-derived club list
            var resolved = null;
            Object.keys(allClubNames).forEach(function (name) {
                if (StandplassStevnerPage.normalizeClub(name) === StandplassStevnerPage.normalizeClub(clubName)) {
                    resolved = name;
                }
            });
            // Expose the resolved name for the metric-toggle handler, which
            // re-renders the chart section without a full drilldown render.
            resolvedClub = resolved;
            if (!resolved) {
                // No match — fall back to toplists with info message
                klubbParam = null;
                var qs = new URLSearchParams(urlState.getSearch());
                qs.delete('klubb');
                // The tab param is drilldown-scoped — it must not
                // linger on the toplists URL the fallback writes.
                qs.delete('tab');
                urlState.setSearch('?' + qs.toString());
                statusEl.textContent = 'Fant ikke klubb «' + clubName + '». Viser toplister i stedet.';
                renderToplists();
                return;
            }

            document.title = 'Klubbstatistikk – ' + resolved + ' – standplass.com';
            titleEl.textContent = resolved;
            leadEl.innerHTML = '<a href="/klubbstatistikk" class="club-stats-back">← Tilbake til topplister</a>';
            id('-club-search-group').style.display = 'none';
            // The year/program/rows controls filter Detaljert's
            // content only — on the Sammendrag tab they hide (the
            // switch path re-shows them; a re-render keeps the tab).
            filtersEl.style.display = activeTab === 'detaljert' ? '' : 'none';

            var stats = getStatsForYear(activeYear, activeProgram);
            var clubStat = stats[resolved];

            var chartHtml = renderDrilldownChartSection(resolved);

            // Viewport tier for the split columns — before any
            // drilldownState() read below.
            ensureDrilldownTierWatcher();

            // The club's own stevner: organizationName match over the
            // active year/program's competitions (the same data
            // getRowsForYear flattens). clubCompIds feeds mest aktive's
            // klubb/andre split; the enriched rows become the Arrangerte
            // stevner table (with unique-participant counts).
            var clubCompIds = {};
            var organizedComps = [];
            Object.keys(yearData).forEach(function (key) {
                if (key.indexOf('|' + activeYear) === -1) { return; }
                var base = key.split('|')[0];
                if (activeProgram === 'felt' && base !== '/data/felt') { return; }
                if (activeProgram === 'bane' && base !== '/data/bane') { return; }
                var comps = yearData[key].competitions || [];
                comps.forEach(function (comp) {
                    if (StandplassStevnerPage.normalizeClub(comp.organizationName) === StandplassStevnerPage.normalizeClub(resolved)) {
                        clubCompIds[comp.id] = true;
                        organizedComps.push(organizedCompRow(canonicalComp(comp), resolved));
                    }
                });
            });
            organizedComps.sort(function (a, b) {
                return (b.startDate || '').localeCompare(a.startDate || '');
            });

            // Mest aktive skyttere (per club, from raw rows)
            var rows = getRowsForYear(activeYear, activeProgram);
            var topShooters = computeShooterActivity(rows, resolved, clubCompIds);

            // Øvelsesfordeling — track starts AND unique shooters per
            // discipline (placeholder rows are not activity).
            var discData = {};
            rows.forEach(function (r) {
                if (isPlaceholderResultRow(r)) { return; }
                if (StandplassStevnerPage.normalizeClub(r.club) !== StandplassStevnerPage.normalizeClub(resolved)) { return; }
                if (!r.discipline) { return; }
                if (!discData[r.discipline]) { discData[r.discipline] = { starts: 0, shooters: {} }; }
                discData[r.discipline].starts++;
                if (r.personId) { discData[r.discipline].shooters[r.personId] = true; }
            });
            var discRows = Object.keys(discData).sort(function (a, b) { return discData[b].starts - discData[a].starts; });

            // Build HTML
            var summaryHtml = clubStat
                ? '<div class="club-stats-summary">'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + clubStat.uniqueShooters + '</span><span class="club-stats-summary-label">Unike skyttere</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + clubStat.totalStarts + '</span><span class="club-stats-summary-label">Starter</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + clubStat.competitionsAttended + '</span><span class="club-stats-summary-label">Stevnedeltakelser</span></div>'
                + '<div class="club-stats-summary-card"><span class="club-stats-summary-value">' + clubStat.topThree + '</span><span class="club-stats-summary-label">Topp-3 plasseringer</span></div>'
                + '</div>'
                : '<p class="ranking-status-msg">Ingen data for ' + esc(resolved) + ' i ' + activeYear + '.</p>';

            drilldownSpecs['mest-aktive'] = mostActiveTableSpec(topShooters, resolved);
            var topShootersHtml = topShooters.length
                ? buildTableCard({
                    title: 'Mest aktive skyttere', rows: topShooters, picker: true,
                    tableHtml: StandplassDataTable.renderTable('mest-aktive',
                        drilldownSpecs['mest-aktive'], drilldownState('mest-aktive'))
                })
                : '';

            drilldownSpecs['ovelsesfordeling'] = disciplineTableSpec(discRows, discData, resolved);
            var discHtml = discRows.length
                ? buildTableCard({
                    title: 'Øvelsesfordeling', rows: discRows,
                    tableHtml: StandplassDataTable.renderTable('ovelsesfordeling',
                        drilldownSpecs['ovelsesfordeling'], drilldownState('ovelsesfordeling'))
                })
                : '';

            var classDist = computeClassDistribution(rows, resolved);
            drilldownSpecs['klassefordeling'] = classDistTableSpec(classDist, resolved);
            var classHtml = renderClassDistributionHtml(classDist, resolved, drilldownState('klassefordeling'));

            top3Rows = rows;
            // Reset the placement-mode/øvelser toggles ONLY when the club
            // changes — a year/program re-render for the same club must keep
            // the user's toggles. top3Club starts '' so the first entry still
            // resets.
            if (resolved !== top3Club) {
                top3State = { mode: 'top3', hidden: {} };
                drilldownSort = {};
                drilldownHidden = {};
                chartSort = null;
            }
            top3Club = resolved;
            var top3Ranking = computeTopThreeRanking(top3Rows, resolved, modePosition(top3State.mode));
            var bestHtml = renderTopThreeHtml(top3Ranking, resolved, activeYear, top3State);

            drilldownSpecs['arrangerte-stevner'] = organizedCompsTableSpec(organizedComps, resolved);
            var orgHtml = organizedComps.length
                ? buildTableCard({
                    title: 'Arrangerte stevner', rows: organizedComps, picker: true,
                    tableHtml: StandplassDataTable.renderTable('arrangerte-stevner',
                        drilldownSpecs['arrangerte-stevner'], drilldownState('arrangerte-stevner'))
                })
                : '';

            var yearNote = activeYear === CURRENT_YEAR
                ? '<p class="club-stats-note">' + activeYear + ': foreløpig, oppdateres jevnlig.</p>'
                : '';

            // The old wires' pickers attached listeners beyond their DOM
            // (outside-click) — destroy them before the swap, exactly as
            // renderToplists does for top3Wire. wireDrilldownTables then
            // re-wires from scratch. destroyWires deletes keys, so a card
            // absent from THIS view (an empty card renders no table and
            // leaves its key unwired) can't crash the next switch.
            destroyWires(drilldownWires);
            // The tab shell lives in its own container above the
            // filter bar (its fixed home — filled and unhidden here),
            // so switching tabs never moves it. Detaljert carries the
            // existing content unmodified (the year selector and every
            // existing control live inside it), Sammendrag is the
            // klubbkort summary. hidden is set per activeTab so a
            // re-render keeps the user's tab.
            tabsEl.innerHTML = renderDrilldownTabsHtml();
            tabsEl.hidden = false;
            contentEl.innerHTML = '<div class="club-stats-tab-panel" data-club-tab-panel="sammendrag"'
                + (activeTab === 'sammendrag' ? '' : ' hidden') + '></div>'
                + '<div class="club-stats-tab-panel" data-club-tab-panel="detaljert"'
                + (activeTab === 'detaljert' ? '' : ' hidden') + '>'
                + summaryHtml + chartHtml + topShootersHtml + discHtml + classHtml + bestHtml + orgHtml + yearNote
                + '</div>';
            // The Sammendrag panel mounts from the module-level cached
            // artifact fetch — one fetch per page load, shared across
            // re-renders — resolving the club by the exact artifact
            // key: this resolved, data-derived name.
            mountClubSummaryPanel(contentEl.querySelector('[data-club-tab-panel="sammendrag"]'), resolved);
            wireTop3();
            wireDrilldownTables();
            wireChartTable();
        }

        // ── Drilldown table wiring ─────────────────────────────────────

        function drilldownState(id) {
            var s = drilldownLiveStates[id];
            if (!s) {
                s = drilldownLiveStates[id] = { sort: null, hidden: {}, runtimeHidden: [], widthTier: null };
            }
            s.sort = drilldownSort[id] || null;
            s.hidden = drilldownHidden[id] || {};
            s.runtimeHidden = [];
            s.widthTier = drilldownWidthTier;
            return s;
        }

        function ensureDrilldownTierWatcher() {
            if (drilldownTierWired) { return; }
            drilldownTierWired = true;
            var mql = window.matchMedia('(max-width: ' + DRILLDOWN_SPLIT_TIER + 'px)');
            drilldownWidthTier = mql.matches ? DRILLDOWN_SPLIT_TIER : null;
            var onTierChange = function () {
                var next = mql.matches ? DRILLDOWN_SPLIT_TIER : null;
                if (next === drilldownWidthTier) { return; }
                drilldownWidthTier = next;
                // Split-column markup is tier-dependent: surgically
                // re-render the two split-carrying tables. The reduced
                // re-wire is enough for the picker too — its checkbox
                // list rebuilds on every open, reading the live state
                // object drilldownState() just refreshed.
                rerenderDrilldownTable('mest-aktive');
                rerenderDrilldownTable('arrangerte-stevner');
            };
            if (typeof mql.addEventListener === 'function') { mql.addEventListener('change', onTierChange); }
            else if (typeof mql.addListener === 'function') { mql.addListener(onTierChange); }
        }

        function rerenderDrilldownTable(id) {
            // Surgical: replace only the table element with a BARE table
            // (columns/rows/ariaLabel/defaultSort only — no picker, no
            // wrapClass) — re-wrapping would nest scroll regions
            // (rung-1 lesson) and re-emitting a toolbar would duplicate
            // the card header's Kolonner button. The reduced re-wire
            // leaves the header button's live wiring (and an open
            // dropdown panel) untouched — rerenderTop3Table's pattern;
            // the panel stays correct because drilldownState() refreshes
            // the state object that wiring captured.
            var tableEl = contentEl.querySelector('table[data-dt-id="' + id + '"]');
            if (!tableEl || !drilldownSpecs[id]) { return; }
            var spec = drilldownSpecs[id];
            tableEl.outerHTML = StandplassDataTable.renderTable(id, {
                columns: spec.columns,
                rows: spec.rows,
                ariaLabel: spec.ariaLabel,
                defaultSort: spec.defaultSort
            }, drilldownState(id));
            wireDrilldownTable(id, false);
        }

        function wireDrilldownTable(id, initialWire) {
            var tableEl = contentEl.querySelector('table[data-dt-id="' + id + '"]');
            if (!tableEl || !drilldownSpecs[id]) { return; }
            var spec = drilldownSpecs[id];
            // The reduced re-wire carries only what the sort path reads
            // (columns for defaultDir, defaultSort for flip state) — no
            // picker, so the header button's existing wiring stays
            // untouched. Root is the table's own card: wirePicker finds
            // button + anchor via querySelector on the root, and with
            // several pickered cards under contentEl only the card
            // scope keeps each table on its own button.
            var wireSpec = initialWire ? spec : { columns: spec.columns, defaultSort: spec.defaultSort };
            var root = tableEl.closest('.ranking-card') || contentEl;
            if (initialWire && drilldownWires[id]) {
                drilldownWires[id].destroy();
                drilldownWires[id] = null;
            }
            var wire = StandplassDataTable.wireTable(root, id, wireSpec, {
                onSortChange: function (sort) {
                    drilldownSort[id] = sort;
                    rerenderDrilldownTable(id);
                    // Same focus-restoration convention as the toplists:
                    // the clicked button was destroyed with the re-render.
                    var btn = contentEl.querySelector('table[data-dt-id="' + id + '"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (btn) { btn.focus(); }
                },
                onColumnsChange: function (hidden) {
                    drilldownHidden[id] = hidden;
                    rerenderDrilldownTable(id);
                }
            }, drilldownState(id));
            if (initialWire) { drilldownWires[id] = wire; }
        }

        function wireDrilldownTables() {
            Object.keys(drilldownSpecs).forEach(function (id) {
                if (!contentEl.querySelector('table[data-dt-id="' + id + '"]')) { return; }
                wireDrilldownTable(id, true);
            });
        }

        function chartTableState() {
            return { sort: chartSort, hidden: {}, runtimeHidden: [], widthTier: null };
        }

        function wireChartTable() {
            if (!chartSpec) { return; }
            if (!contentEl.querySelector('table[data-dt-id="chart-data"]')) { return; }
            StandplassDataTable.wireTable(contentEl, 'chart-data', chartSpec, {
                onSortChange: function (sort) {
                    chartSort = sort;
                    // Surgical: replace only the table — the <details>
                    // open state and the chart above are untouched.
                    var tableEl = contentEl.querySelector('table[data-dt-id="chart-data"]');
                    if (tableEl) {
                        tableEl.outerHTML = StandplassDataTable.renderTable('chart-data', chartSpec, chartTableState());
                        wireChartTable();
                    }
                    var btn = contentEl.querySelector('table[data-dt-id="chart-data"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (btn) { btn.focus(); }
                }
            }, chartTableState());
        }

        // ── Main render ────────────────────────────────────────────────

        var lastView = null;

        function render() {
            statusEl.textContent = '';
            var view = klubbParam || null;
            var viewChanged = view !== lastView;
            lastView = view;
            if (klubbParam) {
                renderDrilldown(klubbParam);
            } else {
                document.title = 'Klubbstatistikk – standplass.com';
                renderToplists();
            }
            if (viewChanged) {
                var mainEl = id('-root') || id('-title');
                if (mainEl && mainEl.focus) { mainEl.focus(); }
            } else {
                statusEl.textContent = 'Viser statistikk for ' + activeYear + ' (' + activeProgram + ').';
            }
        }

        // ── Init ───────────────────────────────────────────────────────

        buildFilters();

        // Metric toggle: one delegated listener for the chart sections'
        // toggle group (overview and drilldown). Swaps only the chart
        // section's DOM — the toplists and drilldown cards stay put.
        contentEl.addEventListener('click', function (e) {
            var btn = e.target.closest ? e.target.closest('.club-metric-toggle') : null;
            if (!btn) { return; }
            activeMetric = normalizeClubChartMetric(btn.getAttribute('data-metric'));
            var qs = new URLSearchParams(urlState.getSearch());
            if (activeMetric === 'shooters') { qs.delete('metric'); } else { qs.set('metric', activeMetric); }
            urlState.setSearch('?' + qs.toString());
            var section = contentEl.querySelector('[data-club-chart-section]');
            if (section) {
                section.outerHTML = resolvedClub
                    ? renderDrilldownChartSection(resolvedClub)
                    : renderOverviewChartSection();
                wireChartTable();
                var refocus = contentEl.querySelector('.club-metric-toggle[aria-pressed="true"]');
                if (refocus) { refocus.focus(); }
            }
        });

        // Top-3 card: one delegated listener for the drilldown's mode
        // buttons. Registered once here — the section's inner HTML is
        // replaced on toggle, so per-render bindings would be lost and
        // per-render listener adds would stack. Column show/hide lives in
        // the shared base's picker (wired per render in wireTop3), not here.
        contentEl.addEventListener('click', function (e) {
            var btn = e.target.closest ? e.target.closest('.top3-mode-btn') : null;
            if (!btn) { return; }
            top3State.mode = btn.getAttribute('data-mode');
            rerenderTop3Section();
            var refocus = contentEl.querySelector('.top3-mode [aria-pressed="true"]');
            if (refocus) { refocus.focus(); }
        });

        // Drilldown tabs + the summary panel's link: the tab buttons
        // live in tabsEl (their fixed home above the filter bar), the
        // summary link inside contentEl — one delegated listener on
        // each container, registered once here (the metric-toggle /
        // top3-mode pattern — re-renders only replace innerHTML, so
        // per-render bindings would be lost and listener adds would
        // stack). The summary's "Se hele klubbstatistikken" link points
        // back at this same page's default tab — a loop — so a click
        // on it inside the Sammendrag panel switches to Detaljert
        // instead of navigating (preventDefault + the same tab-switch
        // path + tab param sync).
        tabsEl.addEventListener('click', function (e) {
            if (!e.target.closest) { return; }
            var tabBtn = e.target.closest('.club-stats-tab-btn');
            if (tabBtn) { switchDrilldownTab(tabBtn.getAttribute('data-tab')); }
        });
        contentEl.addEventListener('click', function (e) {
            if (!e.target.closest) { return; }
            var summaryLink = e.target.closest('a.club-summary-link');
            if (summaryLink && summaryLink.closest('[data-club-tab-panel="sammendrag"]')) {
                e.preventDefault();
                switchDrilldownTab('detaljert');
            }
        });

        function top3Handlers() {
            return {
                onSortChange: function (sort) {
                    top3State.sort = sort;
                    rerenderTop3Table();
                    var sbtn = contentEl.querySelector('table[data-dt-id="top3"] .dt-sort-btn[data-dt-sort="' + sort.key + '"]');
                    if (sbtn) { sbtn.focus(); }
                },
                onColumnsChange: function (hidden) {
                    top3State.hidden = hidden;
                    rerenderTop3Table();
                }
            };
        }

        function rerenderTop3Section() {
            // Full section re-render (mode change): the old wire's dropdown
            // outside-click listener must be destroyed with the section.
            if (top3Wire) { top3Wire.destroy(); top3Wire = null; }
            var top3Section = contentEl.querySelector('[data-card="top3"]');
            if (top3Section) {
                top3Section.outerHTML = renderTopThreeHtml(
                    computeTopThreeRanking(top3Rows, top3Club, modePosition(top3State.mode)),
                    top3Club, activeYear, top3State);
                wireTop3();
            }
        }

        function wireTop3() {
            // Destroy the previous wire FIRST: a re-render that produces
            // no top-3 table (empty ranking, year with no data) must
            // still release the old dropdown's outside-click listener —
            // it outlives its DOM.
            if (top3Wire) { top3Wire.destroy(); top3Wire = null; }
            if (!top3Spec) { return; }
            var tableEl = contentEl.querySelector('table[data-dt-id="top3"]');
            if (!tableEl) { return; }
            // Root is the table's own card, matching wireDrilldownTable:
            // wirePicker finds button + anchor via querySelector on the
            // root, and the drilldown's pickered cards render before this
            // card in the content element — a contentEl root would bind
            // this table's picker to the first drilldown button and leave
            // this card's own Kolonner button dead (it also re-hijacked
            // that drilldown button after every mode change, which
            // re-runs this wire).
            var root = tableEl.closest('.ranking-card') || contentEl;
            top3Wire = StandplassDataTable.wireTable(root, 'top3', top3Spec, top3Handlers(), top3State);
        }

        function rerenderTop3Table() {
            // Surgical re-render: replace only the table element, keeping
            // the toolbar — and its open picker panel — and the existing
            // scroll wrap alive. The replacement must be a BARE table
            // (no wrapClass, no picker): re-wrapping would nest a second
            // scroll region inside the first. The old table's listeners
            // die with it; the new table re-wires without touching the
            // picker.
            var tableEl = contentEl.querySelector('table[data-dt-id="top3"]');
            if (!tableEl || !top3Spec) { return; }
            tableEl.outerHTML = StandplassDataTable.renderTable('top3', {
                columns: top3Spec.columns,
                rows: top3Spec.rows,
                ariaLabel: top3Spec.ariaLabel,
                defaultSort: top3Spec.defaultSort
            }, top3State);
            StandplassDataTable.wireTable(contentEl, 'top3', {
                columns: top3Spec.columns,
                defaultSort: top3Spec.defaultSort
            }, top3Handlers(), top3State);
        }

        statusEl.textContent = 'Laster data…';

        // Birthyear maps for the Alder metric — loaded alongside the year
        // files. A missing/failed file must not break the page: Alder then
        // renders "Ikke nok data for graf." while everything else works.
        function fetchBirthyearsSafe(base) {
            return fetcher.fetchBirthyears(base).catch(function () { return null; });
        }

        // Mestere indexes for the gold card (both branches, all years —
        // the page already loads every year file, so the 12 small
        // championship indexes ride the same gate). Per-fetch failures
        // are skipped years/branches, never a broken page — the person
        // modal's mestere-entries pattern. Each rejected pair is also
        // recorded in mestereFailed (keyed 'year:branch') so the gold
        // card's empty branch can tell a total-scope load failure
        // from an honest no-golds year (allFetchesFailed).
        var mestereIndexes = [];
        var mestereFailed = {};
        function loadMestereIndexes() {
            mestereFailed = {};
            var jobs = [];
            for (var y = FIRST_YEAR; y <= CURRENT_YEAR; y++) {
                (function (year) {
                    ['felt', 'bane'].forEach(function (branch) {
                        jobs.push(
                            fetcher.fetchMestere('/data/' + branch + '/mestere', year)
                                .then(function (index) {
                                    return { year: year, branch: branch, index: index };
                                })
                                .catch(function () {
                                    mestereFailed[year + ':' + branch] = true;
                                    return null;
                                })
                        );
                    });
                })(y);
            }
            return Promise.all(jobs).then(function (entries) {
                mestereIndexes = entries.filter(Boolean);
            });
        }

        Promise.all([
            loadAllYears(),
            fetchBirthyearsSafe('/data/felt'),
            fetchBirthyearsSafe('/data/bane'),
            loadMestereIndexes(),
            // The alias resolver rides the same gate: canonicalized
            // grouping must be in place before any rendering. load()
            // never rejects (a failed fetch degrades to identity), so
            // it cannot fail the page.
            StandplassPersonAliases.load(window.fetch.bind(window), '')
        ]).then(function (loaded) {
            dataLoaded = true;
            birthyears.felt = loaded[1];
            birthyears.bane = loaded[2];
            aliasResolver = loaded[4];
            // One walk over all year files: accumulates club names AND the
            // per-family row sets for the luft-only classification (a
            // property of the shooter across the whole family — all clubs,
            // all years).
            var famRows = { felt: [], bane: [] };
            Object.keys(yearData).forEach(function (key) {
                var rows = flattenCanonicalRows(yearData[key]);
                rows.forEach(function (r) {
                    if (r.club) { allClubNames[r.club] = true; }
                });
                var fam = key.split('|')[0] === '/data/felt' ? 'felt' : 'bane';
                famRows[fam] = famRows[fam].concat(rows);
            });
            luftOnlyMaps.felt = computeLuftOnlyShooters(famRows.felt);
            luftOnlyMaps.bane = computeLuftOnlyShooters(famRows.bane);
            render();
        }, function () {
            statusEl.textContent = 'Kunne ikke laste data. Prøv igjen senere.';
            statusEl.classList.add('ranking-error');
        });
    }

    return {
        esc: esc,
        allFetchesFailed: allFetchesFailed,
        computeClubStats: computeClubStats,
        rankClubs: rankClubs,
        buildCompOrganizerIndex: buildCompOrganizerIndex,
        ALWAYS_OPEN_DISCIPLINES: ALWAYS_OPEN_DISCIPLINES,
        effectiveClass: effectiveClass,
        computeClassDistribution: computeClassDistribution,
        computeShooterActivity: computeShooterActivity,
        organizedCompRow: organizedCompRow,
        mostActiveTableSpec: mostActiveTableSpec,
        disciplineTableSpec: disciplineTableSpec,
        organizedCompsTableSpec: organizedCompsTableSpec,
        classDistTableSpec: classDistTableSpec,
        chartTableSpec: chartTableSpec,
        renderClassDistributionHtml: renderClassDistributionHtml,
        computeTopThreeRanking: computeTopThreeRanking,
        renderTopThreeHtml: renderTopThreeHtml,
        isLuftDiscipline: isLuftDiscipline,
        computeLuftOnlyShooters: computeLuftOnlyShooters,
        computeAgeSeries: computeAgeSeries,
        formatAgeValue: formatAgeValue,
        normalizeClubChartMetric: normalizeClubChartMetric,
        chartProgramLabel: chartProgramLabel,
        seriesForProgram: seriesForProgram,
        destroyWires: destroyWires,
        renderMetricToggleHtml: renderMetricToggleHtml,
        createAgeSeriesCache: createAgeSeriesCache,
        renderLineChart: renderLineChart,
        buildTableCard: buildTableCard,
        init: init
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassClubStats;
}
