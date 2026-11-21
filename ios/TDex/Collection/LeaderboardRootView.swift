import SwiftUI

/// The Leaderboard tab. `RootTabView` builds this with no arguments; the client comes from the environment.
struct LeaderboardRootView: View {
    @Environment(\.apiClient) private var client

    var body: some View {
        LeaderboardScreen(client: client)
    }
}

struct LeaderboardScreen: View {
    @State private var model: LeaderboardViewModel

    init(client: any APIClient) {
        _model = State(initialValue: LeaderboardViewModel(client: client))
    }

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            List {
                Section {
                    Picker("Window", selection: $model.window) {
                        Text("Today").tag(LeaderboardWindow.day)
                        Text("Week").tag(LeaderboardWindow.week)
                        Text("All time").tag(LeaderboardWindow.all)
                    }
                    .pickerStyle(.segmented)

                    Picker("Metric", selection: $model.metric) {
                        Text("Coins").tag(LeaderboardMetric.coins)
                        Text("Cars").tag(LeaderboardMetric.cars)
                    }
                    .pickerStyle(.segmented)
                }

                Section {
                    if let status = model.statusText {
                        Text(status)
                            .foregroundStyle(.secondary)
                    }
                    ForEach(model.entries, id: \.userId) { row in
                        LeaderboardRow(
                            rankText: LeaderboardViewModel.rankText(row.rank),
                            handle: row.handle,
                            scoreText: model.scoreText(row.score),
                            isMe: model.isMe(row))
                    }
                }
            }
            .refreshable { await model.refresh() }
            .safeAreaInset(edge: .bottom) {
                if model.showsPinnedRow, let me = model.board?.me {
                    LeaderboardRow(
                        rankText: LeaderboardViewModel.rankText(me.rank),
                        handle: me.handle,
                        scoreText: model.scoreText(me.score),
                        isMe: true)
                    .padding(.horizontal)
                    .padding(.vertical, 10)
                    .background(.bar)
                }
            }
            .navigationTitle("Leaderboard")
            .task { model.loadIfNeeded() }
        }
    }
}

private struct LeaderboardRow: View {
    let rankText: String
    let handle: String
    let scoreText: String
    let isMe: Bool

    var body: some View {
        HStack {
            Text(rankText)
                .font(.body.monospacedDigit())
                .frame(minWidth: 44, alignment: .leading)
            Text(isMe ? "\(handle) (you)" : handle)
                .fontWeight(isMe ? .semibold : .regular)
            Spacer()
            Text(scoreText)
                .font(.body.monospacedDigit())
                .foregroundStyle(.secondary)
        }
        .listRowBackground(isMe ? Color.accentColor.opacity(0.15) : nil)
    }
}

#Preview {
    LeaderboardRootView()
        .environment(\.apiClient, HTTPAPIClient.mock())
}
