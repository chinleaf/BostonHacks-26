import SwiftUI

struct CatchPadView: View {
    let digits: String
    let onPress: (Character) -> Void
    let onBackspace: () -> Void
    let onClear: () -> Void

    private let rows: [[String]] = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["Clear", "0", "⌫"]]

    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 10) {
                ForEach(0..<CatchViewModel.requiredDigits, id: \.self) { index in
                    Text(slot(index))
                        .font(.system(size: 32, weight: .bold, design: .rounded))
                        .frame(width: 52, height: 64)
                        .background(Color(white: 0.93), in: RoundedRectangle(cornerRadius: 10))
                }
            }
            VStack(spacing: 8) {
                ForEach(rows, id: \.self) { row in
                    HStack(spacing: 8) {
                        ForEach(row, id: \.self) { key in
                            Button { tap(key) } label: {
                                Text(key)
                                    .font(.title2.weight(.semibold))
                                    .frame(maxWidth: .infinity, minHeight: 48)
                                    .background(Color(white: 0.93), in: RoundedRectangle(cornerRadius: 10))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
            .padding(.horizontal, 24)
        }
    }

    private func slot(_ index: Int) -> String {
        guard index < digits.count else { return "" }
        return String(digits[digits.index(digits.startIndex, offsetBy: index)])
    }

    private func tap(_ key: String) {
        switch key {
        case "Clear": onClear()
        case "⌫": onBackspace()
        default: if let digit = key.first { onPress(digit) }
        }
    }
}
