# Workload D — collection and leaderboard

Branch `wl/d-collection`, created from `main` after M0.

**Owns:** `backend/app/read/**` (except `read/stations.py`, which is C's; E0 adds one `include_router` line to D's `router.py` for it, so don't remove that line), `backend/tests/read/**` (except `test_me_stations.py`, C's), `backend/tests/fixtures/seed/**`, `backend/migrations/4??_*.sql`, `ios/TDex/Collection/**`, `ios/TDexTests/Collection/**`, `README.md`, `context/D.md`.

**Provides:** `GET /me`, `GET /dex`, `GET /cars/{label}`, `GET /leaderboard`, the Dex and Leaderboard tabs, and the README and demo script.

**Consumes, read-only:**

- the tables from `000_schema.sql`
- `auth.deps.current_user` and `auth.tokens.mint` (tests only)
- `get_feed().now()`
- `servicetime`
- C's `APIClient`, models and `MockTransport`

D never edits B's or C's files, and never writes to `catches`, `coin_ledger` or `cars` outside its own test seeds.

**The trap to avoid:** D's numbers must equal what B wrote. Rejected catches never count, and coins are always a ledger sum.

**After E1:** `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**` belong to C, which restyles T-Dex and Leaderboard to the T-Dex iOS design (C11, C12). D's D4 and D5 work stays as their starting point. D's remaining iOS duty is reviewing C11 and C12 against the design.

---

## D8 — `players` on `/leaderboard` (optional, about 15 minutes)

**Files:** `app/read/leaderboard.py`, `tests/read/test_leaderboard.py`.

**Decisions.** Add `players`: the count of users with at least one ledger row in the window. It's optional in the contract after E1. It's computed fresh, not from the 30 s top-50 cache, or the cache can't go stale on it.

**Tests.** The seed's 3 users → `players == 3`. A user with no ledger rows isn't counted. Red-proof: count all `users`.

---

## D1 — Seeds and failing tests first (hours ~1–2)

**Goal.** Define "correct" for every read endpoint before writing any of them.

**Files:** `tests/fixtures/seed/seed.py`, `tests/read/conftest.py`, `tests/read/test_me.py`, `tests/read/test_dex.py`, `tests/read/test_cars.py`, `tests/read/test_leaderboard.py`.

**Decisions:**

- The seed inserts directly with SQL into a test DB built from `000_schema.sql`.
- It creates 3 users, 12 cars across Red and Orange with known tiers, accepted and rejected catches, and their ledger rows.
- Write the ledger rows exactly as B5 will: `catch` and `discovery` rows.
- Timestamps sit on purpose at window edges: one catch at 02:50 and one at 03:05 America/New_York on the same night, and one Sunday 23:00 vs Monday 03:10.
- Tests get tokens from `auth.tokens.mint`.
- Every expected number is written out literally in the tests. Don't recompute it with the same SQL the endpoint will use.

**Tests:** one file per endpoint, asserting exact values for each seeded user.

**Done when** the tests exist and fail against the stubs. Report the failures: that's the expected red. For this commit, the red-proof is the whole point.

---

## D2 — `/me`, `/dex` and `/cars/{label}` (hours 2–5)

**Files:** `app/read/router.py`, `app/read/queries.py`.

**Decisions:**

- **`/me`.**
  - `coins` = `sum(coin_ledger.delta)`.
  - `cars_discovered` = count of distinct `car_label` in accepted catches.
  - `times_ridden` = count of accepted catches.
  - It also includes the user's rank today, this week and all time, using D3's query. Until D3 lands, return null for ranks; the contract allows null.
- **`/dex?line=`.** Every row in `cars` for that line, sorted by series then label, with a `caught` flag for this user. Uncaught cars still return their tier, but no ride stats.
- **`/cars/{label}`.** Returns 404 with the contract error shape for an unknown label. Otherwise: tier, provisional flag, this user's rides, and this user's first catch (station and time).
- "Today" and "this week" come from `servicetime` applied to `get_feed().now()`.

**Tests:** D1's tests for these three endpoints pass, including:

- A user with a rejected catch of a car they never caught → `cars_discovered` excludes it. Red-proof: drop `verdict = 'accepted'` and the test fails.
- `coins` equals the ledger sum even when a `catches` row has no ledger row (a reject).

**Live.**

1. Seed the local dev DB.
2. Call `/auth/dev`, then curl all three endpoints.
3. The bodies match the D1 expected values, and their shapes match `contract/examples/`.

