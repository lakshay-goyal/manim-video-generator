"""Command line: python cli.py "How do vaccines work?" --minutes 2"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from tutor import pipeline, tts
from tutor.config import QUALITIES


def main() -> int:
    p = argparse.ArgumentParser(description="Make an animated tutor video from a prompt.")
    p.add_argument("topic", nargs="?")
    p.add_argument("--repair", type=Path, metavar="FOLDER",
                   help="re-check a finished video in outputs/ and redo only its weak scenes")
    p.add_argument("--minutes", type=float, default=2.0)
    p.add_argument("--level", default="curious beginner")
    p.add_argument("--quality", choices=list(QUALITIES), default="720p")
    p.add_argument("--voice", choices=list(tts.VOICES.values()), default="af_heart")
    a = p.parse_args()
    if not a.topic and not a.repair:
        p.error("give a topic, or --repair FOLDER")
    request = pipeline.Repair(a.repair) if a.repair else pipeline.Request(
        a.topic, a.level, a.minutes, a.quality, a.voice)
    progress = asyncio.run(pipeline.run(request, log=lambda m: print(m, flush=True)))
    if progress.error:
        return 1
    u = progress.usage
    print(f"\n{progress.video}\n{progress.finished - progress.started:.0f}s, "
          f"tokens: {u.input} in, {u.cached} cached, {u.output} out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
