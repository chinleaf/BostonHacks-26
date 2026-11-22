import SwiftUI

struct TopBarView: View {
    let pointsText: String
    let percentText: String
    let progress: Double
    let onTrophy: () -> Void
    /// Hidden: a long press on the points pill signs out, so a demo can switch users. The design has no sign-out control.
    var onSignOut: (() -> Void)?

    var body: some View {
        HStack(spacing: 12) {
            Text(pointsText)
                .font(.headline.monospacedDigit())
                .padding(.horizontal, 14).padding(.vertical, 8)
                .background(.thinMaterial, in: Capsule())
                .onLongPressGesture(minimumDuration: 1.0) { onSignOut?() }
                .accessibilityAction(named: "Sign out") { onSignOut?() }
            HStack(spacing: 8) {
                ZStack {
                    Circle().stroke(Color.secondary.opacity(0.3), lineWidth: 4)
                    Circle().trim(from: 0, to: progress)
                        .stroke(Color.accentColor, style: StrokeStyle(lineWidth: 4, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }
                .frame(width: 26, height: 26)
                VStack(alignment: .leading, spacing: 0) {
                    Text(percentText).font(.subheadline.bold().monospacedDigit())
                    Text("completed").font(.caption2).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 12).padding(.vertical, 6)
            .background(.thinMaterial, in: Capsule())
            Spacer(minLength: 0)
            Button(action: onTrophy) {
                Image(systemName: "trophy.fill")
                    .font(.headline)
                    .frame(width: 40, height: 40)
                    .background(.thinMaterial, in: Circle())
            }
            .accessibilityLabel("Leaderboard")
        }
        .padding(.horizontal, 16).padding(.top, 8)
    }
}
