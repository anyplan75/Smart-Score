# 윈도우에서 설치 파일을 만들 때 씁니다. 이 맥에서는 실행하지 않았습니다.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

& "$Root\backend\.venv\Scripts\python.exe" "$Root\packaging\build_backend.py"
Set-Location "$Root\frontend"
$env:SCOREFORGE_STATIC = "1"
$env:NEXT_PUBLIC_SCOREFORGE_SAME_ORIGIN = "1"
npm run build
Set-Location "$Root\desktop"
if (-not (Test-Path node_modules)) { npm install }
npx electron-builder --win dir --x64
# Inno Setup이 설치되어 있으면 Setup.exe를 만듭니다.
$Inno = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (Test-Path $Inno) {
  & $Inno "$Root\packaging\windows\ScoreForge_AI.iss"
} else {
  Write-Host "Inno Setup이 없어 ScoreForge_AI_Setup.exe는 만들지 않았습니다."
}
