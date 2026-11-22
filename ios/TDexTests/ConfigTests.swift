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
}
