# Workload C — iOS catch flow and stations map

Branch `wl/c-ios-catch`, created from `main` after M0. C1 can start before M0, because B1 doesn't touch `ios/`.

**Owns:** everything under `ios/` except `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**`, plus `context/C.md`.

**Provides to D:** the Xcode project, the tab shell, `APIClient` and its models, `MockTransport`, and the auth session. D uses these but never edits them.

**Consumes:** the frozen contract. Until M1 everything runs against `MockTransport`. After M1 it runs against the real API.

**Human decisions to get before C2:**

- Does anyone have a paid Apple Developer membership? Sign in with Apple needs one. Without it, use the dev-handle login.
- What's the production base URL, once B6 deploys?

---

## C1 — Project, tab shell and API layer (hours 0–3)

**Goal.** A building app with three tabs and a typed API client for every contract endpoint, mocked from the contract's own example files.

**Files:**

- `ios/TDex.xcodeproj`. Created in Xcode 16+, iOS 17 deployment target, SwiftUI app lifecycle, using buildable (synchronized) folders.
- **Don't clobber the skeleton.** S0 already created every Swift file below, empty, plus D's two seam views. Create the Xcode project in a temporary folder, move only `TDex.xcodeproj` (and `Assets.xcassets` if wanted) into `ios/`, then point the app target's synchronized folder at `ios/TDex/` and the test target's at `ios/TDexTests/`. Delete the wizard's own `ContentView.swift` and `TDexApp.swift`. The only `@main` is in `App/TDexApp.swift`.
- Fill these S0 files (they exist empty):
- Under `ios/TDex/`:
  - `App/TDexApp.swift`
  - `Shell/RootTabView.swift`
  - `API/Models.swift`, `API/APIClient.swift`, `API/LiveTransport.swift`, `API/MockTransport.swift`
  - `API/Mocks/*.json` (copies of `contract/examples/`)
  - `Catch/CatchRootView.swift` (placeholder)
- `ios/TDexTests/ContractTests.swift`.
- Don't touch `ios/TDex/Collection/` or `ios/TDexTests/Collection/`. S0 already put D's seam views there, and `RootTabView` uses `DexRootView()` and `LeaderboardRootView()` as they are.

**Decisions:**

- Use buildable folders so a new file never edits `project.pbxproj`. Then open the project, add a throwaway Swift file under `Catch/`, confirm `git diff` shows no `project.pbxproj` change, and delete the file. Never use `Collection/` for this check; it's D's.
- `APIClient` is a protocol with one method per endpoint. `Transport` is injected through the environment, Mock by default in previews and tests.
- Models decode with `.convertFromSnakeCase` and ISO 8601 dates. `ReasonCode` is a Swift enum whose raw values exactly match the contract.
- The mock JSON files are copies. A test guarantees they match the contract (below).

**Tests:**

- Every file in `API/Mocks/` decodes into its model. Red-proof: rename a field in one model and the test fails.
- Each mock file is byte-identical to `contract/examples/<same name>`, read through a path relative to `#filePath`. Red-proof: edit one byte and the test fails.

**Live.**

1. Run in the simulator: three tabs appear, and the Catch tab shows "0 coins" from the mocked `/me`.
2. Paste the `project.pbxproj` check result into the report.

---

## C2 — Sign-in (hours 3–5)

**Goal.** A user signs in once, and every request carries our token.

**Files:** `Auth/AuthSession.swift`, `Auth/SignInView.swift`, `Auth/Keychain.swift`, `API/LiveTransport.swift` (attach the header), `ios/TDexTests/AuthTests.swift`.

**Decisions:**

- **Sign in with Apple path.** `SignInWithAppleButton` gets the identity token and posts it to `/auth/apple`. Our token is stored in the Keychain.
- **Dev-handle path.** If there's no paid account, show a handle text field posting to `/auth/dev` instead. It's behind a build flag, labelled "demo login".
- **Headers.** Every request after sign-in carries `Authorization: Bearer <token>`.
- **401.** Any 401 clears the Keychain and returns to the sign-in screen.

**Tests** (stub with `URLProtocol`):

- The header is attached. Red-proof: skip attaching it and the test fails.
- A 401 clears the session.
- The token survives a relaunch, by reading the Keychain again.

**Live.**

1. On a device, sign in against the mock.
2. Kill and relaunch the app: it opens straight to the tabs without signing in again.

**Deferred to M1:** a real `/auth/apple` or `/auth/dev` round trip to B2, with `users` gaining one row.

---

## C3 — Location (hours 5–8)

**Goal.** A trustworthy "last good fix", even underground.

**Files:** `Location/LocationProvider.swift`, `Location/LocationStateView.swift`, `ios/TDexTests/LocationTests.swift`.

**Decisions:**

