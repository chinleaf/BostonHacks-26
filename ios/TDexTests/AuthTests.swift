import Foundation
import Testing
@testable import TDex

private let contractDir = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("contract/examples")

private func exampleData(_ name: String) throws -> Data {
    try Data(contentsOf: contractDir.appendingPathComponent("\(name).json"))
}

private func testStore() -> KeychainTokenStore {
    KeychainTokenStore(service: "com.bostonhacks26.TDex.test.\(UUID().uuidString)")
}

final class StubURLProtocol: URLProtocol {
    nonisolated(unsafe) static var handler: ((URLRequest) -> (HTTPURLResponse, Data))?
    nonisolated(unsafe) static var lastRequest: URLRequest?

    static func session() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubURLProtocol.self]
        return URLSession(configuration: config)
    }

    static func respond(status: Int, body: Data) {
        handler = { request in
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                           headerFields: ["Content-Type": "application/json"])!
            return (response, body)
        }
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        StubURLProtocol.lastRequest = request
        guard let handler = StubURLProtocol.handler else {
            client?.urlProtocol(self, didFailWithError: URLError(.unknown))
            return
        }
        let (response, data) = handler(request)
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

private struct FailingWriteStore: TokenStore {
    func read() throws -> String? { nil }
    func write(_ token: String) throws { throw KeychainError(status: errSecIO) }
    func delete() throws {}
}

@Suite(.serialized) @MainActor
struct AuthTests {
    private func client(store: any TokenStore, onUnauthorized: @escaping @Sendable () async -> Void = {}) -> HTTPAPIClient {
        HTTPAPIClient(
            baseURL: URL(string: "https://stub.invalid")!,
            transport: AuthorizedTransport(
                inner: LiveTransport(session: StubURLProtocol.session()),
                tokens: store, onUnauthorized: onUnauthorized))
    }

    @Test func headerAttachedWhenSignedIn() async throws {
        let store = testStore()
        defer { try? store.delete() }
        try store.write("tok-123")
        StubURLProtocol.lastRequest = nil
        StubURLProtocol.respond(status: 200, body: try exampleData("me"))

        let me = try await client(store: store).me()

        #expect(StubURLProtocol.lastRequest?.value(forHTTPHeaderField: "Authorization") == "Bearer tok-123")
        #expect(me == (try TDexJSON.decoder.decode(Me.self, from: exampleData("me"))))
    }

    @Test func noHeaderWhenSignedOut() async throws {
        let store = testStore()
        StubURLProtocol.lastRequest = nil
        StubURLProtocol.respond(status: 200, body: try exampleData("me"))

        _ = try await client(store: store).me()

        #expect(StubURLProtocol.lastRequest?.value(forHTTPHeaderField: "Authorization") == nil)
    }

    @Test func unauthorizedClearsSession() async throws {
        let store = testStore()
        defer { try? store.delete() }
        try store.write("tok-dead")
        let session = AuthSession(store: store)
        #expect(session.isSignedIn)
        StubURLProtocol.respond(status: 401, body: try exampleData("error"))

        let api = client(store: store, onUnauthorized: { await session.handleUnauthorized() })
        do {
            _ = try await api.me()
            Issue.record("expected me() to throw on 401")
        } catch let error as APIError {
            #expect(error.status == 401)
        }

        #expect(try store.read() == nil)
        #expect(session.isSignedIn == false)
    }

    /// The transport deletes the token itself, so a caller that forgot to wire onUnauthorized
    /// still can't keep a dead token.
    @Test func transportDeletesTokenWithoutCallback() async throws {
        let store = testStore()
        defer { try? store.delete() }
        try store.write("tok-dead")
        StubURLProtocol.respond(status: 401, body: try exampleData("error"))

        do {
            _ = try await client(store: store).me()
            Issue.record("expected me() to throw on 401")
        } catch let error as APIError {
            #expect(error.status == 401)
        }

        #expect(try store.read() == nil)
    }

