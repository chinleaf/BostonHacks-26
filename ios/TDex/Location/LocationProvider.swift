import CoreLocation
import Foundation
import Observation

struct Fix: Equatable, Sendable {
    let latitude: Double
    let longitude: Double
    let horizontalAccuracy: Double   // metres
    let timestamp: Date              // CLLocation.timestamp: when the fix was taken, not when it arrived
    let isSimulated: Bool

    init(_ location: CLLocation) {
        latitude = location.coordinate.latitude
        longitude = location.coordinate.longitude
        horizontalAccuracy = location.horizontalAccuracy
        timestamp = location.timestamp
        isSimulated = location.sourceInformation?.isSimulatedBySoftware ?? false
    }

    init(latitude: Double, longitude: Double, horizontalAccuracy: Double, timestamp: Date, isSimulated: Bool) {
        self.latitude = latitude
        self.longitude = longitude
        self.horizontalAccuracy = horizontalAccuracy
        self.timestamp = timestamp
        self.isSimulated = isSimulated
    }
}

enum FixPolicy {
    static let maxAccuracy: Double = 150           // metres
    /// How long a better, older fix may outrank a newer, worse one. Short on purpose: on a moving train a
    /// 10-minute-old fix is the wrong place, and the server only accepts a fix up to 10 minutes old anyway.
    static let preferBetterFor: TimeInterval = 30

    /// Decides which fix to keep. The first rule that applies wins.
    static func choose(current: Fix?, candidate: Fix, now: Date) -> Fix? {
        // 1. Invalid (negative) or worse than maxAccuracy: never good, however fresh.
        if candidate.horizontalAccuracy < 0 || candidate.horizontalAccuracy > maxAccuracy { return current }
        // 2. Nothing to compare with.
        guard let current else { return candidate }
        // 3. The fix never moves backwards in time (CoreLocation can deliver cached fixes late).
        if candidate.timestamp <= current.timestamp { return current }
        // 4. A newer fix that is as good or better wins.
        if candidate.horizontalAccuracy <= current.horizontalAccuracy { return candidate }
        // 5. The better fix is over 30 s old, so a worse fresh one replaces it (strictly greater).
        if now.timeIntervalSince(current.timestamp) > preferBetterFor { return candidate }
        // 6. Otherwise keep the better, older fix.
        return current
    }
}

enum LocationAccess: Equatable, Sendable {
    case notDetermined, denied, reducedAccuracy, authorized
}

@MainActor @Observable
final class LocationProvider: NSObject {
    private(set) var lastGoodFix: Fix?
    private(set) var access: LocationAccess
    private let manager: CLLocationManager?

    var canCatch: Bool { access == .authorized && lastGoodFix != nil }

    var blockReason: String? {
        switch access {
        case .denied: "Location is off for T-Dex. Turn it on in Settings to catch cars."
        case .reducedAccuracy: "Turn on Precise Location for T-Dex in Settings to catch cars."
        case .notDetermined: "Allow location access to catch cars."
        case .authorized: lastGoodFix == nil ? "Waiting for a location fix…" : nil
        }
    }

    init(manager: CLLocationManager?) {
        self.manager = manager
        if let manager {
            access = Self.access(status: manager.authorizationStatus, accuracy: manager.accuracyAuthorization)
        } else {
            access = .notDetermined
        }
        super.init()
        manager?.delegate = self
    }

    nonisolated static func access(status: CLAuthorizationStatus, accuracy: CLAccuracyAuthorization) -> LocationAccess {
        switch status {
        case .denied, .restricted: return .denied
        case .notDetermined: return .notDetermined
        case .authorizedWhenInUse, .authorizedAlways:
            return accuracy == .reducedAccuracy ? .reducedAccuracy : .authorized
        @unknown default: return .denied
        }
    }

    func start() {
        guard let manager else { return }
        manager.desiredAccuracy = kCLLocationAccuracyBest
        // iOS pauses updates underground and won't resume them on its own.
        manager.pausesLocationUpdatesAutomatically = false
        manager.activityType = .otherNavigation   // a vehicle: don't let iOS throttle updates as if stationary
        manager.distanceFilter = kCLDistanceFilterNone
        if access == .notDetermined { manager.requestWhenInUseAuthorization() }
        startUpdatesIfAllowed()
    }

    func ingest(_ fix: Fix, now: Date) {
        lastGoodFix = FixPolicy.choose(current: lastGoodFix, candidate: fix, now: now)
    }

    func setAccess(_ access: LocationAccess) {
        self.access = access
    }

    private func startUpdatesIfAllowed() {
        if access == .authorized || access == .reducedAccuracy {
            manager?.startUpdatingLocation()
        }
    }

    /// "Location just now, ±40 m" / "Location 2 min old, ±40 m" / "Location over an hour old".
    nonisolated static func label(for fix: Fix, now: Date) -> String {
        let age = now.timeIntervalSince(fix.timestamp)
        let metres = Int(fix.horizontalAccuracy.rounded())
        if age < 60 { return "Location just now, ±\(metres) m" }
        if age < 3600 { return "Location \(Int(age / 60)) min old, ±\(metres) m" }
        return "Location over an hour old"
    }
}

extension LocationProvider: CLLocationManagerDelegate {
    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        MainActor.assumeIsolated {
            for location in locations {
                ingest(Fix(location), now: Date())
            }
        }
    }

    nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        MainActor.assumeIsolated {
            setAccess(Self.access(status: manager.authorizationStatus, accuracy: manager.accuracyAuthorization))
            startUpdatesIfAllowed()
        }
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        // Transient failures (e.g. no fix underground) keep the last good fix; nothing to do.
    }
}
