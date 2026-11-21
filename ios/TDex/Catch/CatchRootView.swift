import SwiftUI

struct CatchRootView: View {
    @Environment(\.apiClient) private var client
    @State private var model = CatchHomeModel()

    var body: some View {
        Text(model.loadError ?? model.coinsText)
            .task { await model.load(using: client) }
    }
}
