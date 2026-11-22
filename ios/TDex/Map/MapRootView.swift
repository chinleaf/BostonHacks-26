import MapKit
import SwiftUI

/// The Map home tab: lines, stations, you, and the top bar. The catch card is C10.
struct MapRootView: View {
    @Environment(\.apiClient) private var client
    @Environment(AppRouter.self) private var router
    @State private var model = MapViewModel(map: try? MapData.loadBundled())

    private static let downtown = MKCoordinateRegion(
        center: CLLocationCoordinate2D(latitude: 42.3550, longitude: -71.0800),
        span: MKCoordinateSpan(latitudeDelta: 0.12, longitudeDelta: 0.12))
    private static let greaterBoston = MKCoordinateRegion(
        center: CLLocationCoordinate2D(latitude: 42.36, longitude: -71.09),
        span: MKCoordinateSpan(latitudeDelta: 0.5, longitudeDelta: 0.5))

    var body: some View {
        Map(initialPosition: .region(Self.downtown),
            bounds: MapCameraBounds(centerCoordinateBounds: Self.greaterBoston, minimumDistance: 800, maximumDistance: 90_000)) {
            UserAnnotation()
            if let map = model.map {
                ForEach(map.lines, id: \.line) { entry in
                    ForEach(Array(entry.coordinatePaths.enumerated()), id: \.offset) { _, path in
                        MapPolyline(coordinates: path).stroke(entry.line.mapColor, lineWidth: 5)
                    }
                }
                ForEach(map.stations) { station in
                    Annotation(station.name, coordinate: station.coordinate, anchor: .center) {
                        StationMarker(station: station)
                    }
                    .annotationTitles(.hidden)
                }
            }
        }
        .mapStyle(.standard(emphasis: .muted, pointsOfInterest: .excludingAll))
        .safeAreaInset(edge: .top) {
            TopBarView(
                pointsText: model.pointsText,
                percentText: model.percentText,
                progress: Double(model.completedPercent ?? 0) / 100,
                onTrophy: { router.openLeaderboard() })
        }
        .task { await model.load(using: client) }
    }
}
