# Workload A

Up Next: M2

## A1 — feed logger (2026-11-21, ~15:00 ET)

Commit: `A1: feed logger writing car_observations from the V3 stream` (hash in `git log`; a
commit can't contain its own hash).

### What landed
- `app/feed/stream.py`: `SSEParser`, `ObsRow`, `ParseStats`, `vehicle_rows`, `event_rows`,
  `Backoff` (1→60 s), async `stream_events`. One row per `attributes.carriages[].label`,
  verbatim string; `attributes.label` (consist string) never used. `ts` = `updated_at`.
- `app/feed/writer.py`: `write_rows(conn, rows)`, one `unnest` insert per event with
  `ON CONFLICT (car_label, ts) DO NOTHING`; returns the inserted count.
- `app/feed/run.py`: `python -m app.feed.run`. Exits 2 unless `FEED_WRITE=1` (before any
  network/DB). Also exits 2 if `MBTA_API_KEY` is empty. Reconnects on `httpx.HTTPError` /
  `psycopg.OperationalError` with backoff; stats line every 60 s. On Windows it uses a
  selector event loop (psycopg async needs it).
- Tests: 9 in `tests/feed/test_stream.py` + `test_writer.py`, all red-proofed. DB tests use
  `TEST_DATABASE_URL` (must end in `_test`), created + migrated by `tests/feed/conftest.py`.

### API version
- Pinned `MBTA-Version: 2026-11-06`. Changelog fetched 2026-11-21: the 2026-11-06 entry only
  makes `/services` and `/shapes` reject `include`. Nothing about `/vehicles` or streaming.
  The changelog lists only breaking changes, so silence isn't proof streaming is unchanged.

### Live run (local dev DB, Saturday ~14:49–15:00 ET, restart at minute 5)
Distinct cars per route (whole run):

| route | distinct cars | rows |
|---|---|---|
| Blue | 42 | 1026 |
| Green-B | 23 | 639 |
| Green-C | 17 | 563 |
| Green-D | 33 | 1211 |
| Green-E | 22 | 752 |
| Mattapan | 2 | 186 |
| Orange | 54 | 930 |
| Red | 78 | 954 |

Label shape: every route has length-4 labels only.

| route | len | min | max | distinct |
|---|---|---|---|---|
| Blue | 4 | 0702 | 0791 | 42 |
| Green-B | 4 | 3624 | 3894 | 23 |
| Green-C | 4 | 3608 | 3888 | 17 |
| Green-D | 4 | 3606 | 3922 | 33 |
| Green-E | 4 | 3601 | 3891 | 22 |
| Mattapan | 4 | 3234 | 3238 | 2 |
| Orange | 4 | 1402 | 1551 | 54 |
| Red | 4 | 1520 | 1967 | 78 |

- Blue labels have a leading zero (`07xx`): kept verbatim, which C's pad must match.
- Mattapan (`32xx`) and Green (`36xx`–`39xx`) are both 4-digit `3xxx` but did not overlap.
- Cross-line collisions (Green-* folded to one line): **0 rows**.
- Freshness: lag 4.0 s then 4.6 s, 60 s apart; count 6718 → 7397.
- Restart dedupe: reset after restart attempted 271, inserted 14; no `UniqueViolation`.
- `skipped_empty_carriages`: none on any route. Malformed vehicles/events: 0.

### Host run command (6b, not done yet — human on the teammate's computer)
```
tmux
until FEED_WRITE=1 make run-logger >> ~/a1-logger.log 2>&1; do sleep 5; done
```

### Deferred checks
- Host logger running with fresh rows (6b).
- A human-read car number found in `car_observations` with the right route (6b.4).
- B6's single-writer handoff: `max(ts)` within 60 s after the switch.
- `LiveFeed` answering `/catch` at M1.

Up Next: A2 — live snapshot, history and the `FeedReader`.

## A2 — LiveFeed, live snapshot and train history (2026-11-21, ~15:40 ET)

Commit: `A2: LiveFeed with live snapshot and train history` (hash in `git log`).

### What landed
- `app/feed/snapshot.py`: `Snapshot(clock)`, pure, one `threading.Lock`. `reset` replaces
  everything; `add`/`update` upsert and re-point that vehicle's cars (old cars unindexed);
  empty-carriage add/update drops the vehicle; `remove` drops vehicle + cars. Any applied
  event sets `last_event_at = clock()`. `age_s()` is `inf` before the first event.
- `app/feed/reader.py`: `LiveFeed(snapshot, conninfo, clock)`. Sync DB through a lazy
  `psycopg_pool.ConnectionPool(min 1, max 4, autocommit)`, opened on the first history query.
- `app/feed/run.py`: loop factored into `consume(...)`. Order per event: `event_rows` →
  `snapshot.apply` → `write_rows` (only if `conn_factory`). `conn_factory=None` never opens
  a DB connection. Stats line adds `snapshot_vehicles/cars/age_s`. `main()` unchanged guards.
- `app/feed/__init__.py`: real `get_feed()`, `start`/`_start`/`stop`. Embedded needs
  `MBTA_API_KEY` (else `RuntimeError` at startup). Done-callback logs a dead consumer.
  `EmptyStationIndex`/`get_stations()` unchanged (A4).
- `app/feed/inspect.py`: `python -m app.feed.inspect <label> [--minutes] [--watch]`, own
  process, embedded, never writes.

### FeedReader behaviour B relies on
- `trains_with_car(label, since)` returns the **whole train's** observations since `since`,
  for every `(vehicle_id, trip_id)` that carried the label since `since` (DB + the live
  snapshot), so a train that already left the snapshot is still found.
- Trip-matched: the same vehicle on its next trip is a different train. `trip_id None`
  matches `None` (`is not distinct from`).
- Sorted by `(ts, vehicle_id)`; `car_labels` sorted; all `ts` UTC. Snapshot and DB rows for
  the same `(vehicle_id, ts)` appear once.
- `snapshot_age_s()` is `inf` when not embedded (`FEED_EMBEDDED` unset) → `FEED_STALE`.
- `now()` is wall-clock UTC; `is_replay()` False until A7.

### Tests
12 new (4 snapshot, 8 reader), each red-proofed; A1's 9 still pass. `make test-A`: 104 passed,
2 failed = the known B2 `/auth/apple`, `/auth/dev` failures in `tests/core`.

### Live (local dev DB, Saturday ~15:29–15:37 ET)
- L1: embedded API, `FEED_WRITE=0`, 150 s: rows 7669 → 7669. Stats: vehicles 80/79/79,
  cars 271/265/265, age 0.0–0.4 s. Clean shutdown, no traceback.
- L2: A1 logger writing; `inspect 3692`: Green-E G-10017 trip 77656462, 33 DB observations
  20:31:49–20:35:51Z, all with lat/lon; ages 0.0–1.6 s. Direct SQL count 33 = 33.

### Deferred checks
- Embedded consumer under the merged API at M1 (`FEED_EMBEDDED=1`).
- `LiveFeed` answering B's `/catch` at M1 (accepted catch for a recently seen car).
- B6's single-writer handoff (`max(ts)` within 60 s after the switch).
- `/health` exposing the API's own snapshot age (A6).
- Host logger still running with fresh rows (A1 6b).

### Concerns
- History queries are sync: an `async def` `/catch` blocks the loop for each query (ms).
- `FEED_EMBEDDED=1 FEED_WRITE=1` under uvicorn on Windows is untested: the async writer
  connection needs a selector loop, and uvicorn may pick proactor there.

Up Next: A3 — recorded fixture for B and replay.

## A3 — recorded fixture and FixtureFeed (2026-11-21, ~16:55 ET)

Commit: `A3: recorded hour 20261121_21, FixtureFeed and SCENARIOS.md` (hash in `git log`).

### Fixture
- `backend/tests/fixtures/feed/obs_20261121_21.jsonl.gz`: window `[2026-11-21T21:02:00Z,
  21:42:00Z)` (40 min, not a full hour). 23958 rows, 225984 bytes,
  SHA-256 `823b4435a3c8dee82472be45e3822362cbdf8d84b64bf10285debbaf7e295eed`.
- **Weekday: no.** Saturday 16:02–16:42 ET. The human decided this because of the deadline.
- Source: the local dev DB, written by the A1 logger. Max gap 3 s, 0 duplicates, 0 null positions.

| route | distinct cars | rows |
|---|---|---|
| Blue | 42 | 3738 |
| Green-B | 23 | 3143 |
| Green-C | 19 | 1893 |
| Green-D | 33 | 4550 |
| Green-E | 23 | 2921 |
| Mattapan | 2 | 663 |
| Orange | 54 | 3312 |
| Red | 78 | 3738 |

### Format `tdex-obs-v1` and CLI
- gzip JSON Lines. Line 1 is the header `{"format","start","end","rows"}` (half-open window); every
  other line is one `car_observations` row keyed by column name, `ts` in ISO UTC, sorted
  `(ts, vehicle_id, car_label)`. `mtime=0`, empty gzip filename and sorted compact JSON, so the
  output is byte-identical every time. Load rejects a wrong `format` or a wrong `rows` count.
- `python -m app.feed.fixture export --start --end --out [--database-url]` (read-only),
  `import PATH --database-url URL`, `summary PATH` (`route|cars|rows`, like `psql -At`).
  Prints database names only.
- `import_rows` refuses unless the dbname ends in `_test`/`_replay`: once from the conninfo,
  before connecting, and again against `current_database()` after connecting. Same `unnest ... ON
  CONFLICT DO NOTHING` insert as `writer.py`, in batches of 5000.

### FixtureFeed(path, at)
- Same answers as `LiveFeed` (whole train, trip-matched, `None` matches `None`, `ts >= since`,
  sorted by `(ts, vehicle_id)`, sorted `car_labels`), **plus it never returns `ts > at`**.
- `now()` is frozen at `at`, `snapshot_age_s()` is 0.0, `is_replay()` is True. A7 adds the moving clock.
- Checked exhaustively on a 14-minute dry-run window: 2382 FixtureFeed-vs-LiveFeed comparisons, 0 mismatches.

### SCENARIOS.md facts
- `orange-1406-masta`, `orange-1406-state` (two_stations: car 1406, trip 79808011,
  place-masta → place-state, 9 min 51 s apart)
- `orange-1448-state`, `orange-1550-state` (same_train: O-548CC845, trip 79807200, 21:31:11)
- `green-d-3606-reservoir` (green: Green-D, place-rsmnl)

### Tests
16 in `tests/feed/test_fixture.py`, all red-proofed. `make test-A`: 120 passed, 2 failed (the known
B2 `/auth/apple`, `/auth/dev`).

### Deferred checks
- B6's fixture-based invariants pass against this file at M1.
- A4: `parent_of()` agrees with every `parent_station_id` in SCENARIOS.md.
- A7: the moving replay clock, `FEED_MODE=replay`, and a SCENARIOS.md catch accepted with `replay: true`.
- Host logger still running with fresh rows (A1 6b).

Up Next: A4 — station index.

## A4 — station index and cars (2026-11-21, ~17:15 ET)

Commit: `A4: station index from V3 route patterns and cars upsert/backfill` (hash in `git log`).

### What landed
- `app/feed/stations.py`: `ROUTE_LINES` / `line_for_route` (the one route→line mapping),
  `haversine_m`, `edges_from_sequences`, `StationIndexImpl`, the seed generator, and
  `python -m app.feed.stations fetch`.
- `app/feed/stations.json` (committed data) and `migrations/101_stations_seed.sql` (generated from it).
- `app/feed/__init__.py`: `get_stations()` loads `StationIndexImpl.from_json()` lazily on first call
  and caches it. No file I/O at import. A missing or bad file raises, with no empty fallback.
  `EmptyStationIndex` is gone.
- `app/feed/writer.py`: `write_rows` also inserts `cars` (label, line, series=label[:2],
  first_seen=earliest ts in the batch) for labels with a mapped route, `on conflict do nothing`,
  in the same transaction as the observations insert. It returns the observation count as before.
  Unmapped or null routes are still observed, just not carded.
- `app/feed/backfill_cars.py`: idempotent. `first_seen` only ever moves earlier. Prints
  `inserted / first_seen_moved / skipped_no_line / multi_line_labels`.
- Neither the writer nor the backfill ever writes `tier`, `tier_provisional` or
  `tier_computed_at` (A5 owns them).

### StationIndex behaviour B relies on
- `parent_of`: platform → parent; a parent → itself; unknown or empty → `None`. Exact string match.
- `nearest`: parent stations only, haversine, **no distance cap** (B applies its own radius),
  ties → lower `stop_id`.
- `neighbors(id, hops)`: BFS over every line's edges (a transfer station reaches both lines),
  always includes `id`; an unknown id → `{id}`.

### Adjacency: route patterns (no fallback needed)
- Edges join consecutive parents of each `typicality == 1` route pattern's representative trip
  (`/trips/<id>?include=stops`). Short-turns (typicality 3–5) and shuttles are excluded.
  Never the direction-0 stop list, which falsely chains Ashmont–North Quincy.
- All 5 branch points (JFK, Ashmont, Kenmore, Copley, Lechmere) match the map exactly, and
  Ashmont↔North Quincy are not within 2 hops of each other.
- Children are kept when `location_type 0` and `vehicle_type in (0, 1)`. The terminal tracks
  (`Alewife-01/02`, `Braintree-01/02`, ...) have `vehicle_type 1`, so no `None` exception was needed.
- A platform's lines come from the typical trips that list it. 12 platforms are listed by no
  typical trip: for those, the route queries' lines are narrowed to the platform's vehicle_type
  (light rail → green/mattapan, heavy rail → red/orange/blue), so Park Street's green drop-off
  platform isn't tagged red. No platform ends up with more than one line.

### Station counts per parent station (JSON = dev DB after migrate; matches the map)
| line | stations |
|---|---|
| blue | 12 |
| green | 70 |
| mattapan | 8 |
| orange | 20 |
| red | 22 |

125 distinct parents. Two lines: Park Street, Downtown Crossing, State, Government Center,
Haymarket, North Station, and Ashmont (red + mattapan).

### stations.json and the seed
- `fetched_at 2026-11-21T22:08:52+00:00`, `MBTA-Version 2026-11-06`: 125 stations, 277
  platforms, 127 edges, 409 seed rows. Two fetches differ only in `fetched_at`.
- `fetch` refuses to overwrite `101_stations_seed.sql` once `schema_migrations` lists it.
  **Any data change from now on needs a new `1xx` migration.**

### Live (local dev DB)
- `parent_of` resolves all 261 distinct observed stop ids, 0 unresolved.
- Backfill: inserted=275, 0 orphans, cars=275=distinct labels. Per line: blue 42, green 99
  (=23+19+33+24, so no car on two branches), mattapan 2, orange 54, red 78. Second run inserted=0.
- Writer-created car: deleted `1465`, ran the logger 2 min, and the writer recreated it with
  `first_seen` 22:09:34Z (its true first ts is 19:49:06Z). The backfill then reported
  first_seen_moved=1 → 19:49:06Z.

### Tests
13 new (8 stations, 5 cars), all red-proofed. `make test-A`: only the 2 known B2 `/auth` failures.

### Deferred checks
- **Host DB:** `make migrate` applies `101`, the backfill runs, the orphan query returns 0, and the
  host logger restarts on the new `writer.py` (A1 6b still open).
- **M1:** B's `/catch` gets a non-null `station_id`/`station_name` for an accepted catch, and
  `UNKNOWN_CAR` disappears for observed cars.
- **M1:** B6's fixture tests pass with the real `get_stations()`.
- Carried forward: the embedded consumer and `LiveFeed` answering `/catch` at M1 (A2), B6's
  single-writer handoff (A2), `/health` snapshot age (A6), B6's fixture invariants and the
  A7 replay clock (A3), and the host logger with fresh rows (A1 6b).

Up Next: A5 — rarity job.

## A5 — rarity job (2026-11-21, ~17:40 ET)

Commit: `A5: hourly rarity job writing cars tiers` (hash in `git log`).

### What landed
- `app/rarity/job.py`: `tier_for(rank, n)`, `service_days`, pure `compute`, `run_job(conn, now)`,
  `run_job_once(conninfo, now)`, and the CLI `python -m app.rarity.job [--database-url]`
  (`now = get_feed().now()`, DB name only).
- `app/rarity/schedule.py`: `run_forever(conninfo, clock, interval_s=3600, job=run_job_once)`:
  runs immediately, then every interval, in a worker thread on its own short-lived connection.
  A failed run logs the type (and sqlstate) and the loop goes on.
- `app/feed/__init__.py` / `run.py`: schedule wiring (below). `run.main(rarity_interval_s=3600)`;
  env `RARITY_INTERVAL_S` is read only in `run.py`'s `__main__` (a local test knob, not a setting).

### Tier rule, exactly as implemented
- Minutes for a car on a service day = distinct `date_trunc('minute', ts)` that day. Days come
  only from `servicetime.service_day_start` (step +27 h, half-open), passed to SQL as arrays.
- **D** = distinct service days with any observation, global across all lines, up to `now`.
- M_c = minutes summed over the days; line_mean = mean of M_c / D over the line's `cars` rows
  (zero-minute cars included); smoothed = (M_c + k·line_mean) / (D + k), **k = 1**. Exact
  fractions, so equal minutes tie exactly.
- Rank within a line ascending by (smoothed, label): fewest minutes = rarest, ties → lower label.
- **Rank 1 = Legendary, always** (human decision: the plan's ≤1% gives no Legendary under 100
  cars). Then integer thresholds: rank·100 ≤ 5n Epic, ≤ 20n Rare, ≤ 50n Uncommon, else Common.
  n=100 → 1/4/15/30/50.
- `tier_provisional = D < 7` (global, so the same for every car). `tier_computed_at = now`.
- Writes only `cars.tier/tier_provisional/tier_computed_at`, one transaction, one UPDATE. Never
  `catches` or `coin_ledger`, never `first_seen/line/series`. No wall clock, no SQL `now()`.

### Where the schedule runs
Only in the single writer (`FEED_WRITE=1`): the standalone logger now (`run.main` runs it beside
`consume`), and the embedded API when `FEED_EMBEDDED=1 FEED_WRITE=1` (task `rarity-schedule`,
cancelled by `stop()`). A `FEED_WRITE=0` inspection API never writes tiers.

### Live (local dev DB, D=1, provisional)
| line | n | L | E | R | U | C |
|---|---|---|---|---|---|---|
| blue | 42 | 1 | 1 | 6 | 13 | 21 |
| green | 100 | 1 | 4 | 15 | 30 | 50 |
| mattapan | 2 | 1 | 0 | 0 | 0 | 1 |
| orange | 54 | 1 | 1 | 8 | 17 | 27 |
| red | 78 | 1 | 2 | 12 | 24 | 39 |

Green was 100, not 99: A4's logger run added car 3855. During the schedule run, green grew to
102 (L1/E4/R15/U31/C51). Legendary minutes ≤ the line median on every line (e.g. red 1902: 29 vs
39). The schedule ran 3× at 60 s inside the logger; the latest `tier_computed_at` moved to that
run's last tick.

### Deferred checks
- **Host:** after the logger restarts on this commit, `tier_computed_at` advances hourly, and
  `tier is null` returns to 0 after each run as new cars appear.
- **M1:** an accepted catch stores a non-null `tier_at_catch` equal to `cars.tier` at that
  moment, and a later rarity run doesn't change it.
- **M1/B6:** the embedded API with `FEED_WRITE=1` runs the schedule, the standalone logger is
  retired, and exactly one process runs the schedule.
- Carried forward: the host checks from A4 (migrate 101, backfill, orphans 0, logger on the new
  writer); B's `/catch` getting `station_id` and `UNKNOWN_CAR` gone (A4); B6's fixture tests
  with the real `get_stations()` (A4); the embedded consumer and `LiveFeed` answering `/catch`
  at M1 (A2); B6's single-writer handoff (A2); `/health` snapshot age (A6); B6's fixture
  invariants and the A7 replay clock (A3); the host logger with fresh rows (A1 6b).

### Concerns
- A car first seen between runs has `tier = null` until the next run (up to 1 h), so B stores
  `tier_at_catch = null` for a catch of it.
- Brand-new cars rank rarest: with D=1, a car seen for 3 minutes is "rarer" than one seen all
  day. Locally, green's Legendary became car 3907, first seen during the schedule run.

Up Next: A6 — feed health.

## A2b — feed.stop() closes the feed only if it has close() (2026-11-21, ~18:00 ET)

Commit: `A2b: feed.stop() closes the feed only if it has close()` (hash in `git log`).

- `wl/a-feed` now contains `origin/main` (D1–D6, B1c–B1e), merged by the human (`adf3118`).
- **Cause:** A2's `stop()` called `_feed.close()`, a `LiveFeed` extra that isn't in the frozen
  `FeedReader` protocol. D's `tests/read/conftest.py` (correctly) puts a protocol-only `FakeFeed`
  in `app.feed._feed` and runs the app lifespan, so every D test errored at teardown.
- **Fix:** `stop()` calls `close()` only if the feed has one. New `tests/feed/test_lifecycle.py`
  (2 tests, red-proofed). No other A code calls anything beyond the 5 protocol methods on
  `_feed`/`get_feed()`, except `inspect.py`, which uses `LiveFeed` extras right after its own
  embedded `_start()`.
- **Full `make test`, before → after:** 232 passed, 1 failed, 62 errors (all `'FakeFeed' object has
  no attribute 'close'`) → 233 passed on a fresh test DB; 232 passed and 1 failed when re-run on
  the same DB. The 2 old B2 `/auth` failures are gone (B1e).
- **Still open (A4b):** `tests/feed/test_stations.py::test_seed_matches_json` fails on any re-run
  of the full suite on the same test DB. D's read fixtures truncate `stations` and seed 5 rows,
  and migration `101` is never re-applied. The fix belongs in A's test (apply 101's SQL inside a
  rolled-back transaction). D's fixture is fine. M1's `make db-reset` before each `make test`
  hides it.

