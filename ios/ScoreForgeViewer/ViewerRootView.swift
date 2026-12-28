// Copyright (c) 2026 anyplan75. All rights reserved.
import SwiftUI

/// 연결 화면과 악보 화면을 바꿉니다. 분석과 악보 만들기는 여기에 없습니다.
struct ViewerRootView: View {
    @State private var teamURL: URL?
    @State private var notice = ""

    var body: some View {
        Group {
            if let teamURL {
                ScoreScreen(url: teamURL) {
                    self.teamURL = nil
                    notice = ""
                }
            } else {
                ConnectScreen(notice: $notice) { url in
                    teamURL = url
                    notice = ""
                }
            }
        }
        .background(ViewerColor.background.ignoresSafeArea())
        .onAppear {
            if let launched = launchedAddress(), let url = TeamAddress.parse(launched) {
                TeamSessionStore.save(url)
                teamURL = url
                return
            }
            if teamURL == nil, let saved = TeamSessionStore.load() {
                teamURL = saved
            }
        }
        .onOpenURL { url in
            guard let parsed = TeamAddress.fromViewerLink(url) else {
                notice = "맥 합주 화면의 QR 주소만 연결할 수 있습니다."
                teamURL = nil
                return
            }
            TeamSessionStore.save(parsed)
            teamURL = parsed
            notice = ""
        }
    }

    private func launchedAddress() -> String? {
        if let env = ProcessInfo.processInfo.environment["SCOREFORGE_TEAM_URL"], !env.isEmpty {
            return env
        }
        let args = CommandLine.arguments
        if let index = args.firstIndex(of: "--team-url"), args.indices.contains(index + 1) {
            return args[index + 1]
        }
        return nil
    }
}

enum ViewerColor {
    static let background = Color(red: 11 / 255, green: 13 / 255, blue: 16 / 255)
    static let card = Color(red: 28 / 255, green: 34 / 255, blue: 42 / 255)
    static let accent = Color(red: 232 / 255, green: 184 / 255, blue: 74 / 255)
    static let text = Color.white
    static let hint = Color(white: 0.78)
}
