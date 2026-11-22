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
                    Text(LocationProvider.label(for: fix, now: context.date))
                }
            }
        }
        .font(.footnote)
        .padding(.horizontal, 24)
    }
}
