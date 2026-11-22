import XCTest
@testable import TDex

@MainActor
final class DexTests: XCTestCase {
    private func car(_ label: String, caught: Bool, rides: Int? = nil, last: String? = nil) -> [String: Any] {
        var json: [String: Any] = [
            "label": label, "series": "17", "tier": "common", "tier_provisional": true,
            "caught": caught, "times_ridden": rides.map { $0 as Any } ?? NSNull(),
        ]
        if let last { json["last_ridden_at"] = last }
        return json
    }

    private func dexResponse(_ line: String, _ cars: [[String: Any]]) throws -> MockResponse {
        let json: [String: Any] = [
            "line": line, "total_count": cars.count,
            "caught_count": cars.filter { ($0["caught"] as? Bool) == true }.count, "cars": cars,
        ]
        return .raw(try JSONSerialization.data(withJSONObject: json), status: 200)
    }

    private func model(_ overrides: [MockRoute: MockResponse]) async -> DexViewModel {
        let model = DexViewModel(client: HTTPAPIClient.mock(MockTransport(overrides: overrides)))
        await model.load()
        return model
    }

    /// red 2 of 4, green 3 of 3, blue 1 of 1, orange 0 of 2.
    private func standardOverrides() throws -> [MockRoute: MockResponse] {
        [
            .dex(line: "red"): try dexResponse("red", [
                car("1001", caught: true, rides: 2), car("1002", caught: false),
                car("1003", caught: true, rides: 1), car("1004", caught: false)]),
            .dex(line: "green"): try dexResponse("green", [
                car("3001", caught: true, rides: 1), car("3002", caught: true, rides: 1), car("3003", caught: true, rides: 1)]),
            .dex(line: "blue"): try dexResponse("blue", [car("0701", caught: true, rides: 5)]),
            .dex(line: "orange"): try dexResponse("orange", [car("1401", caught: false), car("1402", caught: false)]),
        ]
    }

    // MARK: counts

    func testFoundCountsPerLine() async throws {
        let m = await model(try standardOverrides())
        XCTAssertEqual(m.state, .loaded)
        XCTAssertEqual(DexViewModel.lines, [.red, .green, .blue, .orange], "the design's order")
        XCTAssertEqual(m.foundCount(.red), 2)
        XCTAssertEqual(m.totalCount(.red), 4)
        XCTAssertEqual(m.progressText(.red), "2 / 4 cars found")
        XCTAssertEqual(m.foundText(.green), "3 found")
        XCTAssertEqual(m.foundCount(.blue), 1)
        XCTAssertEqual(m.foundCount(.orange), 0)
        XCTAssertEqual(m.progress(.red), 0.5)
    }

    private func meResponse(carsDiscovered: Int) -> MockResponse {
        let json = #"{"user_id":1,"handle":"x","coins":0,"cars_discovered":\#(carsDiscovered),"times_ridden":0,"rank_day":null,"rank_week":null,"rank_all":null}"#
        return .raw(Data(json.utf8), status: 200)
    }

    func testHeaderIsMeCarsDiscovered() async throws {
        var overrides = try standardOverrides()
        overrides[.me] = meResponse(carsDiscovered: 38)
        let m = await model(overrides)
        XCTAssertEqual(m.carsDiscovered, 38)
        XCTAssertEqual(m.headerText, "38 cars found across 4 lines")
    }

    func testHeaderSaysCarForOne() async throws {
        var overrides = try standardOverrides()
        overrides[.me] = meResponse(carsDiscovered: 1)
        let m = await model(overrides)
        XCTAssertEqual(m.headerText, "1 car found across 4 lines")
    }

    func testFailedMeShowsDashInTheHeader() async throws {
        var overrides = try standardOverrides()
        overrides[.me] = .example("error")
        let m = await model(overrides)
        XCTAssertEqual(m.headerText, "— cars found across 4 lines")
        XCTAssertEqual(m.foundCount(.red), 2, "a failed /me must not blank the lines")
    }

    // MARK: grid

