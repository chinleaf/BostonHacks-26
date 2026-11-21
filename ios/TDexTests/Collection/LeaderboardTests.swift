import XCTest
@testable import TDex

/// Wraps C's `MockTransport` and counts `/leaderboard` requests.
private actor CountingTransport: Transport {
    private let inner: MockTransport
    private(set) var leaderboardRequests = 0

    init(inner: MockTransport) {
        self.inner = inner
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        if request.url?.path == "/leaderboard" { leaderboardRequests += 1 }
        return try await inner.send(request)
    }
}

@MainActor
final class LeaderboardTests: XCTestCase {
    private struct Entry {
        let rank: Int
        let userId: Int
        let handle: String
        let score: Int
    }

    /// A `/leaderboard` body in the shape of contract/examples/leaderboard_day_coins.json.
    private func boardBytes(
        window: LeaderboardWindow = .day,
        metric: LeaderboardMetric = .coins,
        entries: [Entry],
        me: Entry
    ) throws -> Data {
        func row(_ e: Entry) -> [String: Any] {
            ["rank": e.rank, "user_id": e.userId, "handle": e.handle, "score": e.score]
        }
        let object: [String: Any] = [
            "window": window.rawValue,
            "metric": metric.rawValue,
            "window_start": window == .all ? NSNull() as Any : "2026-11-21T08:00:00Z" as Any,
            "entries": entries.map(row),
            "me": row(me),
        ]
        return try JSONSerialization.data(withJSONObject: object)
    }

    private func makeModel(serving bytes: Data) -> LeaderboardViewModel {
        let transport = MockTransport(overrides: [
            .leaderboard(window: "day", metric: "coins"): .raw(bytes, status: 200),
        ])
        return LeaderboardViewModel(client: HTTPAPIClient.mock(transport))
    }

    func testPinnedRowShownWhenOutsideTop() async throws {
        let top = (1...50).map { Entry(rank: $0, userId: $0, handle: "rider\($0)", score: 1000 - $0) }
        let me = Entry(rank: 73, userId: 999, handle: "parkstreet", score: 12)
        let model = makeModel(serving: try boardBytes(entries: top, me: me))

        await model.refresh()

        XCTAssertEqual(model.state, .loaded)
        XCTAssertEqual(model.board?.me.rank, 73)
        XCTAssertTrue(model.showsPinnedRow)
    }

    func testPinnedRowHiddenWhenInList() async throws {
        let me = Entry(rank: 3, userId: 42, handle: "parkstreet", score: 120)
        let top = [
            Entry(rank: 1, userId: 7, handle: "ridgeline", score: 340),
            Entry(rank: 2, userId: 8, handle: "alewife", score: 200),
            me,
        ]
        let model = makeModel(serving: try boardBytes(entries: top, me: me))

        await model.refresh()

        XCTAssertEqual(model.state, .loaded)
        XCTAssertTrue(model.entries.contains { model.isMe($0) })
        XCTAssertFalse(model.showsPinnedRow)
    }

    func testSwitchingControlSendsOneRequest() async throws {
        let me = Entry(rank: 1, userId: 42, handle: "parkstreet", score: 5)
        var overrides: [MockRoute: MockResponse] = [:]
        for window in LeaderboardWindow.allCases {
            for metric in LeaderboardMetric.allCases {
                let bytes = try boardBytes(window: window, metric: metric, entries: [me], me: me)
                overrides[.leaderboard(window: window.rawValue, metric: metric.rawValue)] = .raw(bytes, status: 200)
            }
        }
        let counter = CountingTransport(inner: MockTransport(overrides: overrides))
        let model = LeaderboardViewModel(
            client: HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: counter))

        await model.refresh()
        let before = await counter.leaderboardRequests
        XCTAssertEqual(before, 1)

        model.metric = .cars
        await model.inFlight?.value
        // Give any stray second fetch (a second observer, an onChange) time to land.
        try await Task.sleep(for: .milliseconds(300))

        let after = await counter.leaderboardRequests
        XCTAssertEqual(after - before, 1, "switching metric must send exactly one request")
        XCTAssertEqual(model.board?.metric, .cars)

        // Setting the same value again sends nothing.
        model.metric = .cars
        try await Task.sleep(for: .milliseconds(300))
        let unchanged = await counter.leaderboardRequests
        XCTAssertEqual(unchanged, after)
    }
}
