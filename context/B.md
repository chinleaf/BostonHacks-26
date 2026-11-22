# Workload B

## Log

### 2026-11-21 ~12:50 ET (hour ~0:45, M0): B1 scaffold, contract and schema

- Commit: `B1: scaffold, contract, schema and ownership check` on `main`. The hash is in the B1 report, since this entry is written before committing (no amend).
- Landed: frozen files (Makefile, compose, `.env.example`, `.gitignore`, `pyproject.toml`, `OWNERSHIP.toml`, `scripts/migrate.py`, `scripts/check_ownership.py`); `000_schema.sql` (6 tables, `car_observations` hypertable, no FEED_STALE in `catches.reason`); `app/core/*`; `main.py` with the single error shape; stub routers serving `contract/examples/` from disk; real `auth/tokens.py` and `auth/deps.py`; `contract/api.md` plus 19 example files; 85 core tests, all red-proofed.
- Example names follow S0: `car_detail.json`, `leaderboard_day_coins.json`, `error.json` (401), `catch_request.json`; new files `error_not_found.json` and `error_validation.json`.
- Removed six byte-identical root duplicates (`A (1).md` and so on) added by 7929f95, with the human's approval.
- Deferred checks: real Sign in with Apple token (B2, then M1 with C2); accepted catch through A's LiveFeed (M1); FEED_STALE from a real stream stall (A6, then M1); `make test-C` once C1 creates the Xcode project.

Up Next: B2 sign-in endpoints

### 2026-11-21 ~13:20 ET (hour ~1:15, M0): B1b force LF line endings and pin ruff

- Landed: root `.gitattributes` (`* text=auto eol=lf`, plus binary rules for png/jpg/gz and `-text` for xcassets), added to `[frozen].paths` in `OWNERSHIP.toml`; `ruff==0.17.6` pinned in `backend/pyproject.toml`. Renormalizing changed no other tracked file.
- CRLF fix verified in a fresh `core.autocrlf=true` clone: 0 files contain `\r` and `make test` passes. A clone at B1 (5da4d3d) had 59 such files and 23 failing tests.
- Deferred checks unchanged from B1.

Up Next: B2 (needs WSL2 or a containerized API; see Concerns)

### 2026-11-21 ~14:05 ET (hour ~2:00): B2 sign-in endpoints

- Commit: `0671b64 B2: sign-in endpoints` on `wl/b-catch` (branched from `cf478ff`). Not pushed.
- Landed: `app/auth/apple.py` checks the identity token against Apple's JWKS. It accepts RS256 only and requires `iss` = `https://appleid.apple.com`, `aud` = `APPLE_BUNDLE_ID`, `exp` and `sub`. Keys are cached for 1 h, and an unknown `kid` triggers at most one refetch per 60 s.
- `app/auth/router.py`: `/auth/apple` upserts the user by `auth_sub` = `apple:<sub>`, with default handle `rider_<sha256(sub)[:10]>`. `/auth/dev` upserts `dev:<handle>` and returns 404 `error_not_found.json` unless `DEV_AUTH=1`, checked before body validation. `serve_example` and `CONTRACT_DIR` stay in `auth/router.py` because the stub routers import them.
- Tests: `tests/auth` has 30 tests, all passing, with a migrated `TEST_DATABASE_URL` and a fake JWKS signed by a locally generated RSA key. Red-proofs: removing each check made its test go red, covering aud, exp, signature, HS256, the DEV_AUTH gate, the upsert and the JWKS cache.
- `tests/core`: 82 passed, 3 failed. Two failures are expected: `test_stub_serves_example_byte_for_byte[/auth/apple]` and `[/auth/dev]` still assert the B1 stub bytes, and the merge captain must drop them on `main`. The third was already on `main`: `test_every_tracked_path_has_exactly_one_owner` fails on the unowned `context/B (1).md` (from `cf478ff`).
- Live, on the dev DB: users went 0 → 1. `/auth/dev` → 200; the token on `GET /me` → 200; no token → 401; signing in again → still 1 row; a garbage Apple token → 401. With `DEV_AUTH` unset, `/auth/dev` → 404 and no row. The real Apple JWKS fetched 3 keys, and all parse as RS256.
- Deviation: if Apple is unreachable, `/auth/apple` returns 503 `APPLE_UNAVAILABLE` in the error shape. That code is not in `contract/api.md` yet.
- Windows notes: use `127.0.0.1`, not `localhost`, in DB URLs, because `localhost` costs about 2.5 s per connection. psycopg async needs a SelectorEventLoop: the tests pass `loop_factory` to TestClient, but `make run-api` still uses uvicorn's Proactor loop on Windows.
- Deferred checks: a real Apple identity token from C2 (M1); everything else unchanged from B1.