---

## D3 — `/leaderboard` (hours 5–8)

**Files:** `app/read/leaderboard.py`, `app/read/router.py`, `migrations/401_leaderboard_indexes.sql`.

**Decisions:**

- **Windows.** `day`, `week` and `all`. The window starts at `service_date` or `week_start` of `now`.
- **Metrics.** `coins` is the ledger sum within the window. `cars` is distinct accepted car labels caught within the window.
- **Ordering.** Score descending, then earliest time the user reached that score, then user id. Same input, same order, every time.
- **Response.** The top 50, plus the caller's own row with rank even if they're outside the top 50.
- **Cache.** Cache the top 50 per `(window, metric)` for 30 s. The caller's row is computed fresh every time and never comes from the cache.
- **Index.** `401` adds indexes on `coin_ledger (user_id, ts)` and `catches (user_id, server_ts) where verdict = 'accepted'`.

**Tests:**

- The 02:50 catch counts toward the previous service day, and the 03:05 catch counts toward the new one.
- The Monday 03:10 catch is in the new week; the Sunday 23:00 catch isn't.
- A tie resolves the same way across 5 runs.
- Two different users requesting within the cache window each get their own correct row. Red-proof: cache the whole response and the second user sees the first user's row.

**Live.** On the seeded dev DB, `curl /leaderboard?window=day&metric=coins` as two users. The top lists are identical, and each response's own row is correct.

---

## D4 — iOS Dex and car detail (hours 8–12)

**Files:** `ios/TDex/Collection/DexRootView.swift`, `DexViewModel.swift`, `CarDetailView.swift`, `CarTile.swift`, and `ios/TDexTests/Collection/DexTests.swift`. S0 creates that test folder, and D owns it from then on.

**Decisions:**

- **Layout.** Line tabs (Red, Orange, Blue, Green), and a grid grouped by series. A header shows "caught N of M".
- **Tiles.** Caught tiles show the number and a tier badge. Uncaught tiles are silhouettes with the tier badge only. Tapping a tile opens `CarDetailView`.
- **Data.** Use C's `APIClient` from the environment and never construct a transport yourself. Previews and tests use `MockTransport`.

**Tests:**

- The view model splits mock `dex_red.json` into the right caught and uncaught counts.
- An uncaught tile exposes no number. Red-proof: render the label and the test fails.

**Live.**

1. Run in the simulator: the Dex shows the mock data, and tapping a tile shows its detail.
2. `git diff --stat` shows nothing outside `ios/TDex/Collection/` and D's test folder.

---

## M1 — hour 12

Your branch merges third. Then rebase onto `main` and run your deferred checks:

- B's real ledger rows produce `/me` coins equal to their sum.
- A's real `cars` rows populate `/dex`.

---

## D5 — iOS Leaderboard (hours 12–15)

**Files:** `ios/TDex/Collection/LeaderboardRootView.swift`, `LeaderboardViewModel.swift`, `ios/TDexTests/Collection/LeaderboardTests.swift`.

**Decisions:**

- Two segmented controls: Today / Week / All time, and Coins / Cars.
- The player's own row stays pinned at the bottom when it's outside the visible top.
- Pull to refresh.

**Tests:**

- The pinned row appears when the caller's rank is over 50 and is hidden when they're in the list.
- Switching a control triggers exactly one request.

**Live.** Against merged `main` with 2 real test users, the app's ranks match `curl /leaderboard` exactly.

---

## D6 — README and demo script (hours 15–18)

**Files:** `README.md`.

**Contents:**

- What T-Dex is, in 3 sentences.
- How to run it locally, every command, copied from `make`.
- How the anti-cheat works.
- What it does not stop: spoofed GPS plus the public feed, and platform catches.
- Why rarity is "provisional": fewer than 7 days logged.
- How to run replay, and why it uses a separate database.
- A 3-minute demo script: a live catch first, with replay as a labelled fallback.

**Honesty rule.** Every number in the README must be reproducible with a command printed next to it. No claims that aren't backed by one.

**Done when** a teammate who didn't write the code runs the demo from the README alone, and you note the time it took.


## Deferred-check list to carry into M1

- `/me` coins equal B's real ledger.
- `/dex` is populated from A's real `cars` table.
- No D file imports anything from `app/catch` or `app/feed` except `get_feed`.
