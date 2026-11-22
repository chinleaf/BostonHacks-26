import Foundation
import SwiftUI
import Testing
@testable import TDex

private let t0 = Date(timeIntervalSince1970: 1795280400)
private let contractDir = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("contract/examples")

private func exampleData(_ name: String) throws -> Data {
    try Data(contentsOf: contractDir.appendingPathComponent("\(name).json"))
}

/// Wraps a MockTransport, failing the first `failures` calls, and records every request.
actor FlakyTransport: Transport {
    enum Failure { case timeout, html502 }
    private let inner: MockTransport
    private let failure: Failure
    private var remaining: Int
    private(set) var requests: [URLRequest] = []

    init(inner: MockTransport = MockTransport(), failure: Failure, failures: Int) {
        self.inner = inner
        self.failure = failure
        self.remaining = failures
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        requests.append(request)
        if remaining > 0 {
            remaining -= 1
            switch failure {
            case .timeout:
                throw URLError(.timedOut)
            case .html502:
                let response = HTTPURLResponse(url: request.url!, statusCode: 502, httpVersion: "HTTP/1.1", headerFields: nil)!
                return (Data("<html><body>502 Bad Gateway</body></html>".utf8), response)
            }
        }
        return try await inner.send(request)
    }
}

@MainActor
private func readyLocation() -> LocationProvider {
    let provider = LocationProvider(manager: nil)
    provider.ingest(
        Fix(latitude: 42.34960, longitude: -71.09970, horizontalAccuracy: 20, timestamp: t0, isSimulated: true),
        now: t0)
    provider.setAccess(.authorized)
    return provider
}

@MainActor
private func typed(_ digits: String) -> CatchViewModel {
    let vm = CatchViewModel(home: CatchHomeModel(), autoRetries: 0)  // these tests drive the manual Retry path
    for digit in digits { vm.press(digit) }
    return vm
}

private func catchBodies(_ requests: [URLRequest]) -> [Data] {
    requests.filter { $0.url?.path == "/catch" }.compactMap(\.httpBody)
}

private func key(in body: Data) throws -> String {
    let json = try #require(try JSONSerialization.jsonObject(with: body) as? [String: Any])
    return try #require(json["idempotency_key"] as? String)
}

@MainActor
struct CatchTests {
    @Test(arguments: ReasonCode.allCases)
    func everyReasonRendersItsCopy(code: ReasonCode) async throws {
        let transport = MockTransport(overrides: [.postCatch: .example("catch_rejected_\(code.rawValue)")])
        let vm = typed("0712")
        await vm.submit(location: readyLocation(), client: HTTPAPIClient.mock(transport))
        #expect(vm.state == .rejected(banner: ReasonCopy.banner(reason: code, label: "0712", trainHere: nil, nearestStationName: nil)))
    }

    @Test func reasonCopyIsDistinctAndPlain() {
        let messages = ReasonCode.allCases.map { ReasonCopy.text(for: $0) }
        #expect(messages.count == 8)
        #expect(Set(messages).count == 8)
        for (code, message) in zip(ReasonCode.allCases, messages) {
            #expect(!message.isEmpty)
            #expect(!message.contains(code.rawValue), "\(code.rawValue) leaks into its copy")
            #expect(!message.contains("_"))
        }
    }

    @Test func retryAfterTimeoutReusesKeyAndBody() async throws {
        let transport = FlakyTransport(failure: .timeout, failures: 1)
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let vm = typed("0712")
        let location = readyLocation()

        await vm.submit(location: location, client: client)
        #expect(vm.state == .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true))
        await vm.retry(client: client)
        guard case .accepted = vm.state else { Issue.record("expected accepted, got \(vm.state)"); return }

        let bodies = catchBodies(await transport.requests)
        #expect(bodies.count == 2)
        #expect(bodies.first == bodies.last)
    }

    @Test func retryAfterUndecodable502ReusesKey() async throws {
        let transport = FlakyTransport(failure: .html502, failures: 1)
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let vm = typed("0712")
        let location = readyLocation()

        await vm.submit(location: location, client: client)
        #expect(vm.state == .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true))
        await vm.retry(client: client)
        guard case .accepted = vm.state else { Issue.record("expected accepted, got \(vm.state)"); return }

        let bodies = catchBodies(await transport.requests)
        #expect(bodies.count == 2)
        #expect(try key(in: bodies[0]) == key(in: bodies[1]))
        #expect(bodies.first == bodies.last)
    }

