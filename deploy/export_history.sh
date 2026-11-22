#!/usr/bin/env bash
# Export A's logged history (car_observations, cars, stations) from the logger's database into
#   tdex_history_<YYYYmmddTHHMMSSZ>.tar.gz   in the current directory.
# Usage: deploy/export_history.sh [compose-dir]   (default: this repo's docker-compose.yml, service db)
# Read-only against the database (every session runs with default_transaction_read_only=on).
# Train data only: no users, catches, ledger or secrets. Never run it against production.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$(cd "${1:-$ROOT}" && pwd)"
COMPOSE=(docker compose --project-directory "$DIR" -f "$DIR/docker-compose.yml")
PSQL=("${COMPOSE[@]}" exec -T -e PGOPTIONS=-cdefault_transaction_read_only=on db
      psql -U tdex -d tdex -v ON_ERROR_STOP=1 -X -q)

if [ -z "$("${COMPOSE[@]}" ps --status running -q db 2>/dev/null)" ]; then
  echo "service db is not running in $DIR" >&2
  exit 1
fi

OUT_DIR="$(pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

copy_out() {  # table, column list, order by
  "${PSQL[@]}" -c "\\copy (select $2 from $1 order by $3) to stdout with (format csv, header)" \
    > "$WORK/$1.csv"
}
copy_out car_observations \
  "ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon" "ts, car_label"
copy_out cars "label, line, series, first_seen, tier, tier_provisional, tier_computed_at" "label"
copy_out stations "stop_id, parent_stop_id, line, name, lat, lon" "stop_id, line"

ISO='YYYY-MM-DD"T"HH24:MI:SS.US"Z"'
"${PSQL[@]}" -At -F '=' > "$WORK/manifest.txt" <<SQL
select 'format', 'tdex-history-v1';
select 'exported_at', to_char(now() at time zone 'UTC', '$ISO');
select 'stamp', to_char(now() at time zone 'UTC', 'YYYYMMDD"T"HH24MISS"Z"');
select 'car_observations', count(*) from car_observations;
select 'cars', count(*) from cars;
select 'stations', count(*) from stations;
select 'obs_min_ts', coalesce(to_char(min(ts) at time zone 'UTC', '$ISO'), '') from car_observations;
select 'obs_max_ts', coalesce(to_char(max(ts) at time zone 'UTC', '$ISO'), '') from car_observations;
select 'obs_distinct_cars', count(distinct car_label) from car_observations;
SQL

field() { grep "^$1=" "$WORK/manifest.txt" | cut -d= -f2-; }
FILE="$OUT_DIR/tdex_history_$(field stamp).tar.gz"
tar -czf "$FILE" -C "$WORK" manifest.txt car_observations.csv cars.csv stations.csv

echo "$FILE"
cat "$WORK/manifest.txt"
if [ "$(field car_observations)" -eq 0 ]; then
  echo "FAIL: car_observations is empty; nothing to move" >&2
  exit 1
fi
