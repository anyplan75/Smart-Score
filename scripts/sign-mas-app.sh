#!/bin/zsh
# 이미 만들어진 ScoreForge Mac.app 을 Mac App Store 인증서로 서명합니다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${1:-$ROOT/release/mas-arm64/ScoreForge Mac.app}"
PROFILE="$ROOT/build/mas/ScoreForge_Mac_App_Store.provisionprofile"
APP_ENT="$ROOT/desktop/entitlements/mas.plist"
CHILD_ENT="$ROOT/desktop/entitlements/mas.inherit.plist"
IDENTITY="3rd Party Mac Developer Application: JUN CHO (ZJYZ656BL8)"

if [[ ! -d "$APP" ]]; then
  echo "맥 앱 묶음이 없습니다." >&2
  exit 1
fi
if [[ ! -f "$PROFILE" ]]; then
  echo "맥 App Store 프로파일이 없습니다." >&2
  exit 1
fi

BUILD_VERSION="${MAS_BUILD_VERSION:-3}"
/usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 1.0' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion ${BUILD_VERSION}" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Delete :ElectronTeamID' "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c 'Add :ElectronTeamID string ZJYZ656BL8' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Delete :ITSAppUsesNonExemptEncryption' "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c 'Add :ITSAppUsesNonExemptEncryption bool false' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Delete :NSLocalNetworkUsageDescription' "$APP/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c 'Add :NSLocalNetworkUsageDescription string 같은 와이파이의 팀원 기기에 악보 화면을 보여 주기 위해 로컬 네트워크를 사용합니다.' "$APP/Contents/Info.plist"

cp "$PROFILE" "$APP/Contents/embedded.provisionprofile"

python3 - "$APP" "$IDENTITY" "$CHILD_ENT" <<'PY'
import os, subprocess, sys
from pathlib import Path

app = Path(sys.argv[1])
identity = sys.argv[2]
entitlements = sys.argv[3]
def is_macho(path: Path) -> bool:
    try:
        out = subprocess.check_output(["file", "-b", str(path)], stderr=subprocess.DEVNULL).decode("utf-8", "replace")
    except subprocess.CalledProcessError:
        return False
    return "Mach-O" in out

files = []
for dirpath, dirnames, filenames in os.walk(app):
    for name in filenames:
        path = Path(dirpath) / name
        if path.is_symlink() or not path.is_file():
            continue
        if is_macho(path):
            files.append(path)

files.sort(key=lambda p: len(str(p)), reverse=True)
for path in files:
    subprocess.check_call([
        "codesign", "--force", "--timestamp", "--options", "runtime",
        "--entitlements", entitlements, "--sign", identity, str(path),
    ])
print(f"앱 내부 서명 파일 수: {len(files)}")
PY

# 도우미 앱을 먼저 서명한 뒤 바깥 앱을 서명합니다.
for helper in "$APP"/Contents/Frameworks/*.app; do
  [[ -d "$helper" ]] || continue
  codesign --force --timestamp --options runtime --entitlements "$CHILD_ENT" --sign "$IDENTITY" "$helper"
done

codesign --force --timestamp --options runtime --entitlements "$APP_ENT" --sign "$IDENTITY" "$APP"
codesign --verify --deep --strict "$APP"
echo "맥 앱 서명 확인됨"
