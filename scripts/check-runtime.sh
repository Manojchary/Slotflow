#!/usr/bin/env bash
# Runs the deployable image and checks what a deployment relies on.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash on Windows would change container paths.
compose() { docker compose -f docker-compose.runtime.yml "$@"; }
sql() { compose exec -T db psql -qtA -U slotflow -d slotflow -c "$1" | tr -d '\r'; }
fail() { echo "FAILED: $1" >&2; exit 1; }
trap 'compose --profile tools down --volumes --timeout 5 >/dev/null 2>&1' EXIT
image="${API_IMAGE:-slotflow-api:runtime}"

compose --profile tools down --volumes >/dev/null 2>&1
[ -n "${API_IMAGE:-}" ] || compose build --quiet api
compose up --detach --no-build --wait api worker scheduler >/dev/null 2>&1 ||
  { compose logs migrate api worker; fail "the services did not start"; }
echo "ok: migrations, API, worker and scheduler start with a read-only file system"

[ "$(docker run --rm "$image" id -u)" = 10001 ] || fail "the image runs as root"
[ -z "$(docker run --rm "$image" sh -c 'command -v pip')" ] || fail "the image has an installer"
found="$(docker run --rm "$image" sh -c "find / -xdev \( -name '.env*' -o -path '/srv/tests' \) 2>/dev/null || true")"
[ -z "$found" ] || fail "the image contains $found"
if docker history --no-trunc --format '{{.CreatedBy}}' "$image" |
  grep -Eiq '(jwt_secret|key_secret|webhook_secret|password|database_url)='; then
  fail "the image history contains a secret"
fi
if docker run --rm -e DATABASE_URL=postgresql+psycopg://a:b@db/c -e REDIS_URL=redis://redis \
  -e JWT_SECRET=local-development-only-signing-key-change-me "$image" \
  python -c "import app.main" >/dev/null 2>&1; then
  fail "the image accepts the example signing key"
fi
echo "ok: not root, no installer, no settings file or secret inside, example key refused"

compose run --rm --build --quiet-build seed
compose run --rm --no-deps -T k6 run --quiet /scripts/holds.js || fail "a slot was not held exactly once"
echo "ok: of 100 simultaneous requests for a slot, one holds it and 99 get a 409"

# A request waits for a locked slot while the API is told to stop. It must still get its answer.
slot="$(sql "SELECT id FROM slots WHERE status = 'open' AND starts_at > now() + interval '1 day'
  AND id NOT IN (SELECT slot_id FROM bookings) LIMIT 1")"
compose exec -T db psql -q -U slotflow -d slotflow \
  -c "BEGIN; SELECT 1 FROM slots WHERE id = '$slot' FOR UPDATE; SELECT pg_sleep(4); COMMIT" >/dev/null &
sleep 1
answer_file="$(mktemp)"
compose run --rm --no-deps -T seed python -c "
import json, urllib.request
token = json.load(open('/data/seed.json'))['tokens'][0]
request = urllib.request.Request(
    'http://api:8000/api/v1/bookings/holds',
    json.dumps({'slot_id': '$slot'}).encode(),
    {'Content-Type': 'application/json', 'X-SlotFlow-Request': '1',
     'Idempotency-Key': 'shutdown', 'Cookie': 'slotflow_access=' + token},
)
print(urllib.request.urlopen(request, timeout=20).status)
" >"$answer_file" 2>&1 &
request=$!
for _ in $(seq 50); do
  [ "$(sql "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'")" = 0 ] || break
  sleep 0.1
done
[ "$(sql "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'")" = 1 ] ||
  fail "the request did not reach the database in time: $(cat "$answer_file")"
compose stop api >/dev/null 2>&1
wait "$request" || fail "the running request was lost: $(cat "$answer_file")"
grep -q 201 "$answer_file" || fail "the running request got: $(cat "$answer_file")"
rm "$answer_file"
compose stop worker scheduler >/dev/null 2>&1
for service in api worker scheduler; do
  code="$(docker inspect --format '{{.State.ExitCode}}' "$(compose ps --all --quiet "$service")")"
  [ "$code" = 0 ] || fail "$service ended with code $code"
done
echo "ok: a running request finishes during SIGTERM, and every process ends with code 0"

for service in api worker scheduler; do
  logs="$(compose logs --no-log-prefix --no-color "$service")"
  [ -n "$logs" ] || fail "$service logs nothing"
  # Celery prints this one line itself.
  if grep -v -e '^{.*}$' -e '^$' -e '^worker: Warm shutdown' <<<"$logs"; then fail "$service writes lines that are not JSON"; fi
done
echo "ok: all logs are JSON"
