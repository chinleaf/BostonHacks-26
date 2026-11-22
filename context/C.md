# Workload C

Up Next: a real accepted catch from the phone (see C5), then C's M2 items.

## C1a — Xcode project and tab shell
- Hour: ~1 (Nov 21, 13:00–14:00 local) · commit `29b52d2`
- Landed: Xcode project (synchronized folders, shared TDex scheme, Swift Testing, Swift 5 mode, nonisolated default, iOS 17.0), three-tab shell (`AppTab` enum, `.tabItem`), D's seam views used unchanged.
- Bundle id: `com.bostonhacks26.TDex` (provisional until C2).

## C1b — API client, models, mocks and contract tests
- Hour: ~2 (Nov 21, ~14:00 local) · commit: see `git log --grep '^C1b:'`
- Landed: `Models.swift` (TDexJSON coders, models, enums), `APIClient.swift`, `LiveTransport.swift`, `MockTransport.swift`, 19 byte-exact copies of `contract/examples/*.json` in `API/Mocks/`, `CatchHomeModel`, contract tests (16 tests passing).
- Signatures D relies on:
  - `protocol APIClient: Sendable` — `me()`, `dex(line:)`, `car(label:)`, `leaderboard(window:metric:)`, `health()`, `submitCatch(_:)`, `signInWithApple(identityToken:)`, `signInDev(handle:)`.
  - `HTTPAPIClient.mock(_ transport: MockTransport = MockTransport())` — base URL `https://mock.invalid`; read it via `@Environment(\.apiClient)`, never build a transport.
  - `actor MockTransport(overrides: [MockRoute: MockResponse])` — `.example(name)` or `.raw(Data, status:)`; only `dex(line: red)` and `leaderboard(day, coins)` have defaults, anything else throws `MockTransportError.noExample`; `requests` records calls.
  - Models: `AuthToken`, `CatchRequest`, `CatchResult`, `Me`, `Dex` (`.Car`), `CarDetail`, `Leaderboard` (`.Row`, `.MeRow`), `Health`, `APIError`, `APIErrorEnvelope`.
- Deferred checks: real `/me` decoding with no fallback values (M1); mocks still byte-match after the merge (M1); `LiveTransport` untested until C2.
- Up Next: C2 — needs the human decision: Sign in with Apple vs dev-handle.

## C1b — hash backfill
- C1b commit: `93c6e68` (replaces the "see git log" placeholder above).

## C2 — Dev-handle sign-in, Keychain token and auth header
- Hour: ~3 (Nov 21, ~14:20 local) · commit: see `git log --grep '^C2:'`
- Landed: `KeychainTokenStore` (generic password, AfterFirstUnlock, upsert), `AuthorizedTransport` (bearer header, 401 deletes token then calls `onUnauthorized`), `AuthSession`, `SignInView` ("Demo login"), `LiveTransport.init(session:)`, `HTTPAPIClient.mockBaseURL`, `TDexApp` switches on `auth.isSignedIn`. 24 tests pass.
- **Decision:** dev-handle login (`POST /auth/dev`), gated `#if DEBUG || DEMO_LOGIN`. Production must run `DEV_AUTH=1` for the demo to sign in. No Sign in with Apple.
- Header and 401 handling live in `AuthorizedTransport`, not `LiveTransport`, so the mock-backed app runs the same code as production. D reads `@Environment(\.apiClient)` as before; nothing D uses changed.
- **Deferred to M1:** a real `/auth/dev` round trip creating exactly one `users` row; a real 401 from the server signing the app out.
- Up Next: C3

## C1c — Make the Xcode targets iOS-only
- Hour: ~3.5 (Nov 21, ~14:45 local) · hash recorded in the next entry
- Changed: both targets (TDex, TDexTests) now have `SDKROOT = iphoneos`, `SUPPORTED_PLATFORMS = iphoneos iphonesimulator`, `TARGETED_DEVICE_FAMILY = 1,2` (iPhone + iPad), and Mac Catalyst / Designed-for-iPad-on-Mac / visionOS support off. The wizard had made a multiplatform target (macOS, visionOS), which fails as soon as code uses UIKit. No code changes; 24 tests still pass.
- Up Next: C3

## C2 — hash backfill
- C2 commit: `18e7ce3`. C1c: `8803d43` (iOS-only targets, iPhone + iPad).

