import Foundation
import SwiftUI

protocol Transport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

protocol APIClient: Sendable {
    func signInWithApple(identityToken: String) async throws -> AuthToken
    func signInDev(handle: String) async throws -> AuthToken
    func submitCatch(_ request: CatchRequest) async throws -> CatchResult
    func me() async throws -> Me
    func myStations() async throws -> MeStations
    func dex(line: Line) async throws -> Dex
    func car(label: String) async throws -> CarDetail
    func leaderboard(window: LeaderboardWindow, metric: LeaderboardMetric) async throws -> Leaderboard
    func health() async throws -> Health
}

struct HTTPAPIClient: APIClient {
    let baseURL: URL
    let transport: any Transport

    static let mockBaseURL = URL(string: "https://mock.invalid")!

    static func mock(_ transport: MockTransport = MockTransport()) -> HTTPAPIClient {
        HTTPAPIClient(baseURL: mockBaseURL, transport: transport)
    }

    func signInWithApple(identityToken: String) async throws -> AuthToken {
        try await perform(post("/auth/apple", body: ["identity_token": identityToken]))
    }

    func signInDev(handle: String) async throws -> AuthToken {
        try await perform(post("/auth/dev", body: ["handle": handle]))
    }

    func submitCatch(_ request: CatchRequest) async throws -> CatchResult {
        try await perform(post("/catch", body: request))
    }

    func me() async throws -> Me {
        try await perform(get("/me"))
    }

    func myStations() async throws -> MeStations {
        try await perform(get("/me/stations"))
    }

    func dex(line: Line) async throws -> Dex {
        try await perform(get("/dex", query: [URLQueryItem(name: "line", value: line.rawValue)]))
    }

    func car(label: String) async throws -> CarDetail {
        let encoded = label.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? label
        return try await perform(get("/cars/\(encoded)"))
    }

    func leaderboard(window: LeaderboardWindow, metric: LeaderboardMetric) async throws -> Leaderboard {
        try await perform(get("/leaderboard", query: [
            URLQueryItem(name: "window", value: window.rawValue),
            URLQueryItem(name: "metric", value: metric.rawValue),
        ]))
    }

    func health() async throws -> Health {
        try await perform(get("/health"))
    }

    // MARK: - Plumbing

    private func url(_ path: String, query: [URLQueryItem] = []) -> URL {
        var c = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)!
        c.percentEncodedPath = path
        if !query.isEmpty { c.queryItems = query }
        return c.url!
    }

    private func get(_ path: String, query: [URLQueryItem] = []) -> URLRequest {
        var r = URLRequest(url: url(path, query: query))
        r.httpMethod = "GET"
        return r
    }

    private func post<B: Encodable>(_ path: String, body: B) throws -> URLRequest {
        var r = URLRequest(url: url(path))
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try TDexJSON.encoder.encode(body)
        return r
    }

    private func perform<T: Decodable>(_ request: @autoclosure () throws -> URLRequest) async throws -> T {
        let (data, response) = try await transport.send(try request())
        guard (200..<300).contains(response.statusCode) else {
            var error = try TDexJSON.decoder.decode(APIErrorEnvelope.self, from: data).error
            error.status = response.statusCode
            throw error
        }
        return try TDexJSON.decoder.decode(T.self, from: data)
    }
}

// MARK: - Environment

private struct APIClientKey: EnvironmentKey {
    static let defaultValue: any APIClient = HTTPAPIClient.mock()
}

extension EnvironmentValues {
    var apiClient: any APIClient {
        get { self[APIClientKey.self] }
        set { self[APIClientKey.self] = newValue }
    }
}
