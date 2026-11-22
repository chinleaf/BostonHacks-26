import Foundation
import Testing
@testable import TDex

struct ConfigTests {
    @Test func acceptsHTTPSWithHost() {
        #expect(Config.liveBaseURL(from: "https://abc-def.trycloudflare.com")?.host == "abc-def.trycloudflare.com")
        #expect(Config.liveBaseURL(from: "  https://abc.trycloudflare.com\n") != nil)
    }

    @Test(arguments: [nil, "", "   ", "http://abc.trycloudflare.com", "abc.trycloudflare.com", "https://", "ftp://x.y"])
    func rejectsEverythingElse(raw: String?) {
        #expect(Config.liveBaseURL(from: raw) == nil)
    }

    @Test func noBaseURLMeansMocks() {
        #expect(Config.liveBaseURL(from: nil) == nil)
        #expect(HTTPAPIClient.mockBaseURL.host == "mock.invalid")
    }

    @Test func argumentWinsAndIsToBeSaved() {
        #expect(Config.resolve(argument: " https://a.trycloudflare.com ", stored: "https://old.trycloudflare.com")
                == .live("https://a.trycloudflare.com"))
    }

    @Test func savedURLIsUsedWithoutAnArgument() {
        #expect(Config.resolve(argument: nil, stored: "https://old.trycloudflare.com") == .live("https://old.trycloudflare.com"))
        #expect(Config.resolve(argument: "", stored: "https://old.trycloudflare.com") == .live("https://old.trycloudflare.com"))
    }

    @Test func mockArgumentClearsTheSavedURL() {
        #expect(Config.resolve(argument: "mock", stored: "https://old.trycloudflare.com") == .mocks(clear: true))
    }

    @Test func nothingMeansMocksAndAnInvalidSavedURLIsIgnored() {
        #expect(Config.resolve(argument: nil, stored: nil) == .mocks(clear: false))
        #expect(Config.resolve(argument: nil, stored: "http://insecure.example") == .mocks(clear: false))
    }
}
