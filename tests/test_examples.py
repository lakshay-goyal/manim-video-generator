"""Every worked example must render cleanly: scene agents are shown them as models to follow."""

import ast
import asyncio
import re
from typing import get_args

import pytest

from tutor.config import PACKAGE, PREVIEW, SKILLS_DIR
from tutor.models import TemplateName, VideoPlan
from tutor.renderer import Renderer, check_code

EXAMPLES_DIR = PACKAGE / "examples"
EXAMPLES = sorted(EXAMPLES_DIR.glob("*.py"))
HEADER = re.compile(r"# example: (\w+) \| \S.+")


def durations(code: str) -> list[float]:
    found = re.findall(r"^# Beat (\d+) \((\d+\.\d+)s\): \S", code, re.MULTILINE)
    assert [int(i) for i, _ in found] == list(range(len(found)))
    return [float(d) for _, d in found]


def test_there_are_examples():
    assert EXAMPLES


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example_header(path):
    code = path.read_text()
    header = HEADER.fullmatch(code.splitlines()[0])
    assert header and header.group(1) in get_args(TemplateName)
    beats = {n.args[0].value for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "beat"}
    assert beats == set(range(len(durations(code))))
    assert check_code(code) is None


@pytest.mark.render
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example_renders_without_issues(path, tmp_path):
    code = path.read_text()
    beats = durations(code)
    result = asyncio.run(Renderer(1, 300).render(code, beats, tmp_path / "w", PREVIEW, frames=True))
    assert result.ok, result.error
    assert result.issues == []
    assert len(result.frames) == len(beats)


@pytest.mark.render
def test_skeleton_in_core_guide_renders(tmp_path):
    code = re.search(r"```python\n(# Beat 0.+?)```", (SKILLS_DIR / "core.md").read_text(), re.DOTALL)[1]
    beats = durations(code)
    result = asyncio.run(Renderer(1, 300).render(code, beats, tmp_path / "w", PREVIEW, frames=True))
    assert result.ok, result.error
    assert result.issues == []


def test_example_plan_is_valid():
    plan = VideoPlan.model_validate_json((EXAMPLES_DIR / "plan.json").read_text())
    assert plan.scenes and plan.recurring_elements
    assert all(2 <= len(s.beats) <= 6 for s in plan.scenes)
    assert all(12 <= len(b.narration.split()) <= 45 for s in plan.scenes for b in s.beats)
