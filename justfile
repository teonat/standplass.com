# Set up a Python venv and install scraper dependencies
init:
    python3 -m venv .venv
    .venv/bin/pip install -r .github/scripts/requirements.txt
    @echo ""
    @echo "  Venv ready. Activate with: source .venv/bin/activate"
    @echo ""

# Incremental sync, felt -- current year + a rolling 28-day window only
sync-felt:
    python3 .github/scripts/scrape_stevneresultater.py

# Full sync, felt -- every year from 2021, resets processedIds
sync-felt-full:
    FULL_SCAN=true python3 .github/scripts/scrape_stevneresultater.py

# Full sync, felt, for one specific year -- e.g. `just sync-felt-year 2023`
sync-felt-year year:
    FULL_SCAN=true YEAR={{year}} python3 .github/scripts/scrape_stevneresultater.py

# Incremental sync, bane -- current year + a rolling 28-day window only
sync-bane:
    python3 .github/scripts/scrape_bane.py

# Full sync, bane -- every year from 2021, resets processedIds
sync-bane-full:
    FULL_SCAN=true python3 .github/scripts/scrape_bane.py

# Full sync, bane, for one specific year -- e.g. `just sync-bane-year 2023`
sync-bane-year year:
    FULL_SCAN=true YEAR={{year}} python3 .github/scripts/scrape_bane.py

# Incremental result-file parse -- current + previous year, fresh files only
parse-details:
    python3 .github/scripts/parse_result_files.py

# Full result-file parse -- every year from 2021 (backfill; resumable).
# One process per year, in parallel: the workers write disjoint
# per-(branch, year) bundle files, so this is much faster than a
# single-process sweep. Do not shard finer than one process per year
# without measuring core saturation first.
parse-details-full:
    #!/usr/bin/env bash
    set -euo pipefail
    years=$(ls public/data/detaljer/*/[0-9][0-9][0-9][0-9].json 2>/dev/null | sed 's#.*/##; s#\.json$##' | sort -u || true)
    if [ -z "$years" ]; then
        echo "parse-details-full: no year bundles under public/data/detaljer" >&2
        exit 1
    fi
    echo "parse-details-full: years: $(echo $years)"
    pids=""
    for year in $years; do
        FULL_SCAN=true YEAR="$year" python3 -u .github/scripts/parse_result_files.py &
        pids="$pids $!"
    done
    status=0
    for pid in $pids; do
        wait "$pid" || status=1
    done
    exit "$status"

# Full result-file parse for one specific year -- e.g. `just parse-details-year 2023`
parse-details-year year:
    FULL_SCAN=true YEAR={{year}} python3 .github/scripts/parse_result_files.py

# ETag freshness sweep -- re-parse result files replaced behind the same URL
parse-details-sweep:
    SWEEP=true python3 .github/scripts/parse_result_files.py

# Rebuild mestere indexes only -- offline, no fetching (run after classification changes)
parse-details-indexes:
    INDEXES_ONLY=true python3 .github/scripts/parse_result_files.py

# One-off: patch regionOrganizationId into existing year JSONs (run once, after the full scan finishes)
backfill-comp-regions:
    python3 .github/scripts/backfill_comp_regions.py

# Refresh the committed krets reference data from the NSF API (rarely needed)
update-kretser:
    python3 .github/scripts/fetch_kretser.py

# Local dev server for public/, with the same /felt -> /felt.html rewrite Cloudflare does in production
start:
    python3 dev-server.py

# Node suites -- plain node:test runner
test-js:
    node --test tests/js/*.test.js

# Run every suite (js + python)
test: test-js test-python

# Python suites via pytest. Dev deps (pytest, coverage) live in the
# venv -- see requirements-dev.txt -- hence .venv/bin/python here,
# not the python3 the scrape recipes use.
test-python:
    .venv/bin/python -m pytest tests/python/github-scripts/

# The consumer pages load embed.js and their data cross-origin from the dev
# server, so `just start` must be running on :8800; ?origin=... points the
# rig at another deployment instead (e.g. https://standplass.com).
# Serves embed-check/ -- a hub index plus one page per embed case -- on :8890.
embed-check:
    @echo "  embed-check: http://localhost:8890  (needs 'just start' on :8800)"
    python3 -m http.server 8890 --directory embed-check

# Person-alias census: full re-census over all year files, merge new
# tier-1 (certain) cases into public/data/person-aliases.json, print the
# review list. See .github/scripts/person_aliases.py.
aliases:
    python3 .github/scripts/person_aliases.py --write

# Interactive review of the person-alias candidates: y aliases, n rejects.
aliases-review:
    python3 .github/scripts/person_aliases.py --review
