// Copyright (c) 2026 anyplan75. All rights reserved.
import Foundation
import Security

/// 마지막 합주 주소를 이 기기 키체인에만 둡니다. 세션이 닫히면 다시 연결되지 않습니다.
enum TeamSessionStore {
    private static let service = "com.anyplan75.scoreforge.viewer"
    private static let account = "team-address"

    static func save(_ url: URL) {
        let data = Data(url.absoluteString.utf8)
        SecItemDelete(query() as CFDictionary)
        var item = query()
        item[kSecValueData as String] = data
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(item as CFDictionary, nil)
    }

    static func load() -> URL? {
        var item = query()
        item[kSecReturnData as String] = true
        item[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        let status = SecItemCopyMatching(item as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data,
              let text = String(data: data, encoding: .utf8)
        else { return nil }
        return TeamAddress.parse(text)
    }

    static func clear() {
        SecItemDelete(query() as CFDictionary)
    }

    private static func query() -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }
}
