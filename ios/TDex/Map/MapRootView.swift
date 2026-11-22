import MapKit
import SwiftUI

/// The Map home tab: lines, stations, you, and the top bar. The catch card is C10.
struct MapRootView: View {
    @Environment(\.apiClient) private var client
    @Environment(AppRouter.self) private var router
    @Environment(AuthSession.self) private var auth
    @Environment(LocationProvider.self) private var location
    @State private var model: MapViewModel
    @State private var catchVM: CatchViewModel

    private static let downtown = MKCoordinateRegion(
        center: CLLocationCoordinate2D(latitude: 42.3550, longitude: -71.0800),
        span: MKCoordinateSpan(latitudeDelta: 0.12, longitudeDelta: 0.12))
    private static let greaterBoston = MKCoordinateRegion(
        center: CLLocationCoordinate2D(latitude: 42.36, longitude: -71.09),
        span: MKCoordinateSpan(latitudeDelta: 0.5, longitudeDelta: 0.5))

    init() {
        let map = try? MapData.loadBundled()
        let names = Dictionary(uniqueKeysWithValues: (map?.stations ?? []).map { ($0.id, $0.name) })
        _model = State(initialValue: MapViewModel(map: map))
        _catchVM = State(initialValue: CatchViewModel(home: CatchHomeModel(), stationNames: names))
    }

    var body: some View {
        MapReader { proxy in content(proxy) }
    }

    private func content(_ proxy: MapProxy) -> some View {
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
                // The label is its own annotation, so it is added and removed by the Map's content itself.
                if let id = model.selectedStationID, let station = map.stations.first(where: { $0.id == id }) {
                    Annotation(station.name, coordinate: station.coordinate, anchor: .bottom) {
                        StationLabel(station: station, visited: model.isVisited(station))
                            .fixedSize()
                            .padding(.bottom, 10)  // clear of the dot
                            .allowsHitTesting(false)
                    }
                    .annotationTitles(.hidden)
                }
            }
        }
        .mapStyle(.standard(emphasis: .muted, pointsOfInterest: .excludingAll))
        // Simultaneous, so it never competes with pan and pinch. The dots take no touches themselves: the tap is
        // matched to the nearest station on screen, which is also a bigger target than the 9 pt dot.
        .simultaneousGesture(SpatialTapGesture().onEnded { tap in
            guard let map = model.map else { return }
            let points = map.stations.compactMap { station in
                proxy.convert(station.coordinate, to: .local).map { (id: station.id, point: $0) }
            }
            model.tap(at: tap.location, stationPoints: points)
        })
        .safeAreaInset(edge: .top) {
            TopBarView(
                pointsText: model.pointsText,
                percentText: model.percentText,
                progress: Double(model.completedPercent ?? 0) / 100,
                onTrophy: { router.openLeaderboard() },
                onSignOut: { auth.signOut() })
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 8) {
                if let banner = currentBanner {
                    CatchBannerView(title: banner.title, message: banner.message) { catchVM.clear() }
                }
                CatchCardView(
                    vm: catchVM,
                    location: location,
                    onConfirm: { Task { await catchVM.submit(location: location, client: client) } },
                    onRetry: { Task { await catchVM.retry(client: client) } })
            }
        }
        .overlay {
            if model.map == nil {
                Text("The map didn't load. Restart the app to try again.")
                    .font(.footnote).padding(12)
                    .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12))
            }
        }
        .overlay {
            if case .accepted(let card) = catchVM.state {
                CatchSuccessModal(card: card, newTotal: catchVM.newTotal) {
                    catchVM.clear()
                    Task { await model.load(using: client) }
                }
            }
        }
        .task { await model.load(using: client) }
    }

    private var currentBanner: CatchBanner? {
        switch catchVM.state {
        case .rejected(let banner): banner
        case .failed(let message, _): CatchBanner(title: "Couldn't catch that", message: message)
        case .idle, .sending, .retrying, .accepted: nil
        }
    }
}
