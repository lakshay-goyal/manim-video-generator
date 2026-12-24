"""Storage against a local stand-in for R2, and the copying of finished videos into it."""

import io
import json
import urllib.error
import urllib.request

import av
import boto3
import numpy as np
import pytest
from moto.server import ThreadedMotoServer
from PIL import Image

from server import containers, import_outputs, publish, storage
from tutor.llm import AgentError


@pytest.fixture(scope="module")
def endpoint():
    server = ThreadedMotoServer("127.0.0.1", 0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


@pytest.fixture
def r2(endpoint, request):
    bucket = "b" + str(abs(hash(request.node.name)))
    boto3.client(
        "s3", endpoint_url=endpoint, region_name="us-east-1",
        aws_access_key_id="k", aws_secret_access_key="s",
    ).create_bucket(Bucket=bucket)
    return storage.R2Store("account", "key", "secret", bucket, endpoint)


@pytest.fixture(params=["r2", "local"])
def store(request, tmp_path):
    if request.param == "r2":
        return request.getfixturevalue("r2")
    return storage.LocalStore(tmp_path / "data")


def test_round_trip(store, tmp_path):
    assert store.get("chats/a.json") is None
    assert store.list("chats/") == []
    store.check()
    store.put("chats/a.json", b"1", "application/json")
    store.put("chats/a.json", b"2", "application/json")
    (tmp_path / "f").write_bytes(b"x" * 3_000_000)
    store.put_file("videos/v1/final.mp4", tmp_path / "f", "video/mp4")
    store.put("videos/v1/scenes/01.py", b"code", "text/plain")
    store.put("videos/v10/log.txt", b"log", "text/plain")
    assert store.get("chats/a.json") == b"2"
    assert len(store.get("videos/v1/final.mp4")) == 3_000_000
    assert store.list("videos/v1/") == ["videos/v1/final.mp4", "videos/v1/scenes/01.py"]

    store.delete_prefix("videos/v1/")
    store.delete_prefix("videos/none/")
    assert store.list("videos/") == ["videos/v10/log.txt"]
    with pytest.raises(ValueError):
        store.delete_prefix("")


def test_r2_lists_more_than_one_page(r2):
    # The S3 API returns at most 1000 keys at a time.
    for i in range(1003):
        r2._s3.put_object(Bucket=r2._bucket, Key=f"chats/{i:04d}.json", Body=b"")
    assert len(r2.list("chats/")) == 1003


def test_r2_links(r2):
    r2.put("videos/v/final.mp4", bytes(range(100)), "video/mp4")
    assert r2.path("videos/v/final.mp4") is None
    ranged = urllib.request.Request(r2.url("videos/v/final.mp4"), headers={"Range": "bytes=10-19"})
    with urllib.request.urlopen(ranged) as response:
        assert response.status == 206
        assert response.headers["content-type"] == "video/mp4"
        assert response.read() == bytes(range(10, 20))
    link = r2.url("videos/v/final.mp4", 'Is π "big"?\r\nX: 1/2.mp4')
    with urllib.request.urlopen(link) as response:
        disposition = response.headers["content-disposition"]
    assert disposition == (
        "attachment; filename=\"Is big X 1 2.mp4\"; "
        "filename*=UTF-8''Is%20%CF%80%20big%20X%201%202.mp4"
    )


def test_r2_problems_are_explained(r2, endpoint):
    lost = storage.R2Store("account", "key", "secret", "no-such-bucket", endpoint)
    with pytest.raises(AgentError, match="'no-such-bucket' does not exist"):
        lost.check()
    offline = storage.R2Store("account", "key", "sekret", r2._bucket, "http://127.0.0.1:1")
    with pytest.raises(AgentError, match="Could not reach") as e:
        offline.check()
    assert "sekret" not in str(e.value)


@pytest.mark.parametrize("code, status, words", [
    ("InvalidAccessKeyId", 403, "R2_ACCESS_KEY_ID"),
    ("SignatureDoesNotMatch", 403, "R2_SECRET_ACCESS_KEY"),
    ("AccessDenied", 403, "Object Read & Write"),
])
def test_r2_refusals_are_explained(r2, code, status, words):
    error = storage.ClientError(
        {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "ListObjectsV2"
    )
    assert words in r2._reason(error)


def test_container_gets_its_bucket(endpoint, monkeypatch):
    monkeypatch.setattr(containers, "start", lambda *args: pytest.fail("it is running"))
    store = storage.DockerStore(endpoint)
    store.check()
    store.put("chats/a.json", b"1", "application/json")
    store.check()  # a second start keeps what is there
    assert store.get("chats/a.json") == b"1"


def test_container_is_started_when_it_is_down(endpoint, monkeypatch):
    store = storage.DockerStore("http://127.0.0.1:1")
    running = storage.DockerStore(endpoint)
    monkeypatch.setattr(containers, "start", lambda *args: setattr(store, "_s3", running._s3))
    store.check()
    assert store.list("none/") == []


def test_missing_docker_is_explained(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(AgentError, match="not installed"):
        storage.DockerStore("http://127.0.0.1:1").check()


def test_local_paths(tmp_path):
    store = storage.LocalStore(tmp_path / "data")
    store.put("a/b", b"1", "text/plain")
    assert store.path("a/b").read_bytes() == b"1" and store.path("a/c") is None
    assert store.url("a/b") is None
    (tmp_path / "secret").write_text("no")
    for key in ("../secret", "/etc/passwd", "a/../../secret", ""):
        with pytest.raises(ValueError):
            store.get(key)


def test_store_is_chosen_from_the_environment(monkeypatch):
    for name in (*storage.R2_KEYS, "R2_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("STORAGE", raising=False)
    assert storage.make_store().kind == "docker"
    monkeypatch.setenv("STORAGE", "folder")
    assert storage.make_store().kind == "folder"
    monkeypatch.setenv("R2_BUCKET", "b")
    monkeypatch.setenv("R2_ACCOUNT_ID", "abc")
    with pytest.raises(AgentError, match="R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY"):
        storage.make_store()
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "k")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "s")
    store = storage.make_store()
    assert store.kind == "r2"
    assert store.url("x").startswith("https://abc.r2.cloudflarestorage.com/b/x?")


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


def test_import(store, database, outputs):
    before = sorted(outputs.rglob("*"))
    assert import_outputs.import_all(store, database, outputs) == 0
    assert sorted(outputs.rglob("*")) == before

    [chat] = database.load()
    question, answer = chat.messages
    video = answer.video
    assert (chat.title, question.text, video.level) == ("Seasons", "Why seasons?", "my own level")
    assert chat.options.level == "curious beginner" and chat.options.voice == "bf_emma"
    assert [s.start for s in video.scenes] == [0.0, 1.2]
    assert video.duration == pytest.approx(2.0, abs=0.15)

    root = f"videos/{video.id}/"
    assert [k.removeprefix(root) for k in store.list(root)] == [
        "captions.vtt", "final.mp4", "log.txt", "plan.json", "scenes/01.py", "scenes/02.py",
        "thumbnail.jpg",
    ]
    picture = Image.open(io.BytesIO(store.get(root + "thumbnail.jpg")))
    assert picture.size == (640, 360) and np.asarray(picture).std() > 20  # not a black moment

    # A second run changes nothing, not even a chat that was renamed since.
    database.save(chat.model_copy(update={"title": "Mine"}))
    assert import_outputs.import_all(store, database, outputs) == 0
    assert [(c.id, c.title) for c in database.load()] == [(chat.id, "Mine")]


def test_import_of_an_early_video(tmp_path, database, outputs):
    meta = outputs / "20261223-022929-seasons" / "meta.json"
    meta.write_text(json.dumps({"title": "Seasons", "topic": "Why seasons?"}))
    store = storage.LocalStore(tmp_path / "data")
    assert import_outputs.import_all(store, database, outputs) == 0
    video = database.load()[0].messages[1].video
    assert (video.topic, video.quality, video.voice) == ("Why seasons?", "720p", "af_heart")


def test_broken_video_does_not_stop_the_import(tmp_path, database, outputs):
    broken = outputs / "20261222-000000-broken"
    broken.mkdir()
    for name in import_outputs.NEEDED:
        (broken / name).write_text("{}")
    store = storage.LocalStore(tmp_path / "data")
    assert import_outputs.import_all(store, database, outputs) == 1
    assert len(database.load()) == 1
