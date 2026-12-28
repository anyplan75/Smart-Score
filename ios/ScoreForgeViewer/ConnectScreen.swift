// Copyright (c) 2026 anyplan75. All rights reserved.
import SwiftUI
import UIKit

struct ConnectScreen: View {
    @Binding var notice: String
    var onConnect: (URL) -> Void

    @State private var address = ""
    @State private var scanning = false

    var body: some View {
        VStack(spacing: 20) {
            Text("ScoreForge")
                .font(.system(size: 36, weight: .bold))
                .foregroundStyle(ViewerColor.text)
            Text("합주 악보")
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(ViewerColor.accent)

            Button(action: { scanning = true }) {
                label("QR 찍기")
            }
            .buttonStyle(StageButtonStyle(filled: true))

            Button(action: pasteAddress) {
                label("주소 붙여넣기")
            }
            .buttonStyle(StageButtonStyle(filled: false))

            TextField("합주 주소", text: $address)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.URL)
                .font(.system(size: 20, weight: .semibold))
                .padding(.horizontal, 16)
                .frame(height: 64)
                .background(ViewerColor.card)
                .foregroundStyle(ViewerColor.text)
                .clipShape(RoundedRectangle(cornerRadius: 16))

            Button(action: connectTyped) {
                label("연결")
            }
            .buttonStyle(StageButtonStyle(filled: true))

            if !notice.isEmpty {
                Text(notice)
                    .font(.system(size: 20, weight: .semibold))
                    .foregroundStyle(ViewerColor.accent)
                    .multilineTextAlignment(.center)
                    .padding(.top, 8)
            }

            Spacer()
        }
        .padding(24)
        .sheet(isPresented: $scanning) {
            QrScanScreen { raw in
                scanning = false
                open(raw)
            } onCancel: {
                scanning = false
            }
        }
    }

    private func label(_ title: String) -> some View {
        Text(title)
            .font(.system(size: 26, weight: .bold))
            .frame(maxWidth: .infinity)
            .frame(height: 72)
    }

    private func pasteAddress() {
        guard let text = UIPasteboard.general.string, !text.isEmpty else {
            notice = "붙여넣을 주소가 없습니다."
            return
        }
        address = text
        open(text)
    }

    private func connectTyped() {
        open(address)
    }

    private func open(_ raw: String) {
        guard let url = TeamAddress.parse(raw) else {
            notice = "맥 합주 화면의 QR 주소만 연결할 수 있습니다."
            return
        }
        TeamSessionStore.save(url)
        onConnect(url)
    }
}

struct StageButtonStyle: ButtonStyle {
    var filled: Bool

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(filled ? ViewerColor.background : ViewerColor.text)
            .background(filled ? ViewerColor.accent : ViewerColor.card)
            .clipShape(RoundedRectangle(cornerRadius: 18))
            .opacity(configuration.isPressed ? 0.75 : 1)
    }
}
