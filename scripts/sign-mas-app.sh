#!/bin/zsh
# 이미 만들어진 ScoreForge Mac.app 을 Mac App Store 인증서로 서명합니다.
# Electron 리소스(.pak, .nib, icudtl.dat)까지 프로파일 인증서로 다시 서명합니다.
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

BUILD_VERSION="${MAS_BUILD_VERSION:-6}"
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
skip_names = {
    "embedded.provisionprofile",
    "CodeResources",
    "PkgInfo",
    "Info.plist",
}
bundle_suffixes = (".app", ".framework", ".xpc", ".appex", ".bundle", ".plugin", ".nib")
required_names = {"icudtl.dat", "MainMenu.nib"}
required_suffixes = (".pak", ".nib")

def run_codesign_info(path: Path) -> str:
    try:
        return subprocess.check_output(
            ["codesign", "-dv", "--verbose=2", str(path)],
            stderr=subprocess.STDOUT,
        ).decode("utf-8", "replace")
    except subprocess.CalledProcessError as exc:
        return (exc.output or b"").decode("utf-8", "replace")

def is_macho(path: Path) -> bool:
    try:
        out = subprocess.check_output(["file", "-b", str(path)], stderr=subprocess.DEVNULL).decode("utf-8", "replace")
    except subprocess.CalledProcessError:
        return False
    return "Mach-O" in out

def is_signed(path: Path) -> bool:
    text = run_codesign_info(path)
    return "Authority=" in text or "Signature=" in text

def needs_sign(path: Path) -> bool:
    name = path.name
    lower = name.lower()
    if name in skip_names:
        return False
    if path.is_symlink():
        return False
    if path.is_dir():
        return lower.endswith(bundle_suffixes)
    if not path.is_file():
        return False
    if name in required_names or lower.endswith(required_suffixes):
        return True
    if is_macho(path):
        return True
    return is_signed(path)

files = []
bundles = []
for dirpath, dirnames, filenames in os.walk(app):
    current = Path(dirpath)
    if current != app and current.name.lower().endswith(bundle_suffixes):
        bundles.append(current)
    for name in dirnames:
        child = current / name
        if child != app and name.lower().endswith(bundle_suffixes):
            bundles.append(child)
    for name in filenames:
        path = current / name
        if needs_sign(path):
            files.append(path)

# 같은 경로가 두 번 들어가지 않게 합니다.
files = sorted(set(files), key=lambda p: len(str(p)), reverse=True)
bundles = sorted(set(bundles), key=lambda p: len(str(p)), reverse=True)

def sign_file(path: Path) -> None:
    cmd = [
        "codesign", "--force", "--timestamp", "--options", "runtime",
        "--sign", identity, str(path),
    ]
    if path.is_file() and is_macho(path):
        cmd = [
            "codesign", "--force", "--timestamp", "--options", "runtime",
            "--entitlements", entitlements, "--sign", identity, str(path),
        ]
    subprocess.check_call(cmd, stdout=subprocess.DEVNULL)

print(f"다시 서명할 파일 수: {len(files)}")
for path in files:
    sign_file(path)

print(f"다시 서명할 묶음 수: {len(bundles)}")
for path in bundles:
    cmd = [
        "codesign", "--force", "--timestamp", "--options", "runtime",
        "--sign", identity, str(path),
    ]
    if path.suffix.lower() in {".app", ".xpc", ".appex"}:
        cmd = [
            "codesign", "--force", "--timestamp", "--options", "runtime",
            "--entitlements", entitlements, "--sign", identity, str(path),
        ]
    subprocess.check_call(cmd, stdout=subprocess.DEVNULL)

required = []
for dirpath, dirnames, filenames in os.walk(app):
    for name in filenames:
        lower = name.lower()
        if name in required_names or lower.endswith(required_suffixes):
            required.append(Path(dirpath) / name)
    for name in dirnames:
        if name.lower().endswith(".nib"):
            required.append(Path(dirpath) / name)

missing = []
wrong = []
for path in required:
    text = run_codesign_info(path)
    if identity not in text:
        if "Authority=" not in text:
            missing.append(str(path.relative_to(app)))
        else:
            wrong.append(str(path.relative_to(app)))

if missing or wrong:
    if missing:
        print("서명되지 않은 필수 파일:", *missing[:12], sep="\n")
    if wrong:
        print("프로파일 인증서가 아닌 필수 파일:", *wrong[:12], sep="\n")
    sys.exit(1)

print(f"필수 리소스 서명 확인: {len(required)}개")
print(f"앱 내부 서명 파일 수: {len(files)}")
PY

# 도우미 앱을 먼저 서명한 뒤 바깥 앱을 서명합니다.
for helper in "$APP"/Contents/Frameworks/*.app; do
  [[ -d "$helper" ]] || continue
  codesign --force --timestamp --options runtime --entitlements "$CHILD_ENT" --sign "$IDENTITY" "$helper"
done

codesign --force --timestamp --options runtime --entitlements "$APP_ENT" --sign "$IDENTITY" "$APP"
codesign --verify --deep --strict "$APP"

python3 - "$APP" "$IDENTITY" <<'PY'
import os, subprocess, sys
from pathlib import Path

app = Path(sys.argv[1])
identity = sys.argv[2]
bad = []
checked = 0
for dirpath, dirnames, filenames in os.walk(app):
    for name in filenames:
        path = Path(dirpath) / name
        if path.is_symlink() or not path.is_file():
            continue
        lower = name.lower()
        if not (lower.endswith(".pak") or lower.endswith(".nib") or name in {"icudtl.dat", "MainMenu.nib"}):
            continue
        try:
            text = subprocess.check_output(
                ["codesign", "-dv", "--verbose=2", str(path)],
                stderr=subprocess.STDOUT,
            ).decode("utf-8", "replace")
        except subprocess.CalledProcessError as exc:
            text = (exc.output or b"").decode("utf-8", "replace")
        checked += 1
        if identity not in text:
            bad.append(str(path.relative_to(app)))
print(f"업로드 전 리소스 서명 검사: {checked}개")
if bad:
    print("프로파일 인증서로 서명되지 않은 파일:", *bad[:20], sep="\n")
    sys.exit(1)
print("Electron 리소스 서명이 프로파일 인증서와 같습니다.")
PY

echo "맥 앱 서명 확인됨"
