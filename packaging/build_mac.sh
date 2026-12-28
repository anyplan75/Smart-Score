#!/bin/zsh
# 맥 Apple Silicon용 ScoreForge AI.dmg를 만듭니다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

"$ROOT/backend/.venv/bin/python" "$ROOT/packaging/build_backend.py"

cd "$ROOT/frontend"
SCOREFORGE_STATIC=1 NEXT_PUBLIC_SCOREFORGE_SAME_ORIGIN=1 npm run build

cd "$ROOT/desktop"
if [ ! -d node_modules ]; then
  npm install
fi
npx electron-builder --mac dmg --arm64

mkdir -p "$ROOT/EXE/맥"
cp "$ROOT/release/ScoreForge_AI.dmg" "$ROOT/EXE/맥/ScoreForge-맥-0.1.0-arm64.dmg"

"$ROOT/backend/.venv/bin/python" "$ROOT/packaging/check_bundle.py" "$ROOT/release/mac-arm64/ScoreForge AI.app"
echo "설치 파일: $ROOT/EXE/맥/ScoreForge-맥-0.1.0-arm64.dmg"
echo "원본 이름: $ROOT/release/ScoreForge_AI.dmg"
