# Workload B — catch API and anti-cheat

Branch `wl/b-catch` (B1 goes straight to `main`). B's owner is also the merge captain at M1 and M2.

**Owns:** `backend/app/auth/**`, `backend/app/catch/**`, `backend/tests/auth/**`, `backend/tests/catch/**`, `backend/migrations/2??_*.sql`, `deploy/**`, `context/B.md`. B1 alone also writes every file in CLAUDE.md's frozen list, because it creates them.

**Provides to others:** the scaffold, the contract, the schema, `auth/tokens.py`, `auth/deps.current_user`, and `POST /catch`.

**Consumes:** `FeedReader` and `StationIndex` from A, via `get_feed()` and `get_stations()`. Before M1, B fakes both in `tests/catch/fakes.py`.

---

## B1 — Scaffold, contract and schema (on `main`, target 45 minutes, before anyone branches)

**Goal.** Fill the S0 skeleton so all four workloads can start in parallel without ever editing the same file. Every file below already exists empty from S0. B1 fills the frozen ones for real and puts stubs in the owner files that `main.py` imports. B1 creates no new paths, except the `contract/examples/*.json` files beyond those S0 made, if more turn out to be needed.

**Files to fill:**

- The planning docs are already in from S0. Don't touch them.
- `CONTEXT.md`, with headings for log, key decisions and Up Next. Plus `context/A.md` through `context/D.md`, each just a heading and "Up Next:".
- `OWNERSHIP.toml`: a section per branch name with the globs from CLAUDE.md's ownership table.
- `scripts/check_ownership.py`, `scripts/migrate.py`, `Makefile` (targets as in CLAUDE.md), `docker-compose.yml` (TimescaleDB, image tag pinned), `.env.example`, `.gitignore` (`.env`, `__pycache__`, `.venv`, `DerivedData`, `xcuserdata`).
- `backend/pyproject.toml`: fastapi, uvicorn[standard], psycopg[binary], httpx, pyjwt[crypto], pytest, pytest-asyncio, ruff. That's the whole list, so think now about anything missing.
- `backend/migrations/000_schema.sql`, with every MVP table from the spec:
  - `car_observations`: a hypertable on `ts`, with unique `(car_label, ts)` and columns `ts`, `car_label`, `vehicle_id`, `trip_id`, `route_id`, `stop_id`, `current_status`, `lat`, `lon`.
  - `cars`: adds `tier_provisional boolean not null default true`.
  - `stations`: columns `stop_id`, `parent_stop_id`, `line`, `name`, `lat`, `lon`.
  - `users`: `auth_sub` unique, plus `handle`.
  - `catches`: unique `idempotency_key`; `verdict` in ('accepted', 'rejected'); `reason`; `tier_at_catch`; `is_discovery`.
  - `coin_ledger`: foreign key `catch_id` with unique `(catch_id, source)`.
- `backend/app/main.py`: creates the app and includes the routers `feed.router`, `auth.router`, `catch.router` and `read.router`. Its lifespan calls `feed.start(app)` and `feed.stop(app)`. Nobody edits it after M0.
- `backend/app/core/config.py` (env settings), `db.py` (connection pool and `get_conn` dependency), `types.py` (exactly as in CLAUDE.md, plus enums and dataclasses), `servicetime.py`.
- Stubs inside each owner's folder, which owners overwrite later:
  - `app/feed/__init__.py`: `NullFeed`, empty station index, no-op `start` and `stop`. Its `now()` returns UTC wall-clock time, and that's the only place this is allowed.
  - `app/feed/router.py`: `GET /health` returns `contract/examples/health.json`.
  - `app/catch/router.py`: `POST /catch` returns `catch_accepted.json`.
  - `app/read/router.py`: `/me`, `/dex`, `/cars/{label}` and `/leaderboard` return their examples and depend on `current_user`.
  - `app/auth/router.py`: `/auth/apple` and `/auth/dev` return `auth_token.json`.
