import Foundation
import Observation

@MainActor @Observable
final class MapViewModel {
    /// "—" until `/me` answers, and again if it fails. Never 0.
    private(set) var pointsText = "—"
    /// nil until `/me/stations` answers, and again if it fails.
    private(set) var completedPercent: Int?

    let map: MapData?

    init(map: MapData?) {
        self.map = map
    }

    var percentText: String { completedPercent.map { "\($0)%" } ?? "—" }

    func load(using client: any APIClient) async {
        async let me = try? await client.me()
        async let stations = try? await client.myStations()
        let (meResult, stationsResult) = await (me, stations)
        pointsText = meResult.map { Self.pointsText(coins: $0.coins) } ?? "—"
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
