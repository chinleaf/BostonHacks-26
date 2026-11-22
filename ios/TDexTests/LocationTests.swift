import CoreLocation
import Foundation
import Testing
@testable import TDex

private let t0 = Date(timeIntervalSince1970: 1795280400)

private func fix(_ accuracy: Double, at offset: TimeInterval, simulated: Bool = false) -> Fix {
    Fix(latitude: 42.3496, longitude: -71.0997, horizontalAccuracy: accuracy,
        timestamp: t0.addingTimeInterval(offset), isSimulated: simulated)
}

struct FixPolicyTests {
    @Test func olderAccurateFixBeatsNewerInaccurate() {
        let current = fix(20, at: 0)
        let candidate = fix(80, at: 20)
        #expect(FixPolicy.choose(current: current, candidate: candidate, now: t0.addingTimeInterval(20)) == current)
    }

    @Test func newerAsGoodOrBetterReplaces() {
        let current = fix(20, at: 0)
        let better = fix(10, at: 120)
        let equal = fix(20, at: 120)
        #expect(FixPolicy.choose(current: current, candidate: better, now: t0.addingTimeInterval(120)) == better)
        #expect(FixPolicy.choose(current: current, candidate: equal, now: t0.addingTimeInterval(120)) == equal)
    }

    @Test func thirtySecondRule() {
        let current = fix(20, at: 0)
        // exactly 30 s: not "over", keep current
        let at30 = fix(80, at: 30)
        #expect(FixPolicy.choose(current: current, candidate: at30, now: t0.addingTimeInterval(30)) == current)
        // 31 s: the better fix is over 30 s old, the worse fresh one replaces it
        let at31 = fix(80, at: 31)
        #expect(FixPolicy.choose(current: current, candidate: at31, now: t0.addingTimeInterval(31)) == at31)
    }

    @Test func over150NeverKept() {
        #expect(FixPolicy.choose(current: nil, candidate: fix(151, at: 0), now: t0) == nil)
        let current = fix(20, at: 0)
        let terrible = fix(300, at: 900)
        #expect(FixPolicy.choose(current: current, candidate: terrible, now: t0.addingTimeInterval(900)) == current)
    }

    @Test func invalidAndOutOfOrderIgnored() {
        let current = fix(20, at: 0)
        #expect(FixPolicy.choose(current: current, candidate: fix(-1, at: 60), now: t0.addingTimeInterval(60)) == current)
        #expect(FixPolicy.choose(current: current, candidate: fix(5, at: -60), now: t0.addingTimeInterval(60)) == current)
    }
}

@MainActor
struct LocationProviderTests {
    @Test func ingestAppliesPolicy() {
        let provider = LocationProvider(manager: nil)
        let good = fix(20, at: 0)
        provider.ingest(good, now: t0)
        provider.ingest(fix(80, at: 20), now: t0.addingTimeInterval(20))
        #expect(provider.lastGoodFix == good)
        // Past 30 s the worse but fresher fix replaces it.
        let fresher = fix(80, at: 40)
        provider.ingest(fresher, now: t0.addingTimeInterval(40))
        #expect(provider.lastGoodFix == fresher)
    }

    @Test func permissionGatesCatch() {
        let provider = LocationProvider(manager: nil)
        provider.ingest(fix(20, at: 0), now: t0)

        provider.setAccess(.denied)
        #expect(provider.canCatch == false)
        #expect(provider.blockReason == "Location is off for T-Dex. Turn it on in Settings to catch cars.")

        provider.setAccess(.reducedAccuracy)
        #expect(provider.canCatch == false)
        #expect(provider.blockReason == "Turn on Precise Location for T-Dex in Settings to catch cars.")

        provider.setAccess(.authorized)
        #expect(provider.canCatch == true)
        #expect(provider.blockReason == nil)

        let fresh = LocationProvider(manager: nil)
        fresh.setAccess(.authorized)
        #expect(fresh.canCatch == false)
        #expect(fresh.blockReason == "Waiting for a location fix…")
    }
}

struct LocationHelpersTests {
    @Test func accessMapping() {
        #expect(LocationProvider.access(status: .denied, accuracy: .fullAccuracy) == .denied)
        #expect(LocationProvider.access(status: .restricted, accuracy: .fullAccuracy) == .denied)
        #expect(LocationProvider.access(status: .authorizedWhenInUse, accuracy: .reducedAccuracy) == .reducedAccuracy)
        #expect(LocationProvider.access(status: .authorizedWhenInUse, accuracy: .fullAccuracy) == .authorized)
        #expect(LocationProvider.access(status: .notDetermined, accuracy: .fullAccuracy) == .notDetermined)
    }

    @Test func labelFormat() {
        let f = fix(39.6, at: 0)
        #expect(LocationProvider.label(for: f, now: t0) == "Location just now, ±40 m")
        #expect(LocationProvider.label(for: f, now: t0.addingTimeInterval(59)) == "Location just now, ±40 m")
        #expect(LocationProvider.label(for: f, now: t0.addingTimeInterval(60)) == "Location 1 min old, ±40 m")
        #expect(LocationProvider.label(for: f, now: t0.addingTimeInterval(179)) == "Location 2 min old, ±40 m")
        #expect(LocationProvider.label(for: f, now: t0.addingTimeInterval(3600)) == "Location over an hour old")
    }

    @Test func fixFromCLLocation() {
        let location = CLLocation(
            coordinate: CLLocationCoordinate2D(latitude: 42.3496, longitude: -71.0997),
            altitude: 0, horizontalAccuracy: 12, verticalAccuracy: 0,
            course: 0, courseAccuracy: 0, speed: 0, speedAccuracy: 0,
            timestamp: t0,
            sourceInfo: CLLocationSourceInformation(softwareSimulationState: true, andExternalAccessoryState: false))
        let f = Fix(location)
        #expect(f.isSimulated == true)
        #expect(f.timestamp == t0)
        #expect(f.horizontalAccuracy == 12)
    }
}