Up Next: A4b (seed test independent of shared table state), then A6 — feed health.

## M1 — A merged into main (2026-11-21, ~18:30 ET)

- `main` merged `wl/a-feed` as `abe32f6 M1: merge wl/a-feed` (on top of D's `b24d9a3`), and
  `92df4e2` updated `M1.md`. `wl/a-feed` was fast-forwarded to `origin/main` at `92df4e2`.
- B and C are not on `main` yet (6 commits each). Trial merges onto `main` are conflict-free.
- **Trial A+B** (throwaway worktree, nothing committed): the full suite gave 305 passed, plus only
  the A4b failure below. B's real `verify()` against A's `FixtureFeed` and real `get_stations()`
  accepted all 5 `SCENARIOS.md` catches with the right parent station (`place-masta`,
  `place-state` ×3, `place-rsmnl`). The same catches from an off-route fix (Medford) got `TOO_FAR`.

## A4b — seed test checks migration 101 in a rolled-back transaction (2026-11-21, ~18:40 ET)

Commit: `A4b: seed test checks migration 101 in a rolled-back transaction` (hash in `git log`).

- **Cause:** `test_seed_matches_json` read the shared test DB's `stations` table. D's read
  fixtures (correctly) truncate it and seed 5 rows, and `migrate` never re-applies `101`, so every
  re-run of the full suite on the same test DB failed (5 rows vs 409).
- **Fix (test only):** a `seeded_station_rows()` helper truncates `stations`, runs the real
  `101_stations_seed.sql`, reads it back and always rolls back (`force_rollback=True`).
  `test_seed_matches_json` and the new `test_seed_check_ignores_table_contents` both use it.
  `101` and `app/feed/stations.py` are unchanged.
- **Red-proofs:**
  - Helper reads the shared table (no truncate or seed): `assert 5 == 409` (seed test) and
    `assert 1 == 409` (regression test, dummy row).
  - JSON copy with `place-alfcl` renamed: `AssertionError` (sets differ).
- **Full suite:** 234 passed on run 1, 234 on run 2 (same test DB), and 234 on a freshly dropped
  `tdex_test`. 0 failed, 0 errors. ruff is clean.
- **Rule for A's DB tests:** never assume a shared table's contents survive other workloads'
  tests. Build what you check inside the test, or check it in a rolled-back transaction.

### Deferred checks (carried forward)
- **Host:** pull `main`, `make migrate` (`101`, `401`), `backfill_cars`, `rarity.job`, then
  restart the `FEED_WRITE=1` logger (it now runs the hourly rarity schedule). `max(ts)` must be
  within 60 s, `cars where tier is null` must be 0, and labels must all be 4 digits. A1 6b is
  still open, and the local logger has been stopped since ~22:35Z.
- **After B merges:** an accepted `/catch` through `LiveFeed` with a non-null `station_name` and
  `tier_at_catch`, and the embedded consumer under the real API (`FEED_EMBEDDED=1`) with
  `max(ts)` within 60 s.
- **B6:** fixture invariants on A3's fixture; the single-writer handoff.
- **A7:** `import_rows` doesn't create `cars`, so replay must run `backfill_cars` after import.
- **Human decision before the demo:** brand-new cars rank as the rarest on their line.

Up Next: A6 — feed health.

## M1 post-merge checks (run on merged `main`, 2026-11-21, ~18:36 ET)

- Full suite: 307 passed.
- A real `/auth/dev` → `POST /catch` through the embedded `LiveFeed`, with car 1512 at its
  train's position: **accepted** at `place-sbmnl` (Stony Brook), `tier_at_catch` uncommon, and
  ledger `catch 20` + `discovery 40` = 60 coins. The same car from Medford got `TOO_FAR`, with
  no ledger rows.
- The API as the single writer (`FEED_EMBEDDED=1 FEED_WRITE=1`) on Windows: +523 rows in 60 s,
  `max(ts)` lag 3 s, rarity schedule started, no errors.
- A local logger was restarted in a Terminal tab at ~18:41 ET, with `JWT_SECRET` set in `.env`.

## A6 — real /health from snapshot and DB (2026-11-21, ~19:10 ET)

Commit: `A6: real /health from snapshot and DB` (hash in `git log`).

### What landed
- `app/feed/router.py`: `GET /health`, async, no auth. It returns exactly `health.json`'s 5 keys
  in order:
  - `snapshot_age_s` = `round(min(feed.snapshot_age_s(), 86400.0), 1)`, always a float.
  - `last_event_at`: from the snapshot, `YYYY-MM-DDTHH:MM:SSZ`, fraction truncated, or `null`.
  - `cars_in_snapshot`: from the snapshot, or `0`.
  - `observations_last_5m`: **counted in the DB**, `ts > now − 5 min and ts <= now`, with
    `now = feed.now()`, so replay never counts rows from the future.
  - `replay` = `feed.is_replay()`.
- It works with any `FeedReader`: the snapshot is read with `getattr(feed, "snapshot", None)`
  (the A2b lesson). `FixtureFeed` and protocol-only fakes get `cars_in_snapshot 0` and
  `last_event_at null`.
- The DB connection is opened inside the handler (D's `asynccontextmanager(get_conn)` pattern).
  A `psycopg.Error` (including `PoolTimeout`) → 503 `DB_UNAVAILABLE`, logging only the type and
  sqlstate. The router no longer imports `serve_example`.
- **Cap decision:** an infinite age (no feed in this process) is reported as **86400.0** (one
  day). JSON has no Infinity, Starlette's `JSONResponse` refuses it, and C decodes the field as a
  non-optional `Double`. Anything over 60 already means `FEED_STALE`.

### Tests
5 in `tests/feed/test_health.py`, all red-proofed:
- age forced to 0.0 → `0.0 > 60`
- count from the snapshot → `12 == 3`
- `feed.snapshot` read directly → `AttributeError`
- no cap → `ValueError: Out of range float values ... inf`
- an extra key, or the count as a string → fails

The full suite passed twice in a row on the same test DB: 312 passed both times.

### Live (local dev DB; the API was the only writer)
- The human stopped the logger at 23:59:33Z (last row 23:59:29Z). The API came up at 00:01:01Z.
- Healthy: `/health` gave age 0.0 → 0.9 and 268 cars, with `observations_last_5m` 2421 → 2454
  (+30 s). Each equalled a direct SQL `count(*)` with `now()`.
- Consumer killed at 00:01:36Z. At +70 s: `snapshot_age_s` 71.0, `last_event_at` frozen at
  00:01:35Z, and `observations_last_5m` down to 1707. `POST /catch` (car 0750) → **503
  FEED_STALE**, with `catches` unchanged at 2. Clean shutdown, no tracebacks.
- The logger was restarted and verified (53111 → 53390 in 30 s, lag 2 s). Data gaps:
  23:59:29Z → 00:01:01Z, and 00:01:33Z → ~00:03:58Z.

### Deferred checks
- A7: `FixtureFeed`'s `/health` fields (`cars_in_snapshot` and `last_event_at` are 0/null for
  now); the moving replay clock; `FEED_MODE=replay`; running the backfill after the fixture import.
- B6's single-writer handoff and its fixture invariants.
- The host logger (A1 6b).
- The new-car rarity decision (a brand-new car ranks Legendary; null tier until the next hourly run).

Up Next: A7 — demo replay mode.

## A7 — time-shifted demo replay on its own database (2026-11-21, ~19:30 ET)

Commit: `A7: time-shifted demo replay on its own database` (hash in `git log`).

### What landed
- `app/feed/fixture.py`: `ReplayFeed(path, replay_at, wall=utc_now)`, plus
  `prepare_replay(conninfo, fixture)` / the CLI `prepare-replay`. `FixtureFeed` is unchanged
  (B6a builds it directly and relies on its clock staying frozen at `at`).
- `app/feed/__init__.py`: `start()` with `FEED_MODE=replay` → `_start_replay()`. It installs a
  `ReplayFeed` and starts **no** stream consumer and **no** rarity schedule.
- `app/feed/router.py`: `/health` counts `observations_last_5m` over
  `getattr(feed, "recorded_now", feed.now)()`, because the `tdex_replay` rows are in fixture time.
  `ReplayFeed.snapshot` gives `cars_in_snapshot` (the fixture-time last 60 s) and
  `last_event_at` (shifted), which closes A6's deferred replay fields.

### Decision: time-shifted replay (a deliberate deviation from the plan's wording)
- The plan's clock, `now()` = `REPLAY_AT` + wall time since start, would put the server ~3 h in
  the past. C's app sends the phone's real `CLLocation.timestamp` as `fix_ts`, and B rejects
  `fix_ts - now > 60 s` as `STALE_LOCATION`, so every app catch would fail.
- So `now()` is **real UTC**, and every recorded observation is shifted by
  `offset = wall at start − REPLAY_AT`. Internally `recorded_now() = wall − offset`, which is the
  same "REPLAY_AT + elapsed", in fixture time.
- B, C and D work unchanged. Nothing returned is ever later than `now()`.
- **Playable length** = `header end − REPLAY_AT`. With `REPLAY_AT=2026-11-21T21:14:00Z` that's
  **28.0 min**. After the end, `snapshot_age_s` = seconds past the end, so ~60 s later `/catch`
  honestly answers `FEED_STALE`.

### Refusal rules (the API never comes up)
- `FEED_MODE=replay` with `FEED_EMBEDDED=1` or `FEED_WRITE=1`: replay has no stream and no writer.
- `REPLAY_FIXTURE` or `REPLAY_AT` is missing.
- The `DATABASE_URL` dbname doesn't end in `_replay` (checked with `conninfo_to_dict`, before
  connecting).
