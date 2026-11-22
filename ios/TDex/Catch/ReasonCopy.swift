import Foundation

enum ReasonCopy {
    /// Exhaustive on purpose (no `default`): a new ReasonCode is a compile error until it has copy.
    static func text(for code: ReasonCode) -> String {
        switch code {
        case .unknownCar: "We don't know that car number. Check the number printed inside the car."
        case .feedStale: "MBTA data is catching up. Try again in a moment."
        case .notRunning: "That car isn't running right now."
        case .staleLocation: "Your location is too old. Try again once your phone gets a fresh fix."
        case .tooFar: "That car isn't near you right now."
        case .sameTrain: "You already caught a car on this train. Catch one on a different train."
        case .duplicate: "You just caught this car. Catch it again on a later ride."
        case .tooFast: "That's farther than a train could take you since your last catch."
        }
    }

    /// What the Map's red banner says. One row per reason, as in workloads/C.md (C10).
    /// `trainHere` and `nearestStationName` come from the optional B8 fields; both nil means "before B8".
    static func banner(reason: ReasonCode, label: String, trainHere: Bool?, nearestStationName: String?) -> CatchBanner {
        switch reason {
        case .unknownCar, .notRunning, .tooFar:
            if trainHere == false {
                return CatchBanner(title: "No T nearby", message: "Head to a T stop with a train there, then try again.")
            }
            if trainHere == true, let station = nearestStationName {
                return CatchBanner(
                    title: "Car invalid",
                    message: "The train at \(station) has no car #\(label). Check the number above the doors.",
                    outlinesInput: true)
            }
            return CatchBanner(
                title: "Car invalid",
                message: "Car #\(label) isn't on a train near you. Check the number above the doors.",
                outlinesInput: true)
        case .staleLocation: return CatchBanner(title: "Location too old", message: text(for: reason))
        case .sameTrain: return CatchBanner(title: "Already caught on this train", message: text(for: reason))
        case .duplicate: return CatchBanner(title: "Already logged", message: text(for: reason))
        case .tooFast: return CatchBanner(title: "Too fast", message: text(for: reason))
        case .feedStale: return CatchBanner(title: "MBTA data catching up", message: text(for: reason))
        }
    }
}

struct CatchBanner: Equatable {
    let title: String
    let message: String
    var outlinesInput = false
}