- Real from the start: `app/auth/tokens.py`, which mints and verifies HS256 tokens with `JWT_SECRET` (claims `sub` = user id, `exp` = 30 days). Also `app/auth/deps.py`, where `current_user` verifies the bearer token or raises 401.
- `contract/api.md`, covering these endpoints: `POST /auth/apple`, `POST /auth/dev`, `POST /catch`, `GET /me`, `GET /dex?line=`, `GET /cars/{label}`, `GET /leaderboard?window=&metric=`, `GET /health`. Use snake_case JSON and one error shape `{"error": {"code", "message"}}`. `POST /catch` responses include `replay: bool`.
- `contract/examples/*.json`: one per response, plus `catch_rejected_<CODE>.json` for each of the 8 reason codes. The FEED_STALE example is a 503 with the error shape.
- Tests in `backend/tests/core/`: `test_servicetime.py`, `test_no_wallclock.py`, `test_ownership.py`, `test_stubs_match_contract.py`. B1 doesn't touch `ios/`. S0 created its files, and C1 creates the Xcode project.
- In `pyproject.toml`, set pytest `testpaths = ["tests"]`. Every test folder has an `__init__.py` from S0, so same-named files like `tests/feed/test_cars.py` and `tests/read/test_cars.py` don't collide.

**Decisions:**

- Stubs serve the contract example files from disk, never inline copies, so the contract and the stubs can't drift.
- `/auth/dev` exists in the contract either way. Whether production enables it is a human decision.
- `/me` rank fields (`rank_day`, `rank_week`, `rank_all`) are nullable, so D2 can ship before D3.
- `check_ownership.py` enforces only on `wl/*` branches, using the branch name to pick the `OWNERSHIP.toml` section. On `main`, and on any branch not listed, it prints a notice and passes. Merges are the captain's job.
- Reason codes in check order: `UNKNOWN_CAR`, `FEED_STALE`, `NOT_RUNNING`, `STALE_LOCATION`, `TOO_FAR`, `SAME_TRAIN`, `DUPLICATE`, `TOO_FAST`.
- `COINS = {COMMON: 10, UNCOMMON: 20, RARE: 40, EPIC: 80, LEGENDARY: 200}`, with discovery paying ×3.

**Tests (each one red-proofed):**

- **Service time.**
  - 2026-11-22 02:50 America/New_York → service date 2026-11-21.
  - 03:00 the same night → 2026-11-22.
  - A UTC input converts correctly.
  - `week_start` of a Sunday 23:00 → the previous Monday 03:00.
- **No wall clock.** Planting `datetime.now()` in a temp file under `app/catch` makes the test fail.
- **Ownership.** A fake diff on `wl/d-collection` containing `ios/TDex.xcodeproj/project.pbxproj` fails; `ios/TDex/Collection/DexRootView.swift` passes.
- **Stubs match the contract.** Each stub endpoint's response equals its example file byte for byte.

**Live verification.**

1. `make db-up && make migrate` on an empty volume. `timescaledb_information.hypertables` lists `car_observations`, and all 6 tables plus `stations` exist.
2. `make run-api`. Curl every endpoint and `diff` the body against its example file: no differences.
3. `make ownership` on `main` passes.

**Done when** all of the above hold and the commit is on `main`. Tell the team to branch.

---

## B2 — Sign-in endpoints (hours ~1–4)

**Goal.** Real `POST /auth/apple` and `POST /auth/dev`, each upserting the user and returning our token.

**Files:** `app/auth/router.py`, `app/auth/apple.py`, `tests/auth/test_apple.py`, `tests/auth/test_dev.py`.

**Decisions:**

- `/auth/apple` takes `{identity_token}`. It verifies the token against Apple's JWKS at `https://appleid.apple.com/auth/keys`, checking `iss` = `https://appleid.apple.com`, `aud` = `APPLE_BUNDLE_ID`, and `exp`.
- On success it upserts the user by `sub` and returns `mint(user.id)`.
- Cache JWKS for one hour.
- `/auth/dev` takes `{handle}` and is enabled only when `DEV_AUTH=1`; otherwise it returns 404.

**Tests:**

- Sign tokens with a locally generated RSA key and monkeypatch the JWKS fetch.
- Wrong key → 401. Expired → 401. Wrong `aud` → 401.
- Valid token signed in twice → exactly one `users` row.
- `/auth/dev` with `DEV_AUTH` unset → 404.

**Live.**

