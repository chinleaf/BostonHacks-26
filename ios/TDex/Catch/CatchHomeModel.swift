import Foundation
import Observation

@MainActor @Observable
final class CatchHomeModel {
    private(set) var coinsText: String = "—"
    private(set) var loadError: String?

    func load(using client: any APIClient) async {
        do {
            let me = try await client.me()
            coinsText = "\(me.coins) coins"
            loadError = nil
        } catch {
            loadError = "Couldn't load your coins"
        }
    }
}
