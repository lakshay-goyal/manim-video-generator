"""Copies a finished job folder of the tutor into the store."""

from __future__ import annotations

import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import av
from PIL import Image

from tutor.compose import video_duration

from .storage import Store

THUMBNAIL_WIDTH = 640
CONTENT_TYPES = {
    "mp4": "video/mp4", "vtt": "text/vtt; charset=utf-8", "jpg": "image/jpeg",
    "json": "application/json", "txt": "text/plain; charset=utf-8",
    "py": "text/plain; charset=utf-8",
}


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


def publish(store: Store, video_id: str, job: Path, log: list[str]) -> float:
    """Upload what is worth keeping of a finished job. Returns the seconds of video."""
    video = job / "final.mp4"
    small = {
        "captions.vtt": to_vtt((job / "captions.srt").read_text("utf-8")).encode(),
        "thumbnail.jpg": thumbnail(video),
        "plan.json": (job / "plan.json").read_bytes(),
        "log.txt": "\n".join(log).encode(),
    }
    for code in (job / "scenes").glob("[0-9]*/final/scene.py"):
        small[f"scenes/{code.parent.parent.name}.py"] = code.read_bytes()

    root = f"videos/{video_id}"
    with ThreadPoolExecutor(8) as pool:
        uploads = [
            pool.submit(store.put_file, f"{root}/final.mp4", video, CONTENT_TYPES["mp4"]),
            *(
                pool.submit(
                    store.put, f"{root}/{name}", data, CONTENT_TYPES[name.rpartition(".")[2]]
                )
                for name, data in small.items()
            ),
        ]
    for upload in uploads:
        upload.result()
    return video_duration(video)
