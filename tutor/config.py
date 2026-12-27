"""Runtime settings, read from the environment (and .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .llm import AgentError

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = Path(__file__).resolve().parent
KIT_DIR = PACKAGE / "kit"
SKILLS_DIR = PACKAGE / "skills"
TEMPLATES_DIR = PACKAGE / "templates"
EXAMPLES_DIR = PACKAGE / "examples"
OUTPUTS_DIR = ROOT / "outputs"
MODELS_DIR = ROOT / ".models"

load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "z-ai/glm-5.3-flash"
GLM_EFFORT = {"medium": "high", "xhigh": "max"}  # GLM only knows low, high and max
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
    chat_model: str = _env("CHAT_MODEL", "")  # empty: same as the planner
    planner_effort: str = _env("PLANNER_EFFORT", "high")
    scene_effort: str = _env("SCENE_EFFORT", "high")
    max_agents: int = _env_int("MAX_PARALLEL_AGENTS", 6)
    max_renders: int = _env_int(
        "MAX_PARALLEL_RENDERS", max(1, min(4, (os.cpu_count() or 2) // 2))
    )
    max_turns: int = _env_int("SCENE_MAX_TURNS", 12)
    max_reviews: int = _env_int("SCENE_REVIEWS", 2)  # rounds with the independent critic
    variants: int = _env_int("SCENE_VARIANTS", 3)  # versions made of each scene; the best is kept
    render_timeout: int = _env_int("RENDER_TIMEOUT", 420)

    def __post_init__(self) -> None:
        if not self.chat_model:
            object.__setattr__(self, "chat_model", self.planner_model)
        for role in ("planner", "scene"):
            if getattr(self, f"{role}_model").startswith("z-ai/"):
                effort = getattr(self, f"{role}_effort")
                object.__setattr__(self, f"{role}_effort", GLM_EFFORT.get(effort, effort))

    def check(self) -> None:
        """Catch model names that OpenRouter cannot know, such as ones left from another API."""
        for role in ("planner", "scene", "chat"):
            model = getattr(self, f"{role}_model")
            if "/" not in model:
                raise AgentError(
                    f"{role.upper()}_MODEL is '{model}', which is not an OpenRouter model name. "
                    f"In .env, set it to something like {DEFAULT_MODEL}, or remove the line."
                )
