import Foundation

/// Where the app talks to. No base URL means the bundled mocks (simulator, tests, demos without a backend).
enum Config {
    /// Only an `https` URL with a host is accepted. Anything else (nil, empty, `http`, no host) is nil.
    static func liveBaseURL(from raw: String?) -> URL? {
        guard let raw = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty,
              let url = URL(string: raw),
              url.scheme?.lowercased() == "https",
              let host = url.host, !host.isEmpty
        else { return nil }
        return url
    }

    /// DEBUG builds read the launch argument `-baseURL https://<tunnel>.trycloudflare.com`, so a restarted
    /// tunnel only needs a new launch argument, not a rebuild. Release builds always use the mocks until a fixed URL is set here.
    static var requestedBaseURL: String? {
        #if DEBUG
        UserDefaults.standard.string(forKey: "baseURL")
        #else
        nil
        #endif
    }
}