    @Test func newAttemptAfterResultGetsNewKey() async throws {
        let first = MockTransport()
        let second = MockTransport(overrides: [.postCatch: .example("catch_rejected_TOO_FAR")])
        let vm = typed("0712")
        let location = readyLocation()

        await vm.submit(location: location, client: HTTPAPIClient.mock(first))
        guard case .accepted = vm.state else { Issue.record("expected accepted"); return }
        for digit in "0713" { vm.press(digit) }
        await vm.submit(location: location, client: HTTPAPIClient.mock(second))
        #expect(vm.state == .rejected(banner: ReasonCopy.banner(reason: .tooFar, label: "0713", trainHere: nil, nearestStationName: nil)))

        let key1 = try key(in: #require(await catchBodies(first.requests).first))
        let key2 = try key(in: #require(await catchBodies(second.requests).first))
        #expect(key1 != key2)
        let uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
        #expect(key1.wholeMatch(of: uuid) != nil)
        #expect(key2.wholeMatch(of: uuid) != nil)
    }

    @Test func requestBodyCarriesFixAndLeadingZeros() async throws {
        let transport = MockTransport()
        let vm = typed("0712")
        await vm.submit(location: readyLocation(), client: HTTPAPIClient.mock(transport))

        let body = try #require(await catchBodies(transport.requests).first)
        let raw = try #require(try JSONSerialization.jsonObject(with: body) as? [String: Any])
        #expect(raw["car_label"] as? String == "0712")
        let sent = try TDexJSON.decoder.decode(CatchRequest.self, from: body)
        #expect(sent.carLabel == "0712")
        #expect(sent.lat == 42.34960)
        #expect(sent.lon == -71.09970)
        #expect(sent.accuracyM == 20)
        #expect(sent.fixTs == t0)
        #expect(sent.isSimulated == true)
    }

    @Test func padRules() {
        let vm = CatchViewModel(home: CatchHomeModel())
        let location = readyLocation()
        for digit in "07123" { vm.press(digit) }
        #expect(vm.digits == "0712")
        #expect(vm.submitDisabledReason(location: location) == nil)
        vm.backspace()
        #expect(vm.digits == "071")
        #expect(vm.submitDisabledReason(location: location) == "Enter all 4 digits")
        vm.press("a")
        #expect(vm.digits == "071")
        vm.clear()
        #expect(vm.digits == "")
    }

    @Test func deniedWithFixStillShowsReason() async {
        let location = readyLocation()
        location.setAccess(.denied)
        let transport = MockTransport()
        let vm = typed("0712")

        #expect(location.lastGoodFix != nil)
        #expect(vm.submitDisabledReason(location: location)
                == "Location is off for T-Dex. Turn it on in Settings to catch cars.")
        await vm.submit(location: location, client: HTTPAPIClient.mock(transport))
        #expect(await transport.requests.count == 0)
    }

    @Test func acceptedRefreshesCoinsAndRejectDoesNot() async {
        let accepted = MockTransport()
        let vm = typed("0712")
        await vm.submit(location: readyLocation(), client: HTTPAPIClient.mock(accepted))
        #expect(await accepted.requests.compactMap { $0.url?.path } == ["/catch", "/me"])

        let rejected = MockTransport(overrides: [.postCatch: .example("catch_rejected_TOO_FAR")])
        let vm2 = typed("0712")
        await vm2.submit(location: readyLocation(), client: HTTPAPIClient.mock(rejected))
        #expect(await rejected.requests.compactMap { $0.url?.path } == ["/catch"])
    }

    @Test func resultCardModelFromAcceptedExample() throws {
        let result = try TDexJSON.decoder.decode(CatchResult.self, from: exampleData("catch_accepted"))
        let card = try #require(ResultCardModel(result))
        #expect(card.carLabel == "1704")
        #expect(card.lineName == "Red Line")
        #expect(card.tierName == "Rare")
        #expect(card.coinsText == "+120 coins")
        #expect(card.isNew == true)

        var json = try #require(try JSONSerialization.jsonObject(with: exampleData("catch_accepted")) as? [String: Any])
        json["is_discovery"] = false
        let repeat_ = try TDexJSON.decoder.decode(CatchResult.self, from: JSONSerialization.data(withJSONObject: json))
        #expect(ResultCardModel(repeat_)?.isNew == false)
    }

    @Test(.enabled(if: ProcessInfo.processInfo.environment["TDEX_RENDER_CARDS"] != nil))
    func renderCards() throws {
        var directory = URL(fileURLWithPath: "/tmp/c4_cards")
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        } catch {
            directory = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("c4_cards")
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        }
        print("c4 cards directory: \(directory.path)")

        func render<V: View>(_ view: V, name: String) throws {
            let renderer = ImageRenderer(content: view.frame(width: 390).padding(.vertical, 12).background(Color.white))
            renderer.scale = 2
            let png = try #require(renderer.uiImage?.pngData(), "\(name) did not render")
            try png.write(to: directory.appendingPathComponent("\(name).png"))
        }

        let result = try TDexJSON.decoder.decode(CatchResult.self, from: exampleData("catch_accepted"))
        try render(ResultCardView(model: try #require(ResultCardModel(result))), name: "accepted")
        for code in ReasonCode.allCases {
            try render(RejectCardView(message: ReasonCopy.text(for: code)), name: "reject_\(code.rawValue)")
        }
    }
}
