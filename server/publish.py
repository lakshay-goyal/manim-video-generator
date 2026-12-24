"""Copies what is worth keeping of a finished job folder of the tutor into the database."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import av
from PIL import Image

from tutor.compose import video_duration
from tutor.models import VideoPlan

from .database import Database

THUMBNAIL_WIDTH = 640


def to_vtt(srt: str) -> str:
    """Browsers only read WebVTT, which differs in its header, decimal points and escapes."""
    lines = []
    for line in srt.replace("\r\n", "\n").strip().split("\n"):
        if re.match(r"\d+:\d\d:\d\d,\d{3} --> ", line):
            line = line.replace(",", ".")
        else:
            line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append(line)
    return "WEBVTT\n\n" + "\n".join(lines) + "\n"


def thumbnail(video: Path) -> bytes:
    """A JPEG of the busiest of a few moments, since scenes begin and end nearly empty."""
    best = b""
    with av.open(str(video)) as c:
        stream = c.streams.video[0]
        for share in (0.2, 0.35, 0.5, 0.65, 0.8):
            c.seek(int(c.duration * share))  # to the keyframe before it
            frame = next(c.decode(stream), None)
            if frame is None:
                continue
            image = frame.to_image()
            height = round(image.height * THUMBNAIL_WIDTH / image.width)
            out = io.BytesIO()
            image.resize((THUMBNAIL_WIDTH, height), Image.Resampling.LANCZOS).save(
                out, "JPEG", quality=85
            )
            # The more there is to see, the larger the JPEG.
            best = max(best, out.getvalue(), key=len)
    if not best:
        raise RuntimeError(f"no frame could be read from {video}")
    return best


def scene_starts(job: Path) -> list[float] | None:
    """When each scene really starts in the finished video, or None if a report is missing."""
    starts, t = [], 0.0
    for folder in sorted((job / "scenes").glob("[0-9]*")):
        try:
            length = json.loads((folder / "final" / "report.json").read_text())["duration"]
        except (OSError, ValueError, KeyError):
            return None
        starts.append(t)
        t += length
    return starts or None


def publish(database: Database, video_id: str, job: Path, log: list[str]) -> float:
    """Store what a finished job can be rendered from again. Returns the seconds of video."""
    plan = VideoPlan.model_validate_json((job / "plan.json").read_text("utf-8"))
    code = [
        (job / "scenes" / f"{n:02d}" / "final" / "scene.py").read_text("utf-8")
        for n in range(1, len(plan.scenes) + 1)
    ]
    video = job / "final.mp4"
    database.save_source(video_id, plan, code, "\n".join(log), thumbnail(video))
    return video_duration(video)
