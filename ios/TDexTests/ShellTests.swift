import Testing
@testable import TDex

struct ShellTests {
    @Test func tabsAreMapTDexLeaderboardInOrder() {
        #expect(AppTab.allCases.map(\.title) == ["Map", "T-Dex", "Leaderboard"])
    }

    @Test func tabIconsAreDistinct() {
        let icons = AppTab.allCases.map(\.systemImage)
        #expect(Set(icons).count == icons.count)
    }
}
