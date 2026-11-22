import SwiftUI

/// A station dot. One line: small white dot with a line-colored ring. Two or more: a larger white dot with a dark ring.
struct StationMarker: View {
    let station: MapData.Station

    var body: some View {
        Circle()
            .fill(.white)
            .frame(width: size, height: size)
            .overlay(Circle().stroke(ring, lineWidth: station.isTransfer ? 2.5 : 2))
            .allowsHitTesting(false)  // the design has no station sheet
            .accessibilityHidden(true)
    }

    private var size: CGFloat { station.isTransfer ? 14 : 9 }
    private var ring: Color { station.isTransfer ? Color(white: 0.15) : (station.lines.first?.mapColor ?? .gray) }
}