    func testFoundCarsOnlyAndNeverTheUncaught() async throws {
        let m = await model(try standardOverrides())
        let shown = m.foundCars(for: .red)
        XCTAssertEqual(shown.map(\.car.label), ["1001", "1003"])
        XCTAssertEqual(shown.count, m.foundCount(.red), "the grid and the count must agree")
        XCTAssertTrue(shown.allSatisfy(\.car.caught))
        XCTAssertFalse(shown.map(\.car.label).contains("1002"), "an uncaught car's number must never be shown")
    }

    func testNewestFirstAndNumbering() async throws {
        let overrides: [MockRoute: MockResponse] = [
            .dex(line: "red"): try dexResponse("red", [
                car("1001", caught: true, rides: 4, last: "2026-11-21T17:00:00Z"),
                car("1002", caught: false),
                car("1003", caught: true, rides: 1, last: "2026-11-23T17:00:00Z"),
                car("1004", caught: true, rides: 2, last: "2026-11-22T17:00:00Z"),
                car("1005", caught: true, rides: 3)]),   // no date: last
        ]
        let m = await model(overrides)
        let shown = m.foundCars(for: .red)
        XCTAssertEqual(shown.map(\.car.label), ["1003", "1004", "1001", "1005"])
        XCTAssertEqual(shown.map(\.numberText), ["No. 01", "No. 02", "No. 03", "No. 04"])
        XCTAssertEqual(shown.map(\.detailText), ["Nov 23 • 1 ride", "Nov 22 • 2 rides", "Nov 21 • 4 rides", "3 rides"])
    }

    func testWithoutDatesKeepsTheAPIOrderAndShowsRidesOnly() async throws {
        let m = await model(try standardOverrides())
        let shown = m.foundCars(for: .red)
        XCTAssertEqual(shown.map(\.car.label), ["1001", "1003"])
        XCTAssertEqual(shown.map(\.numberText), ["No. 01", "No. 02"])
        XCTAssertEqual(shown.map(\.detailText), ["2 rides", "1 ride"])
    }

    /// The real contract example D7 serves: the date and ride count come straight from `/dex`.
    func testContractVariantWithLastRiddenAt() async throws {
        let overrides: [MockRoute: MockResponse] = [.dex(line: "red"): .example("dex_red_with_last_ridden")]
        let m = await model(overrides)
        let shown = m.foundCars(for: .red)
        XCTAssertEqual(shown.map(\.car.label), ["1704"])
        XCTAssertEqual(shown.first?.car.lastRiddenAt, ISO8601DateFormatter().date(from: "2026-11-21T17:02:14Z"))
        XCTAssertEqual(shown.first?.numberText, "No. 01")
        XCTAssertEqual(shown.first?.detailText, "Nov 21 • 2 rides")
        XCTAssertEqual(m.progressText(.red), "1 / 3 cars found")
    }

    func testDatesReadInNewYorkTime() {
        // 03:46 UTC on Nov 22 is still the evening of Nov 21 in New York.
        let date = ISO8601DateFormatter().date(from: "2026-11-22T03:46:00Z")!
        XCTAssertEqual(DexViewModel.dateText(date), "Nov 21")
    }

    // MARK: empty and failed states

    func testEmptyStateAppearsExactlyWhenZeroAreFound() async throws {
        let idle = DexViewModel(client: HTTPAPIClient.mock())
        XCTAssertFalse(idle.isEmpty(.orange), "nothing is empty before it has loaded")

        let m = await model(try standardOverrides())
        XCTAssertTrue(m.isEmpty(.orange))
        XCTAssertFalse(m.isEmpty(.red))
        XCTAssertFalse(m.isEmpty(.green))
        XCTAssertFalse(m.isEmpty(.blue))
    }

    func testAFailedLineIsNotEmpty() async throws {
        var overrides = try standardOverrides()
        overrides[.dex(line: "blue")] = .example("error")
        let m = await model(overrides)
        XCTAssertTrue(m.isFailed(.blue))
        XCTAssertFalse(m.isEmpty(.blue), "a line that failed to load must say so, not claim it is empty")
        XCTAssertEqual(m.foundCount(.red), 2, "one failing line leaves the others intact")
        XCTAssertEqual(m.state, .failed)
    }

    func testGoToTheMapSetsMap() {
        let router = AppRouter()
        router.selectedTab = .tdex
        router.openMap()
        XCTAssertEqual(router.selectedTab, .map)
    }
}
