#!/usr/bin/env bash
# Production API: start the prod TimescaleDB, apply migrations, then run uvicorn with the
# embedded feed consumer as the single writer (FEED_EMBEDDED=1 FEED_WRITE=1).
#   deploy/run.sh        start production (macOS)
#   deploy/run.sh jobs   cutover step 6: backfill cars, recompute rarity, print tier counts
# Reads only deploy/.env (never the repo-root dev .env). Prints no secret values.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/deploy/.env"
COMPOSE=(docker compose --env-file "$ENV_FILE" -f "$ROOT/deploy/docker-compose.prod.yml")

if [ ! -f "$ENV_FILE" ]; then
  echo "deploy/.env is missing: run deploy/init_env.sh first" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

if [ -z "${PROD_DB_PASSWORD:-}" ]; then
  echo "PROD_DB_PASSWORD is empty in deploy/.env" >&2
  exit 1
fi

export DATABASE_URL="postgresql://tdex:${PROD_DB_PASSWORD}@127.0.0.1:${PROD_DB_PORT:-5433}/tdex"
unset TEST_DATABASE_URL REPLAY_FIXTURE REPLAY_AT
VENV="$ROOT/backend/.venv/bin"
[ -d "$VENV" ] || VENV="$ROOT/backend/.venv/Scripts"  # Windows layout (jobs only)

# deploy/run.sh jobs: cutover step 6. A's two jobs against the PRODUCTION DB, in this order:
# backfill_cars first (gives every observed car a cars row), then the rarity job (tiers only
# cars that have a row). Both are A's modules, called unchanged; both are safe to rerun.
if [ "${1:-}" = "jobs" ]; then
  if [ -z "$("${COMPOSE[@]}" ps --status running -q db 2>/dev/null)" ]; then
    echo "production db (project tdex-prod) is not running: start it with deploy/run.sh" >&2
    exit 1
  fi
  cd "$ROOT/backend"
  echo "== backfill cars"
  "$VENV/python" -m app.feed.backfill_cars
  echo "== recompute rarity"
  "$VENV/python" -m app.rarity.job
  echo "== tier counts per line"
  "${COMPOSE[@]}" exec -T db psql -U tdex -d tdex -c \
    "select line, coalesce(tier, '(none)') as tier, count(*) as cars,
            count(*) filter (where tier_computed_at is null) as not_computed
       from cars group by line, tier order by line, tier"
  exit 0
fi

for name in JWT_SECRET MBTA_API_KEY; do
  if [ -z "${!name:-}" ]; then
    echo "$name is empty in deploy/.env" >&2
    exit 1
  fi
done
if [ -z "${APPLE_BUNDLE_ID:-}" ]; then
  echo "note: APPLE_BUNDLE_ID is empty, so Sign in with Apple returns 401 (dev login still works)"
fi
export FEED_EMBEDDED=1 FEED_WRITE=1 FEED_MODE=live DEV_AUTH="${DEV_AUTH:-1}"

echo "starting prod database (project tdex-prod, 127.0.0.1:${PROD_DB_PORT:-5433})"
"${COMPOSE[@]}" up -d --wait db

echo "applying migrations"
"$ROOT/backend/.venv/bin/python" "$ROOT/scripts/migrate.py"

echo "API on http://127.0.0.1:${PORT:-8000} (FEED_EMBEDDED=1 FEED_WRITE=1 DEV_AUTH=$DEV_AUTH)"
cd "$ROOT/backend"
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
