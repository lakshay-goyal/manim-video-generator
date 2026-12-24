"""Joins scene videos, lays narration at measured beat times, writes captions."""

from __future__ import annotations

import re
import subprocess
import textwrap
from dataclasses import dataclass
from pathlib import Path

import av
import imageio_ffmpeg
import numpy as np
import soundfile as sf

from .tts import SAMPLE_RATE

# Same speech level in every video, at the loudness common for online video.
LOUDNESS = "aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11"


@dataclass
class Clip:
    """One finished scene: its video plus (start_in_scene, narration, audio) per beat."""

    video: Path
    beats: list[tuple[float, str, np.ndarray]]


def video_duration(path: Path) -> float:
    with av.open(str(path)) as c:
        return float(c.duration / av.time_base)


def _run(*args: str) -> None:
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", *args]
    done = subprocess.run(cmd, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"ffmpeg failed: {done.stderr[-1500:]}")


def _stamp(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _split(text: str, width: int) -> list[str]:
    """Wrap into as few pieces as needed, of similar length: no single word left over at the end."""
    pieces = textwrap.wrap(text, width)
    for narrower in range(width - 1, 0, -1):
        tighter = textwrap.wrap(text, narrower)
        if len(tighter) > len(pieces):
            break
        pieces = tighter
    return pieces


def _captions(cues: list[tuple[float, float, str]]) -> str:
    """Split each narration into short cues, timed by their share of the characters."""
    out: list[str] = []
    for start, length, text in cues:
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        parts = [p for s in sentences for p in _split(s, 80)]
        total = sum(map(len, parts)) or 1
        t = start
        for part in parts:
            end = t + length * len(part) / total
            out.append(
                f"{len(out) + 1}\n{_stamp(t)} --> {_stamp(end)}\n"
                + "\n".join(_split(part, 42)) + "\n"
            )
            t = end
    return "\n".join(out)


def compose(clips: list[Clip], out_dir: Path) -> tuple[Path, Path]:
    """Return (final.mp4, captions.srt)."""
    out_dir = out_dir.resolve()
    listing = out_dir / "concat.txt"
    listing.write_text(
        "".join("file '{}'\n".format(str(c.video.resolve()).replace("'", r"'\''")) for c in clips)
    )
    silent = out_dir / "silent.mp4"
    _run("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(silent))

    # One continuous track placed from measured video lengths, so drift cannot build up.
    lengths = [video_duration(c.video) for c in clips]
    track = np.zeros(int((sum(lengths) + 0.5) * SAMPLE_RATE), dtype=np.float32)
    cues: list[tuple[float, float, str]] = []
    offset = 0.0
    for clip, length in zip(clips, lengths):
        for start, text, audio in clip.beats:
            at = int((offset + start) * SAMPLE_RATE)
            piece = audio[: max(0, len(track) - at)]
            track[at : at + len(piece)] += piece
            cues.append((offset + start, len(audio) / SAMPLE_RATE, text))
        offset += length
    peak = float(np.abs(track).max())
    if peak > 0:
        track *= 0.89 / peak
    wav = out_dir / "narration.wav"
    sf.write(wav, track, SAMPLE_RATE)

    srt = out_dir / "captions.srt"
    srt.write_text(_captions(cues), encoding="utf-8")
    final = out_dir / "final.mp4"
    _run(
        "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-af", LOUDNESS,
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-t", f"{sum(lengths):.3f}", "-movflags", "+faststart",
        str(final),
    )
    for tmp in (silent, listing, wav):
        tmp.unlink()
    return final, srt
