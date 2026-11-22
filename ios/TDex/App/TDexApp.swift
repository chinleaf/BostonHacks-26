import CoreLocation
import SwiftUI

@main
struct TDexApp: App {
    @State private var auth: AuthSession
    @State private var location = LocationProvider(manager: CLLocationManager())
    @State private var router: AppRouter
    private let client: any APIClient
    private let usesMocks: Bool

    init() {
        let store = KeychainTokenStore.app
        let auth = AuthSession(store: store)
        _auth = State(initialValue: auth)
        let router = AppRouter()
        #if DEBUG
        // Simulator only: `-startTab tdex` opens that tab first (map, tdex or leaderboard), for screenshots.
        if let raw = UserDefaults.standard.string(forKey: "startTab"), let tab = AppTab(rawValue: raw) {
            router.selectedTab = tab
        }
        #endif
        _router = State(initialValue: router)
        var overrides: [MockRoute: MockResponse] = [:]
        #if DEBUG
        // Simulator only: `-mockCatchResponse catch_rejected_TOO_FAR` serves that existing example for POST /catch.
        if let name = UserDefaults.standard.string(forKey: "mockCatchResponse") {
            overrides[.postCatch] = .example(name)
        }
        #endif
        let inner: any Transport
        let baseURL: URL
        let usesMocks: Bool
        if let raw = Config.requestedBaseURL {
            // A base URL was asked for, so a bad one must fail loudly, never fall back to the mocks.
            guard let live = Config.liveBaseURL(from: raw) else {
                preconditionFailure("-baseURL must be an https URL with a host, got: \(raw)")
            }
            baseURL = live
            inner = LiveTransport()
            usesMocks = false
        } else {
            baseURL = HTTPAPIClient.mockBaseURL
            inner = MockTransport(overrides: overrides)
            usesMocks = true
        }
        self.usesMocks = usesMocks
        client = HTTPAPIClient(
            baseURL: baseURL,
            transport: AuthorizedTransport(
                inner: inner,
                tokens: store,
                onUnauthorized: { [weak auth] in await auth?.handleUnauthorized() }))
    }

    var body: some Scene {
        WindowGroup {
            Group {
                if auth.isSignedIn { RootTabView() } else { SignInView() }
            }
            .environment(auth)
            .environment(location)
            .environment(router)
            .environment(\.apiClient, client)
            #if DEBUG
            .overlay(alignment: .top) {
                // A DEBUG build on the mocks says so, because a mock "logged" looks exactly like a real catch.
                if usesMocks {
                    Text("MOCK DATA: not talking to the server")
                        .font(.caption2.bold())
                        .padding(.horizontal, 8).padding(.vertical, 3)
                        .background(.yellow, in: Capsule())
                        .foregroundStyle(.black)
                        .allowsHitTesting(false)
                }
            }
            #endif
        }
    }
}
