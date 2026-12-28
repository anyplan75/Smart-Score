// Copyright (c) 2026 anyplan75. All rights reserved.
import Foundation

/// 합주 QR 주소만 받습니다. 세션 값은 주소의 # 뒤에 있습니다.
enum TeamAddress {
    static func parse(_ raw: String) -> URL? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed), let scheme = url.scheme?.lowercased() else {
            return nil
        }
        guard scheme == "http" || scheme == "https" else { return nil }
        guard let host = url.host, isAllowedHost(host) else { return nil }
        let path = url.path.isEmpty ? "/" : url.path
        guard path == "/team" || path.hasPrefix("/team/") else { return nil }
        guard let token = url.fragment, !token.isEmpty else { return nil }
        return pageURL(url)
    }

    /// 팀원 화면은 `/team/` 에서 열립니다. QR 주소의 `/team` 도 여기로 맞춥니다.
    static func pageURL(_ url: URL) -> URL {
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return url }
        if parts.path == "/team" { parts.path = "/team/" }
        return parts.url ?? url
    }

    static func fromViewerLink(_ url: URL) -> URL? {
        guard url.scheme?.lowercased() == "scoreforge" else { return parse(url.absoluteString) }
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        guard let raw = items.first(where: { $0.name == "address" })?.value else { return nil }
        return parse(raw)
    }

    static func isAllowedHost(_ host: String) -> Bool {
        let name = host.lowercased()
        if name == "localhost" || name == "127.0.0.1" { return true }
        let parts = name.split(separator: ".").compactMap { Int($0) }
        guard parts.count == 4, parts.allSatisfy({ (0...255).contains($0) }) else { return false }
        if parts[0] == 10 { return true }
        if parts[0] == 192 && parts[1] == 168 { return true }
        if parts[0] == 172 && (16...31).contains(parts[1]) { return true }
        return false
    }
}
