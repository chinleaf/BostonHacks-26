import SwiftUI

struct RootTabView: View {
    @Environment(LocationProvider.self) private var location
    @Environment(AppRouter.self) private var router

    var body: some View {
        @Bindable var router = router
        TabView(selection: $router.selectedTab) {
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
        case .map: MapRootView()
        case .tdex: DexRootView()                // restyled in C11
        case .leaderboard: LeaderboardRootView() // restyled in C12
        }
    }
}
