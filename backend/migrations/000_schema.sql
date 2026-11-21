-- 000_schema.sql: shared MVP schema, frozen at M0. Never edit after it is applied.
-- Invariants enforced here:
--   * car_observations has unique (car_label, ts); every insert uses ON CONFLICT DO NOTHING.
--   * Coins exist only as coin_ledger rows (no counters anywhere).
--   * FEED_STALE is absent from catches.reason, so a FEED_STALE reject cannot be stored.
--   * catches.server_ts and coin_ledger.ts have no now() default: replay mode needs
--     server time to come from the feed clock (one clock).

create extension if not exists timescaledb;

create table car_observations (
  ts             timestamptz not null,          -- vehicle updated_at, not receive time
  car_label      text        not null,          -- one row per carriage
  vehicle_id     text        not null,
  trip_id        text,
  route_id       text,
  stop_id        text,                          -- platform-level id as reported
  current_status text,
  lat            double precision,
  lon            double precision,
  unique (car_label, ts)
);
select create_hypertable('car_observations', 'ts', chunk_time_interval => interval '1 day');
create index car_observations_vehicle_ts on car_observations (vehicle_id, ts desc);

create table cars (
  label            text primary key,
  line             text not null check (line in ('red','orange','blue','green','mattapan')),
  series           text not null,
  first_seen       timestamptz not null,
  tier             text check (tier in ('common','uncommon','rare','epic','legendary')),  -- null until ranked
  tier_provisional boolean not null default true,
  tier_computed_at timestamptz
);

create table stations (
  stop_id        text not null,
  parent_stop_id text,                          -- null on parent stations themselves
  line           text not null check (line in ('red','orange','blue','green','mattapan')),
  name           text not null,
  lat            double precision not null,
  lon            double precision not null,
  primary key (stop_id, line)                   -- parent stations like Park Street serve two lines
);
create index stations_parent on stations (parent_stop_id);

create table users (
  id         bigint generated always as identity primary key,
  auth_sub   text not null unique,              -- 'apple:<sub>' or 'dev:<handle>'
  handle     text not null unique,
  created_at timestamptz not null default now()
);

create table catches (
  id              bigint generated always as identity primary key,
  user_id         bigint not null references users(id),
  car_label       text not null,                -- no FK: UNKNOWN_CAR rejects are stored too
  idempotency_key uuid not null unique,
  lat             double precision not null,
  lon             double precision not null,
  accuracy_m      double precision not null,
  fix_ts          timestamptz not null,
  server_ts       timestamptz not null,         -- from get_feed().now(); no DB default (one clock)
  is_simulated    boolean not null default false,
  verdict         text not null check (verdict in ('accepted','rejected')),
  reason          text check (reason in ('UNKNOWN_CAR','NOT_RUNNING','STALE_LOCATION',
                                         'TOO_FAR','SAME_TRAIN','DUPLICATE','TOO_FAST')),
  vehicle_id      text,
  trip_id         text,
  station_id      text,                         -- parent station id
  min_distance_m  double precision,
  tier_at_catch   text check (tier_at_catch in ('common','uncommon','rare','epic','legendary')),
  is_discovery    boolean not null default false,
  check ((verdict = 'accepted') = (reason is null)),
  check (verdict = 'accepted' or (tier_at_catch is null and not is_discovery))
);
create index catches_user_car_accepted on catches (user_id, car_label) where verdict = 'accepted';

create table coin_ledger (
  id       bigint generated always as identity primary key,
  user_id  bigint not null references users(id),
  catch_id bigint not null references catches(id),
  source   text not null check (source in ('catch','discovery')),
  delta    integer not null,
  ts       timestamptz not null,                -- no DB default (one clock)
  unique (catch_id, source)
);
