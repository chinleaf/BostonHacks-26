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

/// Everything a tile shows, as plain strings, so tests can check it without rendering UI.
struct CarTileDisplayModel: Equatable {
    /// The car number. Nil for an uncaught car: its number is never shown.
    let title: String?
    let badgeText: String
    let accessibilityLabel: String
    let showsSilhouette: Bool

    /// Every string the tile can put on screen or hand to VoiceOver.
    var allStrings: [String] {
        [title, badgeText, accessibilityLabel].compactMap { $0 }
    }
}

struct CarTile: View {
    let car: Dex.Car

    static func displayModel(for car: Dex.Car) -> CarTileDisplayModel {
        let badge = TierBadge.text(for: car.tier)
        if car.caught {
            return CarTileDisplayModel(
                title: car.label,
                badgeText: badge,
                accessibilityLabel: "Car \(car.label), \(badge)",
                showsSilhouette: false)
        }
        return CarTileDisplayModel(
            title: nil,
            badgeText: badge,
            accessibilityLabel: "Uncaught \(badge.lowercased()) car",
            showsSilhouette: true)
    }

    var body: some View {
        let model = Self.displayModel(for: car)
        VStack(spacing: 6) {
            if let title = model.title {
                Text(title)
                    .font(.title3.monospacedDigit().weight(.bold))
            } else {
                Image(systemName: "tram.fill")
                    .font(.title3)
                    .foregroundStyle(.secondary)
                    .opacity(0.35)
            }
            TierBadge(tier: car.tier)
        }
        .frame(maxWidth: .infinity, minHeight: 72)
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.12)))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(model.accessibilityLabel)
        .accessibilityAddTraits(.isButton)
    }
}
