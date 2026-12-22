"""Runtime settings, read from the environment (and .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = Path(__file__).resolve().parent
KIT_DIR = PACKAGE / "kit"
SKILLS_DIR = PACKAGE / "skills"
TEMPLATES_DIR = PACKAGE / "templates"
OUTPUTS_DIR = ROOT / "outputs"
MODELS_DIR = ROOT / ".models"

load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "claude-opus-5-6"
QUALITIES = {  # name: (width, height, fps)
    "480p (fast)": (854, 480, 24),
    "720p": (1280, 720, 30),
    "1080p": (1920, 1080, 30),
}
PREVIEW = (854, 480, 10)


def _env(name: str, default: str):
    return field(default_factory=lambda: os.environ.get(name) or default)


def _env_int(name: str, default: int):
    return field(default_factory=lambda: int(os.environ.get(name) or default))


@dataclass(frozen=True)
class Settings:
    planner_model: str = _env("PLANNER_MODEL", DEFAULT_MODEL)
    scene_model: str = _env("SCENE_MODEL", DEFAULT_MODEL)
    planner_effort: str = _env("PLANNER_EFFORT", "high")
    scene_effort: str = _env("SCENE_EFFORT", "medium")
    max_agents: int = _env_int("MAX_PARALLEL_AGENTS", 6)
    max_renders: int = _env_int(
        "MAX_PARALLEL_RENDERS", max(1, min(4, (os.cpu_count() or 2) // 2))
    )
    max_turns: int = _env_int("SCENE_MAX_TURNS", 12)
    render_timeout: int = _env_int("RENDER_TIMEOUT", 420)
