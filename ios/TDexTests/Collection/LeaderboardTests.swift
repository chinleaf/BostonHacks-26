import XCTest
@testable import TDex

/// Wraps C's `MockTransport` and records every `/leaderboard` request.
private actor CountingTransport: Transport {
    private let inner: MockTransport
    private(set) var queries: [String] = []

    init(inner: MockTransport) {
        self.inner = inner
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        if request.url?.path == "/leaderboard" { queries.append(request.url?.query ?? "") }
        return try await inner.send(request)
    }
}

@MainActor
final class LeaderboardTests: XCTestCase {
    private struct Entry {
        let rank: Int?
        let userId: Int
        let handle: String
        let score: Int
    }

    /// A `/leaderboard` body in the shape of contract/examples/leaderboard_day_coins.json.
    private func boardBytes(entries: [Entry], me: Entry, players: Int? = nil) throws -> Data {
        func row(_ e: Entry) -> [String: Any] {
            ["rank": e.rank.map { $0 as Any } ?? NSNull(), "user_id": e.userId, "handle": e.handle, "score": e.score]
        }
        var object: [String: Any] = [
            "window": "all", "metric": "coins", "window_start": NSNull(),
            "entries": entries.map(row), "me": row(me),
        ]
        if let players { object["players"] = players }
        return try JSONSerialization.data(withJSONObject: object)
    }

    private func entries(_ count: Int) -> [Entry] {
        (1...max(count, 1)).prefix(count).map { Entry(rank: $0, userId: $0, handle: "rider\($0)", score: 1000 - $0) }
    }

    private func loadedModel(entries list: [Entry], me: Entry, players: Int? = nil) async throws -> LeaderboardViewModel {
        let bytes = try boardBytes(entries: list, me: me, players: players)
        let transport = MockTransport(overrides: [.leaderboard(window: "all", metric: "coins"): .raw(bytes, status: 200)])
        let model = LeaderboardViewModel(client: HTTPAPIClient.mock(transport))
        await model.refresh()
        return model
    }

    private let someone = Entry(rank: 73, userId: 999, handle: "parkstreet", score: 12)

    // MARK: podium

    func testPodiumWithFewerThanThreePlayersInventsNothing() async throws {
        for count in 0...2 {
            let model = try await loadedModel(entries: entries(count), me: someone)
            XCTAssertEqual(model.state, .loaded, "\(count) players")
            let slots = [model.podium.first, model.podium.second, model.podium.third]
            XCTAssertEqual(slots.compactMap { $0 }.count, count, "\(count) players")
            XCTAssertTrue(model.rows.isEmpty, "\(count) players")
        }
        let one = try await loadedModel(entries: entries(1), me: someone)
        XCTAssertEqual(one.podium.first?.handle, "rider1")
        XCTAssertNil(one.podium.second)
        XCTAssertNil(one.podium.third)
    }

    func testPodiumThenRowsFromFourthPlace() async throws {
        let model = try await loadedModel(entries: entries(6), me: someone)
        XCTAssertEqual(model.podium.first?.rank, 1)
        XCTAssertEqual(model.podium.second?.rank, 2)
        XCTAssertEqual(model.podium.third?.rank, 3)
        XCTAssertEqual(model.rows.map(\.rank), [4, 5, 6])
    }

    // MARK: pinned row

    func testPinnedRowIsAlwaysPresent() async throws {
        // Outside the listed rows.
        let outside = try await loadedModel(entries: entries(5), me: someone)
        XCTAssertEqual(outside.me?.handle, "parkstreet")
        XCTAssertEqual(LeaderboardViewModel.rankText(outside.me?.rank), "73")

        // Inside the listed rows.
        let inside = Entry(rank: 2, userId: 2, handle: "rider2", score: 998)
        let listed = try await loadedModel(entries: entries(5), me: inside)
        XCTAssertNotNil(listed.me)
        XCTAssertTrue(listed.entries.contains { listed.isMe($0) })

        // Unranked (score 0): the row is still there, with a dash for the rank.
        let unranked = Entry(rank: nil, userId: 500, handle: "newbie", score: 0)
        let none = try await loadedModel(entries: entries(5), me: unranked)
        XCTAssertNotNil(none.me)
        XCTAssertEqual(LeaderboardViewModel.rankText(none.me?.rank), "—")
    }

