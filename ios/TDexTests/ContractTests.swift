import Foundation
import Testing
@testable import TDex

// ios/TDexTests/ContractTests.swift -> repo root is three levels up.
private let repoRoot = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
private let contractDir = repoRoot.appendingPathComponent("contract/examples")
private let mocksDir = repoRoot.appendingPathComponent("ios/TDex/API/Mocks")

private func jsonNames(in dir: URL) -> [String] {
    let files = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
    return files.filter { $0.hasSuffix(".json") }.sorted()
}

private let variantsDir = contractDir.appendingPathComponent("variants")
private let exampleFiles = jsonNames(in: contractDir)
private let variantFiles = jsonNames(in: variantsDir)
private let exampleNames = exampleFiles.map { String($0.dropLast(".json".count)) }

private func contractData(_ name: String) throws -> Data {
    try Data(contentsOf: contractDir.appendingPathComponent("\(name).json"))
}

private func decodeExample<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
    try TDexJSON.decoder.decode(T.self, from: contractData(name))
}

/// Decode with the model, then re-encode. One entry per example file.
private func roundTrip<T: Codable>(_: T.Type) -> @Sendable (Data) throws -> Data {
    { data in try TDexJSON.encoder.encode(TDexJSON.decoder.decode(T.self, from: data)) }
}

private let models: [String: @Sendable (Data) throws -> Data] = {
    var table: [String: @Sendable (Data) throws -> Data] = [
        "auth_token": roundTrip(AuthToken.self),
        "catch_request": roundTrip(CatchRequest.self),
        "catch_accepted": roundTrip(CatchResult.self),
        "me": roundTrip(Me.self),
        "me_stations": roundTrip(MeStations.self),
        "dex_red": roundTrip(Dex.self),
        "car_detail": roundTrip(CarDetail.self),
        "leaderboard_day_coins": roundTrip(Leaderboard.self),
        "health": roundTrip(Health.self),
        "error": roundTrip(APIErrorEnvelope.self),
        "error_not_found": roundTrip(APIErrorEnvelope.self),
        "error_validation": roundTrip(APIErrorEnvelope.self),
        "catch_rejected_FEED_STALE": roundTrip(APIErrorEnvelope.self),
    ]
    for code in ["UNKNOWN_CAR", "NOT_RUNNING", "STALE_LOCATION", "TOO_FAR", "SAME_TRAIN", "DUPLICATE", "TOO_FAST"] {
        table["catch_rejected_\(code)"] = roundTrip(CatchResult.self)
    }
    return table
}()

/// Recursive key paths; array elements are written `[]`.
private func keyPaths(_ value: Any, prefix: String = "", includeNull: Bool) -> Set<String> {
    var out: Set<String> = []
    if let dict = value as? [String: Any] {
        for (k, v) in dict {
            let p = prefix.isEmpty ? k : "\(prefix).\(k)"
            if v is NSNull {
                if includeNull { out.insert(p) }
                continue
            }
            out.insert(p)
            out.formUnion(keyPaths(v, prefix: p, includeNull: includeNull))
        }
    } else if let array = value as? [Any] {
        for element in array {
            out.formUnion(keyPaths(element, prefix: "\(prefix)[]", includeNull: includeNull))
        }
    }
    return out
}

struct ContractTests {
    @Test(arguments: exampleFiles)
    func mocksAreByteIdenticalToContract(file: String) throws {
        let mock = try Data(contentsOf: mocksDir.appendingPathComponent(file))
        let contract = try Data(contentsOf: contractDir.appendingPathComponent(file))
        #expect(mock == contract, "\(file) differs from contract/examples/\(file)")
    }

    @Test(arguments: variantFiles)
    func variantMocksAreByteIdenticalToContract(file: String) throws {
        let mock = try Data(contentsOf: mocksDir.appendingPathComponent(file))
        let contract = try Data(contentsOf: variantsDir.appendingPathComponent(file))
        #expect(mock == contract, "\(file) differs from contract/examples/variants/\(file)")
    }

    /// Each variant decodes with its own model: dex variants as `Dex`, catch variants as `CatchResult`.
    @Test func variantsDecodeWithTheirOwnModels() throws {
        #expect(!variantFiles.isEmpty)
        for file in variantFiles {
            let data = try Data(contentsOf: variantsDir.appendingPathComponent(file))
            if file.hasPrefix("dex_") {
                _ = try TDexJSON.decoder.decode(Dex.self, from: data)
            } else if file.hasPrefix("catch_") {
                _ = try TDexJSON.decoder.decode(CatchResult.self, from: data)
            } else {
                Issue.record("\(file) has no model: add one here")
            }
        }
    }

    @Test func mocksFolderHasExactlyTheContractExamplesAndVariants() {
        #expect(Set(jsonNames(in: mocksDir)) == Set(exampleFiles).union(variantFiles))
        #expect(!exampleFiles.isEmpty)
    }

    @Test func everyExampleHasAModel() {
        #expect(Set(models.keys) == Set(exampleNames))
    }

    @Test(arguments: exampleNames)
    func exampleDecodes(name: String) throws {
        let decode = try #require(models[name], "no model for \(name)")
        _ = try decode(contractData(name))
    }

