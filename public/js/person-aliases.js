// public/js/person-aliases.js
//
// Runtime resolution of merged skyting.no accounts. When NSF merges
// duplicate accounts, a person keeps their old skytter-ID on
// historical results and gets a new one going forward; the committed
// alias file (public/data/person-aliases.json) maps every old ID
// directly to its cluster head. The generator closes the map
// transitively at write time, so runtime resolution is a single lookup
// with no chain-hopping — that single-hop guarantee is a data
// invariant (pinned by tests/python/github-scripts/
// test_person_aliases_data.py), not something this module re-derives.
//
// buildResolver(fileData) is pure (no DOM, no fetching — node-testable):
// resolve(pid) -> {canonical, ids} where `ids` is the person's full ID
// set (canonical first among its sorted members), and canonicalOf(pid)
// is the bulk path — one lookup, no ID-set building (club-stats
// canonicalizes ~225k rows through it). `rejected` pairs are
// generator-side review state and are ignored here.
//
// load(fetchImpl, baseUrl) fetches {baseUrl}/data/person-aliases.json
// once per page and caches the promise — including failures, which
// degrade to the identity resolver: the alias file is an enhancement,
// never a page breaker.
var StandplassPersonAliases = (function () {
    'use strict';

    function buildResolver(fileData) {
        var aliases = (fileData && fileData.aliases) || {};
        var oldsByCanonical = {};
        Object.keys(aliases).forEach(function (old) {
            var canonical = aliases[old];
            if (!canonical || canonical === old) { return; }
            if (!oldsByCanonical[canonical]) { oldsByCanonical[canonical] = []; }
            oldsByCanonical[canonical].push(old);
        });

        function resolve(pid) {
            var canonical = aliases[pid] || pid;
            var ids = [canonical];
            var olds = oldsByCanonical[canonical];
            if (olds) {
                ids = ids.concat(olds);
            }
            ids.sort();
            return { canonical: canonical, ids: ids };
        }

        function canonicalOf(pid) {
            return aliases[pid] || pid;
        }

        return { resolve: resolve, canonicalOf: canonicalOf };
    }

    var caches = {};

    function load(fetchImpl, baseUrl) {
        if (caches[baseUrl]) { return caches[baseUrl]; }
        var promise = fetchImpl(baseUrl + '/data/person-aliases.json')
            .then(function (res) {
                if (!res.ok) {
                    throw new Error('Failed to fetch person-aliases: ' + res.status);
                }
                return res.json();
            })
            .then(
                function (data) { return buildResolver(data); },
                function () { return buildResolver(null); }
            );
        caches[baseUrl] = promise;
        return promise;
    }

    return {
        buildResolver: buildResolver,
        load: load
    };
})();

if (typeof module !== 'undefined' && module.exports) {
    module.exports = StandplassPersonAliases;
}
