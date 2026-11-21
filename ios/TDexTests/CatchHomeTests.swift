import Foundation
import Testing
@testable import TDex

@MainActor
struct CatchHomeTests {
    private func meBytes(coins: Int) throws -> Data {
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("contract/examples/me.json")
        var object = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        object["coins"] = coins
        return try JSONSerialization.data(withJSONObject: object)
    }

    @Test func coinsComeFromMe() async throws {
        let ok = HTTPAPIClient.mock(MockTransport(overrides: [.me: .raw(try meBytes(coins: 37), status: 200)]))
        let model = CatchHomeModel()
        await model.load(using: ok)
        #expect(model.coinsText == "37 coins")
        #expect(model.loadError == nil)

        let broken = HTTPAPIClient.mock(MockTransport(overrides: [.me: .raw(Data("{}".utf8), status: 500)]))
        let failing = CatchHomeModel()
        await failing.load(using: broken)
        #expect(failing.loadError != nil)
    }
}
