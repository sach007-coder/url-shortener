#!/bin/sh
# Usage: loadtest/run.sh on|off   (cache on/off). Restarts the api with a raised rate limit.
set -e
mode=${1:-on}
[ "$mode" = on ] && cache=true || cache=false
RATE_LIMIT_REQUESTS=1000000 CACHE_ENABLED=$cache docker compose up -d --force-recreate --no-deps api
until curl -sf localhost:8000/health >/dev/null; do sleep 1; done
mkdir -p loadtest/results
# --no-deps: otherwise `run` would recreate the api with default settings.
docker compose run --rm --no-deps k6 run --summary-export "/scripts/results/cache-$mode.json" /scripts/redirect.js
