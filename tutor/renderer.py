"""Runs generated Manim code in a restricted subprocess.

Generated code is model output, so it is treated as untrusted:
  * an AST check allows only a small import list and rejects dynamic-execution builtins;
  * the subprocess gets a minimal environment (no API keys) and a timeout;
  * on macOS it also runs under sandbox-exec with no network and writes limited to the job folder.
The AST check is a guard rail, not a security boundary. On Linux, run the app in a container.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import shutil
import signal
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .config import KIT_DIR

ALLOWED_IMPORTS = {
    "tutorkit", "manim", "numpy", "math", "cmath", "random", "itertools", "functools",
    "collections", "dataclasses", "typing", "colorsys", "string", "fractions", "statistics",
    "__future__",
}
BANNED_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "locals",
    "vars", "getattr", "setattr", "delattr", "__builtins__",
}
BANNED_ATTRS = {"tofile", "fromfile", "memmap", "savetxt", "loadtxt", "genfromtxt", "ctypeslib"}
SCENE_CLASS = "GeneratedScene"


def check_code(code: str) -> str | None:
    """Return a reason to reject the code, or None if it may run."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError on line {e.lineno}: {e.msg}"
    has_scene = False
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return f"line {line}: import of '{alias.name}' is not allowed"
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                return f"line {line}: import from '{node.module}' is not allowed"
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            return f"line {line}: '{node.id}' is not allowed"
        elif isinstance(node, ast.Attribute):
            dunder = node.attr.startswith("__") and node.attr != "__init__"
            if dunder or node.attr in BANNED_ATTRS:
                return f"line {line}: attribute '{node.attr}' is not allowed"
        elif isinstance(node, ast.ClassDef) and node.name == SCENE_CLASS:
            has_scene = True
    if not has_scene:
        return f"the code must define `class {SCENE_CLASS}(TutorScene)`"
    return None


@dataclass
class RenderResult:
    ok: bool
    error: str = ""
    video: Path | None = None
    beats: list[dict] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    frames: list[Path] = field(default_factory=list)  # the end of each beat
    mids: list[Path] = field(default_factory=list)  # about halfway through each beat


def _sandbox_prefix(workdir: Path) -> list[str]:
    exe = shutil.which("sandbox-exec") if sys.platform == "darwin" else None
    if not exe:
        return []
    # Paths reach the profile as -D parameters, so quoting in a path cannot alter the rules.
    profile = (
        "(version 1)(allow default)(deny network*)(deny file-write*)"
        '(allow file-write* (subpath (param "WORK")) (subpath (param "TMP")) '
        '(literal "/dev/null"))'
        '(deny file-read* (literal (param "DOTENV")))'
    )
    tmp = os.path.realpath(tempfile.gettempdir())
    dotenv = os.path.realpath(KIT_DIR.parent.parent) + "/.env"
    return [
        exe, "-D", f"WORK={os.path.realpath(workdir)}", "-D", f"TMP={tmp}",
        "-D", f"DOTENV={dotenv}", "-p", profile,
    ]


def _clean_env(spec: Path) -> dict[str, str]:
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "DYLD_FALLBACK_LIBRARY_PATH")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(
        PYTHONPATH=str(KIT_DIR), TUTOR_SPEC=str(spec), PYTHONWARNINGS="ignore",
        PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1", COLUMNS="200", NO_COLOR="1",
    )
    return env


def _explain(output: str) -> str:
    """Keep the useful end of Manim's boxed traceback."""
    text = re.sub(r"[│╭╮╰╯─┃]+", " ", output)
    text = "\n".join(line.rstrip() for line in text.splitlines() if line.strip())
    return text[-2500:]


class Renderer:
    def __init__(self, max_parallel: int, timeout: int):
        self._slots = asyncio.Semaphore(max_parallel)
        self._timeout = timeout

    async def render(
        self,
        code: str,
        durations: list[float],
        workdir: Path,
        resolution: tuple[int, int, int],
        frames: bool = False,
    ) -> RenderResult:
        reason = check_code(code)
        if reason:
            return RenderResult(False, error=reason)

        workdir = workdir.resolve()
        shutil.rmtree(workdir, ignore_errors=True)  # only ever holds this renderer's own output
        workdir.mkdir(parents=True)
        frames_dir = workdir / "frames"
        frames_dir.mkdir()
        (workdir / "scene.py").write_text(code)
        report = workdir / "report.json"
        spec = workdir / "spec.json"
        spec.write_text(json.dumps({
            "durations": durations,
            "report": str(report),
            "frames_dir": str(frames_dir) if frames else None,
        }))
        width, height, fps = resolution
        cmd = [
            *_sandbox_prefix(workdir), sys.executable, "-m", "manim", "render",
            "-r", f"{width},{height}", "--fps", str(fps), "--media_dir", str(workdir / "media"),
            "-o", "out", "--disable_caching", "--progress_bar", "none", "-v", "WARNING",
            "scene.py", SCENE_CLASS,
        ]
        async with self._slots:
            proc = await asyncio.create_subprocess_exec(
                *cmd, cwd=workdir, env=_clean_env(spec), start_new_session=True,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                out, _ = await asyncio.wait_for(proc.communicate(), self._timeout)
            except TimeoutError:
                return RenderResult(False, error=f"render exceeded {self._timeout}s; simplify "
                                    "updaters, reduce the number of objects or lower run_times")
            finally:  # timeout or cancellation: take the whole process group down
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await proc.wait()

        videos = [
            p for p in (workdir / "media").rglob("out.mp4") if "partial_movie_files" not in p.parts
        ]
        if proc.returncode != 0 or not videos or not report.exists():
            return RenderResult(False, error=_explain(out.decode(errors="replace")))
        data = json.loads(report.read_text())
        return RenderResult(
            True, video=videos[0], beats=data["beats"], issues=data["issues"],
            frames=sorted(frames_dir.glob("beat_*.png")), mids=sorted(frames_dir.glob("mid_*.png")),
        )
