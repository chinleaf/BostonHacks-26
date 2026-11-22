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

    @Test func selectionShowsOneLabelAtATime() {
        let model = MapViewModel(map: map(stationCount: 3))
        #expect(model.selectedStationID == nil)
        model.toggleSelection("s0")
        #expect(model.selectedStationID == "s0")
        model.toggleSelection("s1")
        #expect(model.selectedStationID == "s1")
        model.toggleSelection("s1")
        #expect(model.selectedStationID == nil)
    }

    @Test func tapPicksTheNearestStationWithinRadius() {
        let model = MapViewModel(map: map(stationCount: 2))
        let points = [(id: "a", point: CGPoint(x: 100, y: 100)), (id: "b", point: CGPoint(x: 120, y: 100))]
        model.tap(at: CGPoint(x: 117, y: 102), stationPoints: points)
        #expect(model.selectedStationID == "b")
        model.tap(at: CGPoint(x: 117, y: 102), stationPoints: points)  // same station again hides it
        #expect(model.selectedStationID == nil)
        model.tap(at: CGPoint(x: 100, y: 100), stationPoints: points)
        #expect(model.selectedStationID == "a")
        model.tap(at: CGPoint(x: 300, y: 300), stationPoints: points)  // empty map hides it
        #expect(model.selectedStationID == nil)
    }

    @Test func visitedStatusFollowsMeStationsAndIsUnknownOnFailure() async {
        let data = map(stationCount: 2)
        let model = MapViewModel(map: data)
        #expect(model.isVisited(data.stations[0]) == nil)
        await model.load(using: HTTPAPIClient.mock(MockTransport(overrides: [.meStations: .example("error")])))
        #expect(model.isVisited(data.stations[0]) == nil)
        await model.load(using: HTTPAPIClient.mock())
        // The mock list names real stations, so these synthetic ids are not visited.
        #expect(model.isVisited(data.stations[0]) == false)
        let real = (try? MapData.loadBundled())?.stations ?? []
        let hit = real.first { model.visitedStationIDs?.contains($0.id) == true }
        #expect(hit.flatMap { model.isVisited($0) } == true)
    }

    @Test func goodResponsesFillBothPills() async throws {
        let data = try MapData.loadBundled()
        let model = MapViewModel(map: data)
        await model.load(using: HTTPAPIClient.mock())
        #expect(model.pointsText.hasSuffix(" pts"))
        #expect(model.completedPercent == 2 * 100 / data.stations.count)
    }
}