## C3 — Location provider and last good fix
- Hour: ~4 (Nov 21, ~15:30 local) · commit: see `git log --grep '^C3:'`
- Landed: `Fix` + `FixPolicy.choose` (pure: >150 m or invalid never kept; never goes back in time; newer as-good-or-better wins; a worse fresh fix replaces a better one only when it is over 10 min old), `LocationAccess` mapping (denied / reduced accuracy / not determined / authorized), `LocationProvider` (when-in-use only, `pausesLocationUpdatesAutomatically = false`), `LocationStateView` (age label refreshed every 15 s, Open Settings, DEBUG coordinate line), wired through `TDexApp`, `RootTabView`, `CatchRootView`. Info usage string `NSLocationWhenInUseUsageDescription` set in Build Settings (2 pbxproj lines). 34 tests pass.
- Fix fields C4 sends in `POST /catch`: `lat`, `lon` (Fix.latitude/longitude), `accuracy_m` (horizontalAccuracy), `fix_ts` (Fix.timestamp, when the fix was taken), `is_simulated` (Fix.isSimulated). `catch_request.json` has exactly these plus `car_label` and `idempotency_key`.
- `canCatch` / `blockReason` are what C4 binds the Catch button to. A stale fix does not block; the server owns STALE_LOCATION.
- **Deferred:** an on-device underground check (the fix age climbs while the coordinates hold), done on the first device run at or before C5.
- Up Next: C4

## C3 — hash backfill
- C3 commit: `3f5dfa2`.

## C4 — Catch pad, idempotent submit and result card
- Hour: ~5 (Nov 21, ~15:55 local) · commit: see `git log --grep '^C4:'`
- Landed: `CatchViewModel` (4-digit pad, attempts, idempotency), `ReasonCopy` (exhaustive switch, no default), `ResultCardView` / `RejectCardView`, `CatchPadView`, `CatchRootView` layout, DEBUG-only `-mockCatchResponse <example>` launch override in `TDexApp`. 45 tests (44 pass, `renderCards` is opt-in via `TDEX_RENDER_CARDS`).
- **Key rule:** a retry of the same attempt reuses its `idempotency_key`, fix and `fix_ts` unchanged; a new attempt gets a fresh key. The attempt ends only on a definitive server answer (a decoded result or a decoded API error). Timeouts, lost connections and undecodable bodies keep `pending`, so Retry is always safe.
- Fields used from `CatchResult`: coins = `coinsAwarded` ("+120 coins"), discovery = `isDiscovery` (shown as "New!"); `line` and `tier` must be present on an accepted result or the card init fails and the user sees a generic error.
- `submitDisabledReason` shows `location.blockReason` whenever `canCatch` is false, even with a fix present (permission revoked after a fix).
- **Deferred to M1:**
  - every real car label is 4 digits: your human runs `select length(label), count(*) from cars group by 1` on A's database.
  - a real accepted catch through `LiveTransport` (C5).
- Up Next: M1, then C5

## C4 — hash backfill
- C4 commit: `97d8f80`.

## M1 — merged to main
- Hour: ~M1 (Nov 21) · `wl/c-ios-catch` merged last, after A, B and D, as `ba28bab` ("M1: merge wl/c-ios-catch"). A dry-run merge-tree before merging showed no conflicts.
- Verified on merged `main` (`ba28bab`): `xcodebuild test` on iPhone 17 (iOS 26.5) exits 0, `** TEST SUCCEEDED **`, 109 test-case results passed (parameterized cases counted separately), 0 failed, 1 skipped (`CatchTests/renderCards`, opt-in).
- **Mocks still byte-match `contract/examples/`:** `ContractTests/mocksAreByteIdenticalToContract` passes for every file. This closes the C1b deferred check "mocks still byte-match after the merge".
- Backend suite (`make test`) not run by C.
- **Still deferred:**
  - C5: `LiveTransport` base URL from B6 (the `TDexApp.swift` comment `LiveTransport + Config base URL at M1 (C5)` is still there). The app runs on mocks until then.
  - A real `/auth/dev` round trip creating exactly one `users` row (needs `DEV_AUTH=1` on the host).
  - Real `/me` decoding in the app with no fallback values (screenshot).
  - A real accepted catch through `LiveTransport`.
  - Every real car label is 4 digits: `select length(label), count(*) from cars group by 1`.
  - On-device underground check (fix age climbs while coordinates hold).
- Up Next: C5

