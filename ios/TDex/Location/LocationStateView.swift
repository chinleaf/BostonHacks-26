import SwiftUI

struct LocationStateView: View {
    @Environment(LocationProvider.self) private var location
    @Environment(\.openURL) private var openURL

    var body: some View {
        VStack(spacing: 6) {
            if let reason = location.blockReason, !(location.access == .authorized && location.lastGoodFix != nil) {
                Text(reason)
                    .multilineTextAlignment(.center)
                if location.access == .denied || location.access == .reducedAccuracy {
                    Button("Open Settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                }
            }
            if let fix = location.lastGoodFix {
                TimelineView(.periodic(from: .now, by: 15)) { context in
                    VStack(spacing: 2) {
                        Text(LocationProvider.label(for: fix, now: context.date))
                        #if DEBUG
                        Text(String(format: "%.5f, %.5f", fix.latitude, fix.longitude))
                            .font(.caption2).foregroundStyle(.secondary)
                        #endif
                    }
                }
            }
        }
        .font(.footnote)
        .padding(.horizontal, 24)
    }
}
