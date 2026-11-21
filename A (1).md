# Workload A — feed and rarity

Branch `wl/a-feed`, created from `main` after B1 lands at M0.

**Owns:** `backend/app/feed/**`, `backend/app/rarity/**`, `backend/tests/feed/**`, `backend/tests/rarity/**`, `backend/tests/fixtures/feed/**`, `backend/migrations/1??_*.sql`, `context/A.md`.

**Provides to others:** `get_feed()` returning a real `FeedReader`, `get_stations()` returning a real `StationIndex`, the recorded fixture plus `SCENARIOS.md` for B, `cars.tier` for B5 and D, `GET /health`, and replay mode for the demo.

**Consumes:** nothing from other workloads. Only the frozen `core/` files.

**First priority:** get A1 logging on an always-on host as early as possible. Every hour not logged is rarity data the demo never gets back. The host is a human decision; ask for it before A1's live check.

---

## A1 — Feed logger (hours ~1–2)

**Goal.** One streaming connection to the MBTA V3 vehicles feed, writing one `car_observations` row per carriage per vehicle event. It runs standalone until B6 moves it into the API process.

**Files:** `app/feed/stream.py` (SSE client and parser), `app/feed/writer.py`, `app/feed/run.py` (`python -m app.feed.run`), `tests/feed/test_stream.py`, `tests/feed/test_writer.py`, `tests/fixtures/feed/sse_sample.txt`.

**Decisions:**

- **Request.** URL `https://api-v3.mbta.com/vehicles?filter[route_type]=0,1`, with headers `Accept: text/event-stream` and `x-api-key` from env. Streaming requires a key.
- **Parsing.** Lines starting with `:` are keep-alives; ignore them. An event is the `event:` line plus its `data:` lines. Join multi-line data with `\n` before JSON-decoding.
- **Event types:**
  - `reset`: the data is a list of vehicles, and the full state.
  - `add` and `update`: the data is one vehicle.
  - `remove`: the data is `{id, type}`. A1 writes nothing for it; A2's snapshot uses it.
- **Row timestamp.** `ts` is the vehicle's `updated_at`, not receive time, so a reset that re-sends unchanged vehicles dedupes on `(car_label, ts)`.
- **Carriages.** Carriage labels come from `attributes.carriages[].label`. Ignore the vehicle's own `label`, which is a consist string. Vehicles with an empty `carriages` list are skipped and counted in a periodic log line.
- **Relationships.** `route_id`, `trip_id` and `stop_id` come from `relationships.*.data.id`. Any of them may be null.
- **Writes.** Batch-insert per event with `ON CONFLICT (car_label, ts) DO NOTHING`. Refuse to start unless `FEED_WRITE=1`.
- **Reconnect.** Exponential backoff from 1 s up to 60 s, reset after a successful reset event. Log each reconnect with its reason.
- **API version.** Check the 2026-11-06 V3 changelog. If it changes the vehicles resource, write the finding into `context/A.md`, then pin the version the code targets.

**Tests:**

- Parser on `sse_sample.txt`. Hand-write it with one keep-alive, one reset of 2 vehicles × 6 carriages, one update and one remove. Expect 12 rows from the reset, 6 from the update, and 0 from the remove.
- Multi-line `data:` decodes correctly. Red-proof: parse only the first data line and the test fails.
- The same update twice → no duplicate rows. Red-proof: drop `ON CONFLICT` and see the count double or the insert error.
- A vehicle with null `stop` is still written, with a null `stop_id`.

**Live** (on the host that will run production, so no logged hours are wasted):

1. Run it for 10 minutes.
2. `select route_id, count(distinct car_label) from car_observations where ts > now() - interval '10 min' group by 1`. Every subway route should show plausible counts.
3. `select max(ts)` is within 60 s of now. Run it again 1 minute later and the row count has grown. That proves rows are still arriving, not just that the process is up.
4. Find a car number someone reads off a real train in recent rows.
5. Leave the logger running.

---

## A2 — Live snapshot, history and the `FeedReader` (hours 2–4)

**Goal.** The real `get_feed()`: an in-memory snapshot kept current from the stream, plus database history, behind the frozen `FeedReader` protocol.

**Files:** `app/feed/snapshot.py`, `app/feed/reader.py` (`LiveFeed`), `app/feed/__init__.py` (real `get_feed`, `start`, `stop`), `app/feed/inspect.py` (CLI), `tests/feed/test_snapshot.py`, `tests/feed/test_reader.py`.

**Decisions:**

