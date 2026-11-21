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
