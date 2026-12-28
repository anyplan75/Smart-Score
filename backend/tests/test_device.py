# Copyright (c) 2026 anyplan75. All rights reserved.
"""가속 장치 선택과 CPU 자동 전환 시험."""

from __future__ import annotations

import pytest
import torch

from app import device


def set_available(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    monkeypatch.setattr(device, "_is_available", lambda name: name == "cpu" or name in names)


@pytest.mark.parametrize(
    ("available", "requested", "expected"),
    [
        (("cuda",), "auto", "cuda"),
        (("mps",), "auto", "mps"),
        ((), "auto", "cpu"),
        (("mps",), "cpu", "cpu"),
        (("mps",), "cuda", "cpu"),
    ],
)
def test_select_device(
    monkeypatch: pytest.MonkeyPatch, available: tuple[str, ...], requested: str, expected: str
) -> None:
    set_available(monkeypatch, *available)
    assert device.select_device(requested) == expected


@pytest.mark.parametrize(
    "error", [torch.OutOfMemoryError("메모리 부족"), NotImplementedError("미지원 연산")]
)
def test_accelerator_failure_switches_to_cpu(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    set_available(monkeypatch, "mps")
    monkeypatch.setattr(device, "_release_memory", lambda name: None)
    seen: list[tuple[str, str | None]] = []

    def task(name: str) -> str:
        if name != "cpu":
            raise error
        return "성공"

    outcome = device.run_with_fallback(task, "auto", lambda name, why: seen.append((name, why)))
    assert (outcome.result, outcome.device) == ("성공", "cpu")
    assert outcome.fallback_reason == "MPS 실행 실패"
    assert seen == [("mps", None), ("cpu", "MPS 실행 실패")]


def test_cpu_failure_is_not_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    set_available(monkeypatch)

    def task(name: str) -> None:
        raise RuntimeError("CPU 오류")

    with pytest.raises(RuntimeError, match="CPU 오류"):
        device.run_with_fallback(task)


@pytest.mark.skipif(not torch.backends.mps.is_available(), reason="MPS가 없는 컴퓨터")
def test_real_mps_error_switches_to_cpu() -> None:
    def task(name: str) -> float:
        # MPS는 float64를 지원하지 않아 실제 장치 오류가 납니다.
        return float(torch.ones(4).to(name).to(torch.float64).sum())

    outcome = device.run_with_fallback(task)
    assert (outcome.result, outcome.device) == (4.0, "cpu")