- `select current_database()` doesn't end in `_replay` (second check).
- `REPLAY_AT` is outside the fixture's `[start, end)`.

Messages name the database, never the URL. `prepare-replay` also refuses non-`_replay` names.

### Demo runbook
1. **Prepare (idempotent; keeps earlier demo catches):** from `backend/`
   `python -m app.feed.fixture prepare-replay --database-url postgresql://tdex:tdex@127.0.0.1:5432/tdex_replay`.
   It creates the DB, migrates it (000/101/401), loads 23958 rows unshifted, backfills cars, and
   tiers every car as of the recording's end.
   Expect `database=tdex_replay observations=23958 cars=274 untiered=0 stations=409`.
2. **Env** (on top of `.env`):
   - `DATABASE_URL=postgresql://tdex:tdex@127.0.0.1:5432/tdex_replay`
   - `FEED_MODE=replay`
   - `REPLAY_FIXTURE=tests/fixtures/feed/obs_20261121_21.jsonl.gz`
   - `REPLAY_AT=2026-11-21T21:14:00Z`
   - `FEED_EMBEDDED=0`
   - `FEED_WRITE=0`
   - `DEV_AUTH=1`
3. **Start the API:**
   - **Linux/macOS:** `make run-api`.
   - **Windows** (psycopg async needs a selector loop), from `backend/`, run:
     ```
     .venv/Scripts/python -c "import asyncio,uvicorn; asyncio.run(uvicorn.Server(uvicorn.Config('app.main:app',host='0.0.0.0',port=8000)).serve(), loop_factory=asyncio.SelectorEventLoop)"
     ```
   - The log line reads `replay mode: fixture=obs_20261121_21.jsonl.gz replay_at=... playable=28.0 min db=tdex_replay`.
