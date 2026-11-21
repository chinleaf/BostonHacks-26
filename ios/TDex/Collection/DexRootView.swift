import SwiftUI

/// The Dex tab. `RootTabView` builds this with no arguments; the client comes from the environment.
struct DexRootView: View {
    @Environment(\.apiClient) private var client

    var body: some View {
        DexScreen(client: client)
    }
}

struct DexScreen: View {
    static let lines: [Line] = [.red, .orange, .blue, .green]

    @State private var model: DexViewModel
    @State private var line: Line = .red

    private let columns = [GridItem(.adaptive(minimum: 84), spacing: 12)]

    init(client: any APIClient) {
        _model = State(initialValue: DexViewModel(client: client))
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Picker("Line", selection: $line) {
                        ForEach(Self.lines, id: \.self) { line in
                            Text(line.rawValue.capitalized).tag(line)
                        }
                    }
                    .pickerStyle(.segmented)

                    Text(model.headerText)
                        .font(.headline)

                    if let status = model.statusText {
                        Text(status)
                            .foregroundStyle(.secondary)
                    }

                    LazyVGrid(columns: columns, alignment: .leading, spacing: 12) {
                        ForEach(model.sections) { section in
                            Section {
                                ForEach(section.cars, id: \.label) { car in
                                    NavigationLink(value: car.label) {
                                        CarTile(car: car)
                                    }
                                    .buttonStyle(.plain)
                                }
                            } header: {
                                Text("Series \(section.series)")
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .padding(.top, 8)
                            }
                        }
                    }
                }
                .padding()
            }
            .navigationTitle("Dex")
            .navigationDestination(for: String.self) { label in
                CarDetailView(label: label)
            }
            .task(id: line) { await model.load(line: line) }
            .refreshable { await model.load(line: line) }
        }
    }
}

#Preview {
    DexRootView()
        .environment(\.apiClient, HTTPAPIClient.mock())
}
