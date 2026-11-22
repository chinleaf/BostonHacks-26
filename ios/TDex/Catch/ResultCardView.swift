import SwiftUI

struct ResultCardModel: Equatable {
    let carLabel: String
    let line: Line
    let lineName: String
    let tierName: String
    let tier: Tier
    let coinsText: String
    /// What this catch paid, straight from the response.
    let coins: Int
    let isNew: Bool
    /// True when the server answered from a replayed feed. The success modal then shows a persistent "Replay" banner.
    let isReplay: Bool
    /// The station's name from the bundled map, looked up by the response's `station_id`. nil means the chip shows the line only.
    let stationName: String?

    /// Only for an accepted result. Returns nil if the result isn't accepted or lacks a line or tier,
    /// which would be a contract gap: the caller treats it as a failure instead of inventing values.
    init?(_ result: CatchResult, stationName: String? = nil) {
        guard result.verdict == "accepted", let line = result.line, let tier = result.tier else { return nil }
        carLabel = result.carLabel
        self.line = line
        lineName = switch line {
        case .red: "Red Line"
        case .orange: "Orange Line"
        case .blue: "Blue Line"
        case .green: "Green Line"
        case .mattapan: "Mattapan Line"
        }
        tierName = tier.rawValue.capitalized
        self.tier = tier
        coinsText = "+\(result.coinsAwarded) coins"
        coins = result.coinsAwarded
        isNew = result.isDiscovery
        isReplay = result.replay
        self.stationName = stationName
    }
}

extension ResultCardModel {
    /// "Red Line • Park Street", or just "Red Line" when the station isn't known.
    var chipText: String { stationName.map { "\(lineName) • \($0)" } ?? lineName }
}

extension Tier {
    var badgeColor: Color {
        switch self {
        case .common: .gray
        case .uncommon: .green
        case .rare: .blue
        case .epic: .purple
        case .legendary: .orange
        }
    }
}

struct ResultCardView: View {
    let model: ResultCardModel

    var body: some View {
        VStack(spacing: 8) {
            if model.isNew {
                Text("New!")
                    .font(.caption.bold())
                    .padding(.horizontal, 10).padding(.vertical, 4)
                    .background(.yellow, in: Capsule())
                    .foregroundStyle(.black)
            }
            Text(model.carLabel).font(.system(size: 44, weight: .bold, design: .rounded))
            Text(model.lineName).font(.subheadline).foregroundStyle(.secondary)
            Text(model.tierName)
                .font(.caption.bold())
                .padding(.horizontal, 10).padding(.vertical, 4)
                .background(model.tier.badgeColor, in: Capsule())
                .foregroundStyle(.white)
            Text(model.coinsText).font(.title3.bold())
        }
        .padding(20)
        .frame(maxWidth: .infinity)
        .background(Color(white: 0.95), in: RoundedRectangle(cornerRadius: 16))
        .padding(.horizontal, 16)
    }
}

struct RejectCardView: View {
    let message: String

    var body: some View {
        Text(message)
            .multilineTextAlignment(.center)
            .padding(20)
            .frame(maxWidth: .infinity)
            .background(Color(red: 1, green: 0.93, blue: 0.9), in: RoundedRectangle(cornerRadius: 16))
            .padding(.horizontal, 16)
    }
}