Up Next: B3 `verify()` as a pure function

## Local dev environment (shared Docker DB): read before running tests

Each machine runs its own dev-only TimescaleDB (`docker compose`, service `db`). Nothing is shared between teammates. Known hazards, worst first:

1. **The database used to be reachable from the LAN. Fixed on `main` by B1c (`37e7db9`).** `docker-compose.yml` now publishes `"127.0.0.1:5432:5432"`, so the committed `tdex`/`tdex` login only works from the same machine. A container created before B1c still listens on every interface until it is recreated: if `docker compose ps` shows `0.0.0.0:5432`, run `docker compose up -d db` (the data volume persists). Rechecked 2026-11-22 on the Windows dev machine: `127.0.0.1:5432` connects, and the Wi-Fi IP is refused. Production (`deploy/docker-compose.prod.yml`, project `tdex-prod`) is a separate project and also binds `127.0.0.1` only.
2. **Tests on one checkout collide.** B's tests (`tests/auth`) and D's tests (`tests/read`) both truncate `users`, `catches` and `coin_ledger`. If two agents run them against the same `tdex_test` at once, they wipe each other's rows mid-run and fail at random. Give each workload its own test DB, e.g. `TEST_DATABASE_URL=postgresql://tdex:tdex@127.0.0.1:5432/tdex_test_b` (B's conftest creates the database if it is missing).
3. **The schema drifts across branches.** The volume persists, and `schema_migrations` remembers files applied on other branches (`migrate.py` warns "recorded but missing on disk"). Run `make db-reset && make migrate` after switching branches, and always at M1/M2.
4. **Port 5432 may be taken.** A natively installed Postgres on 5432 makes `db-up` fail, or your app connects to the wrong server. Stop the native service, or remap the port locally without committing the change.
5. **The compose project is named after the folder.** Container and volume names derive from the folder name (`bostonhacks-26`), so two checkouts with the same folder name share one database.
6. **Windows specifics:**
   - Start Docker Desktop before `make db-up`.
   - Use `127.0.0.1`, not `localhost`, in `DATABASE_URL` and `TEST_DATABASE_URL` (`localhost` adds about 2.5 s per connection, so test runs look hung).
   - psycopg async can't run on the Proactor event loop. Tests pass a SelectorEventLoop `loop_factory` to TestClient, but `make run-api` doesn't, so use WSL2 or a SelectorEventLoop launcher for live API checks.
7. **The local DB is not production.** Local data differs from person to person, and tests seed their own. Never point the `tdex`/`tdex` credentials at production. The production host and its secrets are human decisions.
8. **Docker Desktop is heavy.** WSL2 can use several GB of RAM. `docker compose stop db` frees it and keeps the data; `docker compose down -v` (= `make db-reset`) deletes it.

Handoff: `README.md` is owned by D. D's agent 3 should copy this section into the README's local-setup part. B doesn't edit `README.md`.

### 2026-11-21 (hour ~3): B2b Apple failures are always 401

