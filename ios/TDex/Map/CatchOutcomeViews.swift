import SwiftUI

/// Red banner above the catch card: icon, bold title, message, and a close button.
struct CatchBannerView: View {
    let title: String
    let message: String
    let onClose: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.white)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.subheadline.bold())
                Text(message).font(.footnote)
            }
            .foregroundStyle(.white)
            .frame(maxWidth: .infinity, alignment: .leading)
            Button(action: onClose) { Image(systemName: "xmark").foregroundStyle(.white) }
                .accessibilityLabel("Dismiss")
        }
        .padding(14)
        .background(Color.red, in: RoundedRectangle(cornerRadius: 14))
        .padding(.horizontal, 12)
    }
}

/// "+120" in a circle of the line's color, "Car #1704 logged", the line and station chip, the server's new total.
struct CatchSuccessModal: View {
    let card: ResultCardModel
    let newTotal: Int?
    let onDone: () -> Void

    var body: some View {
        ZStack {
            Color.black.opacity(0.4).ignoresSafeArea()
            VStack(spacing: 12) {
                if card.isReplay { ReplayBanner() }
                Text("+\(card.coins)")
                    .font(.system(size: 34, weight: .bold, design: .rounded))
                    .foregroundStyle(.white)
                    .frame(width: 120, height: 120)
                    .background(card.line.mapColor, in: Circle())
                Text("POINTS EARNED").font(.caption.bold()).foregroundStyle(.secondary)
                Text("Car #\(card.carLabel) logged").font(.title3.bold())
                Text(card.chipText)
                    .font(.footnote.bold())
                    .padding(.horizontal, 12).padding(.vertical, 5)
                    .background(card.line.mapColor.opacity(0.15), in: Capsule())
                if let newTotal { Text("New total: \(MapViewModel.pointsText(coins: newTotal))").font(.subheadline) }
                Button("Nice!", action: onDone).buttonStyle(.borderedProminent)
            }
            .padding(24)
            .frame(maxWidth: 320)
            .background(.background, in: RoundedRectangle(cornerRadius: 24))
        }
    }
}

/// Persistent while a result came from a replayed feed, so a demo is never mistaken for a live catch.
struct ReplayBanner: View {
    var body: some View {
        Text("Replay")
            .font(.caption.bold())
            .padding(.horizontal, 12).padding(.vertical, 4)
            .background(Color.orange.opacity(0.25), in: Capsule())
            .accessibilityLabel("Replay. This catch came from recorded data, not a live train.")
    }
}
