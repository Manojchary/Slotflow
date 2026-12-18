#!/usr/bin/env bash
# Measures availability with and without the cache, and 100 simultaneous holds of one slot.
# Close other programs first. Results depend on the computer, so compare only within one run.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash on Windows would change container paths.
compose() { docker compose -f docker-compose.runtime.yml "$@"; }
k6() { compose run --rm --no-deps -T "$@" 2>/dev/null; }
trap 'compose --profile tools down --volumes --timeout 5 >/dev/null 2>&1' EXIT
repeats="${REPEATS:-3}"

compose --profile tools down --volumes >/dev/null 2>&1
compose --profile tools build --quiet api seed
compose up --detach --no-build --wait api worker scheduler >/dev/null 2>&1
compose run --rm --no-deps seed 2>/dev/null

start_api() { # with the given cache time, warmed up, so that both variants begin equally
  AVAILABILITY_CACHE_SECONDS="$1" compose up --detach --no-build --no-deps --force-recreate --wait api >/dev/null 2>&1
  compose exec -T redis redis-cli flushall >/dev/null
  k6 -e SHAPE=full -e DURATION=10s k6 run --quiet --no-thresholds /scripts/availability.js >/dev/null
}
hits() { compose exec -T redis redis-cli info stats | tr -d '\r' | awk -F: '/^keyspace_(hits|misses)/ {print $2}' | xargs; }

for round in $(seq "$repeats"); do
  # Change the order each round, so that a slow drift does not favour one of them.
  if ((round % 2)); then order="0 20"; else order="20 0"; fi
  for seconds in $order; do
    start_api "$seconds"
    for shape in steady full; do
      read -r hits_before misses_before <<<"$(hits)"
      result="$(k6 -e SHAPE=$shape k6 run --quiet /scripts/availability.js)" ||
        echo "The next result misses a limit (errors above 1%)." >&2
      read -r hits_after misses_after <<<"$(hits)"
      echo "round=$round cache=${seconds}s shape=$shape cache_hits=$((hits_after - hits_before)) cache_misses=$((misses_after - misses_before)) $result"
    done
  done
done

echo "holds: $(k6 k6 run --quiet /scripts/holds.js)"
active="$(compose exec -T db psql -qtA -U slotflow -d slotflow -c "SELECT count(*), count(DISTINCT slot_id)
  FROM bookings WHERE status = 'held' AND amount_paise > 0")"
echo "holds in PostgreSQL (rows|slots): $active"
