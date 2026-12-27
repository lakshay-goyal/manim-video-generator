"""What is stored of a finished video, and the import of videos from outputs/."""

import io
import json

import av
import numpy as np
import pytest
from PIL import Image

from server import import_outputs, publish


def test_captions_become_webvtt():
    srt = "1\n00:00:00,000 --> 00:00:01,250\nIf a < b, then 1,000 & more.\n"
    assert publish.to_vtt(srt) == (
        "WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.250\nIf a &lt; b, then 1,000 &amp; more.\n"
    )


@pytest.fixture
def outputs(tmp_path):
    job = tmp_path / "outputs" / "20261223-022929-seasons"
    for i, length in enumerate((1.2, 0.8), 1):
        final = job / "scenes" / f"{i:02d}" / "final"
        final.mkdir(parents=True)
        (final / "scene.py").write_text(f"# scene {i}")
        (final / "report.json").write_text(json.dumps({"duration": length}))
    with av.open(str(job / "final.mp4"), "w") as c:
        stream = c.add_stream("mpeg4", rate=10)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt, codec.gop_size = 320, 180, "yuv420p", 2
        noise = np.random.default_rng(0).integers(0, 255, (180, 320, 3), dtype=np.uint8)
        for i in range(20):  # black, except in the middle
            pixels = noise if 8 <= i < 12 else np.zeros_like(noise)
            c.mux(stream.encode(av.VideoFrame.from_ndarray(pixels, format="rgb24")))
        c.mux(stream.encode())
    (job / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    (job / "meta.json").write_text(json.dumps({
        "title": "Seasons", "topic": "Why seasons?", "level": "my own level", "minutes": 1.0,
        "quality": "720p", "voice": "bf_emma"}))
    beat = {"narration": "Hello there.", "visual": "v", "key_phrase": "Hi"}
    (job / "plan.json").write_text(json.dumps({
        "title": "Seasons", "audience": "all", "objectives": ["o"], "recurring_elements": [],
        "scenes": [{"title": f"S{i}", "goal": "g", "template": "recap", "brief": "b",
                    "beats": [beat]} for i in (1, 2)]}))
    (tmp_path / "outputs" / "20261224-000000-unfinished").mkdir()
    return tmp_path / "outputs"


def test_import(database, outputs):
    before = sorted(outputs.rglob("*"))
    assert import_outputs.import_all(database, outputs) == 0
    assert sorted(outputs.rglob("*")) == before

    [chat] = database.load()
    question, answer = chat.messages
    video = answer.video
    assert (chat.title, question.text, video.level) == ("Seasons", "Why seasons?", "my own level")
    assert chat.options.level == "curious beginner" and chat.options.voice == "bf_emma"
    assert [s.start for s in video.scenes] == [0.0, 1.2]
    assert video.duration == pytest.approx(2.0, abs=0.15)

    source = database.source(video.id)
    assert source.code == ["# scene 1", "# scene 2"]
    assert [s.title for s in source.plan.scenes] == ["S1", "S2"]
    picture = Image.open(io.BytesIO(database.thumbnail(video.id)))
    assert picture.size == (640, 360) and np.asarray(picture).std() > 20  # not a black moment

    # A second run changes nothing, not even a chat that was renamed since.
    database.save(chat.model_copy(update={"title": "Mine"}))
    assert import_outputs.import_all(database, outputs) == 0
    assert [(c.id, c.title) for c in database.load()] == [(chat.id, "Mine")]


def test_import_of_an_early_video(database, outputs):
    meta = outputs / "20261223-022929-seasons" / "meta.json"
    meta.write_text(json.dumps({"title": "Seasons", "topic": "Why seasons?"}))
    assert import_outputs.import_all(database, outputs) == 0
    video = database.load()[0].messages[1].video
    assert (video.topic, video.quality, video.voice) == ("Why seasons?", "720p", "af_heart")


def test_broken_video_does_not_stop_the_import(database, outputs):
    broken = outputs / "20261222-000000-broken"
    broken.mkdir()
    for name in import_outputs.NEEDED:
        (broken / name).write_text("{}")
    assert import_outputs.import_all(database, outputs) == 1
    assert len(database.load()) == 1
