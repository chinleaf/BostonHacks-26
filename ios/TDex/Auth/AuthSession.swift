import Foundation
import Observation

@MainActor @Observable
final class AuthSession {
    private(set) var isSignedIn: Bool
    private let store: any TokenStore

    init(store: any TokenStore) {
        self.store = store
        do {
            isSignedIn = try store.read() != nil
        } catch {
            isSignedIn = false
        }
    }

    func signInDev(handle: String, using client: any APIClient) async throws {
        let trimmed = handle.trimmingCharacters(in: .whitespacesAndNewlines)
        let auth = try await client.signInDev(handle: trimmed)
        try store.write(auth.token)
        isSignedIn = true
    }

    func signOut() {
        // Sign out in memory even if the Keychain delete fails; the next launch re-checks the store.
        do { try store.delete() } catch {}
        isSignedIn = false
    }

    func handleUnauthorized() {
        signOut()
    }

    nonisolated static func message(for error: Error) -> String {
        if let api = error as? APIError {
            switch api.status {
            case 404: return "Demo login is turned off on this server"
            case 422: return "That handle isn't allowed. Try another."
            default: break
            }
        }
        if error is URLError { return "Can't reach the server. Check your connection." }
        return "Sign-in failed. Try again."
    }
}
