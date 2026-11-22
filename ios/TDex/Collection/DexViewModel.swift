import Foundation
import Observation

/// One found car as the grid shows it: its position number, and the two lines under the car number.
struct FoundCar: Identifiable, Equatable {
    let car: Dex.Car
    /// "No. 01", by position in the shown order.
    let numberText: String
    /// "Nov 21 • 4 rides", "4 rides" when the API sends no date, nil when it sends neither.
    let detailText: String?
    var id: String { car.label }
}

@MainActor @Observable
final class DexViewModel {
    enum LoadState: Equatable {
        case idle, loading, loaded, failed
    }

    /// The design's order: Red, Green, Blue, Orange.
    static let lines: [Line] = [.red, .green, .blue, .orange]

    private let client: any APIClient

    var selected: Line = .red
    private(set) var state: LoadState = .idle
    private(set) var lineStates: [Line: LoadState] = [:]
    private(set) var dexes: [Line: Dex] = [:]
    /// `/me` `cars_discovered`. Nil until `/me` answers, and again if it fails.
    private(set) var carsDiscovered: Int?

    init(client: any APIClient) {
        self.client = client
    }

    // MARK: Loading

    /// `/me` and `/dex?line=` for all four lines, concurrently. One failing request leaves the others intact.
    func load() async {
        state = .loading
        for line in Self.lines where dexes[line] == nil { lineStates[line] = .loading }
        let client = self.client
        async let me = try? await client.me()
        let results = await withTaskGroup(of: (Line, Dex?).self) { group in
            for line in Self.lines {
                group.addTask { (line, try? await client.dex(line: line)) }
            }
            var out: [Line: Dex?] = [:]
            for await (line, dex) in group { out[line] = dex }
            return out
        }
        carsDiscovered = await me?.carsDiscovered
        for line in Self.lines {
            if let dex = results[line] ?? nil {
                dexes[line] = dex
                lineStates[line] = .loaded
            } else {
                lineStates[line] = dexes[line] == nil ? .failed : .loaded   // keep the last good data on a failed refresh
            }
        }
        state = Self.lines.contains { lineStates[$0] == .failed } ? .failed : .loaded
    }

    // MARK: What the screen shows

    var headerText: String {
        switch carsDiscovered {
        case nil: "— cars found across 4 lines"
        case 1?: "1 car found across 4 lines"
        case let n?: "\(n) cars found across 4 lines"
        }
    }

    func foundCount(_ line: Line) -> Int { dexes[line]?.cars.filter(\.caught).count ?? 0 }
    func totalCount(_ line: Line) -> Int { dexes[line]?.cars.count ?? 0 }

    func foundText(_ line: Line) -> String { "\(foundCount(line)) found" }
    func progressText(_ line: Line) -> String { "\(foundCount(line)) / \(totalCount(line)) cars found" }
    func progress(_ line: Line) -> Double {
        totalCount(line) == 0 ? 0 : Double(foundCount(line)) / Double(totalCount(line))
    }

    /// True once the line loaded and none of its cars is found. Never true while loading or after a failure.
    func isEmpty(_ line: Line) -> Bool {
        lineStates[line] == .loaded && foundCount(line) == 0
    }

    func isFailed(_ line: Line) -> Bool { lineStates[line] == .failed }

    func foundCars(for line: Line) -> [FoundCar] {
        Self.foundCars(from: dexes[line]?.cars ?? [])
    }

    /// Found cars only. Newest ride first when the API sends `last_ridden_at` (cars without one go last);
    /// otherwise the API's order. Numbered by position.
    static func foundCars(from cars: [Dex.Car]) -> [FoundCar] {
        let found = cars.filter(\.caught)
        let ordered: [Dex.Car]
        if found.contains(where: { $0.lastRiddenAt != nil }) {
            ordered = found.enumerated().sorted { a, b in
                switch (a.element.lastRiddenAt, b.element.lastRiddenAt) {
                case let (x?, y?): x != y ? x > y : a.offset < b.offset
                case (_?, nil): true
                case (nil, _?): false
                case (nil, nil): a.offset < b.offset
                }
            }.map(\.element)
        } else {
            ordered = found
        }
        return ordered.enumerated().map { index, car in
            FoundCar(
                car: car,
                numberText: String(format: "No. %02d", index + 1),
                detailText: detailText(for: car))
        }
    }

    static func detailText(for car: Dex.Car) -> String? {
        let rides = car.timesRidden.map { $0 == 1 ? "1 ride" : "\($0) rides" }
        switch (car.lastRiddenAt.map(dateText), rides) {
        case let (date?, rides?): return "\(date) • \(rides)"
        case let (date?, nil): return date
        case let (nil, rides?): return rides
        case (nil, nil): return nil
        }
    }

    /// "Nov 21", in New York time so the service day reads the same on every device.
    static func dateText(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "America/New_York")
        formatter.dateFormat = "MMM d"
        return formatter.string(from: date)
    }
}
