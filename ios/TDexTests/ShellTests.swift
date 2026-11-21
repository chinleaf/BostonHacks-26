import Testing
@testable import TDex

struct ShellTests {
    @Test func tabsAreCatchDexLeaderboardInOrder() {
        #expect(AppTab.allCases.map(\.title) == ["Catch", "Dex", "Leaderboard"])
    }

    @Test func tabIconsAreDistinct() {
        let icons = AppTab.allCases.map(\.systemImage)
        #expect(Set(icons).count == icons.count)
    }
}
