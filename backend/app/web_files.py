# Copyright (c) 2026 anyplan75. All rights reserved.
"""설치 파일에서 웹 화면 파일을 같은 서버로 보여 줍니다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def attach_web(app: FastAPI, web_dir: Path) -> None:
    root = web_dir.resolve()

    @app.get("/{path:path}")
    def show(path: str) -> FileResponse:
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404, "찾을 수 없습니다.")
        target = _resolve(root, path)
        if target is None:
            raise HTTPException(404, "찾을 수 없습니다.")
        return FileResponse(target)


def _resolve(root: Path, path: str) -> Path | None:
    relative = path.strip("/")
    candidates = []
    if relative == "":
        candidates.append(root / "index.html")
    else:
        candidates.extend(
            (
                root / relative,
                root / f"{relative}.html",
                root / relative / "index.html",
            )
        )
    for candidate in candidates:
        resolved = candidate.resolve()
        if root not in resolved.parents and resolved != root:
            continue
        if resolved.is_file():
            return resolved
    return None
