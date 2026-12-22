"""Narration audio. Kokoro (local, open-weight neural TTS) needs no API key."""

from __future__ import annotations

import asyncio
import re
import threading
import urllib.request
from pathlib import Path

import numpy as np

from .config import MODELS_DIR

SAMPLE_RATE = 24_000
_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")

VOICES = {
    "Heart (US, female)": "af_heart",
    "Bella (US, female)": "af_bella",
    "Michael (US, male)": "am_michael",
    "Fenrir (US, male)": "am_fenrir",
    "Emma (UK, female)": "bf_emma",
    "George (UK, male)": "bm_george",
}

_lock = threading.Lock()
_engine = None


def _download(name: str) -> Path:
    path = MODELS_DIR / name
    if not path.exists():
        MODELS_DIR.mkdir(exist_ok=True)
        part = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(_BASE + name, part)
        part.rename(path)
    return path


def _load():
    global _engine
    if _engine is None:
        from kokoro_onnx import Kokoro

        _engine = Kokoro(*(str(_download(n)) for n in _FILES))
    return _engine


def _speakable(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`#]", "", text)).strip()


def synthesize(text: str, voice: str, speed: float = 1.0) -> np.ndarray:
    """Return mono float32 audio at SAMPLE_RATE."""
    with _lock:  # one at a time: onnxruntime already uses every core
        audio, rate = _load().create(
            _speakable(text), voice=voice, speed=speed, lang="en-gb" if voice[0] == "b" else "en-us"
        )
    if rate != SAMPLE_RATE:
        raise RuntimeError(f"unexpected TTS sample rate {rate}")
    return np.asarray(audio, dtype=np.float32)


async def synthesize_async(text: str, voice: str, speed: float = 1.0) -> np.ndarray:
    return await asyncio.to_thread(synthesize, text, voice, speed)
