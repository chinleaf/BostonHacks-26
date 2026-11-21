import SwiftUI

struct CatchRootView: View {
    @Environment(\.apiClient) private var client
    @Environment(LocationProvider.self) private var location
    @State private var model: CatchHomeModel
    @State private var catchVM: CatchViewModel

    init() {
        let home = CatchHomeModel()
        _model = State(initialValue: home)
        _catchVM = State(initialValue: CatchViewModel(home: home))
    }

    var body: some View {
        VStack(spacing: 12) {
            Text(model.loadError ?? model.coinsText)
            LocationStateView()
            CatchPadView(
                digits: catchVM.digits,
                onPress: { catchVM.press($0) },
                onBackspace: { catchVM.backspace() },
                onClear: { catchVM.clear() })
            actionButton
            if let reason = disabledReason {
                Text(reason).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            outcome
            Spacer(minLength: 0)
        }
        .padding(.top, 24)
        .task { await model.load(using: client) }
    }

    private var canRetry: Bool {
        if case .failed(_, canRetry: true) = catchVM.state { return true }
        return false
    }

    private var disabledReason: String? {
        canRetry ? nil : catchVM.submitDisabledReason(location: location)
    }

    @ViewBuilder
    private var actionButton: some View {
        if canRetry {
            Button("Retry") { Task { await catchVM.retry(client: client) } }
                .buttonStyle(.borderedProminent)
        } else {
            Button("Catch") { Task { await catchVM.submit(location: location, client: client) } }
                .buttonStyle(.borderedProminent)
                .disabled(disabledReason != nil)
        }
    }

    @ViewBuilder
    private var outcome: some View {
        switch catchVM.state {
        case .accepted(let card): ResultCardView(model: card)
        case .rejected(let message): RejectCardView(message: message)
        case .failed(let message, _): RejectCardView(message: message)
        case .idle, .sending: EmptyView()
        }
    }
}
