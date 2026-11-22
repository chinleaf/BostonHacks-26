import Foundation
import Testing
@testable import TDex

private let t0 = Date(timeIntervalSince1970: 1795280400)
private let acceptedURL = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("contract/examples/catch_accepted.json")

/// Collects what `pause` saw, so tests can look at the state during each wait.
private final class PauseLog: @unchecked Sendable {
    var waits: [Int] = []
    var states: [CatchViewModel.State] = []
    var vm: CatchViewModel?
}

@MainActor
private func readyLocation() -> LocationProvider {
    let provider = LocationProvider(manager: nil)
    provider.ingest(
        Fix(latitude: 42.35639, longitude: -71.0624, horizontalAccuracy: 20, timestamp: t0, isSimulated: false),
        now: t0)
    provider.setAccess(.authorized)
    return provider
}

@MainActor
private func makeVM(typed digits: String = "1704", log: PauseLog = PauseLog(), autoRetries: Int = 3) -> CatchViewModel {
    let vm = CatchViewModel(home: CatchHomeModel(), autoRetries: autoRetries, pause: { n in
        await MainActor.run {
            log.waits.append(n)
            if let vm = log.vm { log.states.append(vm.state) }
        }
    })
    log.vm = vm
    vm.setDigits(digits)
    return vm
}

private func catchBodies(_ requests: [URLRequest]) -> [Data] {
    requests.filter { $0.url?.path == "/catch" }.compactMap(\.httpBody)
}

@MainActor
struct ResilienceTests {
    @Test func offlineThenOnlineSendsOneKeyThreeTimesAndEndsAccepted() async throws {
        let transport = FlakyTransport(failure: .timeout, failures: 2)
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let log = PauseLog()
        let vm = makeVM(log: log)

        await vm.submit(location: readyLocation(), client: client)

        guard case .accepted = vm.state else { Issue.record("expected accepted, got \(vm.state)"); return }
        let bodies = catchBodies(await transport.requests)
        #expect(bodies.count == 3)
        #expect(Set(bodies).count == 1, "every retry must send the same key, fix and fix_ts")
        let json = try #require(try JSONSerialization.jsonObject(with: bodies[0]) as? [String: Any])
        #expect(json["idempotency_key"] is String)
        #expect(log.waits == [1, 2])
        #expect(log.states == [.retrying(attempt: 1), .retrying(attempt: 2)], "the card shows Retrying… during each wait")
    }

    @Test func givesUpAfterThreeRetriesThenManualRetryReusesTheKey() async throws {
        let transport = FlakyTransport(failure: .timeout, failures: 4)  // the first try and all 3 retries fail
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let vm = makeVM()
        let location = readyLocation()

        await vm.submit(location: location, client: client)
        #expect(vm.state == .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true))
        #expect(catchBodies(await transport.requests).count == 4)

        await vm.retry(client: client)
        guard case .accepted = vm.state else { Issue.record("expected accepted, got \(vm.state)"); return }
        let bodies = catchBodies(await transport.requests)
        #expect(bodies.count == 5)
        #expect(Set(bodies).count == 1)
    }

    @Test func retryingShowsTheRetryingReason() async {
        let transport = FlakyTransport(failure: .timeout, failures: 1)
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let location = readyLocation()
        let log = PauseLog()
        let vm = makeVM(log: log)
        // Look at the disabled reason while the first retry is waiting.
        let seen = ReasonBox()
        let probing = CatchViewModel(home: CatchHomeModel(), autoRetries: 1, pause: { _ in
            await MainActor.run { seen.value = log.vm?.submitDisabledReason(location: location) }
        })
        log.vm = probing
        probing.setDigits("1704")
        await probing.submit(location: location, client: client)
        #expect(seen.value == "Retrying…")
        _ = vm
    }

    @Test func aServerAnswerIsNeverRetried() async {
        for example in ["catch_rejected_TOO_FAR", "catch_rejected_FEED_STALE", "catch_rejected_DUPLICATE"] {
            let mock = MockTransport(overrides: [.postCatch: .example(example)])
            let vm = makeVM()
            await vm.submit(location: readyLocation(), client: HTTPAPIClient.mock(mock))
            let paths = await mock.requests.compactMap { $0.url?.path }
            #expect(paths.filter { $0 == "/catch" }.count == 1, "\(example) must not be retried")
        }
    }

    @Test func cancellationStopsTheRetriesAndKeepsTheKey() async throws {
        let transport = FlakyTransport(failure: .timeout, failures: 10)
        let client = HTTPAPIClient(baseURL: HTTPAPIClient.mockBaseURL, transport: transport)
        let vm = CatchViewModel(home: CatchHomeModel(), autoRetries: 3, pause: { _ in })
        vm.setDigits("1704")
        let location = readyLocation()
        let task = Task { await vm.submit(location: location, client: client) }
        task.cancel()
        await task.value
        #expect(vm.state == .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true))
        #expect(vm.pending != nil, "the unresolved attempt must survive so Retry reuses its key")
    }

    // MARK: replay banner

    @Test func replayBannerOnlyWhenReplayIsTrue() throws {
        let live = try TDexJSON.decoder.decode(CatchResult.self, from: Data(contentsOf: acceptedURL))
        #expect(live.replay == false)
        #expect(try #require(ResultCardModel(live)).isReplay == false)

        var json = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: acceptedURL)) as? [String: Any])
        json["replay"] = true
        let replayed = try TDexJSON.decoder.decode(CatchResult.self, from: JSONSerialization.data(withJSONObject: json))
        #expect(try #require(ResultCardModel(replayed)).isReplay == true)
    }
}

private final class ReasonBox: @unchecked Sendable { var value: String? }