    @Test(arguments: exampleNames)
    func noKeyIsDroppedOrRenamed(name: String) throws {
        let decode = try #require(models[name], "no model for \(name)")
        let original = try JSONSerialization.jsonObject(with: contractData(name))
        let reencoded = try JSONSerialization.jsonObject(with: decode(contractData(name)))

        let nonNull = keyPaths(original, includeNull: false)
        let all = keyPaths(original, includeNull: true)
        let back = keyPaths(reencoded, includeNull: true)

        #expect(nonNull.subtracting(back).isEmpty, "\(name): dropped or renamed: \(nonNull.subtracting(back).sorted())")
        #expect(back.subtracting(all).isEmpty, "\(name): invented keys: \(back.subtracting(all).sorted())")
    }

    @Test func reasonCodesMatchContract() {
        let fromFiles = Set(exampleNames.compactMap { name -> String? in
            let prefix = "catch_rejected_"
            return name.hasPrefix(prefix) ? String(name.dropFirst(prefix.count)) : nil
        })
        #expect(Set(ReasonCode.allCases.map(\.rawValue)) == fromFiles)
        #expect(ReasonCode.allCases.count == 8)
    }

    private struct Stamp: Decodable { let t: Date }

    @Test func datesAcceptBackendFormats() throws {
        func parse(_ s: String) throws -> Double {
            try TDexJSON.decoder.decode(Stamp.self, from: Data(#"{"t": "\#(s)"}"#.utf8)).t.timeIntervalSince1970
        }
        #expect(try parse("2026-11-21T17:00:00Z") == 1795280400)
        #expect(abs(try parse("2026-11-21T17:00:00.123Z") - 1795280400.123) < 0.001)
        #expect(abs(try parse("2026-11-21T17:00:00.123456+00:00") - 1795280400.123) < 0.001)
        #expect(try parse("2026-11-21T12:00:00-05:00") == 1795280400)
        #expect(throws: DecodingError.self) { try parse("not a date") }
    }

    @Test func requestsEncodeContractKeys() throws {
        // The CatchRequest we send must carry exactly the contract's keys, ISO date included.
        let req = try decodeExample(CatchRequest.self, "catch_request")
        let json = try #require(try JSONSerialization.jsonObject(with: TDexJSON.encoder.encode(req)) as? [String: Any])
        #expect(json["fix_ts"] as? String == "2026-11-21T17:02:11Z")
        #expect(Set(json.keys) == ["car_label", "lat", "lon", "accuracy_m", "fix_ts", "idempotency_key", "is_simulated"])
    }

    // MARK: Client + mock transport, end to end through the app bundle

    @Test func clientServesEveryRouteFromBundle() async throws {
        let client = HTTPAPIClient.mock()
        #expect(try await client.signInWithApple(identityToken: "x") == decodeExample(AuthToken.self, "auth_token"))
        #expect(try await client.signInDev(handle: "parkstreet") == decodeExample(AuthToken.self, "auth_token"))
        let request = try decodeExample(CatchRequest.self, "catch_request")
        #expect(try await client.submitCatch(request) == decodeExample(CatchResult.self, "catch_accepted"))
        #expect(try await client.me() == decodeExample(Me.self, "me"))
        #expect(try await client.dex(line: .red) == decodeExample(Dex.self, "dex_red"))
        #expect(try await client.car(label: "1500") == decodeExample(CarDetail.self, "car_detail"))
        #expect(try await client.leaderboard(window: .day, metric: .coins)
                == decodeExample(Leaderboard.self, "leaderboard_day_coins"))
        #expect(try await client.health() == decodeExample(Health.self, "health"))
    }

    @Test func feedStaleThrowsWithStatus503() async throws {
        let client = HTTPAPIClient.mock(MockTransport(overrides: [
            .postCatch: .example("catch_rejected_FEED_STALE"),
        ]))
        let request = try decodeExample(CatchRequest.self, "catch_request")
        do {
            _ = try await client.submitCatch(request)
            Issue.record("expected submitCatch to throw")
        } catch let error as APIError {
            #expect(error.status == 503)
            #expect(error.reason == .feedStale)
        }
    }

    @Test func tooFarIsAReturnedResult() async throws {
        let client = HTTPAPIClient.mock(MockTransport(overrides: [
            .postCatch: .example("catch_rejected_TOO_FAR"),
        ]))
        let request = try decodeExample(CatchRequest.self, "catch_request")
        let result = try await client.submitCatch(request)
        #expect(result.reason == .tooFar)
        #expect(result.verdict == "rejected")
    }

    @Test func nonRedDexThrowsNoExample() async {
        let client = HTTPAPIClient.mock()
        await #expect(throws: MockTransportError.self) { try await client.dex(line: .orange) }
    }

    @Test func transportRecordsRequests() async throws {
        let transport = MockTransport()
        let client = HTTPAPIClient.mock(transport)
        _ = try await client.me()
        #expect(await transport.requests.count == 1)
        #expect(await transport.requests.first?.url?.path == "/me")
    }
}
