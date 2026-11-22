import SwiftUI

/// The T-Dex tab. `RootTabView` builds this with no arguments; the client comes from the environment.
struct DexRootView: View {
    @Environment(\.apiClient) private var client

    var body: some View {
        DexScreen(client: client)
    }
}

extension Line {
    var shortName: String { rawValue.capitalized }
    var letter: String { String(rawValue.prefix(1)).uppercased() }
}

struct DexScreen: View {
    @Environment(AppRouter.self) private var router
    @State private var model: DexViewModel

    private let columns = [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)]
    private let background = Color(red: 0.96, green: 0.95, blue: 0.93)

    init(client: any APIClient) {
        _model = State(initialValue: DexViewModel(client: client))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            header
            HStack(alignment: .top, spacing: 12) {
                lineSelector
                content
            }
        }
        .padding(.horizontal, 16).padding(.top, 8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .background(background.ignoresSafeArea())
        // The design is light only: its cards are hard-coded white, so Dark Mode turned the default text white on white.
        .environment(\.colorScheme, .light)
        .task { await model.load() }
    }

    // MARK: Header

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 2) {
                Text("T-Dex").font(.system(size: 28, weight: .bold, design: .rounded))
                Text(model.headerText).font(.footnote).foregroundStyle(.secondary)
            }
            Spacer()
            HStack(spacing: 4) {
                ForEach(DexViewModel.lines, id: \.self) { line in
                    Circle().fill(line.mapColor).frame(width: 7, height: 7)
                }
            }
            .padding(.top, 10)
            .accessibilityHidden(true)
        }
    }

    // MARK: Line selector

    private var lineSelector: some View {
        VStack(spacing: 10) {
            ForEach(DexViewModel.lines, id: \.self) { line in
                let selected = model.selected == line
                Button { model.selected = line } label: {
                    VStack(spacing: 4) {
                        Text(line.letter)
                            .font(.subheadline.bold())
                            .foregroundStyle(selected ? line.mapColor : .white)
                            .frame(width: 30, height: 30)
                            .background(selected ? .white : line.mapColor, in: Circle())
                        Text(line.shortName).font(.caption.bold())
                        Text(model.foundText(line)).font(.system(size: 10))
                    }
                    .foregroundStyle(selected ? .white : .primary)
                    .frame(width: 64).padding(.vertical, 10)
                    .background(selected ? line.mapColor : .white, in: RoundedRectangle(cornerRadius: 14))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(line.shortName) Line, \(model.foundText(line))")
                .accessibilityAddTraits(selected ? [.isSelected] : [])
            }
            Spacer(minLength: 0)
        }
    }

    // MARK: Right side

    private var content: some View {
        let line = model.selected
        return VStack(spacing: 12) {
            progressCard(line)
            if model.isFailed(line) {
                Text("Couldn't load this line. Pull down to try again.")
                    .font(.footnote).foregroundStyle(.secondary).padding(.top, 24)
                Spacer(minLength: 0)
            } else if model.isEmpty(line) {
                emptyState(line)
            } else {
                ScrollView {
                    LazyVGrid(columns: columns, spacing: 10) {
                        ForEach(model.foundCars(for: line)) { found in
                            CarTile(found: found, line: line)
                        }
                    }
                    .padding(.bottom, 12)
                }
                .refreshable { await model.load() }
            }
        }
    }

    private func progressCard(_ line: Line) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("\(line.shortName) Line").font(.subheadline.bold())
                Spacer()
                Text(model.progressText(line)).font(.caption).foregroundStyle(.secondary)
            }
            ProgressView(value: model.progress(line)).tint(line.mapColor)
        }
        .padding(12)
        .background(.white, in: RoundedRectangle(cornerRadius: 14))
    }

    private func emptyState(_ line: Line) -> some View {
        VStack(spacing: 12) {
            Spacer(minLength: 24)
            Text("????")
                .font(.system(size: 22, weight: .bold, design: .monospaced))
                .foregroundStyle(line.mapColor)
                .frame(width: 96, height: 72)
                .background(.white, in: RoundedRectangle(cornerRadius: 12))
                .rotationEffect(.degrees(-8))
                .accessibilityHidden(true)
            Text("No \(line.shortName) Line cars yet").font(.headline)
            Text("Ride the \(line.shortName) Line and log the number above the doors to start this set.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            Button("Go to the map") { router.openMap() }
                .buttonStyle(.borderedProminent).tint(line.mapColor)
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity)
    }
}

#Preview {
    DexRootView()
        .environment(\.apiClient, HTTPAPIClient.mock())
        .environment(AppRouter())
}