## C5 — Live transport behind `-baseURL`
- Hour: ~M1 cutover (Nov 21, ~21:00 local) · commit `b9de82e`
- Landed: `Config.liveBaseURL(from:)` (https with a host only) and DEBUG-only launch argument `-baseURL <url>`; `TDexApp` then uses `LiveTransport` inside `AuthorizedTransport` with that URL. No argument keeps the mocks; Release builds always use the mocks. An invalid `-baseURL` crashes on purpose, never falls back to the mocks. `ConfigTests` (3 tests, 9 cases); `xcodebuild test` 119 passed, 0 failed; red-proof: accepting any scheme made `ConfigTests` fail.
- The production URL is a Cloudflare quick tunnel that changes on every `deploy/tunnel.sh` restart. It lives only in the Xcode scheme's launch arguments, never in code. **Do not commit the scheme change**: `TDex.xcscheme` is shared, and a committed `-baseURL` would point everyone's Debug runs at a dead tunnel.
- **Verified live on production (B6c, Mac host, `DEV_AUTH=1`, tunnel `GET /health` 200):**
  - iPhone Debug build signs in with a dev handle (`damian`) and lands on the three tabs; the Dex lists real production cars (locked tiles for uncaught cars).
  - `/auth/dev` from the app created the `users` row (`deploy/verify.sh damian`, `/me` coins 0 = ledger sum 0).
  - A real `POST /catch` from the phone reached the production API and was stored: `catches` id 1, car 1704, `rejected` / `UNKNOWN_CAR`, no ledger row. 1704 is the contract-example number, not a car the production feed has seen.
