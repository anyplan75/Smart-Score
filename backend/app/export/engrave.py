# Copyright (c) 2026 anyplan75. All rights reserved.
"""MusicXML을 MuseScore로 조판해 인쇄용 PDF로 만듭니다."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("scoreforge.export")

_COMMAND_NAMES = ("mscore", "MuseScore4", "musescore4", "musescore", "mscore4portable")
_INSTALL_PLACES = (
    Path("/Applications/MuseScore 4.app/Contents/MacOS/mscore"),
    Path("C:/Program Files/MuseScore 4/bin/MuseScore4.exe"),
)
_TIMEOUT_SEC = 300

# 오선 한 칸의 너비(mm). 악기가 많은 총보는 한 쪽에 더 많이 들어가게 줄입니다.
_WIDE_STAFF, _NARROW_STAFF = 1.75, 1.2
_CROWDED_STAVES = 5

# MuseScore는 MusicXML의 벤딩을 읽지 않습니다. 벤딩을 손가락 번호로 바꿔 넘긴 뒤,
# MuseScore 파일 안에서 벤딩 기호로 되돌립니다.
_BEND_MARK = "bend:"
# MuseScore의 벤딩 그림: 시간은 음 길이를 60으로, 높이는 온음을 100으로 봅니다.
_BEND_UP = ((0, 0), (15, 1), (60, 1))
_BEND_AND_RELEASE = ((0, 0), (10, 1), (20, 1), (30, 0), (60, 0))
_BEND_PER_SEMITONE = 50


class EngravingFailed(Exception):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


@dataclass(frozen=True)
class PrintJob:
    source: Path
    pdf: Path


def find_musescore() -> Path | None:
    chosen = os.environ.get("SCOREFORGE_MUSESCORE")
    if chosen:
        return Path(chosen) if Path(chosen).is_file() else None
    for name in _COMMAND_NAMES:
        if found := shutil.which(name):
            return Path(found)
    return next((path for path in _INSTALL_PLACES if path.is_file()), None)


def engrave_pdfs(jobs: Sequence[PrintJob], work_dir: Path) -> None:
    """PDF를 만듭니다. 만들지 못한 PDF는 파일이 없는 것으로 구분합니다."""
    program = find_musescore()
    if program is None:
        raise EngravingFailed(
            "PDF를 만들려면 MuseScore 4를 설치해 주세요. 설치 파일에는 MuseScore가 들어 있지 않습니다."
        )
    marked, sheets = [], []
    for number, job in enumerate(jobs):
        source = work_dir / f"{number}.musicxml"
        _mark_bends(job.source, source)
        marked.append((source, work_dir / f"{number}.mscx"))
        sheets.append((work_dir / f"{number}.mscx", work_dir / f"{number}.pdf"))
    _convert(program, marked, work_dir)
    ready = [(sheet, pdf) for sheet, pdf in sheets if sheet.is_file()]
    if not ready:
        raise EngravingFailed("MuseScore가 악보를 읽지 못함")
    for sheet, _ in ready:
        _finish_sheet(sheet)
    _convert(program, ready, work_dir)
    for (_, pdf), job in zip(sheets, jobs, strict=True):
        if pdf.is_file():
            job.pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(pdf, job.pdf)


def _convert(program: Path, pairs: list[tuple[Path, Path]], work_dir: Path) -> None:
    job_file = work_dir / "job.json"
    job_file.write_text(
        json.dumps([{"in": str(source), "out": str(target)} for source, target in pairs]),
        encoding="utf-8",
    )
    try:
        result = subprocess.run(
            [str(program), "-j", str(job_file)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=_TIMEOUT_SEC,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise EngravingFailed("MuseScore가 응답하지 않음") from None
    except OSError as error:
        raise EngravingFailed("MuseScore를 실행하지 못함") from error
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace")[-500:]
        logger.warning("MuseScore 종료 코드 %d: %s", result.returncode, message)


def _mark_bends(source: Path, target: Path) -> None:
    tree = ET.parse(source)
    for technical in tree.iter("technical"):
        bend = technical.find("bend")
        if bend is None:
            continue
        released = bend.find("release") is not None
        mark = ET.Element("fingering")
        mark.text = f"{_BEND_MARK}{bend.findtext('bend-alter')}:{int(released)}"
        technical.remove(bend)
        technical.append(mark)
    tree.write(target, encoding="utf-8", xml_declaration=True)


def _finish_sheet(path: Path) -> None:
    tree = ET.parse(path)
    for note in tree.iter("Note"):
        for mark in note.findall("Fingering"):
            text = mark.findtext("text") or ""
            if text.startswith(_BEND_MARK):
                note.remove(mark)
                note.append(_bend(text))
    score = tree.getroot().find("Score")
    assert score is not None
    style = score.find("Style")
    if style is None:
        style = ET.Element("Style")
        score.insert(0, style)
    crowded = len(score.findall("Part/Staff")) > _CROWDED_STAVES
    for tag in ("spatium", "Spatium"):
        for item in style.findall(tag):
            style.remove(item)
    ET.SubElement(style, "spatium").text = str(_NARROW_STAFF if crowded else _WIDE_STAFF)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _bend(mark: str) -> ET.Element:
    semitones, released = mark.removeprefix(_BEND_MARK).split(":")
    height = round(float(semitones) * _BEND_PER_SEMITONE)
    bend = ET.Element("Bend")
    for time, level in _BEND_AND_RELEASE if released == "1" else _BEND_UP:
        ET.SubElement(bend, "point", time=str(time), pitch=str(level * height), vibrato="0")
    return bend
