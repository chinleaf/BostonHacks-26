#!/usr/bin/env bash
# Production API: start the prod TimescaleDB, apply migrations, then run uvicorn with the
# embedded feed consumer as the single writer (FEED_EMBEDDED=1 FEED_WRITE=1).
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

for name in JWT_SECRET PROD_DB_PASSWORD MBTA_API_KEY; do
  if [ -z "${!name:-}" ]; then
    echo "$name is empty in deploy/.env" >&2
    exit 1
  fi
done
if [ -z "${APPLE_BUNDLE_ID:-}" ]; then
  echo "note: APPLE_BUNDLE_ID is empty, so Sign in with Apple returns 401 (dev login still works)"
fi

export DATABASE_URL="postgresql://tdex:${PROD_DB_PASSWORD}@127.0.0.1:${PROD_DB_PORT:-5433}/tdex"
unset TEST_DATABASE_URL REPLAY_FIXTURE REPLAY_AT
export FEED_EMBEDDED=1 FEED_WRITE=1 FEED_MODE=live DEV_AUTH="${DEV_AUTH:-1}"

echo "starting prod database (project tdex-prod, 127.0.0.1:${PROD_DB_PORT:-5433})"
"${COMPOSE[@]}" up -d --wait db

echo "applying migrations"
"$ROOT/backend/.venv/bin/python" "$ROOT/scripts/migrate.py"

echo "API on http://127.0.0.1:${PORT:-8000} (FEED_EMBEDDED=1 FEED_WRITE=1 DEV_AUTH=$DEV_AUTH)"
cd "$ROOT/backend"
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
