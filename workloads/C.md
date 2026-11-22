# Workload C — iOS app (catch, map, T-Dex, leaderboard)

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

## Post-M1: build the app to the T-Dex iOS design

**Design source:** https://claude.ai/artifact/HwayCtYsKPBF4JmvFyXyqy ("T-Dex iOS"), with 8 artboards. When a prompt and the design disagree on looks, the design wins. When they disagree on data or behaviour, this plan wins, because the design shows placeholder numbers: a flat "+50", "1,284 players", "218 cars".

**What the design changes:**

- **Three tabs:** Map (home), T-Dex and Leaderboard. The Catch tab is gone; catching happens in a card at the bottom of the Map.
- **Map top bar:** a points pill, a "% completed" ring, and a trophy button that opens Leaderboard.
- **Catch outcomes:**
  - a "+N points" success modal
  - a red "No T nearby" banner when there's no train at your stop
  - a red "Car invalid" banner when there's a train but that car isn't on it
- **T-Dex** shows only found cars, per line, with a line selector and progress.
- **Leaderboard** is all-time points only, with a podium and your own row pinned.
- **Fog of war** and **nearby place pins** (café, shops, food), each with a card.

**Ownership.** E1 moves `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**` from D to C, so C can restyle T-Dex and Leaderboard. Run E1 on `main`, after E0, before C11.

**Order and cut lines.** C5, the first live catch, still comes first. Everything below assumes it has passed.

1. C5: first live catch (unchanged)
2. C7: map data export (unchanged)
3. C8: `GET /me/stations` (unchanged)
4. C9: Map home and the new tab shell
5. C10: catch card on the Map
6. C6: rough edges and replay banner, applied to the new catch card

**Must-have line.** A demo-ready app.

7. C11: T-Dex restyle
8. C12: Leaderboard restyle

**Good-demo line.**

9. C13: fog of war
10. C14: nearby places

**Capacity.** That's 10 commits for one person. If C falls behind, cut from the bottom of the list. D4's Dex and D5's Leaderboard already work, so C11 and C12 are polish, not blockers.

**Backend this design needs from others** (C codes against optional fields, so nothing blocks):

- **B8 (B).** `station_id` on accepted catches, for the "Red Line • Park Street" chip. On rejects, `nearest_station_id` and `train_here`, which is what separates "No T nearby" from "Car invalid".
- **D8 (D, optional, ~15 min).** `players` on `/leaderboard`, for "1,284 players". Without it, the subtitle just says "total points".

The old C7–C10 "stations map" section is replaced by this one. There is no station sheet, because the design doesn't have one.

---

## C7 — Map data export and bundle

**Files:** `ios/tools/export_map.py`, `ios/TDex/Map/Data/tdex_map.json` (generated), `ios/tools/test_export_map.py`.

**Decisions:**

- **Dependencies.** Python 3 standard library only: `urllib`, `json`, `argparse`. Run it as `MBTA_API_KEY=… python3 ios/tools/export_map.py --out ios/TDex/Map/Data/tdex_map.json`.
- **Stations.**
  - Fetch V3 `/stops?filter[route]=<route>` for Red, Orange, Blue and Green-B to Green-E.
  - Keep parent stations only (`location_type == 1`, `place-…` IDs), resolving any platform to its parent.
  - Merge across routes into one entry per station, with `lines` as the contract's `Line` values. Green-B to Green-E are all Green; Mattapan is excluded.
- **Lines.** `/shapes?filter[route]=<route>`, decode each polyline, Douglas–Peucker at 10 m, drop duplicates, round to 5 decimals. Stay under 500 KB.
- **Output.** Exactly `contract/map_data.md`. Refuse to write if any station has no lines or any line has no paths.

**Tests** (stdlib `unittest`, canned JSON):

- Park Street appears once with Red and Green. Red-proof: skip the merge.
- Google's polyline example `_p~iF~ps|U_ulLnnqC_mqNvxq`@` decodes to (38.5, −120.2), (40.7, −120.95), (43.252, −126.453).
- Simplification keeps each path's first and last points.

**Live.**

1. Report station counts per line and the file size.
2. Every bundled station ID appears in production's parent station IDs; get the query output from B's owner. Report any mismatch.

