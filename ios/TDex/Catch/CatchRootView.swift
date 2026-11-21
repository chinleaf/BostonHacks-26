import SwiftUI

struct CatchRootView: View {
    @Environment(\.apiClient) private var client
    @State private var model = CatchHomeModel()

    var body: some View {
        VStack(spacing: 12) {
            Text(model.loadError ?? model.coinsText)
            LocationStateView()
        }
        .task { await model.load(using: client) }
    }
}
