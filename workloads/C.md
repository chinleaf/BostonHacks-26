# Workload C — iOS catch flow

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

## Deferred-check list to carry into M1

- Real sign-in creates exactly one user (with B2).
- The real `/me` decodes with no fallback values.
- All contract mocks still byte-match `contract/` after the merge.
