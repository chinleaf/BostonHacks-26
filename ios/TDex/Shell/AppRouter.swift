import Observation

enum AppTab: String, CaseIterable, Identifiable {
    case map, tdex, leaderboard
    var id: Self { self }
    var title: String {
        switch self {
        case .map: "Map"
        case .tdex: "T-Dex"
        case .leaderboard: "Leaderboard"
        }
    }
    var systemImage: String {
        switch self {
        case .map: "map.fill"
        case .tdex: "square.grid.3x3.fill"
        case .leaderboard: "trophy.fill"
        }
    }
}

/// One place that decides which tab is showing. The Map's trophy button, T-Dex's "Go to the map" and
/// Leaderboard's back chevron all set `selectedTab` through this.
@MainActor @Observable
final class AppRouter {
    var selectedTab: AppTab = .map

    func openLeaderboard() { selectedTab = .leaderboard }
    func openMap() { selectedTab = .map }
}
