import SwiftUI

/// A station dot. One line: small white dot with a line-colored ring. Two or more: a larger white dot with a dark ring.
struct StationMarker: View {
    let station: MapData.Station

    var body: some View {
        Circle()
            .fill(.white)
            .frame(width: size, height: size)
            .overlay(Circle().stroke(ring, lineWidth: station.isTransfer ? 2.5 : 2))
            .allowsHitTesting(false)  // taps are matched to the nearest station by the map, see MapRootView
            .accessibilityHidden(true)
    }

    private var size: CGFloat { station.isTransfer ? 14 : 9 }
    private var ring: Color { station.isTransfer ? Color(white: 0.15) : (station.lines.first?.mapColor ?? .gray) }
}

/// The pop-up: white, outlined in the line's color (a gradient across lines at a transfer), name and visited status.
struct StationLabel: View {
    let station: MapData.Station
    let visited: Bool?

    var body: some View {
        VStack(spacing: 2) {
            Text(station.name)
                .font(.system(size: 13, weight: .semibold, design: .rounded))
                .foregroundStyle(.black)
            if let visited {
                Label(visited ? "Visited" : "Not visited yet", systemImage: visited ? "checkmark.circle.fill" : "circle")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(visited ? Color.green : Color.gray)
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 6)
        .background(.white, in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(outline, lineWidth: 2.5))
        .shadow(color: .black.opacity(0.15), radius: 3, y: 1)
    }

    /// One line: its color. Several: all of them, so a transfer station reads as both.
    private var outline: LinearGradient {
        let colors = station.lines.map(\.mapColor)
        return LinearGradient(colors: colors.isEmpty ? [.gray] : (colors.count == 1 ? colors + colors : colors),
                              startPoint: .leading, endPoint: .trailing)
    }
}
