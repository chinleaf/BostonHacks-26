#!/usr/bin/env bash
# Import an export_history.sh file into the PRODUCTION database (deploy/docker-compose.prod.yml,
# project tdex-prod). One transaction; every insert is idempotent, so importing the same file
# twice changes nothing the second time. Touches only stations, cars and car_observations.
# Usage: deploy/import_history.sh tdex_history_<stamp>.tar.gz
# Never run it against the dev database. Prints no secrets.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/deploy/.env"
COMPOSE=(docker compose --env-file "$ENV_FILE" -f "$ROOT/deploy/docker-compose.prod.yml")

if [ $# -ne 1 ] || [ ! -f "$1" ]; then
  echo "usage: deploy/import_history.sh tdex_history_<stamp>.tar.gz" >&2
  exit 2
fi
if [ ! -f "$ENV_FILE" ]; then
  echo "deploy/.env is missing: this machine is not set up as production" >&2
  exit 1
fi
if [ -z "$("${COMPOSE[@]}" ps --status running -q db 2>/dev/null)" ]; then
  echo "production db (project tdex-prod) is not running: start it with deploy/run.sh" >&2
  exit 1
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
tar -xzf "$1" -C "$WORK"
for f in manifest.txt car_observations.csv cars.csv stations.csv; do
  [ -f "$WORK/$f" ] || { echo "$1 has no $f: not an export_history.sh file" >&2; exit 1; }
done
field() { grep "^$1=" "$WORK/manifest.txt" | cut -d= -f2-; }
[ "$(field format)" = "tdex-history-v1" ] || { echo "unknown export format" >&2; exit 1; }

# One psql session, one transaction (-1). The CSVs travel inline as COPY ... FROM STDIN data,
# so nothing is copied into the container and no host path is handed to docker.
copy_in() {  # staging table, column list, csv file
  printf 'copy %s (%s) from stdin with (format csv, header);\n' "$1" "$2"
  cat "$WORK/$3"
  printf '%s\n' '\.'
}
{
cat <<'SQL'
create temp table s_stations (like stations) on commit drop;
create temp table s_cars (like cars) on commit drop;
create temp table s_obs (like car_observations) on commit drop;
SQL
copy_in s_stations "stop_id, parent_stop_id, line, name, lat, lon" stations.csv
copy_in s_cars "label, line, series, first_seen, tier, tier_provisional, tier_computed_at" cars.csv
copy_in s_obs "ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon" \
  car_observations.csv
cat <<'SQL'
with ins as (
  insert into stations (stop_id, parent_stop_id, line, name, lat, lon)
  select stop_id, parent_stop_id, line, name, lat, lon from s_stations
  on conflict (stop_id, line) do nothing
  returning 1)
select 'stations', (select count(*) from ins), 0, (select count(*) from s_stations);

with up as (
  insert into cars as c (label, line, series, first_seen, tier, tier_provisional, tier_computed_at)
  select label, line, series, first_seen, tier, tier_provisional, tier_computed_at from s_cars
  on conflict (label) do update set
    first_seen = least(c.first_seen, excluded.first_seen),
    tier = coalesce(c.tier, excluded.tier),
    tier_provisional = case when c.tier is null then excluded.tier_provisional else c.tier_provisional end,
    tier_computed_at = coalesce(c.tier_computed_at, excluded.tier_computed_at)
  returning (xmax = 0) as inserted)
select 'cars', (select count(*) filter (where inserted) from up),
       (select count(*) filter (where not inserted) from up), (select count(*) from s_cars);

with ins as (
  insert into car_observations (ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon)
  select ts, car_label, vehicle_id, trip_id, route_id, stop_id, current_status, lat, lon from s_obs
  on conflict (car_label, ts) do nothing
  returning 1)
select 'car_observations', (select count(*) from ins), 0, (select count(*) from s_obs);

select 'prod', coalesce(to_char(min(ts) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'), '-'),
       coalesce(to_char(max(ts) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'), '-'),
       count(distinct car_label) from car_observations;
select 'check', (select count(distinct car_label) from car_observations) >= :m_cars
            and (nullif(:'m_min', '') is null
                 or (select min(ts) from car_observations) <= nullif(:'m_min', '')::timestamptz);
SQL
} | "${COMPOSE[@]}" exec -T db psql -U tdex -d tdex -v ON_ERROR_STOP=1 -X -q -1 -At -F ' ' \
  -v m_cars="$(field obs_distinct_cars)" -v m_min="$(field obs_min_ts)" > "$WORK/result.txt"

echo "table             inserted  updated  in_file"
awk '$1 != "prod" && $1 != "check" { printf "%-17s %8s %8s %8s\n", $1, $2, $3, $4 }' "$WORK/result.txt"
read -r _ pmin pmax pcars < <(grep '^prod ' "$WORK/result.txt")
echo "production car_observations: min(ts)=$pmin max(ts)=$pmax distinct cars=$pcars"
echo "export manifest:             min(ts)=$(field obs_min_ts) max(ts)=$(field obs_max_ts) distinct cars=$(field obs_distinct_cars)"
if [ "$(grep '^check ' "$WORK/result.txt" | cut -d' ' -f2)" != "t" ]; then
  echo "FAIL: production has fewer distinct cars or a later min(ts) than the export" >&2
  exit 1
fi
echo "OK"
