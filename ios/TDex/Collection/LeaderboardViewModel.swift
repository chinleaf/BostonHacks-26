import Foundation
import Observation
import SwiftUI

/// The top three, in podium order. A slot is nil when there aren't that many players: nothing is invented.
struct Podium: Equatable {
    let first: Leaderboard.Row?
    let second: Leaderboard.Row?
    let third: Leaderboard.Row?
}

/// A handle's avatar: its first letter, uppercased, on a color picked by a stable hash.
enum Avatar {
    private static let palette: [Line] = [.red, .green, .blue, .orange]

    /// FNV-1a over the UTF-8 bytes. Unlike `hashValue`, it is the same on every launch and every device.
    static func stableHash(_ handle: String) -> UInt32 {
        var hash: UInt32 = 0x811C_9DC5
        for byte in handle.utf8 {
            hash ^= UInt32(byte)
            hash = hash &* 0x0100_0193
        }
        return hash
    }

    static func line(for handle: String) -> Line { palette[Int(stableHash(handle) % 4)] }
    static func color(for handle: String) -> Color { line(for: handle).mapColor }
    static func letter(for handle: String) -> String { handle.first.map { String($0).uppercased() } ?? "?" }
}

@MainActor @Observable
final class LeaderboardViewModel {
    enum LoadState: Equatable {
        case idle, loading, loaded, failed
    }

    private let client: any APIClient

    private(set) var board: Leaderboard?
    private(set) var state: LoadState = .idle

    /// The request currently running. Tests await it; a new request cancels it.
    @ObservationIgnored private(set) var inFlight: Task<Void, Never>?
    @ObservationIgnored private var generation = 0

    init(client: any APIClient) {
        self.client = client
    }

    // MARK: What the screen shows

    var entries: [Leaderboard.Row] { board?.entries ?? [] }

    var podium: Podium {
        Podium(first: entries.first, second: entries.dropFirst().first, third: entries.dropFirst(2).first)
    }

    /// Rows from #4 onward.
    var rows: [Leaderboard.Row] { Array(entries.dropFirst(3)) }

    /// "1,284 players • total points", or just "total points" when the response has no `players`.
    var subtitle: String {
        guard let players = board?.players else { return "total points" }
        return "\(Self.number(players)) \(players == 1 ? "player" : "players") • total points"
    }

    /// The caller's own row, always shown at the bottom once the board has loaded.
    var me: Leaderboard.MeRow? { board?.me }

    func isMe(_ row: Leaderboard.Row) -> Bool {
        row.userId == board?.me.userId
    }

    /// One line of copy per state. Nil when the list itself is the content.
    var statusText: String? {
        switch state {
        case .idle, .loading: board == nil ? "Loading the leaderboard…" : nil
        case .failed: "Couldn't load the leaderboard. Pull down to try again."
        case .loaded: entries.isEmpty ? "Nobody has scored yet." : nil
        }
    }

    /// "9,870": a fixed locale, so the text doesn't depend on the device's region.
    static func number(_ value: Int) -> String {
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = true
        formatter.groupingSeparator = ","
        formatter.groupingSize = 3
        return formatter.string(from: NSNumber(value: value)) ?? String(value)
    }

    static func rankText(_ rank: Int?) -> String {
        rank.map(String.init) ?? "—"
    }

    // MARK: Loading (always the all-time coins board)

    /// First appearance only. `.task` can fire again when the tab reappears; that must not refetch.
    func loadIfNeeded() {
        guard state == .idle else { return }
        reload()
    }

    /// Pull to refresh.
    func refresh() async {
        await reload().value
    }

    /// Cancels any in-flight request and starts one for `window=all&metric=coins`.
    @discardableResult
    func reload() -> Task<Void, Never> {
        inFlight?.cancel()
        generation += 1
        let mine = generation
        let client = client
        state = .loading

        let task = Task { [weak self] in
            do {
                let result = try await client.leaderboard(window: .all, metric: .coins)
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
