#!/usr/bin/env bash
# End-to-end check of a running stack (`docker compose up -d`): health, login, create the
# fixture building, read it back, add a door, and see the stale-version 409.
#
#   scripts/smoke.sh                       # reads the generated admin password from `docker compose logs init`
#   ADMIN_PASSWORD=... scripts/smoke.sh    # or use the one you set
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIXTURE="$ROOT/building_data(1).json"

json() { python3 -c "import json,sys; print(json.load(sys.stdin)$1)"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
status() { # status <expected> <curl args...>
  local expected="$1"; shift
  local got
  got="$(curl -s -o /tmp/smoke.body -w '%{http_code}' "$@")"
  [ "$got" = "$expected" ] || fail "expected $expected, got $got: $(cat /tmp/smoke.body)"
}

echo "waiting for $BASE_URL/health"
for _ in $(seq 1 60); do
  curl -fs "$BASE_URL/health" >/dev/null 2>&1 && break
  sleep 1
done
status 200 "$BASE_URL/health"
echo "  health ok"

PASSWORD="${ADMIN_PASSWORD:-}"
if [ -z "$PASSWORD" ]; then
  PASSWORD="$(cd "$ROOT" && docker compose logs init 2>/dev/null \
    | sed -n 's/.*generated admin password for [^:]*: \([^ ]*\) .*/\1/p' | tail -1)"
fi
[ -n "$PASSWORD" ] || fail "no admin password: set ADMIN_PASSWORD, or reset with 'make reset'"

status 401 "$BASE_URL/api/buildings"
echo "  protected route rejects a missing token"

status 200 -X POST "$BASE_URL/api/token" -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$PASSWORD\"}"
TOKEN="$(json "['access_token']" </tmp/smoke.body)"
AUTH=(-H "Authorization: Bearer $TOKEN")
echo "  login ok"

status 201 -X POST "$BASE_URL/api/buildings" "${AUTH[@]}" -H 'Content-Type: application/json' \
  --data-binary "@$FIXTURE"
ID="$(json "['id']" </tmp/smoke.body)"
echo "  created $ID from the fixture file"

status 200 "$BASE_URL/api/buildings/$ID" "${AUTH[@]}"
[ "$(json "['version']" </tmp/smoke.body)" = "1" ] || fail "version is not 1"
echo "  read back at version 1"

# Rooms 6 and 13 are neighbors with no door in the fixture.
status 201 -X POST "$BASE_URL/api/buildings/$ID/doors" "${AUTH[@]}" -H 'Content-Type: application/json' \
  -d '{"id": 99001, "room_ids": [6, 13], "version": 1}'
echo "  door added"
status 200 -X POST "$BASE_URL/api/buildings/$ID/doors" "${AUTH[@]}" -H 'Content-Type: application/json' \
  -d '{"id": 99001, "room_ids": [6, 13], "version": 1}'
echo "  the same request again is a no-op (200)"

status 409 -X PATCH "$BASE_URL/api/buildings/$ID" "${AUTH[@]}" -H 'Content-Type: application/json' \
  -d '{"name": "stale", "version": 1}'
echo "  a stale version is 409"

status 200 -X DELETE "$BASE_URL/api/buildings/$ID" "${AUTH[@]}" -H 'Content-Type: application/json' \
  -d '{"version": 2}'
echo "  archived"
echo "OK"
