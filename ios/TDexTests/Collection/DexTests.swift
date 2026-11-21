import XCTest
@testable import TDex

@MainActor
final class DexTests: XCTestCase {
    /// Loads C's mock `dex_red.json` through the real client and C's `MockTransport`.
    private func loadedRedDex() async -> DexViewModel {
        let model = DexViewModel(client: HTTPAPIClient.mock())
        await model.load(line: .red)
        return model
    }

    func testSplitsCaughtAndUncaught() async throws {
        let model = await loadedRedDex()
        XCTAssertEqual(model.state, .loaded)

        // Counted by hand from ios/TDex/API/Mocks/dex_red.json:
        // 3 cars (1704, 1705, 1901); only 1704 has "caught": true.
        XCTAssertEqual(model.caughtCount, 1)
        XCTAssertEqual(model.totalCount, 3)
        XCTAssertEqual(model.headerText, "caught 1 of 3")

        // Series sections keep the API's order.
        XCTAssertEqual(model.sections.map(\.series), ["17", "19"])
        XCTAssertEqual(model.sections.map { $0.cars.map(\.label) }, [["1704", "1705"], ["1901"]])
    }

    func testUncaughtTileHidesNumber() async throws {
        let model = await loadedRedDex()
        let cars = model.sections.flatMap(\.cars)
        let uncaught = cars.filter { !$0.caught }
        XCTAssertFalse(uncaught.isEmpty, "the mock must contain uncaught cars for this test to mean anything")

        for car in uncaught {
            let display = CarTile.displayModel(for: car)
            XCTAssertNil(display.title, "uncaught \(car.label) has a title")
            XCTAssertTrue(display.showsSilhouette)
            for shown in display.allStrings {
                XCTAssertFalse(shown.contains(car.label), "uncaught car's number leaked in \"\(shown)\"")
                XCTAssertNil(shown.rangeOfCharacter(from: .decimalDigits), "digits leaked in \"\(shown)\"")
            }
            XCTAssertTrue(display.accessibilityLabel.hasPrefix("Uncaught "))
        }

        // Sanity: a caught tile does show its number, so the check above isn't vacuous.
        let caught = try XCTUnwrap(cars.first { $0.caught })
        XCTAssertEqual(CarTile.displayModel(for: caught).title, caught.label)
    }
}
