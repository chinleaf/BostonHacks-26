import Foundation

/// Wraps any Transport: attaches the bearer token, and signs the user out on a 401.
/// Lives here (not inside LiveTransport) so the mock-backed app runs the same code as production.
struct AuthorizedTransport: Transport {
    let inner: any Transport
    let tokens: any TokenStore
    let onUnauthorized: @Sendable () async -> Void

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        var request = request
        if let token = try tokens.read() {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        let (data, response) = try await inner.send(request)
        if response.statusCode == 401 {
            var deleteError: Error?
            do { try tokens.delete() } catch { deleteError = error }
            await onUnauthorized()
            if let deleteError { throw deleteError }
        }
        return (data, response)
    }
}