- Landed on `wl/b-catch` (created from `main` at B1c `37e7db9`; B2 itself went straight to `main`). `/auth/apple` now returns the contract's 401 (`error.json`) when Apple's JWKS is unreachable, where it used to return 503 `APPLE_UNAVAILABLE`, which is not in the frozen contract. An empty `APPLE_BUNDLE_ID` also returns 401; it used to be an unhandled `MissingSetting`, i.e. a 500. The specific reason is logged at WARNING and the token never is.
- Kept as B2 shipped them (harmless): 10-hex-char Apple handle (`rider_` + 10), 60 s rate limit on unknown-`kid` refetches, `expires_at` read back from the minted token instead of a `tokens.expiry()` helper.
- Local dev: use `127.0.0.1` in `.env` (see B1c). With `localhost`, the DB tests hang on Windows.
- Deferred checks: a real Apple identity token from C2 (M1); everything else unchanged from B1.

Up Next: B3 `verify()` as a pure function

### 2026-11-21 (hour ~4): B3 verify() as a pure function

- Landed on `wl/b-catch`: `app/catch/verify.py` (eight checks in `ReasonCode` order, first failure wins; no I/O, no clock, one `snapshot_age_s()` and one `trains_with_car()` call), `thresholds.py`, `geo.py` (haversine), `verify_cli.py`, `tests/catch/fakes.py` (synthetic S0–S9 1 km apart plus FAR 15 km north), `tests/catch/scenarios.json` (13 scenarios), `tests/catch/test_verify.py` (48 tests).
- Semantic decisions:
  - Radius = `max(RADIUS_M, ACCURACY_MULT * accuracy_m)`, capped at `ACCURACY_MULT * RADIUS_M` (800 m): `accuracy_m` is client-controlled.
  - Station rule only if the fix is within the radius of its nearest station; otherwise an off-line fix would match any train near "its" station. All station comparisons use parent ids.
  - `FIX_MAX_FUTURE` = 60 s (added): a future-dated fix is `STALE_LOCATION`, so it can't slide the proximity window.
  - `SAME_TRAIN` = an accepted catch of a *different* car on the same vehicle+trip within `RIDE_WINDOW`; `DUPLICATE` = the same car within `RIDE_WINDOW`, whatever the trip.
  - `TOO_FAST` considers all priors, accepted or rejected, since every attempt reports a position.
  - `min_distance_m` is set on every verdict from `STALE_LOCATION` onward (window observations, else all observations), for B7.
- Tested on the Windows clone, not WSL: B3 has no DB, HTTP or clock, so WSL wasn't needed.
- Deferred checks: the invariants on A3's real fixture (B6); a real Apple token from C2 (M1); accepted catch through LiveFeed (M1); FEED_STALE from a real stall (A6, then M1); `make test-C` once C1 lands.

Up Next: B4 POST /catch wiring and the ledger

### 2026-11-21 (hour ~4.5): B3b TOO_FAST counts accepted priors only

