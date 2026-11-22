#!/usr/bin/env bash
# B6 live verification, checked where the data lands (CLAUDE.md invariant 7).
#   deploy/verify.sh              writer freshness + latest catches with their ledger rows
#   deploy/verify.sh <handle>     also: GET /me coins for that dev user == their ledger sum
# Talks to the prod DB through the container and to the API on 127.0.0.1. Prints no secrets
# (the dev token is held in a variable, never echoed).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/deploy/.env"
API="http://127.0.0.1:${PORT:-8000}"
COMPOSE=(docker compose --env-file "$ENV_FILE" -f "$ROOT/deploy/docker-compose.prod.yml")

sql() { "${COMPOSE[@]}" exec -T db psql -U tdex -d tdex -v ON_ERROR_STOP=1 -At -F ' | ' -c "$1"; }

echo "== 1. embedded writer: seconds since newest car_observations row (must be < 60)"
age="$(sql "select coalesce(extract(epoch from now() - max(ts))::int, -1) from car_observations")"
echo "$age"
if [ "$age" -lt 0 ] || [ "$age" -ge 60 ]; then
  echo "FAIL: writer is not keeping car_observations fresh"
  fail=1
fi

echo "== history: min(ts) | max(ts) | span_h | distinct cars (after import: hours, not minutes)"
sql "select to_char(min(ts) at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'),
            to_char(max(ts) at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'),
            round((extract(epoch from max(ts) - min(ts)) / 3600)::numeric, 1),
            count(distinct car_label)
       from car_observations"

echo "== 2. latest catches: id | handle | car | verdict | reason | station | tier | server_ts | ledger"
sql "select c.id, u.handle, c.car_label, c.verdict, coalesce(c.reason, '-'),
            coalesce(c.station_id, '-'), coalesce(c.tier_at_catch, '-'), c.server_ts,
            coalesce((select string_agg(l.source || '=' || l.delta, ',' order by l.id)
                        from coin_ledger l where l.catch_id = c.id), '-')
       from catches c join users u on u.id = c.user_id
      order by c.id desc limit 5"

if [ $# -ge 1 ]; then
  handle="$1"
  if ! [[ "$handle" =~ ^[a-z0-9_]{3,20}$ ]]; then  # same rule as /auth/dev; also keeps SQL safe
    echo "handle must match ^[a-z0-9_]{3,20}$" >&2
    exit 2
  fi
  echo "== 3. GET /me coins vs ledger sum for dev user '$handle'"
  token="$(curl -fsS -X POST "$API/auth/dev" -H 'Content-Type: application/json' \
    -d "{\"handle\": \"$handle\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')"
  me="$(curl -fsS "$API/me" -H "Authorization: Bearer $token")"
  unset token
  api_coins="$(printf '%s' "$me" | python3 -c 'import json,sys; print(json.load(sys.stdin)["coins"])')"
  db_coins="$(sql "select coalesce(sum(l.delta), 0) from coin_ledger l join users u
                    on u.id = l.user_id where u.auth_sub = 'dev:' || '$handle'")"
  echo "api /me coins = $api_coins, ledger sum = $db_coins"
  if [ "$api_coins" != "$db_coins" ]; then
    echo "FAIL: /me coins differ from the ledger"
    fail=1
  fi
fi

if [ "${fail:-0}" -ne 0 ]; then
  exit 1
fi
echo "OK"
