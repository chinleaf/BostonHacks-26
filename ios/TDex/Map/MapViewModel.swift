import CoreGraphics
import Foundation
import Observation

@MainActor @Observable
final class MapViewModel {
    /// "—" until `/me` answers, and again if it fails. Never 0.
    private(set) var pointsText = "—"
    /// nil until `/me/stations` answers, and again if it fails.
    private(set) var completedPercent: Int?

    /// Station ids the player has visited. nil until `/me/stations` answers, and again if it fails.
    private(set) var visitedStationIDs: Set<String>?
    /// The station whose label is showing. One at a time; nil when none.
    var selectedStationID: String?

    let map: MapData?

    init(map: MapData?) {
        self.map = map
    }

    /// nil when the visited list isn't known, so the label shows no status rather than a wrong one.
    func isVisited(_ station: MapData.Station) -> Bool? {
        visitedStationIDs.map { $0.contains(station.id) }
    }

    /// Tapping the showing station hides it; tapping another one switches to it.
    func toggleSelection(_ id: String) {
        selectedStationID = selectedStationID == id ? nil : id
    }

    /// A tap on the map: the nearest station within `radius` points is selected (or hidden if it is already showing);
    /// a tap with none that close hides the label.
    func tap(at point: CGPoint, stationPoints: [(id: String, point: CGPoint)], radius: CGFloat = 28) {
        let nearest = stationPoints
            .map { (id: $0.id, distance: hypot($0.point.x - point.x, $0.point.y - point.y)) }
            .filter { $0.distance <= radius }
            .min { $0.distance < $1.distance }
        if let nearest { toggleSelection(nearest.id) } else { selectedStationID = nil }
    }

    var percentText: String { completedPercent.map { "\($0)%" } ?? "—" }

    func load(using client: any APIClient) async {
        async let me = try? await client.me()
        async let stations = try? await client.myStations()
        let (meResult, stationsResult) = await (me, stations)
        pointsText = meResult.map { Self.pointsText(coins: $0.coins) } ?? "—"
        visitedStationIDs = stationsResult.map { Set($0.stations.map(\.stationId)) }
        if let map, let stationsResult {
            completedPercent = Self.percent(visited: stationsResult, in: map)
        } else {
            completedPercent = nil
        }
    }

    /// "2,450 pts": a fixed locale, so the result doesn't depend on the device's region.
    static func pointsText(coins: Int) -> String {
        let formatter = NumberFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = true
        formatter.groupingSeparator = ","
        formatter.groupingSize = 3
        return "\(formatter.string(from: NSNumber(value: coins)) ?? String(coins)) pts"
    }

    /// Visited bundled stations over all bundled stations, rounded down. Stations the bundle doesn't know don't count.
    static func percent(visited: MeStations, in map: MapData) -> Int {
        guard !map.stations.isEmpty else { return 0 }
        let known = map.stationIDs
        let count = Set(visited.stations.map(\.stationId)).filter { known.contains($0) }.count
        return count * 100 / map.stations.count
    }
}
