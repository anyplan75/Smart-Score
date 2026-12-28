// Copyright (c) 2026 anyplan75. All rights reserved.
import SwiftUI
import UIKit
import WebKit

struct ScoreScreen: View {
    let url: URL
    var onLeave: () -> Void

    @State private var failed = ""
    @State private var reloadToken = 0

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Button("나가기") {
                    TeamSessionStore.clear()
                    onLeave()
                }
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(ViewerColor.background)
                .padding(.horizontal, 18)
                .frame(height: 56)
                .background(ViewerColor.accent)
                .clipShape(RoundedRectangle(cornerRadius: 14))

                Spacer(minLength: 12)

                Button("다시 연결") {
                    failed = ""
                    reloadToken += 1
                }
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(ViewerColor.text)
                .padding(.horizontal, 18)
                .frame(height: 56)
                .background(ViewerColor.card)
                .clipShape(RoundedRectangle(cornerRadius: 14))
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(ViewerColor.background)

            if failed.isEmpty {
                TeamWebView(url: url, reloadToken: reloadToken) { message in
                    failed = message
                }
            } else {
                VStack(spacing: 20) {
                    Text(failed)
                        .font(.system(size: 22, weight: .bold))
                        .foregroundStyle(ViewerColor.text)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 24)
                    Button("다시 연결") {
                        failed = ""
                        reloadToken += 1
                    }
                    .buttonStyle(StageButtonStyle(filled: true))
                    .padding(.horizontal, 24)
                    .frame(height: 72)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(ViewerColor.background)
            }
        }
        .background(ViewerColor.background)
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }
}

struct TeamWebView: UIViewRepresentable {
    let url: URL
    var reloadToken: Int
    var onFail: (String) -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(onFail: onFail)
    }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.allowsInlineMediaPlayback = true
        configuration.mediaTypesRequiringUserActionForPlayback = []
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.isOpaque = false
        webView.backgroundColor = UIColor(red: 11 / 255, green: 13 / 255, blue: 16 / 255, alpha: 1)
        webView.scrollView.backgroundColor = webView.backgroundColor
        webView.scrollView.bounces = false
        context.coordinator.load(url, in: webView)
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {
        context.coordinator.onFail = onFail
        if context.coordinator.reloadToken != reloadToken {
            context.coordinator.reloadToken = reloadToken
            context.coordinator.load(url, in: webView)
        }
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        var onFail: (String) -> Void
        var reloadToken = 0

        init(onFail: @escaping (String) -> Void) {
            self.onFail = onFail
        }

        func load(_ url: URL, in webView: WKWebView) {
            webView.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15))
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            fail(error)
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            fail(error)
        }

        private func fail(_ error: Error) {
            let code = (error as NSError).code
            if code == NSURLErrorCancelled { return }
            onFail("합주 화면에 연결하지 못했습니다. 맥에서 세션을 열고 같은 와이파이인지 확인하세요.")
        }
    }
}
