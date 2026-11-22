import Foundation
import Observation

@MainActor @Observable
final class CatchHomeModel {
    private(set) var coinsText: String = "—"
    private(set) var loadError: String?
    /// The server's coin total from the last successful `/me`; nil if it never loaded or the last load failed.
    private(set) var coins: Int?

    func load(using client: any APIClient) async {
        do {
            let me = try await client.me()
            coinsText = "\(me.coins) coins"
            coins = me.coins
            loadError = nil
        } catch {
            coins = nil
            loadError = "Couldn't load your coins"
        }
    }
}