1. With `DEV_AUTH=1`, call `/auth/dev`, then `GET /me` with the token → 200 (D's stub on `main`).
2. With no token → 401.
3. `select count(*) from users` goes up by exactly one.

**Deferred to M1:** a real Apple identity token from C2's build.

---

## B3 — `verify()` as a pure function (hours 4–8)

**Goal.** All eight checks with no database, no HTTP and no clock of its own.

**Files:** `app/catch/verify.py`, `app/catch/thresholds.py`, `app/catch/geo.py` (haversine), `tests/catch/fakes.py`, `tests/catch/test_verify.py`, `app/catch/verify_cli.py`.

**Signature.**

```python
verify(req: CatchRequest, feed: FeedReader, stations: StationIndex,
       prior: list[PriorCatch], known_car: bool, now: datetime) -> Verdict
```

`Verdict` carries `accepted`, `reason`, `vehicle_id`, `trip_id`, `station_id` and `min_distance_m`.

**Thresholds** live in `thresholds.py` as named constants:

| Constant | Value |
| --- | --- |
| `FEED_MAX_AGE_S` | 60 |
| `RUNNING_LOOKBACK` | 10 min |
| `FIX_MAX_AGE` | 10 min |
| `WINDOW_BEFORE_FIX` | 3 min |
| `RADIUS_M` | 400 |
| `ACCURACY_MULT` | 2 |
| `STATION_HOPS` | 1 |
| `RIDE_WINDOW` | 20 min |
| `MAX_SPEED_MPS` | 30 |

**Decisions:**

- Check order is exactly the reason-code order, and the first failure wins.
- `station_id` on an accepted verdict is the parent station of the matching observation's stop.
- `min_distance_m` is always filled in when there are observations, rejects included. B7 needs it.

**Fakes.** Use synthetic stations `S0`–`S9`, 1 km apart along one latitude on one line, plus `FAR`, 15 km away. No real coordinates.

**Tests:** one per reason code, plus these six invariants.

- Car two stations away for the whole window → `TOO_FAR`. Red-proof: replace the proximity check with "car is running" and the test fails.
- Train stopped at the player's station 2 min before `fix_ts` → accept. The same at 5 min before → `TOO_FAR`.
- A second car on the same train and trip 5 min later → `SAME_TRAIN`.
- `S0` then `FAR` 2 min later → `TOO_FAST`.
- Feed age 90 s → `FEED_STALE`.
- A fix 11 min old → `STALE_LOCATION`, even if the train is right there.

**Live.** `python -m app.catch.verify_cli tests/catch/scenarios.json` prints a table of scenario → verdict, and it matches the expected column in the file.

**Deferred to M1:** run the same invariants on A3's real fixture (that's B6).

---

## B4 — `POST /catch` wiring and the ledger (hours 8–10)

**Goal.** The real endpoint: verify, then store, then pay, in one transaction.

**Files:** `app/catch/router.py`, `app/catch/store.py`, `tests/catch/test_catch_api.py`.

**Decisions:**

- `now` comes from `get_feed().now()`.
- `FEED_STALE` returns 503 and stores nothing.
- Accepted and rejected catches are both stored. Only accepted ones get ledger rows.
- Pay a flat 10 coins for now (×3 on discovery); B5 swaps in tiers.
- Idempotency: if the key already exists, return the stored verdict and write nothing.
- Discovery means the user has no earlier accepted catch of this `car_label`.
- The response includes `replay: get_feed().is_replay()`.