4. **`/health`:** `replay: true`, `snapshot_age_s: 0.0`, and `cars_in_snapshot` ~160–190, with
   `last_event_at` moving with real time.
5. **Good catch:** car 1406 is at Massachusetts Avenue (`orange-1406-masta`) about 28 s after
   start (fixture 21:14:28Z).
6. **Replay again:** restart the API; the offset is recomputed at start. For a clean
   leaderboard, drop `tdex_replay` and run step 1 again.

### Tests
9 new in `tests/feed/test_replay.py`. The red-proofs:
- name check removed → no refusal
- writer/embedded check removed → no refusal
- `recorded_now` frozen → `0 == 1`
- window check removed → DID NOT RAISE
- age always 0 → `0.0 > 60`
- `FixtureFeed.now()` advancing → this test and `test_fixture.py` fail
- backfill skipped → `UNKNOWN_CAR`
- `is_replay` False → `False is True`
- DB window on `now()` → `0 == 2771`

The full suite passed twice in a row on the same test DB: 321 passed both times.

### Live (local)
- **Production baseline on `tdex`:** catches|ledger|users = 2|2|2.
- **`prepare-replay`, run twice:** `observations=23958 cars=274 untiered=0 stations=409` both times.
- **Replay against `tdex`:** startup refused (`RuntimeError ... refuses database 'tdex'`),
  uvicorn exited with code 3, and nothing was served.
