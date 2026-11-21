import Foundation
import Observation

@MainActor @Observable
final class LeaderboardViewModel {
    enum LoadState: Equatable {
        case idle, loading, loaded, failed
    }

    private let client: any APIClient

    private var storedWindow: LeaderboardWindow
    private var storedMetric: LeaderboardMetric

    private(set) var board: Leaderboard?
    private(set) var state: LoadState = .idle

    /// The request currently running. Tests await it; a new request cancels it.
    @ObservationIgnored private(set) var inFlight: Task<Void, Never>?
    @ObservationIgnored private var generation = 0

    init(client: any APIClient, window: LeaderboardWindow = .day, metric: LeaderboardMetric = .coins) {
        self.client = client
        self.storedWindow = window
        self.storedMetric = metric
    }

    /// Setting a new value sends exactly one request. The view binds the pickers straight to
    /// these and has no `onChange`, so nothing else fetches on a switch.
    var window: LeaderboardWindow {
        get { storedWindow }
        set {
            guard newValue != storedWindow else { return }
            storedWindow = newValue
            reload()
        }
    }

    var metric: LeaderboardMetric {
        get { storedMetric }
        set {
            guard newValue != storedMetric else { return }
            storedMetric = newValue
            reload()
        }
    }

    var entries: [Leaderboard.Row] { board?.entries ?? [] }

    func isMe(_ row: Leaderboard.Row) -> Bool {
        row.userId == board?.me.userId
    }

    /// True when the caller's own row isn't among the listed rows (rank over 50, not in the
    /// returned top, or unranked with a score of 0).
    var showsPinnedRow: Bool {
        guard let board else { return false }
        return !board.entries.contains { $0.userId == board.me.userId }
    }

    /// One line of copy per state. Nil when the list itself is the content.
    var statusText: String? {
        switch state {
        case .idle, .loading: board == nil ? "Loading the leaderboard…" : nil
        case .failed: "Couldn't load the leaderboard. Pull down to try again."
        case .loaded: entries.isEmpty ? "Nobody has scored in this window yet." : nil
        }
    }

    func scoreText(_ score: Int) -> String {
        switch board?.metric ?? storedMetric {
        case .coins: score == 1 ? "1 coin" : "\(score) coins"
        case .cars: score == 1 ? "1 car" : "\(score) cars"
        }
    }

    static func rankText(_ rank: Int?) -> String {
        rank.map { "#\($0)" } ?? "—"
    }

    /// First appearance only. `.task` can fire again when the tab reappears; that must not refetch.
    func loadIfNeeded() {
        guard state == .idle else { return }
        reload()
    }

    /// Pull to refresh.
    func refresh() async {
        await reload().value
    }

    /// Cancels any in-flight request and starts one for the current window and metric.
    @discardableResult
    func reload() -> Task<Void, Never> {
        inFlight?.cancel()
        generation += 1
        let mine = generation
        let window = storedWindow
        let metric = storedMetric
        let client = client
        state = .loading

        let task = Task { [weak self] in
            do {
                let result = try await client.leaderboard(window: window, metric: metric)
                guard let self, !Task.isCancelled, mine == self.generation else { return }
                self.board = result
                self.state = .loaded
            } catch {
                guard let self, !Task.isCancelled, mine == self.generation else { return }
                self.board = nil
                self.state = .failed
            }
        }
        inFlight = task
        return task
    }
}
