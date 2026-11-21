import SwiftUI

enum AppTab: String, CaseIterable, Identifiable {
    case catchCar, dex, leaderboard          // `catch` is a keyword
    var id: Self { self }
    var title: String {
        switch self {
        case .catchCar: "Catch"
        case .dex: "Dex"
        case .leaderboard: "Leaderboard"
        }
    }
    var systemImage: String {
        switch self {
        case .catchCar: "tram.fill"
        case .dex: "square.grid.3x3.fill"
        case .leaderboard: "list.number"
        }
    }
}

struct RootTabView: View {
    @Environment(LocationProvider.self) private var location
    @State private var selection: AppTab = .catchCar

    var body: some View {
        TabView(selection: $selection) {
            ForEach(AppTab.allCases) { tab in
                content(for: tab)
                    .tabItem { Label(tab.title, systemImage: tab.systemImage) }
                    .tag(tab)
            }
        }
        .task { location.start() }
    }

    @ViewBuilder
    private func content(for tab: AppTab) -> some View {
        switch tab {
        case .catchCar: CatchRootView()
        case .dex: DexRootView()                 // D's seam view, used as-is
        case .leaderboard: LeaderboardRootView() // D's seam view, used as-is
        }
    }
}