- Production history (A's export imported by B6c): 285 cars, 6.7 h, rarity recomputed, `D=1 provisional=True`.
- **Still open:**
  - an **accepted** catch from the phone on a real train, with `deploy/verify.sh damian` ending OK (catch row, `catch` + `discovery` ledger rows, `/me` coins = ledger sum). Not done yet.
  - real `/me` decoding in the app with no fallback values (screenshot after the accepted catch).
  - every real car label is 4 digits: `select length(label), count(*) from cars group by 1` on production.
  - on-device underground check (fix age climbs while coordinates hold).
  - `/health` reports zeros (`cars_in_snapshot: 0`) while the writer is healthy; use `deploy/verify.sh` for freshness until A6 lands.
- Up Next: the accepted catch, then M2.

## C7 — Map data export and bundle
- Hour: post-M1 (Nov 21, ~21:15 local) · commit `6a3fce9`
- Landed: `ios/tools/export_map.py` (stdlib only; `MBTA_API_KEY` optional), `ios/tools/test_export_map.py` (19 tests, `python -m unittest discover -s ios/tools`), generated `ios/TDex/Map/Data/tdex_map.json` (41.2 KB).
- Counts: red 22, orange 20, blue 12, green 70 stations (118 total); paths red 10, orange 2, blue 4, green 26.
- All 118 bundled IDs are parent IDs in `101_stations_seed.sql`; the 7 seed parents not bundled are the Mattapan line (excluded by the contract).
- **Deferred:** the same ID check against production (`select distinct coalesce(parent_stop_id, stop_id) from stations`), from B's owner.

## Merge — wl/c-ios-catch into main (human's request)
- `f785154` merges C5 + C7 into `main` (on top of `0fc6261`, A8), locally, at the human's request; not pushed. `wl/c-ios-catch` fast-forwarded to it, so it now has E0.
- Backend suite on merged `main`: 332 passed. iOS suite not run (Windows; needs a Mac).
- Plan followed from here: `workloads/C (3).md` (the human's decision): C8, C9 Map home + tab shell, C10 catch card on the Map, C6 last.

## C8 — GET /me/stations
- Hour: post-M1 (Nov 21, ~21:45 local) · commit: see `git log --grep '^C8:'`
- Landed: `backend/app/read/stations.py` replaces E0's stub (one SQL query: accepted, non-null `station_id`, grouped per station, `last_catch_at` desc then `station_id`); `backend/tests/read/test_me_stations.py` (10 tests on D's seed and fixtures).
- **Deferred:** production check after deploy (`curl /me/stations` row count = `select count(distinct station_id) from catches where user_id = … and verdict = 'accepted'`).
- Up Next: C9 (Map home and the new tab shell), on a Mac.

## C9 — Map home and the three-tab shell
- Hour: post-M1 (Nov 21, ~21:40 local) · commit `20e1088`
- Landed: `AppRouter` + `AppTab` (Map, T-Dex, Leaderboard; the Catch tab is gone), `Map/` (`MapData` decodes the bundled `tdex_map.json`, `MapViewModel`, `MapRootView`, `StationMarker`, `TopBarView`), `APIClient.myStations()` and a `meStations` mock route. Points pill from `/me` (fixed `en_US_POSIX` grouping, "2,450 pts"), "% completed" ring from `/me/stations` (floored), trophy sets `.leaderboard`. A failed `/me` or `/me/stations` shows "—", never 0.
- Tests: 9 `MapTests`, `ShellTests` updated. Red-proofs: round instead of floor, and a "0 pts" fallback, each turned `MapTests` red.
- Line colors are the standard MBTA colors and the tab icons (`map.fill`, `square.grid.3x3.fill`, `trophy.fill`) are C's choice: the design artifact could not be read (it only loads "Loading…"), so nothing is compared to the artboards.
- Known: the Red Line paths overlap near Braintree and Ashmont. That is in C7's exported data, not C9.

## C10 — Catch card on the Map
- Hour: post-M1 (Nov 21, ~22:20 local) · commit `3f8df7d`
- Landed: `CatchCardView` (text field, Enter arms Confirm, Confirm, Retry), `CatchOutcomeViews` (red banner, success modal), `ReasonCopy.banner` (one row per reason, as in workloads/C.md), `CatchViewModel` (`setDigits`, `enter`, `canConfirm`, `newTotal` from a fresh `/me`), optional `nearest_station_id` and `train_here` on `CatchResult`, E1's three variant mocks with byte-match tests. `CatchRootView` and `CatchPadView` deleted.
- Tests: `MapCatchTests` (the 10-row banner table, Confirm disabled until Enter, coins from the response, `New total` from `/me`, line-only chip with no `station_id`), variant byte-match and decode tests, `CatchTests` adapted. 152 passed, 0 failed, 1 skipped on `409a656` (the branch merged with `origin/main`). Red-proofs: swapped `train_here` branches, hard-coded coins, a locally computed new total, Confirm without Enter: each turned `MapCatchTests` red.
- Simulator on mocks, all confirmed by the human: success modal (+120, "Car #1704 logged", "Red Line • Park Street", "New total: 0 pts"), "No T nearby" banner, "Car invalid" banner with the red outline.
- **Live on production (B6c, Nov 22 ~03:10 UTC), run from the iPhone 17 simulator through the tunnel:**
  - `9999` → "Car invalid"; `catches` id 3, `UNKNOWN_CAR`, no ledger row.
  - `0702` with the simulator's location far away (San Francisco default) → `TOO_FAR`; `catches` id 4, no ledger row.
  - `0702` with the simulator location set (`simctl location set`) to the car's last logged position → **accepted**; `catches` id 5, station `place-bmmnl`, tier `common`, ledger `catch=10, discovery=20`; `/me` coins 30 = ledger sum 30 (`deploy/verify.sh damian` ended OK).
  - **This was a simulated-location catch from the simulator, not a ride.** The server ignores the simulated flag today (README, "What it doesn't stop"). A catch on a real train from a real phone is still open.
- Production does not send the optional B8 fields yet, so rejects show "Car invalid" (the fallback), never "No T nearby".
- **Blocked on hardware:** the human's iPhone runs iOS 27.0 and Xcode is 26.6, so `devicectl` reports `connected (no DDI)` and Xcode cannot mount the developer disk image. A phone run needs an Xcode that supports the phone's iOS, or another device.
- **Not committed on purpose:** the scheme's `-baseURL https://<tunnel>.trycloudflare.com` launch argument (`TDex.xcscheme`). The tunnel URL changes on every `deploy/tunnel.sh` restart.
- **Stashed:** C6 work in `stash@{0}` ("C6 WIP: auto-retry, replay banner, idle hint (pre-C9/C10)") and `c6_wip.patch` in the session scratchpad. Reapply onto the Map catch card.

## C5 — production verification (update)
- The C5 live path works: the app signs in and catches through the tunnel (see C10). Production `damian` rows: `users` 1, `catches` 5 (4 rejects, 1 accept).
- **Still open:** a real train and a real phone; real `/me` decoding screenshot; 4-digit label check (`select length(label), count(*) from cars group by 1`); on-device underground check.
- Up Next: C6 on the Map catch card, then C11 and C12.

## C6 — Auto-retry and the Replay banner on the Map catch card
- Hour: post-M1 (Nov 21, ~23:00 local) · commit `695fc23`
- Landed: a lost connection (timeout, dropped link, undecodable body) is retried up to 3 times with the same idempotency key, fix and `fix_ts`, waiting 1, 2 and 3 s, with "Retrying…" in the card; then the Retry button. A server answer (accepted, rejected, the 503) is never retried. A cancelled task stops retrying and keeps the unresolved attempt. A response with `replay: true` shows a persistent "Replay" banner on the success modal. If the bundled map fails to load, the Map shows one line saying so.
- Tests: 6 `ResilienceTests`. Red-proofs: disabling the auto-retry and forcing the replay flag each turned them red.
- **Not verified:** the live airplane-mode check on a device (exactly one `catches` row for that key). The human's iPhone runs iOS 27.0, Xcode 26.6 cannot mount its developer disk image (`devicectl`: `connected (no DDI)`), and the simulator has no airplane mode. The retry logic is covered by the tests only.

## C10 follow-up — tunnel launch argument removed from the shared scheme
- Commit `680ac5d`. The `-baseURL https://…trycloudflare.com` launch argument had been committed to `TDex.xcscheme` in a merge commit and pushed (`5ca93ac`). It overrides the mocks for everyone who runs the scheme and the tunnel URL changes on every restart. Removed. **Set it locally** (Edit Scheme > Run > Arguments) and never commit it.

## App icon
- Commit `3cc3204`. The 1024×1024 logo from the T-Dex design (no alpha) is the universal `AppIcon`; the dark and tinted slots stay empty. Verified in the build (`AppIcon60x60@2x.png` is the logo, `CFBundleIconName = AppIcon`); not looked at on the Home Screen.

## C11 — T-Dex restyle
- Hour: post-M1 (Nov 22, ~00:00 local) · commits `71f3926`, `d88ccef`
- Landed: line selector (Red, Green, Blue, Orange) with found counts, a progress card ("12 / 218 cars found"), found cars only as numbered tiles ("No. 01") with the car number and "{date} • {n} rides", and the "No {Line} Line cars yet" state with "Go to the map" (`AppRouter.openMap`). Header from `/me` `cars_discovered`. `/me` and the four `/dex?line=` calls load concurrently; one failure leaves the rest intact and a failed line says so instead of claiming it is empty. Tiles are not tappable; `CarDetailView.swift` is unreferenced.
- **Contract gap, resolved:** `/dex` had `times_ridden` but no date. C asked for an optional `last_ridden_at`; the contract (E1b) and the backend (D7) now have it. `Dex.Car.lastRiddenAt` is optional: with it, newest ride first and "Nov 21 • 2 rides" in New York time; without it, the API's order and "2 rides" only. `d88ccef` copies `variants/dex_red_with_last_ridden.json` into `API/Mocks` and loads it in a `DexTests` case.
- Also added: a DEBUG-only `-startTab <map|tdex|leaderboard>` launch argument, for screenshots.
- Tests: 11 `DexTests`. Red-proofs: showing uncaught cars, and reversing the sort, each turned them red.
- Live: simulator on mocks and on production (as `damian`: Blue 1 found, Red empty state). Not compared pixel for pixel to the artboards.
- **Open:** production (`~/tdex-prod`, `9fd85a9`) predates D7, so `last_ridden_at` is absent there until that clone pulls `main` and restarts.

## C12 — Leaderboard restyle
- Hour: post-M1 (Nov 22, ~00:30 local) · commit `8659e08`
- Landed: always `window=all&metric=coins` (the toggles are gone); back chevron to the Map; podium (#2 left, #1 centre with a crown, #3 right); rows from #4; the caller's row always pinned at the bottom ("1 damian (you) 30", a dash for an unranked rank); subtitle "{players} players • total points" or "total points" without `players` (optional, absent until D8); avatars are the handle's first letter on a line color from FNV-1a, never `hashValue`. Fewer than three players leave podium slots empty.
- Tests: 11 `LeaderboardTests`. Red-proofs: `hashValue` for the avatar, a list overlapping the podium, hiding the pinned row when the caller is listed.
- Live: simulator against production as `damian`: crown on #1 `damian` 30, pinned row `damian (you) 30`; `curl /leaderboard?window=all&metric=coins` returns `entries: [damian 30]`.

## Merges and test totals
- `724ebb2`, `409a656`, `5ca93ac`, `a3b6a92`: `origin/main` merged into `wl/c-ios-catch` (never rebased). On `a3b6a92` plus the C11 follow-up: `xcodebuild test` on iPhone 17 (iOS 26.5): **169 passed, 0 failed, 1 skipped** (the opt-in `renderCards`); after C12: **177 passed, 0 failed, 1 skipped**.
- `make ownership` prints errors whenever local `main` is behind `origin/main` (it diffs against the local ref). Update it with `git fetch origin main:main`. Diffed against `origin/main`, every C commit touches only `ios/**` and `context/C.md`.

## Where C stands (Nov 22)
- Done in code: C1a–C4, C5 (live transport), C6, C7, C8, C9, C10, C11, C12, the app icon.
- **Open:**
  - a real accepted catch from a phone on a real train (B6c done-condition 7). The only accepted production catch so far was a **simulated-location catch from the simulator** (`catches` id 5, car `0702`, `place-bmmnl`, ledger `catch=10, discovery=20`, `/me` 30 = ledger 30): not a ride.
  - the C6 airplane-mode live check (needs a device).
  - real `/me` decoding screenshot; the 4-digit label check (`select length(label), count(*) from cars group by 1`); the on-device underground check.
  - C13 fog of war and C14 nearby places (cut first).
- **Phone blocker:** the human's iPhone is on iOS 27.0; Xcode 27 (and the macOS update it needs) is being installed. Production runs on that same Mac, so the macOS restart takes the API and the tunnel down: restart `deploy/run.sh` then `deploy/tunnel.sh`, and expect a new tunnel URL (update the local `-baseURL`).
- Up Next: the real-train catch, then C13/C14 if there is time.

## C6 live check, persisted base URL, 30 s location rule (Nov 22, ~00:50 local)
- **First phone run failed, and why.** On the real iPhone (iOS 27, Xcode 27) the app showed a "logged" popup for car 3673 that was the bundled mock (`Car #1704 logged`, +120). Production had no row for it. The `-baseURL` launch argument is not persisted, so a start without it (icon tap, killed app) silently fell back to the mocks. Also, the argument typed into the Xcode scheme did not reach the app; `devicectl device process launch … -baseURL <url>` did.
- **Fix (`Config.swift`, `TDexApp.swift`):** `Config.resolve(argument:stored:)`. An argument wins and is saved to `UserDefaults` (`persistedBaseURL`, valid https URLs only); with no argument the saved URL is used; `-baseURL mock` clears it; neither means mocks. A DEBUG build on the mocks shows a yellow "MOCK DATA" pill at the top. Release is unchanged (always mocks).
- **Fix (`LocationProvider.swift`):** `FixPolicy.preferBetterFor` 600 s → 30 s. Rule 6 kept an older, more accurate fix for up to 10 minutes and ignored newer, worse ones; that is why the location was stale for up to 10 minutes. Also `activityType = .otherNavigation` and `distanceFilter = kCLDistanceFilterNone`. Live: `catches` id 10 reached the server with its fix 15 s old.
- **Tests:** 4 new `ConfigTests`, `LocationTests` moved to the 30 s rule (`thirtySecondRule`; `ingestAppliesPolicy` also checks the replace after 30 s). Full suite on iPhone 17: 182 passed, 0 failed. Not red-proofed by reverting the constant.
- **C6 airplane-mode check: done, on the device, against production.** Two runs of `9999` with airplane mode toggled during Confirm: `catches` ids 12 and 13, one row each, distinct keys, both `UNKNOWN_CAR`, `coin_ledger` unchanged at 4 rows. Id 12 shows the resend: `fix_ts` 05:48:27, `server_ts` 05:49:03 (the same fix, sent after the network came back). The database cannot show that the app sent twice; the unit tests cover the unchanged key.
- **Server pipeline check (not a ride):** a simulated catch for Orange car `1418` at North Station through `/catch` as the test user `b6c_probe` (`is_simulated: true`): accepted, `catches` id 11, `place-north`, tier rare (provisional), ledger `catch=40, discovery=80`. The server accepts a spoofed location; the flag is ignored (B7).
- **Still open:** a real accepted catch from the phone on a real train (B6c done-condition 7; `context/B.md` is B's to update). The feed dropped and reconnected several times (`ReadTimeout`, `snapshot_age_s` up to ~90 s); a catch during that is `FEED_STALE` and pays nothing. That is A's code.
- **Not committed on purpose:** the tunnel `-baseURL` in `TDex.xcscheme` and the 10 added lines in `project.pbxproj` that Xcode 27 wrote. They stay modified in the working tree; never commit them.

## Dark Mode fix for T-Dex and Leaderboard (Nov 22, ~01:20 local)
- On the iPhone (Dark Mode) the T-Dex and Leaderboard text was white on white. Both screens use hard-coded white cards and a cream background with default `.primary` text, which turns white in Dark Mode. The design is light only. `DexRootView` and `LeaderboardRootView` now set `.environment(\.colorScheme, .light)`.
- Verified: the human confirmed on the phone that the design looks right. Full suite on iPhone 17: 182 passed, 0 failed. No automated test covers Dark Mode, and I could not capture a Dark Mode simulator screenshot (the simulator stopped at sign-in).
- The T-Dex shows one Blue car for `damian` because production holds one accepted catch for him (car `0702`). That is the data, not a bug.

## B6c done-condition 7: real catches from the phone on a real train (Nov 22, ~01:10 local)
- **Verified downstream, against production (invariant 7).** Two accepted catches from the iPhone as `damian`, `is_simulated = false`, on the Green Line B branch at Boston University Central (`place-bucen`):
  - `catches` id 14, car `3624`, vehicle `G-10045`, trip `77655907`, accuracy 11.8 m, nearest train 19 m, `fix_ts` 06:01:54 → `server_ts` 06:02:01 (fix 7 s old), tier common, discovery. Ledger rows 5 and 6: `catch=10`, `discovery=20`.
  - `catches` id 16, car `3634`, vehicle `G-10126`, accuracy 14.2 m, nearest train 9 m, fix 3 s old, tier common, discovery. Ledger rows 7 and 8: `catch=10`, `discovery=20`.
  - `car_observations` agree: 3624 was `INCOMING_AT`, then `STOPPED_AT` at stop 70145 at 06:01:58, about 4 s after the fix, at 42.35011, -71.10722. 3634 was `STOPPED_AT` at 70144 at 06:04:27.
  - `deploy/verify.sh damian`: writer 4 s old, `/me` coins 90 = ledger sum 90, OK.
- **Rejects, all correct and none paid:** ids 15 (`3857`) and 17 (`3894`) `SAME_TRAIN`: each is a second car on the train just caught (same `vehicle_id`), so the anti-cheat took them as intended. Id 18 (`8493`) `UNKNOWN_CAR` (not a car on the feed). None created a ledger row.
- **Location:** the fix reached the server 3 to 7 s old with the 30 s rule, against 15 s and 36 s (a resend) earlier.
- This replaces the "simulated catch from the simulator" (id 5) as the first real catch; ids 11 (`b6c_probe`, simulated) stays a server-pipeline check only.
- **Still open:** the production clone predates D7 and D8 (no `last_ridden_at` on the T-Dex, no `players` on the Leaderboard), the 4-digit label check (`select length(label), count(*) from cars group by 1`), the on-device underground check, `b6c_probe` showing on the Leaderboard, and the B6c entry in `context/B.md` (B's file). C13 and C14 are cut first.

## Production updated to main for D7 (Nov 22, ~01:15 local)
- `~/tdex-prod` fast-forwarded from `9fd85a9` to `bd74642` (`git merge --ff-only origin/main`; the only backend change was D7's `last_ridden_at` in `app/read/queries.py`, no migrations, no `deploy/` change). Only the API was restarted (SIGTERM, then `deploy/run.sh`); the tunnel is unchanged, so the URL is the same, because it only forwards to port 8000.
- **Verified through the API as `damian`:** `GET /dex?line=green` returns caught cars `3624` and `3634` with `last_ridden_at` 06:02:01Z and 06:04:37Z; `line=blue` returns `0702` with `03:12:21Z`; `/me` coins 90, `cars_discovered` 3, `rank_all` 2. `car_observations` newest row 4 s old after the restart.
- **Closed:** the open item "production predates D7". The T-Dex tiles now get "Nov 22 • 1 rides" and newest-first order.
- **Still open:** D8's `players` is not on `main`, so the Leaderboard subtitle stays "total points"; `b6c_probe` (120 coins) outranks `damian` (90) on the board, which is why `rank_all` is 2.

## Production: test account removed (Nov 22, ~01:25 local)
- On the human's instruction, `b6c_probe` (user 6) was deleted from production in one transaction: 2 `coin_ledger` rows (`catch=40`, `discovery=80`), 3 `catches` (ids 6 and 7 `UNKNOWN_CAR`, id 11 the simulated `1418` accept), then the `users` row. The foreign keys do not cascade, so the order was ledger, catches, user. This was a delete on production data, done once, by hand; the ledger stays append-only in the code.
- **Verified through the API:** `GET /leaderboard?window=all&metric=coins` returns one entry, `damian` 90, rank 1; `/me` coins 90, `rank_all` 1; `deploy/verify.sh damian` OK (`/me` 90 = ledger 90). `damian` kept 15 `catches` rows and 90 coins.
- **Not done, and not ours:** D8's `players` field. Nothing in `backend/` returns it; `backend/app/read/**` is D's. The Leaderboard subtitle stays "total points" until D ships it.

## 4-digit label check, production (Nov 22, ~01:30 local)
- `select length(label), count(*) from cars group by 1` returns `4 | 286`: all 286 cars have a 4-digit label. `car_observations` agrees (286 distinct labels, all length 4), no observed car lacks a `cars` row, and no label fails `^[0-9]{4}$`. The app's 4-digit catch field matches production data.
- The player count (D8) is dropped by the human; the Leaderboard subtitle stays "total points".
- **Still open:** the on-device underground check (needs a ride), and the B6c entry in `context/B.md` (B's file). C13 and C14 stay cut.

## M2 merge and production update (Nov 22, ~01:55 local)
- **Merged into `main` by the human, in order:** B (`1552bf8`, one `context/B.md` conflict, both sides kept), then C (`090e009`, no conflicts). A and D were already in `main`. The captain then reworded `contract/api.md`'s accepted `station_id` sentence for B9 (`a9612a2`, the M2 captain task in `context/B.md`). The `wl/*` branches were deleted afterwards.
- **Tests on merged `main`:** backend `make test` 406 passed, 0 failed (fresh DB, `make migrate` applied `000`, `101`, `200`, `201`, `401`; run again after the contract edit: 406 passed). iOS `xcodebuild test`: `** TEST SUCCEEDED **`.
- **Production (`~/tdex-prod`) fast-forwarded to `a9612a2`** and the API restarted (the tunnel and its URL are unchanged). `201_catch_matched_station.sql` applied on startup; `catches.matched_station_id` exists; `schema_migrations` lists the five files. `deploy/verify.sh damian`: `/me` 90 = ledger 90, OK; `/health` live (`snapshot_age_s` 0.6).
- **Not verified:** B9's nearest-station rule on a live accepted catch. The three accepted catches in production predate it (ids 5, 14, 16). It will show on the next real catch: `station_id` is the station nearest the fix, not the train's.
- **B7a reject report on production (15 rows):** 3 accepted, 12 rejected (9 `UNKNOWN_CAR`, 2 `SAME_TRAIN`, 1 `TOO_FAR`). Far too few and too artificial (typed test numbers, one simulator fix 4,336 km away) to pick B7b thresholds from. The two `SAME_TRAIN` rows were real coupled cars, 8.9 and 19.2 m from the player. B7b needs more real play first.

## Hidden sign-out for switching demo users (Nov 22, ~02:30 local)
- There was no way to sign out in the app: `AuthSession.signOut()` was only called on a 401, and the token lives in the Keychain, which survives deleting the app. A long press (1 s) on the points pill on the Map now signs out (`TopBarView.onSignOut`, wired to `auth.signOut()` in `MapRootView`; also a VoiceOver "Sign out" action). It is invisible, so the design is unchanged. After it, the sign-in screen appears and any handle can be typed (`demo` is the seeded demo account).
- Test: `AuthTests.signOutThenSignInAsAnotherUser` (sign in as `mo`, sign out, the Keychain is empty and a fresh session is signed out, then sign in as `demo` posts the second handle). Full suite on iPhone 17: 183 passed, 0 failed. The gesture itself is not covered by an automated test, only the sign-out and re-sign-in behind it.
- Committed directly on `main` on the human's instruction; the `wl/*` branches had been deleted after the M2 merge.
