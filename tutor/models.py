"""Typed contract between the master agent, the scene agents and the pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TemplateName = Literal[
    "title_hook",
    "process_flow",
    "equation_derivation",
    "function_graph",
    "comparison",
    "code_walkthrough",
    "array_algorithm",
    "timeline",
    "geometry",
    "recap",
]


class Beat(BaseModel):
    narration: str = Field(
        description="1-3 sentences read aloud by text-to-speech. Plain spoken words only: "
        "no symbols, formulas, markdown or stage directions."
    )
    visual: str = Field(
        description="What appears, moves or changes on screen while this narration plays."
    )
    key_phrase: str = Field(description="At most 7 words that sum up the beat, as on-screen text.")


class ScenePlan(BaseModel):
    title: str = Field(description="On-screen scene title, at most 6 words.")
    goal: str = Field(description="The one thing the viewer understands after this scene.")
    template: TemplateName = Field(description="Closest visual pattern to start from.")
    brief: str = Field(
        description="Self-contained prompt for the scene agent: objects, layout, exact numbers and "
        "labels, colours, how the picture evolves. The agent sees no other scene's brief."
    )
    beats: list[Beat] = Field(description="2-6 beats in order.")


class RecurringElement(BaseModel):
    name: str
    depiction: str = Field(description="Exact shape, colour name from the theme, and label.")


class SceneChange(BaseModel):
    number: int | None = Field(
        description="Number of the current scene that this is or that it is made from, from 1. "
        "Null for a new scene."
    )
    scene: ScenePlan | None = Field(
        description="The complete changed or new scene. Null keeps the current scene as it is."
    )
    instructions: str = Field(
        description="For a changed scene: what the animator must do to the current animation."
    )


class PlanChange(BaseModel):
    title: str = Field(description="Title of the video; keep it unless the request is about it.")
    recurring_elements: list[RecurringElement] | None = Field(
        description="The complete new list, or null to keep the current one."
    )
    scenes: list[SceneChange] = Field(
        description="Every scene of the changed video, in order. A current scene that is not "
        "listed is removed."
    )
    summary: str = Field(description="What is different now, in one short sentence in the past tense.")


class VideoPlan(BaseModel):
    title: str
    audience: str
    objectives: list[str]
    recurring_elements: list[RecurringElement] = Field(
        description="Things drawn in more than one scene, so that parallel agents draw them alike."
    )
    scenes: list[ScenePlan]

    @property
    def words(self) -> int:
        return sum(len(b.narration.split()) for s in self.scenes for b in s.beats)
