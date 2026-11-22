import Foundation

enum MockRoute: Hashable, Sendable {
    case authApple, authDev, postCatch, me, meStations, health
    case dex(line: String), car, leaderboard(window: String, metric: String)
}

enum MockResponse: Sendable {
    case example(String)               // example name without .json
    case raw(Data, status: Int)
}

enum MockTransportError: Error {
    case noExample(String)
    case missingBundleResource(String)
}

private final class BundleToken {}

actor MockTransport: Transport {
    /// Default example served for each route.
    private static let defaults: [MockRoute: String] = [
        .authApple: "auth_token",
        .authDev: "auth_token",
        .postCatch: "catch_accepted",
        .me: "me",
        .meStations: "me_stations",
        .health: "health",
        .dex(line: "red"): "dex_red",
        .car: "car_detail",
        .leaderboard(window: "day", metric: "coins"): "leaderboard_day_coins",
        // The app only asks for all/coins now; the demo mock serves the same example body for it.
        .leaderboard(window: "all", metric: "coins"): "leaderboard_day_coins",
    ]

    /// HTTP status per example, from contract/api.md. Anything not listed is 200.
    private static let statuses: [String: Int] = [
        "error": 401,
        "error_not_found": 404,
        "error_validation": 422,
        "catch_rejected_FEED_STALE": 503,
    ]

    private let overrides: [MockRoute: MockResponse]
    private(set) var requests: [URLRequest] = []

    init(overrides: [MockRoute: MockResponse] = [:]) {
        self.overrides = overrides
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        requests.append(request)
        let route = try Self.route(for: request)

        let data: Data
        let status: Int
        if let override = overrides[route] {
            switch override {
            case .example(let name):
                data = try Self.loadExample(name)
                status = Self.statuses[name] ?? 200
            case .raw(let bytes, let code):
                data = bytes
                status = code
            }
        } else if let name = Self.defaults[route] {
            data = try Self.loadExample(name)
            status = Self.statuses[name] ?? 200
        } else {
            throw MockTransportError.noExample("\(route)")
        }

        let response = HTTPURLResponse(
            url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": "application/json"])!
        return (data, response)
    }

    private static func route(for request: URLRequest) throws -> MockRoute {
        let method = request.httpMethod ?? "GET"
        let url = request.url!
        let path = url.path
        let query = Dictionary(
            uniqueKeysWithValues: (URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? [])
                .map { ($0.name, $0.value ?? "") })

        switch (method, path) {
        case ("POST", "/auth/apple"): return .authApple
        case ("POST", "/auth/dev"): return .authDev
        case ("POST", "/catch"): return .postCatch
        case ("GET", "/me"): return .me
        case ("GET", "/me/stations"): return .meStations
        case ("GET", "/health"): return .health
        case ("GET", "/dex"): return .dex(line: query["line"] ?? "")
        case ("GET", "/leaderboard"):
            return .leaderboard(window: query["window"] ?? "", metric: query["metric"] ?? "")
        case ("GET", _) where path.hasPrefix("/cars/") && path.count > "/cars/".count:
            return .car
        default:
            throw MockTransportError.noExample("\(method) \(path)")
        }
    }

    private static func loadExample(_ name: String) throws -> Data {
        guard let url = Bundle(for: BundleToken.self).url(forResource: name, withExtension: "json") else {
            throw MockTransportError.missingBundleResource(name)
        }
        return try Data(contentsOf: url)
    }
}
