# Copyright (c) 2026 anyplan75. All rights reserved.
"""가속 장치 자동 감지와 CPU 자동 전환."""

from __future__ import annotations

import gc
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import torch

logger = logging.getLogger("scoreforge.device")

Result = TypeVar("Result")

DEVICE_NAMES = {"cuda": "CUDA", "mps": "MPS", "cpu": "CPU"}


@dataclass(frozen=True)
class DeviceRun[Result]:
    result: Result
    device: str
    fallback_reason: str | None


def _is_available(device: str) -> bool:
    if device == "cuda":
        return torch.cuda.is_available()
    if device == "mps":
        return torch.backends.mps.is_available()
    return True


def select_device(requested: str = "auto") -> str:
    """Windows는 CUDA, macOS는 MPS를 먼저 고르고 둘 다 없으면 CPU를 고릅니다."""
    if requested == "auto":
        return next(device for device in ("cuda", "mps", "cpu") if _is_available(device))
    if not _is_available(requested):
        logger.warning("%s를 쓸 수 없어 CPU로 바꿉니다.", DEVICE_NAMES[requested])
        return "cpu"
    return requested


def _release_memory(device: str) -> None:
    gc.collect()
    if device == "cuda":
        torch.cuda.empty_cache()
    elif device == "mps":
        torch.mps.empty_cache()


def run_with_fallback[Result](
    task: Callable[[str], Result],
    requested: str = "auto",
    on_device: Callable[[str, str | None], None] = lambda device, reason: None,
) -> DeviceRun[Result]:
    """고른 장치로 실행하고, 장치 오류(메모리 부족, 미지원 연산 등)가 나면 CPU로 다시 실행합니다."""
    device = select_device(requested)
    reason = None
    if requested not in ("auto", device):
        reason = f"{DEVICE_NAMES[requested]}를 쓸 수 없음"

    if device != "cpu":
        on_device(device, reason)
        try:
            return DeviceRun(task(device), device, reason)
        except Exception as error:  # noqa: BLE001
            # 장치마다 오류 종류가 달라(MPS는 TypeError도 냄) 모두 전환합니다.
            # 코드 자체의 문제라면 CPU에서도 똑같이 실패해 드러납니다.
            logger.warning("%s 실행에 실패해 CPU로 바꿉니다: %s", DEVICE_NAMES[device], error)
            reason = f"{DEVICE_NAMES[device]} 실행 실패"
        # 실패한 텐서를 붙잡고 있는 예외가 사라진 뒤에 비워야 메모리가 실제로 반납됩니다.
        _release_memory(device)

    on_device("cpu", reason)
    return DeviceRun(task("cpu"), "cpu", reason)
