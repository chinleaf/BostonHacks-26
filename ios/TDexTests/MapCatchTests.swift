import Foundation
import Testing
@testable import TDex

private let t0 = Date(timeIntervalSince1970: 1795280400)
private let acceptedURL = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("contract/examples/catch_accepted.json")
private let names = ["place-pktrm": "Park Street", "place-dwnxg": "Downtown Crossing"]

@MainActor
private func readyLocation() -> LocationProvider {
    let provider = LocationProvider(manager: nil)
    provider.ingest(
        Fix(latitude: 42.35639, longitude: -71.0624, horizontalAccuracy: 20, timestamp: t0, isSimulated: false),
        now: t0)
    provider.setAccess(.authorized)
    return provider
}

@MainActor
private func vm(typed digits: String, home: CatchHomeModel? = nil) -> CatchViewModel {
    let vm = CatchViewModel(home: home ?? CatchHomeModel(), stationNames: names)
    vm.setDigits(digits)
    return vm
}

private func banner(_ state: CatchViewModel.State) -> CatchBanner? {
    if case .rejected(let banner) = state { return banner }
    return nil
}

@MainActor
struct MapCatchTests {
    // MARK: banner table

    struct Row: Sendable {
        let example: String
        let title: String
        let message: String
        let outlined: Bool
    }

    static let rows: [Row] = [
        Row(example: "catch_rejected_TOO_FAR_no_train", title: "No T nearby",
            message: "Head to a T stop with a train there, then try again.", outlined: false),
        Row(example: "catch_rejected_TOO_FAR_train_here", title: "Car invalid",
            message: "The train at Park Street has no car #1704. Check the number above the doors.", outlined: true),
        Row(example: "catch_rejected_TOO_FAR", title: "Car invalid",
            message: "Car #1704 isn't on a train near you. Check the number above the doors.", outlined: true),
        Row(example: "catch_rejected_UNKNOWN_CAR", title: "Car invalid",
            message: "Car #1704 isn't on a train near you. Check the number above the doors.", outlined: true),
        Row(example: "catch_rejected_NOT_RUNNING", title: "Car invalid",
            message: "Car #1704 isn't on a train near you. Check the number above the doors.", outlined: true),
        Row(example: "catch_rejected_STALE_LOCATION", title: "Location too old",
            message: ReasonCopy.text(for: .staleLocation), outlined: false),
        Row(example: "catch_rejected_SAME_TRAIN", title: "Already caught on this train",
            message: ReasonCopy.text(for: .sameTrain), outlined: false),
        Row(example: "catch_rejected_DUPLICATE", title: "Already logged",
            message: ReasonCopy.text(for: .duplicate), outlined: false),
        Row(example: "catch_rejected_TOO_FAST", title: "Too fast",
            message: ReasonCopy.text(for: .tooFast), outlined: false),
        Row(example: "catch_rejected_FEED_STALE", title: "MBTA data catching up",
            message: ReasonCopy.text(for: .feedStale), outlined: false),
    ]

    @Test(arguments: rows)
    func everyRowRendersItsTitleAndMessage(row: Row) async {
        let transport = MockTransport(overrides: [.postCatch: .example(row.example)])
        let model = vm(typed: "1704")
        await model.submit(location: readyLocation(), client: HTTPAPIClient.mock(transport))
        let shown = banner(model.state)
        #expect(shown?.title == row.title)
        #expect(shown?.message == row.message)
        #expect(shown?.outlinesInput == row.outlined)
    }

    @Test func trainHereBranchesAreNotSwapped() {
        let none = ReasonCopy.banner(reason: .tooFar, label: "12", trainHere: false, nearestStationName: "Park Street")
        let here = ReasonCopy.banner(reason: .tooFar, label: "12", trainHere: true, nearestStationName: "Park Street")
        #expect(none.title == "No T nearby")
        #expect(here.title == "Car invalid")
        #expect(here.message.contains("Park Street"))
    }

    @Test func trainHereWithoutAKnownStationFallsBackToCarInvalid() {
        let shown = ReasonCopy.banner(reason: .tooFar, label: "12", trainHere: true, nearestStationName: nil)
        #expect(shown.title == "Car invalid")
        #expect(shown.message == "Car #12 isn't on a train near you. Check the number above the doors.")
    }

    // MARK: input

    @Test func confirmIsDisabledUntilEnter() {
        let location = readyLocation()
        let model = vm(typed: "1704")
        #expect(model.submitDisabledReason(location: location) == nil)
        #expect(!model.canConfirm(location: location))
        model.enter()
        #expect(model.canConfirm(location: location))
        model.setDigits("170")
        #expect(!model.isArmed, "editing the number un-arms Confirm")
        #expect(!model.canConfirm(location: location))
    }

    @Test func fieldKeepsDigitsOnlyUpToFour() {
        let model = vm(typed: "")
        model.setDigits("a1-7 0x42 9")
        #expect(model.digits == "1704")
        model.enter()
        #expect(!vm(typed: "").isArmed)
        let empty = vm(typed: "")
        empty.enter()
        #expect(!empty.isArmed, "Enter on an empty field arms nothing")
    }

    // MARK: success modal

    @Test func modalShowsTheCoinsThisCatchPaid() async throws {
        let model = vm(typed: "1704")
        await model.submit(location: readyLocation(), client: HTTPAPIClient.mock(MockTransport()))
        guard case .accepted(let card) = model.state else { Issue.record("expected accepted"); return }
        #expect(card.coins == 120)
        #expect(card.carLabel == "1704")
        #expect(card.chipText == "Red Line • Park Street")
    }

    @Test func newTotalIsTheRefreshedMeNotAlocalSum() async throws {
        let home = CatchHomeModel()
        let me = Data(#"{"user_id":1,"handle":"x","coins":777,"cars_discovered":1,"times_ridden":1,"rank_day":null,"rank_week":null,"rank_all":null}"#.utf8)
        let transport = MockTransport(overrides: [.me: .raw(me, status: 200)])
        let client = HTTPAPIClient.mock(transport)
        await home.load(using: client)          // previous total: 777
        let model = vm(typed: "1704", home: home)
        await model.submit(location: readyLocation(), client: client)
        #expect(model.newTotal == 777, "previous 777 + 120 would be 897")
    }

    @Test func failedRefreshLeavesTheTotalOut() async {
        let transport = MockTransport(overrides: [.me: .example("error")])
        let model = vm(typed: "1704")
        await model.submit(location: readyLocation(), client: HTTPAPIClient.mock(transport))
        guard case .accepted = model.state else { Issue.record("expected accepted"); return }
        #expect(model.newTotal == nil)
    }

    @Test func noStationIDMeansTheChipShowsTheLineOnly() async throws {
        var json = try #require(try JSONSerialization.jsonObject(
            with: Data(contentsOf: acceptedURL)) as? [String: Any])
        json["station_id"] = NSNull()
        json["station_name"] = NSNull()
        let data = try JSONSerialization.data(withJSONObject: json)
        let transport = MockTransport(overrides: [.postCatch: .raw(data, status: 200)])
        let model = vm(typed: "1704")
        await model.submit(location: readyLocation(), client: HTTPAPIClient.mock(transport))
        guard case .accepted(let card) = model.state else { Issue.record("expected accepted"); return }
        #expect(card.chipText == "Red Line")
    }
}
