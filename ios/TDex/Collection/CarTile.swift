import SwiftUI

// MARK: - Tier badge (the one place a Tier maps to a colour and a word)

struct TierBadge: View {
    let tier: Tier?

    /// `tier` is null in `/dex` until the rarity job has ranked the car.
    static func text(for tier: Tier?) -> String {
        tier?.rawValue.capitalized ?? "Unranked"
    }

    static func color(for tier: Tier?) -> Color {
        switch tier {
        case .common: .gray
        case .uncommon: .green
        case .rare: .blue
        case .epic: .purple
        case .legendary: .orange
        case nil: .secondary
        }
    }

    var body: some View {
        Text(Self.text(for: tier))
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .foregroundStyle(.white)
            .background(Capsule().fill(Self.color(for: tier)))
    }
}

// MARK: - Car tile

/// A found car: a band in the line's color with "No. 01", then the car number, then "Nov 21 • 4 rides".
struct CarTile: View {
    let found: FoundCar
    let line: Line

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Image(systemName: "tram.fill").font(.caption2)
                Spacer(minLength: 4)
                Text(found.numberText).font(.caption2.bold().monospacedDigit())
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 10).padding(.vertical, 6)
            .background(line.mapColor)

            VStack(spacing: 2) {
                Text(found.car.label)
                    .font(.system(size: 22, weight: .bold, design: .monospaced))
                if let detail = found.detailText {
                    Text(detail).font(.caption2).foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 10)
        }
        .background(.white)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .shadow(color: .black.opacity(0.06), radius: 3, y: 1)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(found.numberText), car \(found.car.label)\(found.detailText.map { ", \($0)" } ?? "")")
    }
}
