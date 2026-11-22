import SwiftUI

/// The catch card at the bottom of the Map: type the car number, press Enter, then Confirm.
struct CatchCardView: View {
    let vm: CatchViewModel
    let location: LocationProvider
    let onConfirm: () -> Void
    let onRetry: () -> Void
    @FocusState private var focused: Bool

    var body: some View {
        VStack(spacing: 10) {
            HStack(spacing: 10) {
                Image(systemName: "tram.fill").foregroundStyle(.secondary)
                TextField("Car ID, e.g. 12", text: Binding(get: { vm.digits }, set: { vm.setDigits($0) }))
                    .keyboardType(.numbersAndPunctuation)
                    .submitLabel(.done)
                    .focused($focused)
                    .onSubmit { vm.enter() }
                    .accessibilityLabel("Car ID")
            }
            .padding(12)
            .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(.red, lineWidth: invalidInput ? 2 : 0))

            LocationStateView()
            Text(helperText).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)

            if canRetry {
                Button("Retry", action: onRetry).buttonStyle(.borderedProminent)
            } else {
                Button("Confirm", action: onConfirm)
                    .buttonStyle(.borderedProminent)
                    .disabled(!vm.canConfirm(location: location))
            }
        }
        .padding(16)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
        .padding(.horizontal, 12).padding(.bottom, 8)
    }

    private var canRetry: Bool {
        if case .failed(_, canRetry: true) = vm.state { return true }
        return false
    }

    private var invalidInput: Bool {
        if case .rejected(let banner) = vm.state { return banner.outlinesInput }
        return false
    }

    private var helperText: String {
        if let reason = vm.submitDisabledReason(location: location), vm.isArmed { return reason }
        return "Type the number above the doors, then press Enter."
    }
}
