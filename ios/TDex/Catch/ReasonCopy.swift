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
}
