# Copyright (c) 2026 anyplan75. All rights reserved.
# 분석 서버를 파이썬 없이 실행되는 폴더로 묶습니다. 학습 모델 가중치는 넣지 않습니다.

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
BACKEND = ROOT / "backend"

datas = []
binaries = []
hiddenimports = collect_submodules("app")

for package in (
    "torch",
    "demucs",
    "madmom",
    "librosa",
    "basic_pitch",
    "onnxruntime",
    "soundfile",
    "scipy",
    "sklearn",
    "numba",
    "llvmlite",
    "music21",
    "pretty_midi",
    "mido",
    "tinysoundfont",
    "huggingface_hub",
    "uvicorn",
    "fastapi",
    "starlette",
    "cryptography",
    "python_stretch",
):
    try:
        collected = collect_all(package)
    except Exception:
        continue
    datas += collected[0]
    binaries += collected[1]
    hiddenimports += collected[2]

# 첫 실행 때 받을 모델과 비밀 파일은 묶음에서 뺍니다.
blocked = (
    ".safetensors",
    ".th",
    "nmp.onnx",
    "nmp.tflite",
    "saved_model.pb",
    ".mlmodel",
    ".env",
    ".pem",
    ".key",
    "private.key",
)


def allowed(item):
    source = str(item[0]).replace("\\", "/")
    name = Path(source).name
    if any(name.endswith(suffix) or suffix in source for suffix in blocked):
        return False
    if "/backend/models/" in source or "/비밀파일/" in source or "/tools/keygen" in source:
        return False
    return True


datas = [item for item in datas if allowed(item)]
binaries = [item for item in binaries if allowed(item)]

a = Analysis(
    [str(BACKEND / "app" / "desktop.py")],
    pathex=[str(BACKEND)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="scoreforge-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="scoreforge-backend",
)
