# Copyright (c) 2026 anyplan75. All rights reserved.
"""처리 모드 고르기와 라이선스 목록."""

from pathlib import Path

from test_server import running

from app.runtime import Hardware, RuntimeStore, recommend, resolve


def test_gpu와_메모리와_코어가_넉넉하면_고속_정밀을_고른다() -> None:
    rich = Hardware("mps", 8, 16 * 1024**3)
    assert recommend(rich) == "precision"
    assert recommend(Hardware(None, 8, 32 * 1024**3)) == "compat"
    assert recommend(Hardware("mps", 8, 8 * 1024**3)) == "compat"
    assert recommend(Hardware("cuda", 2, 32 * 1024**3)) == "compat"
    assert resolve("compat", rich) == "compat"
    assert resolve("auto", rich) == "precision"


def test_고른_모드는_파일에_남는다(tmp_path: Path) -> None:
    store = RuntimeStore(tmp_path)
    assert store.load() == "auto"
    store.save("compat")
    assert store.load() == "compat"


def test_라이선스와_모드를_화면이_읽는다(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        licenses = client.get("/api/licenses").json()
        assert "비영리" in licenses["notice"]
        names = {item["name"]: item["license"] for item in licenses["items"]}
        assert names["madmom 분석 모델"] == "CC BY-NC-SA 4.0"
        assert names["Demucs htdemucs_6s 모델"] == "모름"
        assert names["MS Basic 악기 소리"] == "모름"
        saved = client.put("/api/runtime", json={"choice": "compat"})
        assert saved.status_code == 200
        assert saved.json()["mode"] == "compat"
        assert saved.json()["device"] == "cpu"
        bad = client.put("/api/runtime", json={"choice": "fast"})
        assert bad.status_code == 422