    @Test func tokenSurvivesRelaunch() async throws {
        let service = "com.bostonhacks26.TDex.test.\(UUID().uuidString)"
        let storeA = KeychainTokenStore(service: service)
        defer { try? storeA.delete() }
        let sessionA = AuthSession(store: storeA)
        #expect(sessionA.isSignedIn == false)
        try await sessionA.signInDev(handle: "mo", using: HTTPAPIClient.mock())

        let storeB = KeychainTokenStore(service: service)
        let sessionB = AuthSession(store: storeB)
        let expected = try TDexJSON.decoder.decode(AuthToken.self, from: exampleData("auth_token")).token

        #expect(sessionB.isSignedIn)
        #expect(try storeB.read() == expected)
    }

    @Test func signInPostsHandleToAuthDev() async throws {
        let transport = MockTransport()
        let session = AuthSession(store: testStore())
        try await session.signInDev(handle: "  mo  ", using: HTTPAPIClient.mock(transport))
        defer { session.signOut() }

        let requests = await transport.requests
        #expect(requests.count == 1)
        let request = try #require(requests.first)
        #expect(request.httpMethod == "POST")
        #expect(request.url?.path == "/auth/dev")
        let bodyData = try #require(request.httpBody)
        let body = try #require(try JSONSerialization.jsonObject(with: bodyData) as? [String: String])
        #expect(body == ["handle": "mo"])
    }

    @Test func signOutThenSignInAsAnotherUser() async throws {
        let service = "com.bostonhacks26.TDex.test.\(UUID().uuidString)"
        let store = KeychainTokenStore(service: service)
        defer { try? store.delete() }
        let transport = MockTransport()
        let session = AuthSession(store: store)
        try await session.signInDev(handle: "mo", using: HTTPAPIClient.mock(transport))
        #expect(session.isSignedIn)

        session.signOut()
        #expect(session.isSignedIn == false)
        #expect(try store.read() == nil)
        // A relaunch stays signed out: the token is really gone, not just hidden.
        #expect(AuthSession(store: KeychainTokenStore(service: service)).isSignedIn == false)

        try await session.signInDev(handle: "demo", using: HTTPAPIClient.mock(transport))
        #expect(session.isSignedIn)
        let requests = await transport.requests
        var bodies: [[String: String]] = []
        for request in requests {
            let data = try #require(request.httpBody)
            bodies.append(try #require(try JSONSerialization.jsonObject(with: data) as? [String: String]))
        }
        #expect(bodies == [["handle": "mo"], ["handle": "demo"]])
    }

    @Test func writeFailureLeavesSignedOut() async {
        let session = AuthSession(store: FailingWriteStore())
        await #expect(throws: KeychainError.self) {
            try await session.signInDev(handle: "mo", using: HTTPAPIClient.mock())
        }
        #expect(session.isSignedIn == false)
    }

    @Test func errorCopyHasNoCodes() throws {
        func apiError(_ example: String, status: Int) throws -> APIError {
            var error = try TDexJSON.decoder.decode(APIErrorEnvelope.self, from: exampleData(example)).error
            error.status = status
            return error
        }
        let notFound = try apiError("error_not_found", status: 404)
        let invalid = try apiError("error_validation", status: 422)

        let messages = [
            AuthSession.message(for: notFound),
            AuthSession.message(for: invalid),
            AuthSession.message(for: URLError(.notConnectedToInternet)),
            AuthSession.message(for: NSError(domain: "x", code: 1)),
        ]
        #expect(messages == [
            "Demo login is turned off on this server",
            "That handle isn't allowed. Try another.",
            "Can't reach the server. Check your connection.",
            "Sign-in failed. Try again.",
        ])
        #expect(Set(messages).count == 4)
        #expect(!messages[0].contains(notFound.code))
        #expect(!messages[1].contains(invalid.code))
    }
}
