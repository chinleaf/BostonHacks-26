import SwiftUI
import Observation

@MainActor @Observable
final class CarDetailModel {
    enum LoadState: Equatable {
        case loading, loaded, failed
    }

    private let client: any APIClient
    let label: String

    private(set) var state: LoadState = .loading
    private(set) var detail: CarDetail?

    init(client: any APIClient, label: String) {
        self.client = client
        self.label = label
    }

    func load() async {
        state = .loading
        do {
            detail = try await client.car(label: label)
            state = .loaded
        } catch {
            detail = nil
            state = .failed
        }
    }

    /// The number is shown only once the player has caught the car.
    static func title(for detail: CarDetail?) -> String {
        guard let detail else { return "Car" }
        return detail.caught ? "Car \(detail.label)" : "Uncaught car"
    }
}

/// Pushed from a `CarTile`. Loads `GET /cars/{label}`.
struct CarDetailView: View {
    let label: String
    @Environment(\.apiClient) private var client

    var body: some View {
        CarDetailScreen(client: client, label: label)
    }
}

private struct CarDetailScreen: View {
    @State private var model: CarDetailModel

    init(client: any APIClient, label: String) {
        _model = State(initialValue: CarDetailModel(client: client, label: label))
    }

    var body: some View {
        Group {
            switch model.state {
            case .loading:
                ProgressView("Loading car…")
            case .failed:
                Text("Couldn't load this car.")
                    .foregroundStyle(.secondary)
            case .loaded:
                if let detail = model.detail {
                    content(detail)
                }
            }
        }
        .navigationTitle(CarDetailModel.title(for: model.detail))
        .navigationBarTitleDisplayMode(.inline)
        .task { await model.load() }
    }

    private func content(_ detail: CarDetail) -> some View {
        List {
            Section("Rarity") {
                HStack {
                    Text("Tier")
                    Spacer()
                    TierBadge(tier: detail.tier)
                }
                if detail.tierProvisional {
                    Text("Provisional: fewer than 7 service days of the feed have been logged, so this tier may change.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            Section("You") {
                LabeledContent("Your rides", value: "\(detail.timesRidden)")
                if let first = detail.firstCatch {
                    LabeledContent("First caught at", value: first.stationName)
                    LabeledContent("First caught on") {
                        Text(first.serverTs, format: .dateTime.month().day().hour().minute())
                    }
                } else {
                    Text("Not caught yet")
                        .foregroundStyle(.secondary)
                }
            }
            Section("Car") {
                LabeledContent("Line", value: detail.line.rawValue.capitalized)
                LabeledContent("Series", value: detail.series)
            }
        }
    }
}

#Preview {
    NavigationStack {
        CarDetailView(label: "1704")
    }
    .environment(\.apiClient, HTTPAPIClient.mock())
}
