import SwiftUI

/// The Leaderboard tab. `RootTabView` builds this with no arguments; the client comes from the environment.
struct LeaderboardRootView: View {
    @Environment(\.apiClient) private var client

    var body: some View {
        LeaderboardScreen(client: client)
    }
}

struct LeaderboardScreen: View {
    @Environment(AppRouter.self) private var router
    @State private var model: LeaderboardViewModel

    private let background = Color(red: 0.96, green: 0.95, blue: 0.93)

    init(client: any APIClient) {
        _model = State(initialValue: LeaderboardViewModel(client: client))
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(spacing: 16) {
                    if let status = model.statusText {
                        Text(status).font(.footnote).foregroundStyle(.secondary).padding(.top, 24)
                    }
                    if model.board != nil {
                        PodiumView(podium: model.podium)
                        VStack(spacing: 0) {
                            ForEach(model.rows, id: \.userId) { row in
                                RankRow(
                                    rank: LeaderboardViewModel.rankText(row.rank), handle: row.handle,
                                    score: LeaderboardViewModel.number(row.score), isMe: model.isMe(row))
                                Divider().padding(.leading, 56)
                            }
                        }
                        .background(.white, in: RoundedRectangle(cornerRadius: 16))
                    }
                }
                .padding(.horizontal, 16).padding(.bottom, 12)
            }
            .refreshable { await model.refresh() }
            if let me = model.me {
                PinnedRow(
                    rank: LeaderboardViewModel.rankText(me.rank), handle: me.handle,
                    score: LeaderboardViewModel.number(me.score))
                    .padding(.horizontal, 16).padding(.vertical, 8)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(background.ignoresSafeArea())
        // The design is light only: its cards are hard-coded white, so Dark Mode turned the default text white on white.
        .environment(\.colorScheme, .light)
        .task { model.loadIfNeeded() }
    }

    private var header: some View {
        HStack(spacing: 12) {
            Button { router.openMap() } label: {
                Image(systemName: "chevron.left")
                    .font(.headline)
                    .frame(width: 36, height: 36)
                    .background(.white, in: Circle())
            }
            .accessibilityLabel("Back to the map")
            VStack(alignment: .leading, spacing: 1) {
                Text("Leaderboard").font(.system(size: 24, weight: .bold, design: .rounded))
                Text(model.subtitle).font(.footnote).foregroundStyle(.secondary)
            }
            Spacer()
        }
        .padding(.horizontal, 16).padding(.top, 8).padding(.bottom, 12)
    }
}

private struct AvatarView: View {
    let handle: String
    var size: CGFloat = 34

    var body: some View {
        Text(Avatar.letter(for: handle))
            .font(.system(size: size * 0.45, weight: .bold, design: .rounded))
            .foregroundStyle(.white)
            .frame(width: size, height: size)
            .background(Avatar.color(for: handle), in: Circle())
            .accessibilityHidden(true)
    }
}

private struct PodiumView: View {
    let podium: Podium

    var body: some View {
        HStack(alignment: .bottom, spacing: 8) {
            slot(podium.second, place: 2, height: 56)
            slot(podium.first, place: 1, height: 84, crown: true)
            slot(podium.third, place: 3, height: 44)
        }
        .padding(.top, 8)
    }

    @ViewBuilder
    private func slot(_ row: Leaderboard.Row?, place: Int, height: CGFloat, crown: Bool = false) -> some View {
        VStack(spacing: 4) {
            if let row {
                if crown { Image(systemName: "crown.fill").foregroundStyle(.orange) }
                AvatarView(handle: row.handle, size: crown ? 52 : 42)
                Text(row.handle).font(.caption.bold()).lineLimit(1)
                Text(LeaderboardViewModel.number(row.score)).font(.caption2).foregroundStyle(.secondary)
            }
            Text("\(place)")
                .font(.title3.bold()).foregroundStyle(row == nil ? .clear : .white)
                .frame(maxWidth: .infinity).frame(height: height)
                .background(row == nil ? Color.clear : (crown ? Color.orange : Color(white: 0.8)),
                            in: RoundedRectangle(cornerRadius: 10))
        }
        .frame(maxWidth: .infinity)
    }
}

private struct RankRow: View {
    let rank: String
    let handle: String
    let score: String
    let isMe: Bool

    var body: some View {
        HStack(spacing: 12) {
            Text(rank).font(.subheadline.monospacedDigit()).foregroundStyle(.secondary).frame(width: 28, alignment: .leading)
            AvatarView(handle: handle)
            Text(isMe ? "\(handle) (you)" : handle).font(.subheadline.weight(isMe ? .bold : .regular))
            Spacer()
            Text(score).font(.subheadline.bold().monospacedDigit())
        }
        .padding(.horizontal, 12).padding(.vertical, 10)
    }
}

private struct PinnedRow: View {
    let rank: String
    let handle: String
    let score: String

    var body: some View {
        HStack(spacing: 12) {
            Text(rank).font(.subheadline.bold().monospacedDigit()).frame(width: 28, alignment: .leading)
            AvatarView(handle: handle)
            Text("\(handle) (you)").font(.subheadline.bold())
            Spacer()
            Text(score).font(.subheadline.bold().monospacedDigit())
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 14).padding(.vertical, 12)
        .background(Color.black, in: RoundedRectangle(cornerRadius: 16))
    }
}

#Preview {
    LeaderboardRootView()
        .environment(\.apiClient, HTTPAPIClient.mock())
        .environment(AppRouter())
}
