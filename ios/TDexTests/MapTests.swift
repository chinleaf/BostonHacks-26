import Foundation
import Testing
@testable import TDex

private func station(_ id: String, lines: [Line] = [.red]) -> MapData.Station {
    MapData.Station(id: id, name: id, lines: lines, lat: 42.35, lon: -71.06)
}

private func map(stationCount: Int) -> MapData {
    MapData(generatedAt: "", source: "", stations: (0..<stationCount).map { station("s\($0)") }, lines: [])
}

private func visited(_ ids: [String]) -> MeStations {
    MeStations(stations: ids.map { MeStations.Station(stationId: $0, catches: 1, carsDiscovered: 1, lastCatchAt: Date(timeIntervalSince1970: 0)) })
}

@MainActor
struct MapTests {
    @Test func bundleDecodesWithFourLinesAndEveryStationHasALine() throws {
        let data = try MapData.loadBundled()
        #expect(Set(data.lines.map(\.line)) == [.red, .orange, .blue, .green])
        #expect(!data.stations.isEmpty)
        #expect(data.stations.allSatisfy { !$0.lines.isEmpty })
        #expect(data.lines.allSatisfy { !$0.coordinatePaths.isEmpty && $0.coordinatePaths.allSatisfy { $0.count >= 2 } })
    }

    @Test func everyMockVisitedIDIsInTheBundle() async throws {
        let data = try MapData.loadBundled()
        let stations = try await HTTPAPIClient.mock().myStations()
        #expect(!stations.stations.isEmpty)
        #expect(data.unknownIDs(in: stations) == [])
    }

    @Test func aFakeIDIsCaught() throws {
        let data = try MapData.loadBundled()
        #expect(data.unknownIDs(in: visited(["place-pktrm", "place-not-a-station"])) == ["place-not-a-station"])
    }

    @Test func ringFloorsInsteadOfRounding() {
        // 2 of 7 = 28.57%: floor 28, round 29.
        #expect(MapViewModel.percent(visited: visited(["s0", "s1"]), in: map(stationCount: 7)) == 28)
        #expect(MapViewModel.percent(visited: visited([]), in: map(stationCount: 7)) == 0)
        #expect(MapViewModel.percent(visited: visited(["s0", "gone"]), in: map(stationCount: 4)) == 25)
    }

    @Test func pointsUseFixedGrouping() {
        #expect(MapViewModel.pointsText(coins: 2450) == "2,450 pts")
        #expect(MapViewModel.pointsText(coins: 0) == "0 pts")
        #expect(MapViewModel.pointsText(coins: 1_234_567) == "1,234,567 pts")
    }

    @Test func trophyOpensTheLeaderboard() {
        let router = AppRouter()
        #expect(router.selectedTab == .map)
        router.openLeaderboard()
        #expect(router.selectedTab == .leaderboard)
    }

    @Test func failedMeShowsDashNotZero() async {
        let transport = MockTransport(overrides: [.me: .example("error")])
        let model = MapViewModel(map: try? MapData.loadBundled())
        await model.load(using: HTTPAPIClient.mock(transport))
        #expect(model.pointsText == "—")
        #expect(model.completedPercent != nil, "a failed /me must not blank the ring")
    }

    @Test func failedStationsShowsDashAndKeepsPoints() async {
        let transport = MockTransport(overrides: [.meStations: .example("error")])
        let model = MapViewModel(map: try? MapData.loadBundled())
        await model.load(using: HTTPAPIClient.mock(transport))
        #expect(model.percentText == "—")
        #expect(model.pointsText != "—")
    }

    @Test func goodResponsesFillBothPills() async throws {
        let data = try MapData.loadBundled()
        let model = MapViewModel(map: data)
        await model.load(using: HTTPAPIClient.mock())
        #expect(model.pointsText.hasSuffix(" pts"))
        #expect(model.completedPercent == 2 * 100 / data.stations.count)
    }
}
