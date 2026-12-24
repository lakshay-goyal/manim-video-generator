"""Copies finished videos from outputs/ into the app: uv run python -m server.import_outputs

Safe to run again: a video that is already there is skipped. outputs/ is left as it is.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from tutor.config import OUTPUTS_DIR
from tutor.llm import AgentError
from tutor.models import VideoPlan
from tutor.pipeline import Request, _estimated_starts

from .database import Database, make_database
from .publish import publish, scene_starts
from .schemas import BeatView, Chat, Message, Options, SceneView, Video
from .storage import Store, make_store

NEEDED = ("final.mp4", "captions.srt", "meta.json", "plan.json")


def _id(kind: str, folder: Path) -> str:
    """The same id every time for the same folder."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"manim-tutor/{kind}/{folder.name}").hex


def _created(folder: Path) -> float:
    try:
        return time.mktime(time.strptime(folder.name[:15], "%Y%m%d-%H%M%S"))
    except ValueError:
        return (folder / "final.mp4").stat().st_mtime


def import_video(store: Store, database: Database, folder: Path) -> bool:
    """Returns False if it was already there."""
    chat_id, video_id = _id("chat", folder), _id("video", folder)
    if database.has(chat_id):
        return False
    saved = json.loads((folder / "meta.json").read_text())
    # Early videos saved only some of their settings; the rest had the defaults.
    meta = asdict(Request(topic=saved["title"])) | saved
    plan = VideoPlan.model_validate_json((folder / "plan.json").read_text())
    starts = scene_starts(folder)
    if starts is None or len(starts) != len(plan.scenes):
        starts = _estimated_starts(plan)
    created = _created(folder)
    finished = max(created, (folder / "final.mp4").stat().st_mtime)
    choices = {k: meta[k] for k in ("level", "quality", "voice")}

    duration = publish(store, video_id, folder, ["Imported from outputs/"])
    video = Video(
        id=video_id, status="done", topic=meta["topic"], minutes=meta["minutes"], **choices,
        stage="Finished", title=plan.title, objectives=plan.objectives,
        scenes=[
            SceneView(
                title=s.title, goal=s.goal, start=start, state="done",
                beats=[BeatView(narration=b.narration, key_phrase=b.key_phrase) for b in s.beats],
            )
            for s, start in zip(plan.scenes, starts)
        ],
        log=["Imported from outputs/"], created_at=created, started_at=created,
        finished_at=finished, duration=duration,
    )
    try:
        options = Options(**choices)
    except ValueError:  # the command line accepts any level
        options = Options(quality=meta["quality"], voice=meta["voice"])
    chat = Chat(
        id=chat_id, title=plan.title, created_at=created, updated_at=finished, options=options,
        messages=[
            Message(id=_id("question", folder), role="user", text=meta["topic"],
                    created_at=created),
            Message(id=_id("answer", folder), role="assistant", video=video, created_at=created),
        ],
    )
    # Last, so that an interrupted import is repeated.
    database.save(chat)
    return True


def import_all(store: Store, database: Database, outputs: Path) -> int:
    """Returns how many could not be imported."""
    failed = 0
    for folder in sorted(p for p in outputs.glob("*") if p.is_dir()):
        if not all((folder / name).exists() for name in NEEDED):
            print(f"unfinished  {folder.name}")
            continue
        try:
            new = import_video(store, database, folder)
            print(f"{'imported' if new else 'present':<10}  {folder.name}")
        except Exception as e:
            failed += 1
            print(f"failed      {folder.name}: {e}")
    return failed


def main() -> int:
    try:
        store, database = make_store(), make_database()
        store.check()
        database.check()
    except AgentError as e:
        print(e, file=sys.stderr)
        return 1
    return 1 if import_all(store, database, OUTPUTS_DIR) else 0


if __name__ == "__main__":
    sys.exit(main())