- Changed: check 8 (`TOO_FAST`) now skips rejected priors. A rejected attempt may be a poor GPS fix, and `PriorCatch` has no accuracy field (`types.py` is frozen), so counting it could lock an honest player out for up to `RIDE_WINDOW`. Accepted priors passed the proximity check, so their positions are trusted. Window, radius and speed rules are unchanged; no threshold changed.
- Tests: new `test_too_fast_ignores_rejected_prior_so_honest_player_is_not_locked_out` and `test_too_fast_still_catches_teleport_after_accepted_prior`. Four existing TOO_FAST cases (incl. invariant 4's scenario) used a rejected prior and now use an accepted one on another vehicle and trip. New scenario `too_fast_ignores_rejected_prior` (14 scenarios).
- Note for B7: `min_distance_m` is the distance to the nearest observation in the proximity window (else in all fetched observations), **not** to the matched observation, which is chosen closest in time.
- Deferred checks unchanged from B3.

Up Next: B4

### 2026-11-21 (hour ~5): B4 POST /catch with store, idempotency and ledger

- Landed on `wl/b-catch`: real `POST /catch` in `app/catch/router.py`, with all SQL in `app/catch/store.py`. It reads `now = feed.now()` once, then in one transaction: takes a per-user `pg_advisory_xact_lock`, looks up the idempotency key (another user's key gives 422), runs `verify()`, then inserts the `catches` row (`on conflict (idempotency_key) do nothing`). Accepted catches get ledger rows: `catch` = BASE (10), plus `discovery` = 2×BASE on a first catch of that car. `FEED_STALE` raises 503 and stores nothing; the DB's reason check refuses it too. Never SQL `now()`. `build_response` serves fresh and stored results identically and never exposes `min_distance_m`.
- `feed_dep` / `stations_dep` are the injection points; tests override them with B3's fakes plus a `ClockedFeed`.
- DB setup: Windows clone, Docker Desktop TimescaleDB (`127.0.0.1:5432`), tests on `tdex_test`. The live check ran uvicorn from a SelectorEventLoop launcher (`make run-api` uses Proactor on Windows, which psycopg async can't use).
- **Blocked on main:** frozen `tests/core/test_stubs_match_contract.py` still expects stub bytes from `POST /catch`, so `make test-B` has 1 failure on this branch, the same situation B1c fixed for `/auth/*`. The merge captain must drop that case on `main` before M1.
- Deferred: the accepted path against the real feed (M1).

Up Next: B5 coins by tier

### 2026-11-21 (hour ~6): B5 coins by tier with tier frozen at catch time

- Landed on `wl/b-catch` (after the human merged `origin/main`, bringing in B1d and B1e): `insert_catch` copies `cars.tier` into `catches.tier_at_catch` in the same insert, inside the per-user-locked transaction (NULL for rejects and for unranked cars). `insert_ledger` pays `COINS[tier_at_catch]` (unranked pays Common), plus a `discovery` row of 2× on a first catch. `build_response` reads `tier` from `tier_at_catch`, never the current `cars` row, so a retry after a re-rank is byte-identical. `BASE = 10` is gone. No code path UPDATEs `catches` or `coin_ledger`.
- B4's API tests now expect rare values (`COINS[Tier.RARE]`), because their seeded cars are rare.
- DB setup unchanged from B4 (Windows clone, Docker Desktop, `127.0.0.1`).
- Live: one Rare discovery for `btest1` in the dev DB → `tier_at_catch` rare, `sum(delta)` 120 (`catch` 40 + `discovery` 80); cleaned up afterwards.
- Deferred: accepted path through LiveFeed (M1), real Apple token (M1), FEED_STALE from a real stall (A6, then M1), B6 fixture invariants, `make test-C`.

Up Next: M1 merge (B is merge captain), then B6

### 2026-11-21 (hour ~13): B6a anti-cheat invariants on A3's recorded fixture

- Landed on `wl/b-catch` (fast-forwarded to M1 `main`, `ba28bab`): `tests/catch/test_invariants_fixture.py`, tests only. It replays `obs_20261121_21.jsonl.gz` through `FixtureFeed(at=now)` with A4's real `StationIndexImpl.from_json()` (committed `stations.json`, no network or DB). All 5 `SCENARIOS.md` facts are hard-coded with their line numbers, and a test checks every field still appears in that fact's block. Covered: accept with platform→parent mapping (Orange and Green-D), the station rule alone (player at Mass Ave, train reported at Back Bay 729+ m away), TOO_FAR two stations on, inside versus outside the window before the fix, SAME_TRAIN (1550 after 1448), TOO_FAST (Reservoir to State in 2 min), FEED_STALE (age adapter 90 s), STALE_LOCATION, and an end-to-end `POST /catch` on `FixtureFeed` (accepted, `place-masta`, `replay: true`, ledger 40 + 80).
- `k = 6`: a fix at Mass Ave 6 min after 1406 stopped there is TOO_FAR; at 5 min it still matches Back Bay by the station rule (B3's synthetic case was 5 min).
- Real data didn't support invariant 1 as written for Orange: the fixture writes a row only on a stop or status change, and 1406 left Mass Ave 66 s after STOPPED_AT, so a fix at t + 1 min matches the 21:15:34 IN_TRANSIT_TO Back Bay row and the catch is stored at `place-bbsta`. The test pins that, with its precondition; the STOPPED_AT-time request proves `place-masta`. Green-D at t + 1 min is still stopped at Reservoir and maps as expected. Thresholds and `verify.py` unchanged (B7).
- Deferred: accepted catch through LiveFeed in production (B6b with C5), real Apple token (C2), FEED_STALE from a real stall (A6), `make test-C`.

Up Next: B6b production deploy (waiting on host/secrets/auth-dev decisions)

### 2026-11-21 (hour ~14): B6b production deploy files

- Human decisions: production runs on Mohamed's Mac, reached through a Cloudflare quick tunnel (HTTPS, cellular). Secrets generated on the host, `MBTA_API_KEY` pasted by hand, `/auth/dev` enabled in production, and A stops the standalone logger live when production starts writing.
- Landed in `deploy/`: `env.example`, `init_env.sh` (writes gitignored `deploy/.env` with a fresh `JWT_SECRET` and DB password, prints neither, refuses to overwrite), `docker-compose.prod.yml` (project `tdex-prod`, volume `tdex_pg_prod`, `127.0.0.1:5433`), `run.sh` (prod DB, migrate, uvicorn on 127.0.0.1 with `FEED_EMBEDDED=1 FEED_WRITE=1`; reads only `deploy/.env`), `tunnel.sh` (cloudflared), `verify.sh` (writer age < 60 s, latest catches with ledger rows, `/me` coins == ledger sum), and a runbook `README.md`.
- Dry run on the Windows dev box (stand-in for `run.sh`, which targets the macOS venv): prod DB up on 5433 beside dev 5432, migrate applied then skipped on rerun, `verify.sh` failed correctly with no writer, then passed (age 0, catch=40,discovery=80, `/me` 120 == ledger 120) after seeding one row; bad handle refused. Embedded writer not exercised: no MBTA key on this machine. Throwaway stack and env removed.
- Deferred (needs Mohamed's Mac and C5): the B6 live run on a real train, the embedded writer taking over from A's logger.

Up Next: B6 live run with Mohamed and C5, then B7 threshold review

### 2026-11-22 (hour ~15): B6bb move A's logged history into production

- Human facts: A's standalone logger runs on A's own computer against A's local DB, which holds every hour logged so far; production stays on Mohamed's Mac (`tdex-prod`, 127.0.0.1:5433). Without a move, production would start with empty `car_observations` and `cars` (rarity from minutes, UNKNOWN_CAR for unseen cars).
- Landed in `deploy/`: `export_history.sh` (read-only, `default_transaction_read_only=on`; `car_observations`, `cars`, `stations` as CSV plus `manifest.txt` into `tdex_history_<stamp>.tar.gz`, stamp from the DB clock) and `import_history.sh` (production only, refuses if `tdex-prod` db is down; one psql session and one transaction, CSVs streamed inline as COPY FROM STDIN into staging tables; stations and car_observations ON CONFLICT DO NOTHING; cars upsert keeps the earliest `first_seen` and an existing tier; checks distinct cars and min(ts) against the manifest). `verify.sh` gained a history line. README rewritten around the cutover.
- Cutover order: (1) Mac `run.sh`, wait for `verify.sh` writer < 60 s twice a minute apart; (2) A stops the logger; (3) A runs `export_history.sh`; (4) AirDrop/USB the file; (5) Mac `import_history.sh <file>`; (6) Mac rarity job against production; (7) Mac `verify.sh`.
- Proof on this machine with a throwaway prod DB: import 1 inserted 45 of 50 observations (5 pre-seeded duplicates), A1 → first_seen 10:00 tier rare, A2 → first_seen 11:00 tier epic kept, A3 inserted; import 2 inserted 0 everywhere and counts plus a cars checksum were identical; red-proof without ON CONFLICT hit a unique violation and rolled back. Throwaway DB, volume, env and dev seed rows removed.

Up Next: B6c run on Mohamed's Mac with A and C5

### 2026-11-22 (hour ~22): B8 station context on catch responses

- Landed on `wl/b-catch` (contains E1 `a081e01` via the merge of `origin/main`): `UNKNOWN_CAR`, `NOT_RUNNING` and `TOO_FAR` rejects carry `nearest_station_id` and `train_here`, appended after `replay` exactly as E1's variants show; every other response omits them. Pure `station_context()` in `verify.py` (fix validity = the STALE_LOCATION rules, nearest parent, radius guard, `STOPPED_AT`/`INCOMING_AT` at that station or a 1-hop neighbor within `[fix_ts - WINDOW_BEFORE_FIX, now]`). `verify()`'s body is unchanged; its radius line is repeated in `_radius()` and a test proves both give the same accept/reject boundary. Accepted responses keep `station_id` (tested, unchanged).
- Deviations from the plan's file list, both needed: `store.py` gets `fetch_nearby_observations()` (the frozen `FeedReader` has no "trains at a station" query, and `UNKNOWN_CAR` has no car for `trains_with_car`), and migration `200_catch_station_context.sql` stores the two values so a retry is byte-identical.
- `current_status` in A's recorded hour: exactly `STOPPED_AT`, `INCOMING_AT`, `IN_TRANSIT_TO`, no nulls.
- Tests: `make test-B` 226 passed (207 before), `make test` 382. Red-proofs: no window, no radius guard, context for every reason, and recomputing instead of storing each fail their tests; restored, pass.
- Live (dev DB, TestClient with a real StationIndexImpl from seeded rows and a feed clocked at DB now()): unknown car at LIVE_A with a stopped train → `train_here: true`; at LIVE_B (3 km away) → `false`; both stored; seed cleaned up.
- Deferred: the same two curls on production after B6c; the "player's nearest station" label for accepted catches (team decision) still needs its own prompt, since B8 keeps `verify()` frozen.

Up Next: B6c / B7

### 2026-11-22 (hour ~22): B6bc runbook backfills cars before rarity and uses real /health

- `deploy/run.sh jobs` (new subcommand, cutover step 6): against the production DB, with `run.sh`'s own `deploy/.env` and `DATABASE_URL`, it runs A's `python -m app.feed.backfill_cars`, then `python -m app.rarity.job`, then prints tier counts per line. Both of A's modules are called unchanged; both are idempotent (backfill only adds missing cars and only moves `first_seen` earlier; rarity recomputes the same tiers, only `tier_computed_at` advances). `jobs` needs only `PROD_DB_PASSWORD`; the server path still requires `JWT_SECRET` and `MBTA_API_KEY`. The venv is found under `bin/` or `Scripts/`.
- README: step 6 is `deploy/run.sh jobs`; step 1 checks A6's real `/health` (`snapshot_age_s` < 15) as "API consuming", and keeps `verify.sh` as the proof rows land. Order of steps 1–5 and 7 unchanged.
- Proof on a throwaway prod DB: car A9 only in `car_observations`; step 6 inserted its `cars` row and tiered it, 0 observed cars without a row, 0 null `tier_computed_at`; a second run inserted 0 with identical counts. Red-proof: rarity alone left A9 with no row (25 orphan observations); the full step 6 fixed it. Cleaned up.

Up Next: B6c live run on Mohamed's Mac

## M2 captain tasks (frozen files, do on main at M2)

- contract/api.md: replace the accepted-catch `station_id` sentence
  ("on an accepted catch it is the parent station of the matched train, as in catch_accepted.json")
  with: "on an accepted catch it is the parent station nearest the player's fix when the fix is
  within the match radius and that station serves the car's line, else the matched train's station."
- Optional: note in contract/api.md that `station_name` is looked up at response time, not stored.

### 2026-11-22 (B6c, live): real catches in production

- Done-condition 7: Nov 22, two real catches from an iPhone as `damian` at Boston University Central (catches 14 and 16, cars 3624 and 3634, not simulated). Ledger `catch`=10 and `discovery`=20 each. `/me` coins 90 = ledger sum 90, including <the third accepted catch, from the query above>. `car_observations` show the car stopped at the stop within about 4 s of the fix. `SAME_TRAIN` rejected the coupled cars 3857 and 3894, and `UNKNOWN_CAR` rejected 8493; none paid. `deploy/verify.sh damian` OK.
### 2026-11-22 (hour ~23): B7a read-only reject report for threshold review

- Landed: `app/catch/reject_report.py` (`python -m app.catch.reject_report [--database-url URL] [--hours N] [--exclude-handle H ...] [--csv]`) and `tests/catch/test_reject_report.py`. Read-only is enforced (`default_transaction_read_only=on`); `--hours` is anchored to the newest catch's `server_ts`, never the clock; all aggregation is SQL with `percentile_disc`; `build_report()` returns plain data. Sections: header (DB host/name, window, current thresholds), verdicts and reasons in `ReasonCode` order, per-reason distance/accuracy/fix-age percentiles plus `train_here` share, TOO_FAR near-miss histogram vs `RADIUS_M` (800 m cap marked), accepted distances (how many over `RADIUS_M`, i.e. station-rule accepts), stale-fix ages, TOO_FAST accuracy. Empty sections print `(none)`.
- Per-reason stats keep any unexpected reason group (appended after `ReasonCode` order) rather than silently dropping it; that is what makes the verdict-filter red-proof visible.
- Tests: `make test-B` 238 passed (226 before). Red-proofs: no verdict filter (accepted rows leak in as a `None` group), `percentile_cont` (p10/p50/p90 = 190/550/910), and `--exclude-handle` ignored each fail; restored, pass.
- Live (dev DB, 18 seeded rows under `b7a_seed`): full report as expected; `--exclude-handle b7a_seed --csv` gives `(none)` in every data section; seed removed (0 catches left).
- Production, after B6c (humans, on Mohamed's Mac, prod clone, `wl/b-catch`):
  `( set -a; . deploy/.env; set +a; export DATABASE_URL="postgresql://tdex:${PROD_DB_PASSWORD}@127.0.0.1:${PROD_DB_PORT:-5433}/tdex"; cd backend && .venv/bin/python -m app.catch.reject_report --exclude-handle b6c_probe )`
  Add `--hours N` for recent play only and `--csv > rejects.csv` for a spreadsheet. Pick B7b's values from it.
- Hazard 1 ("dev DB reachable from the LAN") was already corrected in `992eda4`: bound to 127.0.0.1 since B1c (`37e7db9`); recreate a `0.0.0.0:5432` container with `docker compose up -d db`.

Up Next: B7b, once the humans pick values from the production report

### 2026-11-22 (hour ~24): B9 accepted catches show the player's nearest station

- Rule: an accepted catch's `station_id` is the parent station nearest the player's fix if the fix is within `_radius()` of it and it serves the car's line; otherwise the train's matched station, as before. The matched station is stored in the new `catches.matched_station_id` (migration `201`); it is not in the response.
- Landed: `player_station()` in `verify.py` (pure; shares `_nearest_station()` with B8's `station_context()`, whose tests pass unchanged); `verify()`'s body untouched. The router reads `cars.line` for accepted catches; `insert_catch` stores both columns. Rejects are unchanged (SAME_TRAIN / DUPLICATE / TOO_FAST still store verify()'s matched station in `station_id`, as since B4) and store `matched_station_id` NULL. Retries return the stored value.
- Note for D (and C8): `/cars/{label}`'s `first_catch.station_id` and `/me/stations` now show the player's station for new catches; older rows keep the train's station.
- Tests: `make test-B` 249 passed (238 before). Red-proofs: storing `verdict.station_id` (station-rule accept labelled S1, not S0) and dropping the line check each fail; restored, pass.
- Live (dev DB via TestClient, A's StationIndexImpl from seeded LIVE_A/LIVE_B with an edge, A's LiveFeed clocked at DB now()): 9991 caught at LIVE_A with the train at LIVE_B → accepted, `station_id` LIVE_A ("Live Alpha"); row `LIVE_A|LIVE_B`; seed removed.
- Deferred: the same check on production after B6c. At M2 the captain should reword `contract/api.md`'s accepted `station_id` line (it says "the parent station of the matched train").

Up Next: B6c / B7b
