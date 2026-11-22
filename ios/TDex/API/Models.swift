import Foundation

// MARK: - Coding

enum TDexJSON {
    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .custom { decoder in
            let string = try decoder.singleValueContainer().decode(String.self)
            guard let date = parseDate(string) else {
                throw DecodingError.dataCorrupted(.init(
                    codingPath: decoder.codingPath,
                    debugDescription: "Unparseable ISO 8601 date: \(string)"))
            }
            return date
        }
        return d
    }()

    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .custom { keys in
            AnyKey(snakeCased(keys.last!.stringValue))
        }
        e.dateEncodingStrategy = .iso8601
        e.outputFormatting = [.sortedKeys]
        return e
    }()

    /// Accepts whole seconds or 1–6 fractional digits, with `Z` or a ±hh:mm offset.
    static func parseDate(_ s: String) -> Date? {
        if let d = try? Date(s, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true)) { return d }
        if let d = try? Date(s, strategy: Date.ISO8601FormatStyle()) { return d }
        if let r = s.range(of: #"\.\d{4,}"#, options: .regularExpression) {
            let truncated = s.replacingCharacters(in: r, with: String(s[r].prefix(4)))
            return try? Date(truncated, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
        }
        return nil
    }

    /// camelCase -> snake_case, also splitting before a digit run: observationsLast5M -> observations_last_5m.
    /// (`.convertToSnakeCase` doesn't round-trip the contract's `observations_last_5m` key.)
    static func snakeCased(_ s: String) -> String {
        var out = ""
        var previous: Character?
        for ch in s {
            if let p = previous {
                if ch.isUppercase, !p.isNumber { out.append("_") }
                else if ch.isNumber, p.isLetter { out.append("_") }
            }
            out.append(ch.lowercased())
            previous = ch
        }
        return out
    }

    private struct AnyKey: CodingKey {
        var stringValue: String
        var intValue: Int? { nil }
        init(_ s: String) { stringValue = s }
        init?(stringValue: String) { self.stringValue = stringValue }
        init?(intValue: Int) { nil }
    }
}

// MARK: - Enums (raw values copied from the contract)

enum Line: String, Codable, CaseIterable, Sendable {
    case red, orange, blue, green, mattapan
}

enum Tier: String, Codable, CaseIterable, Sendable {
    case common, uncommon, rare, epic, legendary
}

enum ReasonCode: String, Codable, CaseIterable, Sendable {
    case unknownCar = "UNKNOWN_CAR"
    case feedStale = "FEED_STALE"
    case notRunning = "NOT_RUNNING"
    case staleLocation = "STALE_LOCATION"
    case tooFar = "TOO_FAR"
    case sameTrain = "SAME_TRAIN"
    case duplicate = "DUPLICATE"
    case tooFast = "TOO_FAST"
}

enum LeaderboardWindow: String, Codable, CaseIterable, Sendable {
    case day, week, all
}

enum LeaderboardMetric: String, Codable, CaseIterable, Sendable {
    case coins, cars
}

// MARK: - Errors

struct APIError: Error, Codable, Equatable, Sendable {
    let code: String
    let message: String
    /// HTTP status. Not part of the JSON body; the client sets it.
    var status: Int = 0

    var reason: ReasonCode? { ReasonCode(rawValue: code) }

    private enum CodingKeys: String, CodingKey { case code, message }
}

struct APIErrorEnvelope: Codable, Equatable, Sendable {
    let error: APIError
}

// MARK: - Responses and requests

struct AuthToken: Codable, Equatable, Sendable {
    let token: String
    let expiresAt: Date
    let userId: Int
    let handle: String
}

struct CatchRequest: Codable, Equatable, Sendable {
    let carLabel: String
    let lat: Double
    let lon: Double
    let accuracyM: Double
    let fixTs: Date
    let idempotencyKey: String
    let isSimulated: Bool
}

struct CatchResult: Codable, Equatable, Sendable {
    let verdict: String
    let reason: ReasonCode?
    let catchId: Int
    let carLabel: String
    let line: Line?
    let tier: Tier?
    let tierProvisional: Bool?
    let coinsAwarded: Int
    let isDiscovery: Bool
    let stationId: String?
    let stationName: String?
    let serverTs: Date
    let replay: Bool
    /// Rejects with UNKNOWN_CAR, NOT_RUNNING or TOO_FAR only, and absent until B8 ships (contract/api.md).
    var nearestStationId: String? = nil
    var trainHere: Bool? = nil
}

struct Me: Codable, Equatable, Sendable {
    let userId: Int
    let handle: String
    let coins: Int
    let carsDiscovered: Int
    let timesRidden: Int
    let rankDay: Int?
    let rankWeek: Int?
    let rankAll: Int?
}

/// GET /me/stations (E0 seam; C8/C9 build on it).
struct MeStations: Codable, Equatable, Sendable {
    struct Station: Codable, Equatable, Sendable {
        let stationId: String
        let catches: Int
        let carsDiscovered: Int
        let lastCatchAt: Date
    }
    let stations: [Station]
}

struct Dex: Codable, Equatable, Sendable {
    struct Car: Codable, Equatable, Sendable {
        let label: String
        let series: String
        let tier: Tier?
        let tierProvisional: Bool
        let caught: Bool
        let timesRidden: Int?
        /// The most recent accepted catch of this car. Optional in the contract (requested for C11, absent until D ships it).
        var lastRiddenAt: Date? = nil
    }
    let line: Line
    let totalCount: Int
    let caughtCount: Int
    let cars: [Car]
}

struct CarDetail: Codable, Equatable, Sendable {
    struct FirstCatch: Codable, Equatable, Sendable {
        let stationId: String
        let stationName: String
        let serverTs: Date
    }
    let label: String
    let line: Line
    let series: String
    let tier: Tier
    let tierProvisional: Bool
    let caught: Bool
    let timesRidden: Int
    let firstCatch: FirstCatch?
}

struct Leaderboard: Codable, Equatable, Sendable {
    struct Row: Codable, Equatable, Sendable {
        let rank: Int
        let userId: Int
        let handle: String
        let score: Int
    }
    /// The caller's own row. `rank` is null when the caller's score is 0.
    struct MeRow: Codable, Equatable, Sendable {
        let rank: Int?
        let userId: Int
        let handle: String
        let score: Int
    }
    let window: LeaderboardWindow
    let metric: LeaderboardMetric
    let windowStart: Date?
    let entries: [Row]
    let me: MeRow
    /// Users with points in the window. Optional in the contract (absent until D8 ships).
    var players: Int? = nil
}

struct Health: Codable, Equatable, Sendable {
    let snapshotAgeS: Double
    let lastEventAt: Date?
    let carsInSnapshot: Int
    /// `.convertFromSnakeCase` maps `observations_last_5m` to `observationsLast5M` (capital M).
    let observationsLast5M: Int
    let replay: Bool
}
