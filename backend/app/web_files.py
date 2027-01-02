# Copyright (c) 2026 anyplan75. All rights reserved.
"""설치 파일에서 웹 화면 파일을 같은 서버로 보여 줍니다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

# 맥 앱 샌드박스는 시스템 mime.types를 읽지 못합니다. 화면 파일 종류는 여기서만 정합니다.
_WEB_TYPES = {
    ".css": "text/css",
    ".eot": "application/vnd.ms-fontobject",
    ".html": "text/html",
    ".ico": "image/x-icon",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".js": "text/javascript",
    ".json": "application/json",
    ".map": "application/json",
    ".mjs": "text/javascript",
    ".otf": "font/otf",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
    ".txt": "text/plain",
    ".wasm": "application/wasm",
    ".webmanifest": "application/manifest+json",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}


def attach_web(app: FastAPI, web_dir: Path) -> None:
    root = web_dir.resolve()

    @app.get("/{path:path}")
    def show(path: str) -> FileResponse:
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404, "찾을 수 없습니다.")
        target = _resolve(root, path)
        if target is None:
            raise HTTPException(404, "찾을 수 없습니다.")
        return FileResponse(target, media_type=_media_type(target))


def _media_type(path: Path) -> str:
    return _WEB_TYPES.get(path.suffix.lower(), "application/octet-stream")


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
