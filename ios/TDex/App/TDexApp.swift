import SwiftUI

@main
struct TDexApp: App {
    var body: some Scene {
        WindowGroup {
            RootTabView()
                // LiveTransport + Config base URL at M1 (C5)
                .environment(\.apiClient, HTTPAPIClient.mock())
        }
    }
}