- **Replay on `tdex_replay`:**
  - `/health` gave `replay: true`, age 0.0, cars 163 → 182.
  - `/auth/dev a7_demo`, then `POST /catch` 1406 with a real-now `fix_ts`: **accepted**,
    `replay: true`, `station_id place-masta`, uncommon, 60 coins. `/me` coins = 60.
  - The catch and its 2 ledger rows (`catch 20`, `discovery 40`) are in `tdex_replay`.
- **Afterwards:** `tdex` is still 2|2|2, and the logger is undisturbed (lag 3 s).
- **Cross-merge** (throwaway worktree: A7 + `origin/main` + `origin/wl/b-catch`): no conflicts.
  The full suite passed twice (340, 340), and B6a (`test_invariants_fixture.py`) passed 19/19.

### Deferred checks for M2
- The real iOS app against replay (C): sign in, the banner shows, an accepted catch.
- D's Dex and leaderboard against `tdex_replay`.
- B6 production deploy: replay must never point at production. `deploy/run.sh` already forces
  `FEED_MODE=live` and unsets `REPLAY_*`.
- The host logger (A1 6b).
- The new-car rarity decision.

Up Next: M2 — merge A1–A7 into main (human).

## A8 — late-joining cars rank Common; new cars are born tiered (2026-11-21, ~21:10 ET)
Commit: `A8: late-joining cars rank Common and new cars are born tiered` (hash: `git log --grep '^A8:'`).

