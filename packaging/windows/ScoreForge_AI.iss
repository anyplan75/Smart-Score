; ScoreForge AI 윈도우 설치 파일. 이 맥에서는 컴파일하지 않습니다.
; Inno Setup 6에서 이 파일을 열고 컴파일하면 ScoreForge_AI_Setup.exe가 나옵니다.
; 먼저 윈도우에서 분석 서버와 Electron 앱을 만든 뒤, 아래 경로를 그 결과에 맞춥니다.

#define MyAppName "ScoreForge AI"
#define MyAppVersion "0.1.0"
#define MyAppExe "ScoreForge AI.exe"

[Setup]
AppId={{8F3C2A71-6B14-4E59-9C2D-1A7E5B0D4F21}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=..\..\release
OutputBaseFilename=ScoreForge_AI_Setup
Compression=lzma
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExe}
; 비밀 파일과 모델 가중치는 설치 원본에 없어야 합니다.
; private.key, keygen.py, .env, *.safetensors 는 넣지 않습니다.

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면 바로가기"; GroupDescription: "바로가기"; Flags: checkedonce

[Files]
; electron-builder가 윈도우에서 만든 폴더. 맥에서 만든 dmg와는 별개입니다.
Source: "..\..\release\win-unpacked\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "ScoreForge AI 실행"; Flags: nowait postinstall skipifsilent
