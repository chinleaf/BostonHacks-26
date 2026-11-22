import Foundation
import Observation

@MainActor @Observable
final class CatchViewModel {
    static let requiredDigits = 4

    enum State: Equatable {
        case idle, sending
        /// A lost connection is being retried on its own, with the same idempotency key.
        case retrying(attempt: Int)
        case accepted(ResultCardModel)
        case rejected(banner: CatchBanner)
        case failed(message: String, canRetry: Bool)
    }

    private(set) var digits = ""
    private(set) var state: State = .idle
    /// The unresolved attempt, if any. Its idempotency key is reused until the server answers definitively.
    private(set) var pending: CatchRequest?
    /// True once the user has pressed Enter on the keyboard. Confirm stays disabled until then.
    private(set) var isArmed = false
    private let home: CatchHomeModel
    /// Parent station id -> name, from the bundled map.
    private let stationNames: [String: String]
    private let autoRetries: Int
    private let pause: @Sendable (Int) async -> Void

    /// `autoRetries`: how many times a lost connection is retried on its own, with the same key, before the
    /// user is offered the Retry button. `pause` waits before retry n (1-based); tests pass a no-op.
    init(
        home: CatchHomeModel,
        stationNames: [String: String] = [:],
        autoRetries: Int = 3,
        pause: @escaping @Sendable (Int) async -> Void = { n in try? await Task.sleep(for: .seconds(n)) }
    ) {
        self.home = home
        self.stationNames = stationNames
        self.autoRetries = autoRetries
        self.pause = pause
    }

    /// The server's coin total after the last accepted catch (a fresh `/me`), or nil if that fetch failed.
    var newTotal: Int? { home.coins }

    // MARK: Text field

    /// Digits only, at most 4. Any edit un-arms Confirm.
    func setDigits(_ raw: String) {
        guard pending == nil else { return }
        let filtered = String(raw.filter { $0.isASCII && $0.isNumber }.prefix(Self.requiredDigits))
        if filtered != digits { isArmed = false }
        digits = filtered
    }

    /// The keyboard's Enter key.
    func enter() {
        isArmed = !digits.isEmpty
    }

    func canConfirm(location: LocationProvider) -> Bool {
        isArmed && submitDisabledReason(location: location) == nil
    }

    // MARK: Pad

    func press(_ digit: Character) {
        guard pending == nil, digit.isASCII, digit.isNumber, digits.count < Self.requiredDigits else { return }
        digits.append(digit)
    }

    func backspace() {
        guard pending == nil, !digits.isEmpty else { return }
        digits.removeLast()
    }

    /// Clearing also abandons any unresolved attempt.
    func clear() {
        digits = ""
        isArmed = false
        pending = nil
        state = .idle
    }

    func submitDisabledReason(location: LocationProvider) -> String? {
        if state == .sending { return "Sending…" }
        if case .retrying = state { return "Retrying…" }
        if !location.canCatch { return location.blockReason }
        if digits.count < Self.requiredDigits { return "Enter all 4 digits" }
        return nil
    }

    // MARK: Attempts

    func submit(location: LocationProvider, client: any APIClient) async {
        guard pending == nil else {
            assertionFailure("submit called with an unresolved attempt; the UI must offer Retry")
            return
        }
        guard submitDisabledReason(location: location) == nil, let fix = location.lastGoodFix else { return }
        let request = CatchRequest(
            carLabel: digits,
            lat: fix.latitude,
            lon: fix.longitude,
            accuracyM: fix.horizontalAccuracy,
            fixTs: fix.timestamp,
            idempotencyKey: UUID().uuidString.lowercased(),
            isSimulated: fix.isSimulated)
        pending = request
        await send(request, client: client)
    }

    /// Re-sends the pending attempt unchanged: same key, same fix, same fix_ts.
    func retry(client: any APIClient) async {
        guard let request = pending else { return }
        await send(request, client: client)
    }

    private func send(_ request: CatchRequest, client: any APIClient) async {
        state = .sending
        var retries = 0
        while true {
            do {
                let result = try await client.submitCatch(request)
                pending = nil
                await handle(result, label: request.carLabel, client: client)
                return
            } catch let error as APIError {
                // The server answered: this attempt is over, so no retry.
                pending = nil
                if error.reason == .feedStale {
                    state = .rejected(banner: ReasonCopy.banner(reason: .feedStale, label: request.carLabel, trainHere: nil, nearestStationName: nil))
                } else {
                    state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
                }
                return
            } catch {
                // Timeouts, lost connections, undecodable bodies (e.g. a proxy's HTML 502): we can't know
                // whether the server stored the catch. Keep `pending` so every retry reuses the same key.
                guard retries < autoRetries, !Task.isCancelled else { break }
                retries += 1
                state = .retrying(attempt: retries)
                await pause(retries)
                if Task.isCancelled { break }
            }
        }
        state = .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true)
    }

    private func handle(_ result: CatchResult, label: String, client: any APIClient) async {
        if result.verdict == "accepted" {
            guard let card = ResultCardModel(result, stationName: result.stationId.flatMap { stationNames[$0] }) else {
                state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
                return
            }
            digits = ""
            isArmed = false
            state = .accepted(card)
            await home.load(using: client)
        } else if let reason = result.reason {
            state = .rejected(banner: ReasonCopy.banner(
                reason: reason,
                label: label,
                trainHere: result.trainHere,
                nearestStationName: result.nearestStationId.flatMap { stationNames[$0] }))
        } else {
            state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
        }
    }
}
