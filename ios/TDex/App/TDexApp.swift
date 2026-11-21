import CoreLocation
import SwiftUI

@main
struct TDexApp: App {
    @State private var auth: AuthSession
    @State private var location = LocationProvider(manager: CLLocationManager())
    private let client: any APIClient

    init() {
        let store = KeychainTokenStore.app
        let auth = AuthSession(store: store)
        _auth = State(initialValue: auth)
        var overrides: [MockRoute: MockResponse] = [:]
        #if DEBUG
        // Simulator only: `-mockCatchResponse catch_rejected_TOO_FAR` serves that existing example for POST /catch.
        if let name = UserDefaults.standard.string(forKey: "mockCatchResponse") {
            overrides[.postCatch] = .example(name)
        }
        #endif
        // LiveTransport + Config base URL at M1 (C5)
        client = HTTPAPIClient(
            baseURL: HTTPAPIClient.mockBaseURL,
            transport: AuthorizedTransport(
                inner: MockTransport(overrides: overrides),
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
            .environment(\.apiClient, client)
        }
    }
}