    // MARK: avatars

    func testAvatarColorIsStable() {
        // Fixed expectations: FNV-1a, never `hashValue`, which Swift randomizes on every launch.
        XCTAssertEqual(Avatar.stableHash("parkstreet"), 4_221_001_538)
        XCTAssertEqual(Avatar.stableHash("abrar"), 3_296_303_963)
        XCTAssertEqual(Avatar.line(for: "parkstreet"), .blue)
        XCTAssertEqual(Avatar.line(for: "oakgrove"), .green)
        XCTAssertEqual(Avatar.line(for: "abrar"), .orange)
        XCTAssertEqual(Avatar.line(for: "parkstreet"), Avatar.line(for: "parkstreet"))
    }

    func testAvatarLetterIsTheUppercasedFirstLetter() {
        XCTAssertEqual(Avatar.letter(for: "abrar"), "A")
        XCTAssertEqual(Avatar.letter(for: "Wonderland_w"), "W")
        XCTAssertEqual(Avatar.letter(for: ""), "?")
    }

    // MARK: subtitle and numbers

    func testSubtitleHasNoCountWithoutPlayers() async throws {
        let model = try await loadedModel(entries: entries(3), me: someone)
        XCTAssertEqual(model.subtitle, "total points")
    }

    func testSubtitleWithPlayers() async throws {
        let many = try await loadedModel(entries: entries(3), me: someone, players: 1284)
        XCTAssertEqual(many.subtitle, "1,284 players • total points")
        let one = try await loadedModel(entries: entries(1), me: someone, players: 1)
        XCTAssertEqual(one.subtitle, "1 player • total points")
    }

    func testNumbersUseFixedGrouping() {
        XCTAssertEqual(LeaderboardViewModel.number(9870), "9,870")
        XCTAssertEqual(LeaderboardViewModel.number(12), "12")
        XCTAssertEqual(LeaderboardViewModel.number(1_234_567), "1,234,567")
    }

    // MARK: requests

    func testAlwaysAsksForTheAllTimeCoinsBoardOnce() async throws {
        let bytes = try boardBytes(entries: entries(3), me: someone)
        let counter = CountingTransport(inner: MockTransport(overrides: [
            .leaderboard(window: "all", metric: "coins"): .raw(bytes, status: 200),
        ]))
        let model = LeaderboardViewModel(
            client: HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: counter))

        model.loadIfNeeded()
        await model.inFlight?.value
        model.loadIfNeeded()   // the tab reappearing must not refetch
        try await Task.sleep(for: .milliseconds(200))

        let queries = await counter.queries
        XCTAssertEqual(queries.count, 1)
        XCTAssertTrue(queries[0].contains("window=all"))
        XCTAssertTrue(queries[0].contains("metric=coins"))
    }

    func testAFailedLoadSaysSoAndShowsNoRows() async throws {
        let transport = MockTransport(overrides: [.leaderboard(window: "all", metric: "coins"): .example("error")])
        let model = LeaderboardViewModel(client: HTTPAPIClient.mock(transport))
        await model.refresh()
        XCTAssertEqual(model.state, .failed)
        XCTAssertEqual(model.statusText, "Couldn't load the leaderboard. Pull down to try again.")
        XCTAssertNil(model.me)
        XCTAssertTrue(model.rows.isEmpty)
    }

    func testBackChevronGoesToTheMap() {
        let router = AppRouter()
        router.openLeaderboard()
        XCTAssertEqual(router.selectedTab, .leaderboard)
        router.openMap()
        XCTAssertEqual(router.selectedTab, .map)
    }
}