- Request when-in-use permission only. Set `desiredAccuracy = kCLLocationAccuracyBest`.
- **Last good fix.** Keep the most recent fix with `horizontalAccuracy ≤ 150 m`. A worse new fix never replaces a better recent one unless that one is over 10 minutes old.
- **Simulated fixes.** Expose `isSimulated` from `CLLocation.sourceInformation?.isSimulatedBySoftware`. Send it with catches as a flag; the server ignores it for now.
- **State label.** For example, "Location 2 min old, ±40 m". Permission denied disables the Catch button and explains why.

**Tests** (inject fixes into the provider's logic, not into `CLLocationManager`):

- An old accurate fix followed by a new inaccurate one → the old one is kept.
- The 10-minute rule.
- Permission denied → Catch disabled.

**Live.**

1. On a device, walk inside or switch off Wi-Fi and cellular.
2. The fix age climbs and the coordinates stay the last good ones.

---

## C4 — Catch pad and result card (hours 8–11)

**Goal.** The one action in the app.

**Files:** `Catch/CatchPadView.swift`, `Catch/CatchViewModel.swift`, `Catch/ResultCardView.swift`, `Catch/ReasonCopy.swift`, `ios/TDexTests/CatchTests.swift`.

**Decisions:**

- **Number pad.** Accepts up to 4 digits, keeping leading zeros.
- **Idempotency key.** Each new attempt gets a fresh UUID. A retry after a timeout or network error reuses the same key.
- **Request body.** Sends `car_label`, the last good fix with its `fix_ts`, and the idempotency key.
- **Reason copy.** Plain words for every reason code, in one table in `ReasonCopy.swift`. For example, `TOO_FAR` → "That car isn't near you right now", and `FEED_STALE` → "MBTA data is catching up. Try again in a moment". No code ever reaches the screen.
- **Result card.** An accepted catch shows the car number, line, tier badge, coins, and "New!" on a discovery.

**Tests:**

- With `MockTransport` serving each `catch_rejected_<CODE>.json`, every code renders distinct, non-empty copy. Red-proof: remove one entry and the test fails.
- A retry after a simulated timeout sends the same key.
- A new tap after a result sends a new key.

**Live.** In the simulator, cycle the mock through accepted and all 8 rejects, and screenshot each.

---

## M1 — hour 12

Your branch merges last. Then rebase onto `main`, point `LiveTransport` at the URL your human gives you, and run the C2 deferred check.

---

## C5 — First live catch (hours 11–14, with B6)

**Goal.** The project's proof: a real catch on a real train.

**Files:** `App/Config.swift` (base URL per build configuration), plus fixes only if the live run finds bugs.

**Live** (this is the done condition):

1. On a real train, catch the car you're in → accepted, with tier and coins shown.
2. B confirms the `catches` row and ledger rows in production.
3. From somewhere away from that train, try a car you just saw in the feed → the too-far message.
4. Paste both screenshots and B's SQL output into the report.

---

## C6 — Rough edges and the replay banner (hours 14–18)

**Files:** `Catch/*`, `Shell/*`, `ios/TDexTests/ResilienceTests.swift`.

**Decisions:**

- **Offline.** Losing network mid-catch shows "Retrying…" and retries with the same key, up to 3 times.
- **Empty states.** Each empty state gets one line of copy.
- **Replay banner.** A response with `replay: true` shows a persistent "Replay" banner on the result card.

**Tests:**

- An offline, then online sequence produces exactly one catch request with the same key reaching the mock.
- The replay banner appears only when `replay` is true.

**Live.** On a device, toggle airplane mode during a catch. B's production DB shows exactly one `catches` row for that key.

---

## Post-M1 addition: stations map (C owns all of it)

**Priority rule.** C5, the first live catch, comes first:

- Before C5 passes, work on the map only while waiting for B6 to deploy. Drop it the moment B6 is ready.
- After C5 passes, finish C6's replay banner before C10.
- If the live catch slips, the map is the first thing cut.

**Paths.** `ios/**` is already C's. E0 also gives C two backend files: `backend/app/read/stations.py` and `backend/tests/read/test_me_stations.py`. Everything else under `backend/app/read/` stays D's, including the `include_router` line E0 adds to D's `router.py`.

**Order.** The export first (no backend needed), then the endpoint (so production never serves E0's stub to a real map), then the map, then the sheet.

## C7 — Map data export and bundle

**Files:** `ios/tools/export_map.py`, `ios/TDex/Map/Data/tdex_map.json` (generated), `ios/tools/test_export_map.py`.

**Decisions:**

- **Dependencies.** Python 3 standard library only: `urllib`, `json`, `argparse`. Nothing to install. Run it as `MBTA_API_KEY=… python3 ios/tools/export_map.py --out ios/TDex/Map/Data/tdex_map.json`.
- **Stations.**
  - Fetch V3 `/stops?filter[route]=<route>` for Red, Orange, Blue and Green-B to Green-E.
  - Keep parent stations only, `location_type == 1`, whose IDs look like `place-…`. If the response holds platforms instead, resolve each to its parent station.
  - Merge across routes, so one entry per station, with `lines` as the contract's `Line` values. Green-B to Green-E are all Green. Mattapan is excluded.
- **Lines.** Fetch `/shapes?filter[route]=<route>`, decode each encoded polyline, simplify with Douglas–Peucker at 10 m, drop exact duplicates, and round to 5 decimals. Target under 500 KB; report the size.
- **Output.** Exactly `contract/map_data.md`. Refuse to write if any station has no lines or any line has no paths.

**Tests** (stdlib `unittest`, with canned JSON):

- Park Street appears once with Red and Green, even though it comes back under several routes. Red-proof: skip the merge and it appears twice.
- Google's documented polyline example `_p~iF~ps|U_ulLnnqC_mqNvxq`@` decodes to (38.5, −120.2), (40.7, −120.95), (43.252, −126.453).
- Simplification keeps each path's first and last points.

**Live.**

1. Run it against the real API and report station counts per line and the file size.
2. Ask B's owner for the production query `select distinct coalesce(parent_stop_id, stop_id) from stations` (adjusted to however A stored parents; see `context/A.md`). Every bundled station ID must be in that list. Report any mismatch, since a mismatch would mean visits never light up on the map.

## C8 — `GET /me/stations` (backend, in C's carve-out)

**Files:** `backend/app/read/stations.py` (replaces E0's stub), `backend/tests/read/test_me_stations.py`.

**Decisions:**

- **Behaviour.** Exactly as `contract/api.md` and `me_stations.json` define it after E0. One row per `catches.station_id` with at least one **accepted** catch for the caller: `catches`, `cars_discovered` (distinct `car_label`), `last_catch_at`. Sorted by `last_catch_at` descending, skipping null `station_id`.
- **Reuse, don't rebuild.** Use `auth.deps.current_user` and `core.db` the same way D's routes do. Read their code as the model, but import nothing from `app/catch` or `app/feed`.
- **Setup.** Bring up the backend locally once: `make db-up`, `make migrate`, then `make test-D`, which runs `tests/read`. If that environment costs more than 20 minutes, stop and ask B's owner for help rather than working around it.

**Tests:**

- A station with accepted and rejected catches counts only the accepted ones. Red-proof: drop `verdict = 'accepted'`.
- Another user's catches never appear. Red-proof: drop the user filter.
- A null `station_id` is ignored.
- No token → 401.

**Live.** After deploy, for a user with real catches, the count of rows from `curl /me/stations` equals `select count(distinct station_id) from catches where user_id = … and verdict = 'accepted'` on production.

## C9 — Map tab

**Files:** `Map/MapRootView.swift`, `Map/MapViewModel.swift`, `Map/MapData.swift`, `Map/StationMarker.swift`, `Shell/RootTabView.swift` (add the tab), `API/APIClient.swift`, `API/Models.swift`, `API/MockTransport.swift`, `API/Mocks/me_stations.json` (if E0 didn't copy it), `ios/TDexTests/MapTests.swift`.

**Decisions:**

- **API.** Add `myStations()` to `APIClient`, additively, with no change to the signatures D uses. Add a `meStations` mock route.
- **Map data.** `MapData` decodes the bundled file once and fails loudly in debug builds if it doesn't decode.
- **Map view.** Use iOS 17 SwiftUI MapKit:
  - `Map` with a `MapPolyline` per path, stroked in the line's color.
  - An `Annotation` per station whose content is a `Button`.
  - The initial camera frames the network, and `.mapCameraBounds` keeps panning around Greater Boston.
- **Markers.**
  - Colored by line; a multi-line station is neutral with a ring of its line colors.
  - Visited stations are filled; unvisited ones are hollow.
  - Each marker has an accessibility label like "Park Street, Red and Green lines, visited".
- **Failure.** If `/me/stations` fails, the map still draws and shows "Couldn't load your visits". Never silently show everything as unvisited.

**Tests:**

- The bundle decodes, has 4 lines, and every station has at least one line.
- Every `station_id` in `me_stations.json` exists in the bundle. Red-proof: a fake ID in a test copy makes the test fail.
- Visited marking matches by ID. Red-proof: match by name and break it.
- On a mock error, the banner shows and no station is marked visited.

**Live.** In the simulator, check the lines, markers and mock visits. Then on production, the app's visited count equals C8's SQL count.

## C10 — Station sheet

**Files:** `Map/StationSheetView.swift`, `Map/MapViewModel.swift`, `ios/TDexTests/MapTests.swift`.

**Decisions:**

- A medium-detent sheet with the station name, line chips, and your catches, cars and last catch (as relative time).
- An unvisited station says "Not caught here yet".
- No live arrivals (A9 is optional and cut first).

**Tests:** a visited station shows exactly its `me_stations.json` numbers. An unvisited one shows the empty state. Red-proof: fall back to another station's stats.

**Live.** On a device, tap your real catch station: its numbers match `/me/stations`.

## Deferred-check list to carry into M1

- Real sign-in creates exactly one user (with B2).
- The real `/me` decodes with no fallback values.
- All contract mocks still byte-match `contract/` after the merge.
