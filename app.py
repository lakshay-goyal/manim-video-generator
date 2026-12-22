"""Streamlit front end. Run with: uv run streamlit run app.py"""

from __future__ import annotations

import asyncio
import json
import threading
import time

import streamlit as st

from tutor import pipeline, tts
from tutor.config import OUTPUTS_DIR, QUALITIES

st.set_page_config(page_title="AI Tutor Videos", page_icon="🎬", layout="centered")

LEVELS = ["child (about 10)", "curious beginner", "high school", "undergraduate", "expert"]
ICONS = {"waiting": "⚪", "working": "🔵", "done": "🟢", "simplified": "🟡"}


class Job:
    """Runs the pipeline on its own thread, because Streamlit reruns the script constantly."""

    def __init__(self, request: pipeline.Request):
        self.progress = pipeline.Progress()
        self.lines: list[str] = []
        self._loop = asyncio.new_event_loop()
        self._task: asyncio.Task | None = None
        self._thread = threading.Thread(target=self._main, args=(request,), daemon=True)
        self._thread.start()

    def _main(self, request: pipeline.Request) -> None:
        async def work():
            self._task = asyncio.current_task()
            await pipeline.run(request, self.progress, self.lines.append)

        try:
            self._loop.run_until_complete(work())
        except asyncio.CancelledError:
            pass
        finally:
            self._loop.close()

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def cancel(self) -> None:
        if self.running and self._task:
            self._loop.call_soon_threadsafe(self._task.cancel)


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def storyboard(p: pipeline.Progress) -> None:
    for i, (scene, status) in enumerate(zip(p.plan.scenes, p.scenes)):
        detail = f" · {status.detail}" if status.detail and status.state != "done" else ""
        with st.expander(
            f"{ICONS[status.state]} ~{clock(p.starts[i])}  {scene.title}{detail}", expanded=False
        ):
            st.markdown(f"**Goal:** {scene.goal}")
            st.caption(f"Template: {scene.template}")
            st.write(scene.brief)
            for beat in scene.beats:
                st.markdown(f"> {beat.narration}")


def show_video(video, captions, title: str, key: str) -> None:
    st.subheader(title)
    st.video(str(video), subtitles=str(captions) if captions.exists() else None)
    st.download_button("Download video", video.read_bytes(), f"{key}.mp4", "video/mp4", key=key)


@st.fragment(run_every=1.5)
def live(job: Job) -> None:
    p = job.progress
    if not job.running:
        st.rerun()  # leave the polling fragment
    st.markdown(f"**{p.stage}** · {clock(time.time() - p.started)}")
    if p.scenes:
        ready = sum(s.state in ("done", "simplified") for s in p.scenes)
        st.progress(ready / len(p.scenes), f"{ready} of {len(p.scenes)} scenes ready")
        st.markdown(f"### {p.plan.title}")
        storyboard(p)
    if st.button("Cancel"):
        job.cancel()


def finished(job: Job) -> None:
    p = job.progress
    if p.error:
        st.error(p.error)
    if p.video:
        show_video(p.video, p.captions, p.plan.title, "result")
        simple = [str(i) for i, s in enumerate(p.scenes, 1) if s.state == "simplified"]
        if simple:
            st.warning(
                f"Scene {', '.join(simple)} uses a plain text layout because its agent failed."
            )
        u = p.usage
        st.caption(
            f"Made in {clock(p.finished - p.started)} · {u.input:,} input, {u.cached:,} cached and "
            f"{u.output:,} output tokens"
        )
    if p.plan:
        st.markdown("### Storyboard")
        storyboard(p)
    with st.expander("Log"):
        st.code("\n".join(job.lines) or "empty", language=None)


st.title("AI Tutor Videos")
job: Job | None = st.session_state.get("job")
busy = job is not None and job.running

with st.form("request"):
    topic = st.text_area("What do you want to understand?", placeholder="Why is the sky blue?")
    left, right = st.columns(2)
    minutes = left.slider("Length (minutes)", 1, 15, 2)
    level = right.selectbox("Level", LEVELS, index=1)
    quality = left.selectbox("Quality", list(QUALITIES), index=1)
    voice = right.selectbox("Voice", list(tts.VOICES))
    if st.form_submit_button("Make video", type="primary", disabled=busy):
        if topic.strip():
            st.session_state.job = Job(
                pipeline.Request(topic.strip(), level, minutes, quality, tts.VOICES[voice])
            )
            st.rerun()
        st.warning("Enter a topic first.")

if busy:
    live(job)
elif job:
    finished(job)

past = sorted(OUTPUTS_DIR.glob("*/final.mp4"), reverse=True)
if past and not busy:
    with st.expander(f"Earlier videos ({len(past)})"):
        names = {}
        for video in past:
            meta = video.parent / "meta.json"
            title = json.loads(meta.read_text())["title"] if meta.exists() else video.parent.name
            names[f"{title} ({video.parent.name[:15]})"] = video
        picked = names[st.selectbox("Video", list(names))]
        show_video(picked, picked.parent / "captions.srt", picked.parent.name[16:], "past")
