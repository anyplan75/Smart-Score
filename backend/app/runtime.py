# Copyright (c) 2026 anyplan75. All rights reserved.
"""이 컴퓨터의 장치와 처리 모드.

고속 정밀 모드는 GPU를 쓰고, 일반 호환 모드는 CPU와 메모리 분할을 씁니다.
고른 값은 곡 자료가 아니라 이 컴퓨터의 data/runtime.json에 둡니다.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

logger = logging.getLogger("scoreforge.runtime")

Choice = Literal["auto", "precision", "compat"]
Mode = Literal["precision", "compat"]

CHOICES: tuple[Choice, ...] = ("auto", "precision", "compat")
MODE_NAMES = {"precision": "고속 정밀", "compat": "일반 호환"}

# 고속 정밀 모드를 자동으로 고르는 기준. 이보다 작으면 일반 호환 모드입니다.
MIN_RAM_BYTES = 16 * 1024**3
MIN_CORES = 4

# 일반 호환 모드에서 쓰는 값
COMPAT_THREADS = 2
COMPAT_SEGMENT_SEC = 4
COMPAT_PITCH_SEC = 20.0
COMPAT_PITCH_OVERLAP_SEC = 1.0


@dataclass(frozen=True)
class Hardware:
    gpu: str | None
    cores: int
    ram_bytes: int


def probe() -> Hardware:
    """CUDA, MPS, CPU 코어 수, 메모리를 봅니다. torch가 없으면 GPU는 없는 것으로 봅니다."""
    gpu = None
    try:
        import torch

        if torch.cuda.is_available():
            gpu = "cuda"
        elif torch.backends.mps.is_available():
            gpu = "mps"
    except Exception:  # noqa: BLE001
        logger.warning("가속 장치를 확인하지 못했습니다.")
    cores = os.cpu_count() or 1
    return Hardware(gpu, cores, _ram_bytes())


def recommend(hardware: Hardware) -> Mode:
    """GPU가 있고 메모리 16GB 이상, 코어 4개 이상이면 고속 정밀 모드입니다."""
    if hardware.gpu and hardware.ram_bytes >= MIN_RAM_BYTES and hardware.cores >= MIN_CORES:
        return "precision"
    return "compat"


def resolve(choice: Choice, hardware: Hardware) -> Mode:
    if choice == "auto":
        return recommend(hardware)
    return choice


class RuntimeStore:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "runtime.json"

    def load(self) -> Choice:
        try:
            raw = json.loads(self._path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return "auto"
        choice = raw.get("choice") if isinstance(raw, dict) else None
        return choice if choice in CHOICES else "auto"

    def save(self, choice: Choice) -> None:
        if choice not in CHOICES:
            raise ValueError("처리 모드는 자동, 고속 정밀, 일반 호환 중 하나여야 합니다.")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"choice": choice}, ensure_ascii=False), "utf-8")
        os.replace(temporary, self._path)


def apply_thread_limit(mode: Mode) -> None:
    """일반 호환 모드에서는 계산 스레드를 줄입니다. 무거운 라이브러리를 불러오기 전에 부릅니다."""
    if mode != "compat":
        return
    threads = str(COMPAT_THREADS)
    for name in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[name] = threads


def _ram_bytes() -> int:
    if sys.platform == "win32":
        return _windows_ram()
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return 0


def _windows_ram() -> int:
    import ctypes

    class Memory(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total", ctypes.c_ulonglong),
            ("avail", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("avail_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("avail_virtual", ctypes.c_ulonglong),
            ("avail_extended", ctypes.c_ulonglong),
        ]

    status = Memory()
    status.length = ctypes.sizeof(Memory)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 0
    return int(status.total)