### The rule (decided in the A8 prompt) and its two constants
- `log_start` = `min(ts)` over `car_observations` with `ts <= now`.
- Late joiner = `log_start + LATE_JOIN_AFTER_START (1 h) < first_seen <= now` **and** `first_seen > now - WARMUP (24 h)`.
- Late joiners are Common, not ranked, not in `n` or the line mean; `per_line` counts them under Common.
- `first_seen <= now` is an addition to the prompt: a car first seen after `now` hasn't joined yet (`test_job_uses_passed_now` needs it).
- The writer and `backfill_cars` insert new cars as `common`, `tier_provisional = true`. Neither ever UPDATEs a tier.

### Before / after (dev DB `tdex`, 2026-11-21 ~21:06 ET)
- `tier is null`: 0 before, 0 after. `catches|ledger` 2|2 both times.
- green 1/4/15/31/52 → 1/3/15/28/56; red 1/3/12/26/42 → 1/2/12/24/45 (others unchanged).
- Car 3819 (first seen 21:36Z, 16 min) was Legendary, is now Common.
- Replay: `database=tdex_replay observations=23958 cars=274 untiered=0 stations=409`; cars table md5 identical on pre-A8 and A8 code.
- Rolled-back `backfill` of an unseen label 9999: inserted row had `tier=common, provisional=true`.

### Deferred checks
- Host, after restart: `tier is null` stays 0.
- B: `tier_at_catch` for a catch of a brand-new car is `common`, not null.
- The production host's `log_start` is the real start of logging.

Up Next: M2