- **Snapshot contents.** It holds `vehicle_id → TrainObservation` and `car_label → vehicle_id`, plus `last_event_at`.
  - A `reset` replaces everything.
  - `add` and `update` upsert, and re-point the car index for that vehicle's carriages.
  - `remove` deletes the vehicle and its cars.
- **Embedded mode.** `start(app)` launches the stream consumer as an asyncio task when `FEED_EMBEDDED=1`. It writes to the DB only if `FEED_WRITE=1`. With `FEED_EMBEDDED` unset, `get_feed()` still answers from DB history, but `snapshot_age_s()` returns infinity, so `/catch` would say `FEED_STALE`. That's deliberate.
- **Clock.** `LiveFeed.now()` is UTC wall-clock time. It is the only wall-clock read in app code besides `run.py`'s logging.
- **History queries.** `trains_with_car(label, since)` combines the snapshot with the DB: it finds the vehicle and trip pairs that carried the label since `since`, then returns all observations of those trains since `since`. That way B can see where the train was, not only where the car was logged. `train_history` is the per-train version.

**Tests:**

- `remove` drops the car from the snapshot.
- A `reset` missing a vehicle removes it.
- Age is computed against an injected clock.
- `trains_with_car` finds a train that left the snapshot 2 minutes ago. Red-proof: a snapshot-only implementation fails this.

**Live.** Locally run `FEED_EMBEDDED=1 FEED_WRITE=0 make run-api`, so the host logger stays the only writer. Then `python -m app.feed.inspect <label from recent rows>` prints that car's train with positions from the last 10 minutes, and the snapshot age stays under 15 s.

---

## A3 — Recorded fixture for B and replay (hours 4–6)

**Goal.** One real hour of observations, frozen into the repo, that both tests and the demo can replay.

**Files:**

- `app/feed/fixture.py`, providing:
  - `export(start, end, path)`
  - `load(path) -> list[TrainObservation]`
  - `FixtureFeed(path, at: datetime)`, which implements `FeedReader` with its clock frozen at `at`
- `tests/fixtures/feed/obs_<YYYYMMDD>_<HH>.jsonl.gz`
- `tests/fixtures/feed/SCENARIOS.md`
- `tests/feed/test_fixture.py`

**Decisions:**

- Pick a weekday hour with all lines running. Keep the file under 10 MB; if it's bigger, use 30 minutes instead.
- `SCENARIOS.md` lists at least 5 facts B6 turns into tests. Each is car X on train V, trip T, stopped at parent station P at time t, with coordinates. Include:
  - one car and its train at two different stations 6+ minutes apart
  - two cars on the same train
  - one Green Line car
- `FixtureFeed.snapshot_age_s()` returns 0 and `is_replay()` returns True.

**Tests:**

- A snapshot rebuilt from the fixture at time T matches a DB query of the same hour at T, comparing sets of `(car_label, vehicle_id)` seen in the 60 s before T.
- Every `SCENARIOS.md` fact is asserted against `load()`. Red-proof: shift one timestamp in the scenario and it fails.

**Live.** Load the fixture into an empty test DB and run the same per-route count query as A1 for that hour. The counts match the host DB's counts for the same hour.

---

## A4 — Cars and stations (hours 6–8)

**Goal.** A `cars` row for every observed car, and a real `StationIndex`.

**Files:** `app/feed/stations.py` (loader and `StationIndexImpl`), `app/feed/writer.py` (upsert `cars` on new labels), `app/feed/backfill_cars.py`, `migrations/101_station_indexes.sql` if needed, `tests/feed/test_stations.py`, `tests/feed/test_cars.py`.

**Decisions:**

- **Station data.** Load from V3 `/stops`, including parent stations, for the subway routes.
- **Parent stations.** Vehicles report platform-level stop ids. `parent_of()` maps them to parent stations, and every station comparison in the app uses parent ids. This is the easiest thing in the whole project to get silently wrong.
- **Adjacency.** Build `neighbors()` from each route's stop order. Confirm the order for Red (two branches) and Green (four branches) against the MBTA map. If route order can't be trusted for branches, fall back to: same line and within 1.6 km. Record which one you used in `context/A.md`.
- **Cars.** `line` comes from the route, mapping `Green-B` through `Green-E` to `Green`. `series` is the first two characters of the label. `first_seen` is the first `ts`. New cars start with a null tier.

**Tests:**

- A platform stop id resolves to its parent. Red-proof: compare raw stop ids and the test fails.
- `nearest()` on synthetic points.
- `neighbors()` across a branch point on a synthetic graph.
- After the backfill, every distinct label in `car_observations` has a `cars` row.

