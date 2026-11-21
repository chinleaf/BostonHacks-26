import Foundation
import Observation

@MainActor @Observable
final class CatchViewModel {
    static let requiredDigits = 4

    enum State: Equatable {
        case idle, sending
        case accepted(ResultCardModel)
        case rejected(message: String)
        case failed(message: String, canRetry: Bool)
    }

    private(set) var digits = ""
    private(set) var state: State = .idle
    /// The unresolved attempt, if any. Its idempotency key is reused until the server answers definitively.
    private(set) var pending: CatchRequest?
    private let home: CatchHomeModel

    init(home: CatchHomeModel) {
        self.home = home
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
        pending = nil
        state = .idle
    }

    func submitDisabledReason(location: LocationProvider) -> String? {
        if state == .sending { return "Sending…" }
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
        do {
            let result = try await client.submitCatch(request)
            pending = nil
            await handle(result, client: client)
        } catch let error as APIError {
            pending = nil
            if error.reason == .feedStale {
                state = .rejected(message: ReasonCopy.text(for: .feedStale))
            } else {
                state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
            }
        } catch {
            // Timeouts, lost connections, undecodable bodies (e.g. a proxy's HTML 502): we can't know
            // whether the server stored the catch. Keep `pending` so a retry reuses the same key.
            state = .failed(message: "Couldn't reach the server. Tap Retry.", canRetry: true)
        }
    }

    private func handle(_ result: CatchResult, client: any APIClient) async {
        if result.verdict == "accepted" {
            guard let card = ResultCardModel(result) else {
                state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
                return
            }
            digits = ""
            state = .accepted(card)
            await home.load(using: client)
        } else if let reason = result.reason {
            state = .rejected(message: ReasonCopy.text(for: reason))
        } else {
            state = .failed(message: "Something went wrong with that catch. Try again.", canRetry: false)
        }
    }
}