## C8 — `GET /me/stations` (backend, in C's carve-out)

**Files:** `backend/app/read/stations.py` (replaces E0's stub), `backend/tests/read/test_me_stations.py`.

**Decisions:**

- **Behaviour.** Exactly as `contract/api.md` and `me_stations.json` define it. One row per `catches.station_id` with at least one **accepted** catch for the caller, carrying `catches`, `cars_discovered` and `last_catch_at`. Sorted by `last_catch_at` descending; null `station_id` skipped.
- **Reuse.** Use `auth.deps.current_user` and `core.db` the way D's routes do. Import nothing from `app/catch` or `app/feed`.
- **Setup.** `make db-up`, `make migrate`, `make test-D`. If that costs more than 20 minutes, stop and ask B's owner for help.

**Tests:**

- Accepted only. Red-proof: drop `verdict = 'accepted'`.
- Another user's catches are excluded. Red-proof: drop the user filter.
- A null `station_id` is ignored.
- No token → 401.

**Live.** The row count from `curl /me/stations` equals the production SQL `count(distinct station_id)` for that user's accepted catches.

## C9 — Map home and the new tab shell

**Goal.** The design's "Map (home)" artboard, minus the catch card (C10), fog (C13) and place pins (C14).

**Files:**

- `Shell/RootTabView.swift` and `Shell/AppRouter.swift` (new)
- `Map/MapRootView.swift`, `Map/MapViewModel.swift`, `Map/MapData.swift`, `Map/StationMarker.swift`, `Map/TopBarView.swift`
- `API/APIClient.swift`, `API/Models.swift`, `API/MockTransport.swift`, `API/Mocks/me_stations.json`
- `ios/TDexTests/MapTests.swift`

**Decisions:**

- **Tabs.** Exactly three, in this order: Map, T-Dex, Leaderboard, with the design's icons and labels.
  - `AppRouter` is an `@Observable` with `selectedTab: AppTab` (`.map`, `.tdex`, `.leaderboard`), injected through the environment. The trophy button, T-Dex's "Go to the map", and Leaderboard's back chevron all set it.
  - Remove the Catch tab. Keep `CatchViewModel` and its C4 tests; C10 reuses them.
- **API.** Add `myStations()` to `APIClient`, additively. Add a `meStations` mock route.
- **Map:**
  - `Map` with `.mapStyle(.standard(emphasis: .muted, pointsOfInterest: .excludingAll))`.
  - A 5-pt `MapPolyline` per path, in its line color.
  - `UserAnnotation()` for you.
  - Station dots: small white circles with a line-colored ring. Transfer stations (2+ lines) get a larger white dot with a dark ring, as in the design.
  - The initial camera frames downtown, and `.mapCameraBounds` keeps panning around Greater Boston.
  - Stations aren't tappable (the design shows no station sheet).
- **Top bar:**
  - The points pill is `/me` `coins`, formatted with a comma grouping separator via a fixed `en_US_POSIX` formatter (not the device locale), so "2,450 pts" tests deterministically.
  - The "% completed" ring is visited stations (`/me/stations` IDs) ÷ total stations in the bundle, rounded down.
  - The trophy button sets `.leaderboard`.
- **Failure.** If `/me` or `/me/stations` fails, show "—" in that pill, never 0, and keep the map usable.

**Tests:**

- The bundle decodes, with 4 lines and every station having at least one line.
- Every `me_stations.json` ID exists in the bundle. Red-proof: a fake ID in a test copy fails.
- With a mock of 2 visited out of N bundle stations, the ring shows `floor(200 / N)%`. Red-proof: round instead of floor, with an N where the two differ.
- 2450 formats as "2,450 pts".
- The trophy sets `.leaderboard`.
- A failed `/me` shows "—".

**Live.** In the simulator, compare against the "Map (home)" artboard side by side and attach both screenshots.

## C10 — Catch card on the Map

**Goal.** The design's catch flow: type, press Enter, Confirm. Then a success modal or a red banner, as in "Map: car logged", "Map: no T nearby" and "Map: car invalid".

**Files:** `Map/CatchCardView.swift`, `Map/CatchOutcomeViews.swift`, `Catch/CatchViewModel.swift` (adapt), `Catch/ReasonCopy.swift` (rewrite to the table below), `API/Models.swift` (optional fields), `API/Mocks/` (E1's variant examples), `ios/TDexTests/CatchTests.swift`, `ios/TDexTests/ContractTests.swift` (also check `contract/examples/variants/`), `ios/TDexTests/MapCatchTests.swift`. Delete `Catch/CatchRootView.swift` and `Catch/CatchPadView.swift` only once nothing references them.

**Decisions:**

- **Input.**
  - A text field with a train icon and the placeholder "Car ID, e.g. 12".
  - `.keyboardType(.numbersAndPunctuation)` and `.submitLabel(.done)`. `.numberPad` has no Enter key, and the design needs one.
  - Digits only, at most 4.
  - Pressing Enter arms Confirm; Confirm stays disabled until then.
  - Helper text: "Type the number above the doors, then press Enter."
- **Submit.** Through `CatchViewModel`, with C4's idempotency rules unchanged.
- **Success modal:**
  - "+{coins}" in a circle of the car's line color, using the coins this catch actually paid, from the response. Never hard-code 50.
  - "POINTS EARNED", then "Car #{label} logged".
  - A chip: "{Line} Line • {station name}". The station name comes from the bundle via `station_id`; with no `station_id`, the chip shows the line only.
  - "New total: {coins} pts", from a fresh `/me` fetched after the catch, so the number is the server's. If that refetch fails, leave the line out.
  - "Nice!" dismisses, and the top pill updates.
- **Banners.** Red, above the card, with an icon, a bold title, a message and ✕. "Car invalid" also outlines the input in red.

  | Reject | Condition | Title | Message |
  | --- | --- | --- | --- |
  | `UNKNOWN_CAR`, `NOT_RUNNING` or `TOO_FAR` | `train_here == false` | No T nearby | Head to a T stop with a train there, then try again. |
  | `UNKNOWN_CAR`, `NOT_RUNNING` or `TOO_FAR` | `train_here == true`, station known | Car invalid | The train at {station} has no car #{n}. Check the number above the doors. |
  | `UNKNOWN_CAR`, `NOT_RUNNING` or `TOO_FAR` | fields absent (before B8) | Car invalid | Car #{n} isn't on a train near you. Check the number above the doors. |
  | `STALE_LOCATION` | — | Location too old | C4's message |
  | `SAME_TRAIN` | — | Already caught on this train | C4's message |
  | `DUPLICATE` | — | Already logged | C4's message |
  | `TOO_FAST` | — | Too fast | C4's message |
  | `FEED_STALE` (503) | — | MBTA data catching up | C4's message |

**Tests:**

- Every row of the table renders its title and message. Red-proof: swap the `train_here` branches and the test fails.
- Confirm is disabled until Enter.
- With mock coins of 120, the modal shows "+120". Red-proof: hard-code 50.
- "New total" equals the refreshed `/me` mock, not previous + coins. Red-proof: compute locally with a mock where the two differ.
- No `station_id` → the chip shows the line only.

**Live.** Against production, three outcomes, screenshotted next to the matching artboards:

1. A real catch shows the modal.
2. A number from a train elsewhere in the feed shows the right banner.
3. A made-up number shows "Car invalid".

## C6 — Rough edges and the replay banner (now on the Map catch card)

Same as the C6 section above, applied to C10's catch card and modal. The "Replay" banner shows on the success modal.

## C11 — T-Dex restyle (Collection/, C's after E1)

**Goal.** The "T-Dex" and "T-Dex: empty line" artboards.

**Files:** `Collection/DexRootView.swift`, `Collection/DexViewModel.swift`, `Collection/CarTile.swift`, `ios/TDexTests/Collection/DexTests.swift`.

**Decisions:**

- **Data.**
  - The header "{n} cars found across 4 lines" is `/me` `cars_discovered`.
  - The line selector and progress card ("12 / 218 cars found") come from `/dex?line=` for all 4 lines, fetched concurrently. Found means `caught == true`; total is the row count.
- **Grid.**
  - Found cars only, as in the design; uncaught cars aren't shown.
  - Sorted by most recent ride, newest first, and numbered "No. 01", "No. 02", … by position, as the design shows.
  - Each tile: the number, then "{date} • {n} rides".
  - Use whichever date and ride-count fields `/dex` returns for caught cars, and name them in the report. If they're missing, stop and report a contract gap; don't invent values.
- **Empty line.** The "No {Line} cars yet" state, with "Go to the map" setting `.map`.
- **No car detail.** Tapping a tile does nothing; the design has no car detail view. Leave `CarDetailView.swift` unreferenced.

**Tests:**

- Found counts per line.
- Newest-first order and numbering.
- The empty state appears exactly when there are 0 found.
- "Go to the map" sets `.map`.
- Red-proof: include uncaught cars and the counts break.

**Live.** The simulator screens match both artboards; attach screenshots.

## C12 — Leaderboard restyle (Collection/, C's after E1)

**Goal.** The "Leaderboard" artboard.

**Files:** `Collection/LeaderboardRootView.swift`, `Collection/LeaderboardViewModel.swift`, `ios/TDexTests/Collection/LeaderboardTests.swift`.

**Decisions:**

- **Data.** Always `window=all&metric=coins`. The design has no window toggles, so remove D5's.
- **Layout:**
  - Podium: #2 left, #1 center with a crown, #3 right.
  - Rows from #4 onward.
  - Your row pinned at the bottom as "{rank} {handle} (you) {points}".
  - A back chevron sets `.map`.
- **Subtitle.** "{players} players • total points" if the response has `players`; otherwise "total points".
- **Avatars.** The first letter of the handle, uppercased, on a color picked deterministically: a stable hash of the handle, mod 4, onto the line colors. Never random.

**Tests:**

- The podium with only 1 or 2 players doesn't crash or invent rows.
- The pinned row is always present.
- The avatar color is stable across runs. Red-proof: use `hashValue`, which Swift randomizes per launch, and watch it fail across two test processes; or assert a fixed expected color for a fixed handle.
- With no `players`, the subtitle has no count.

**Live.** The screen matches the artboard, and your pinned row matches `curl /leaderboard?window=all&metric=coins`.

## C13 — Fog of war (cut first after C14)

**Files:** `Map/FogOverlay.swift`, `Map/MapViewModel.swift`, `ios/TDexTests/MapTests.swift`.

**Decisions.**

- One `MapPolygon` built from an `MKPolygon` covering Greater Boston, with `interiorPolygons` cut out: a 400 m circle (32-point approximation) around each visited station. Fill it with gray at about 35% opacity.
- The design's hatching is out of scope.
- The ring's percentage and the revealed holes use the same visited set.

**Tests:**

- The number of holes equals the number of visited stations.
- 0 visited → no holes.
- Red-proof: reveal around every station and the test fails.

**Live.** On a device, explored stations are clear and the rest is fogged.

## C14 — Nearby places (cut first)

**Goal.** The "Map: nearby place" artboard: café, food and shop pins, and a card.

**Files:** `Map/PlacesProvider.swift`, `Map/PlaceCardView.swift`, `Map/MapRootView.swift`, `ios/TDexTests/PlacesTests.swift`.

**Decisions:**

- **Pins.** `MKLocalPointsOfInterestRequest` around the user's location, 800 m radius, filtered to cafés, restaurants and stores. At most 6 pins, each with an icon per category.
- **Card:**
  - The name.
  - "{Category} • {n} min walk from {nearest station}". The ETA comes from `MKDirections` in walking mode, requested on tap only. The nearest station comes from the bundle.
  - "Go" opens Apple Maps walking directions via `MKMapItem.openInMaps`.
  - ✕ dismisses.
- **Opening hours.** The design's "Open until 6 PM" line needs opening hours. As far as I know, MapKit's public API doesn't expose them. Check Apple's current docs in the prompt. If they aren't available, leave the line out rather than faking it.

**Tests:**

- Category → icon mapping.
- The card text formats a stubbed ETA and station.
- Pins are capped at 6.
- Red-proof: drop the cap.

**Live.** On a device near Park Street, tap a pin, then Go: Apple Maps opens walking directions.

## Deferred-check list to carry into M1

- Real sign-in creates exactly one user (with B2).
- The real `/me` decodes with no fallback values.
- All contract mocks still byte-match `contract/` after the merge.