**Tests (use FastAPI dependency overrides with B3's fakes):**

- The same request twice → identical response and one ledger row. Red-proof: skip the key lookup and see two rows or an IntegrityError surface.
- A reject → a `catches` row with its reason and zero ledger rows.
- Two concurrent requests with the same key → one catch row.
- A second accepted catch of the same car → no discovery multiplier.

**Live** (local, on `main`'s NullFeed):

1. `POST /catch` for any car → `UNKNOWN_CAR` or `NOT_RUNNING`.
2. psql shows that reject row and no `coin_ledger` row.

**Deferred to M1:** the accepted path against the real feed.

---

## B5 — Coins by tier (hours 10–12)

**Files:** `app/catch/store.py`, `tests/catch/test_coins.py`.

**Decisions:**

- Read `cars.tier` inside the same transaction and copy it to `tier_at_catch`.
- A car with no tier yet (new and unranked) pays Common.
- The ledger `source` is `catch` for the base amount. A discovery adds a separate `discovery` row worth 2× base, so the total is 3× and each row stays explainable.

**Tests:**

- Rare first catch → ledger rows of 40 + 80 = 120.
- Rare repeat catch → 40.
- `UPDATE cars SET tier = 'common'` afterwards → that catch's `tier_at_catch` and ledger rows are unchanged.

**Live:**

1. Set a dev `cars` row to `rare`.
2. Use the B4 test client against the dev DB with fakes.
3. `select sum(delta)` for the user = 120.

---

## M1 — hour 12, merge captain duties

1. Merge `wl/a-feed`, `wl/b-catch`, `wl/d-collection`, `wl/c-ios-catch`, in that order.
2. After each merge: fresh DB, `make migrate`, `make test`. Any conflict means an ownership breach, so stop and find out who before resolving it.
3. Ask everyone to rebase onto `main` and run their deferred checks.

---

## B6 — Real-fixture invariants and production deploy (hours 12–14)

**Goal.** Prove `verify()` on real recorded data, then deploy so C5 can catch a real car.

**Files:** `tests/catch/test_invariants_fixture.py` (imports A3's fixture loader, read-only), `deploy/` (compose override, run script, README).

**Decisions:**

- Production runs the API with `FEED_EMBEDDED=1 FEED_WRITE=1`.
- At the moment the API starts writing, A stops their standalone logger. Coordinate live. Two writers is harmless thanks to `ON CONFLICT`, but zero writers loses data.
- The host and secrets are human decisions. The prompt states them.

**Tests:** the six invariants, rebuilt from scenarios in `tests/fixtures/feed/SCENARIOS.md`.

**Live (with C5):**

1. A phone on a real train catches a car and gets accepted.
2. In the production DB, that catch row has `verdict = 'accepted'` plus its ledger rows.
3. `GET /me` coins equals that user's ledger sum.
4. `car_observations` max `ts` is within 60 s of now, which proves the embedded writer took over.

---

## B7 — Threshold review (hours 14–18)

**Goal.** Tune the anti-cheat thresholds from real rejects.

**Files:** `app/catch/reject_report.py`, `app/catch/thresholds.py`, `tests/catch/*` (updated values only).

**Decisions.**

1. The report prints rejects grouped by reason, with `min_distance_m`, fix accuracy and fix age.
2. The humans pick the new values.
3. A follow-up prompt states those values. Claude Code only applies them and updates the tests' expected boundaries.

**Done when** the thresholds are set from logged rejects and every invariant test passes at the new boundaries, including the red-proofs.

---

## B8 — Station context on catch responses (for the T-Dex iOS design)

**Goal.** Let the app tell "No T nearby" apart from "Car invalid", and show "Red Line • Park Street" on success. All three fields are optional in the contract after E1, so C ships without them, using fallback copy.

**Files:** `app/catch/verify.py`, `app/catch/router.py`, `tests/catch/test_verify.py`, `tests/catch/test_catch_api.py`.

**Decisions:**

- **Accepted responses** include `station_id`: the parent station already on the verdict.
- **Rejected responses** for `UNKNOWN_CAR`, `NOT_RUNNING` and `TOO_FAR` include `nearest_station_id` and `train_here`, whenever the fix is valid.
  - `nearest_station_id` = `get_stations().nearest(fix)`.
  - `train_here` = any train observed stopped at or incoming to that station or its neighbors (`STATION_HOPS`), within the same window `TOO_FAR` uses.
  - Compute both even for `UNKNOWN_CAR`, which is checked before location, because the design's "No T nearby" takes precedence over the car number.
- **Other reasons** omit the fields.
- **Shape.** No change to verdict order or reason codes. Only the response gets richer.

**Tests:**

- Player at `S3` with a train stopped at `S3`, catching an unknown car → `train_here: true`, `nearest_station_id: S3`.
- The same with no train within the window → `train_here: false`. Red-proof: ignore the time window.
- An accepted catch includes `station_id`.

**Live.** On production, curl one catch while standing (or faking the fix) at a station with a train, and one at a station without. Paste both responses.

## Deferred-check list to carry into M1

- A real Sign in with Apple token, from C2.
- An accepted catch through the real `LiveFeed`, from A2.
- `FEED_STALE` triggered by a real stream stall, from A6.
