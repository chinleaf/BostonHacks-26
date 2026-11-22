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

    /// What a DEBUG launch asked for: the live URL (if any), and whether the saved one must change.
    enum BaseURLChoice: Equatable {
        case live(String)      // use this URL, and save it
        case mocks(clear: Bool) // use the mocks; `clear` drops any saved URL
    }

    /// `argument` is the launch argument `-baseURL`, `stored` the URL saved by an earlier launch.
    /// An argument wins and is saved, so tapping the icon later keeps talking to the same server.
    /// `-baseURL mock` goes back to the mocks and forgets the saved URL. With neither, the mocks.
    static func resolve(argument: String?, stored: String?) -> BaseURLChoice {
        let arg = argument?.trimmingCharacters(in: .whitespacesAndNewlines)
        if let arg, arg.lowercased() == "mock" { return .mocks(clear: true) }
        if let arg, !arg.isEmpty { return .live(arg) }
        if let stored, liveBaseURL(from: stored) != nil { return .live(stored) }
        return .mocks(clear: false)
    }

    private static let storedKey = "persistedBaseURL"

    /// DEBUG builds read the launch argument `-baseURL https://<tunnel>.trycloudflare.com` once and remember it,
    /// so a relaunch from the Home Screen stays on the same server. A restarted tunnel needs one new launch argument.
    /// Release builds always use the mocks until a fixed URL is set here.
    static var requestedBaseURL: String? {
        #if DEBUG
        let defaults = UserDefaults.standard
        let choice = resolve(argument: defaults.string(forKey: "baseURL"), stored: defaults.string(forKey: storedKey))
        switch choice {
        case .live(let raw):
            // Only a valid URL is saved; an invalid argument still fails loudly in TDexApp.
            if liveBaseURL(from: raw) != nil { defaults.set(raw, forKey: storedKey) }
            return raw
        case .mocks(let clear):
            if clear { defaults.removeObject(forKey: storedKey) }
            return nil
        }
        #else
        nil
        #endif
    }
}
