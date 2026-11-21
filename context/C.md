# Workload C

Up Next:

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
