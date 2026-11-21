import Foundation
import Observation

/// One series of cars, in the order `/dex` returned them.
struct DexSection: Identifiable, Equatable {
    let series: String
    let cars: [Dex.Car]
    var id: String { series }
}

@MainActor @Observable
final class DexViewModel {
    enum LoadState: Equatable {
        case idle, loading, loaded, failed
    }

    private let client: any APIClient

    private(set) var line: Line = .red
    private(set) var state: LoadState = .idle
    private(set) var sections: [DexSection] = []
    private(set) var caughtCount = 0
    private(set) var totalCount = 0

    init(client: any APIClient) {
        self.client = client
    }

    var headerText: String { "caught \(caughtCount) of \(totalCount)" }

    /// One line of copy per state. Nil when the grid itself is the content.
    var statusText: String? {
        switch state {
        case .idle, .loading: "Loading your Dex…"
        case .failed: "Couldn't load the Dex. Pull down to try again."
        case .loaded: totalCount == 0 ? "No cars known on this line yet." : nil
        }
    }

    /// Calls the client's dex method once for `line`.
    func load(line: Line) async {
        self.line = line
        state = .loading
        do {
            let dex = try await client.dex(line: line)
            guard line == self.line else { return }   // the user switched lines meanwhile
            apply(dex.cars)
            state = .loaded
        } catch {
            guard line == self.line else { return }
            apply([])
            state = .failed
        }
    }

    private func apply(_ cars: [Dex.Car]) {
        sections = Self.sections(from: cars)
        caughtCount = cars.filter(\.caught).count
        totalCount = cars.count
    }

    /// Groups cars by series, keeping the API's order for both series and cars.
    static func sections(from cars: [Dex.Car]) -> [DexSection] {
        var order: [String] = []
        var bySeries: [String: [Dex.Car]] = [:]
        for car in cars {
            if bySeries[car.series] == nil { order.append(car.series) }
            bySeries[car.series, default: []].append(car)
        }
        return order.map { DexSection(series: $0, cars: bySeries[$0] ?? []) }
    }
}