**Live** (on the host DB):

1. Station counts per line, checked against the map by eye and written into `context/A.md`.
2. `select count(*) from (select distinct car_label from car_observations) o left join cars c on c.label = o.car_label where c.label is null` returns 0.

---

## A5 — Rarity job (hours 8–12)

**Goal.** Tiers for every car, using the spec's smoothed formula, recomputed hourly.

**Files:** `app/rarity/job.py` (`python -m app.rarity.job`), `app/rarity/schedule.py` (hourly asyncio loop, started from `feed.start` when `FEED_EMBEDDED=1`), `tests/rarity/test_job.py`.

**Decisions:**

- **Minutes.** A car's minutes for a service day = distinct `date_trunc('minute', ts)` values on that service day.
- **Smoothing.** smoothed = (M_c + k × line_mean) / (D + k), with k = 1, where D is the number of distinct service days logged.
- **Ranking.** Rank within each line, fewest smoothed minutes first, with ties broken by label.
- **Tiers.** Assign by cumulative share of rank / n: ≤ 1% Legendary, ≤ 5% Epic, ≤ 20% Rare, ≤ 50% Uncommon, otherwise Common.
- **Provisional flag.** `tier_provisional = D < 7`.
- **What it writes.** The job writes `cars` only. It never touches `catches` or `coin_ledger`.
- **Service days.** Use `servicetime.service_date`, never your own date math.

**Tests:**

- With 2 synthetic days, a car seen on 1 day ranks rarer than one seen on both.
- With 100 synthetic cars, the tier counts are 1/4/15/30/50, within one car.
- A synthetic catch row is byte-identical before and after the job. Red-proof: add an UPDATE to `catches` in the job and the test fails.

**Live** (host DB):

1. Run the job and print tier counts per line.
2. Pick one Legendary car and show its minutes next to its line median.
3. `tier_computed_at` is within the last minute for every car.

---

## M1 — hour 12

Your branch merges first. Then rebase onto `main` and run your deferred checks:

- the embedded consumer under the real API
- B6's fixture tests passing against your fixture loader

---

## A6 — Feed health (hours 12–14)

**Files:** `app/feed/router.py`, `tests/feed/test_health.py`.

**Decisions.** `GET /health` returns:

- `snapshot_age_s`, `last_event_at` and `cars_in_snapshot`
- `observations_last_5m`, counted from the DB, not from memory, so it shows what actually landed
- `replay`

The shape is exactly `contract/examples/health.json`.

**Tests:**

- No events for 70 s on an injected clock → `snapshot_age_s` is over 60.
- `observations_last_5m` counts DB rows. Red-proof: return the in-memory count instead and the test fails.

**Live:**

1. Kill the consumer task on a dev API.
2. Within 60 s, `/health` shows a stale age and `observations_last_5m` stops growing.
3. `POST /catch` returns 503 `FEED_STALE`.

---

## A7 — Demo replay mode (hours 14–18)

**Goal.** A labelled fallback demo: the full catch path running against the recorded hour.

**Files:** `app/feed/__init__.py`, `app/feed/fixture.py`, `tests/feed/test_replay.py`.

**Decisions:**

- **Enabling it.** `FEED_MODE=replay` plus `REPLAY_FIXTURE` and `REPLAY_AT` makes `get_feed()` return a `FixtureFeed`.
- **Clock.** In replay, `now()` returns `REPLAY_AT + (wall time since process start)`, so the clock moves and stale-location checks still behave.
- **Separate database.** Replay must use its own `DATABASE_URL` (e.g. `tdex_replay`), so replayed catches never reach the real leaderboard. Refuse to start if replay points at the production database.
- **Labelling.** `is_replay()` is True, so responses carry `replay: true` and C6 shows a banner.

**Tests:**

- Replay refuses the production `DATABASE_URL`.
- The clock advances with wall time.
- A catch built from a `SCENARIOS.md` fact is accepted through `POST /catch` with `replay: true`.

**Live:**

1. Start replay on a separate DB.
2. Curl a catch for a `SCENARIOS.md` car at its listed station → 200, `replay: true`.
3. The production DB's catch count is unchanged.

## Deferred-check list to carry into M1

- B6's fixture-based invariants pass against A3.
- `LiveFeed` answers `/catch` in the merged API.
- The single writer switches cleanly at B6. Afterwards, `max(ts)` stays within 60 s of now.
