import SwiftUI

struct SignInView: View {
    @Environment(AuthSession.self) private var auth
    @Environment(\.apiClient) private var client
    @State private var handle = ""
    @State private var isWorking = false
    @State private var errorText: String?

    var body: some View {
        VStack(spacing: 16) {
            Text("T-Dex").font(.largeTitle.bold())
            #if DEBUG || DEMO_LOGIN
            Text("Demo login").font(.caption).foregroundStyle(.secondary)
            TextField("Handle", text: $handle)
                .textFieldStyle(.roundedBorder)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .disabled(isWorking)
            Button {
                Task { await signIn() }
            } label: {
                if isWorking { ProgressView() } else { Text("Sign in") }
            }
            .buttonStyle(.borderedProminent)
            .disabled(trimmedHandle.isEmpty || isWorking)
            if let errorText {
                Text(errorText).font(.footnote).foregroundStyle(.red)
            }
            #else
            Text("Sign-in isn't available in this build.")
            #endif
        }
        .padding(24)
    }

    private var trimmedHandle: String {
        handle.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func signIn() async {
        isWorking = true
        errorText = nil
        do {
            try await auth.signInDev(handle: handle, using: client)
        } catch {
            errorText = AuthSession.message(for: error)
        }
        isWorking = false
    }
}
