"""Speech to text (spec 15): Sarvam by default, faster-whisper offline as an option. Audio is converted in memory,
never stored, and any failure raises STTUnavailable so that the citizen can type instead."""
from __future__ import annotations

import importlib.util
import io
import logging
import os
import subprocess
import sys
import threading
import wave
from dataclasses import dataclass
from functools import lru_cache
from math import exp
from pathlib import Path

from app.config import settings

log = logging.getLogger(__name__)

MAX_SECONDS = 30  # limit of Sarvam's real-time endpoint
MIN_SECONDS = 0.5
MAX_BYTES = 5 * 1024 * 1024
SAMPLE_RATE = 16_000
TIMEOUT_SECONDS = 30.0
# Below this, or with very few words, the citizen checks the transcript first (spec 15).
MIN_CONFIDENCE = 0.6
MIN_WORDS = 4
MODELS_DIR = Path(__file__).resolve().parents[4] / "models" / "whisper"


class STTUnavailable(Exception):
    """`code` is safe to log."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class BadAudio(ValueError):
    """The recording itself cannot be used. The message is shown to the caller."""


@dataclass(frozen=True)
class Transcript:
    text: str
    confidence: float | None
    model: str

    @property
    def needs_check(self) -> bool:
        return len(self.text.split()) < MIN_WORDS or (self.confidence is not None and self.confidence < MIN_CONFIDENCE)


def status() -> str:
    if settings.STT_PROVIDER == "sarvam":
        return "ok" if settings.SARVAM_API_KEY else "disabled"
    if settings.STT_PROVIDER == "whisper_local":
        return "ok" if importlib.util.find_spec("faster_whisper") else "error"
    return "disabled"


def to_wav(audio: bytes) -> bytes:
    """Whatever the browser recorded -> 16 kHz mono WAV, cut just after the limit."""
    import imageio_ffmpeg  # ships one static ffmpeg binary

    if len(audio) > MAX_BYTES:
        raise BadAudio("the recording is too large")
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin",
        # The input is untrusted: read only from the pipe, so a crafted file cannot open other files or URLs.
        "-protocol_whitelist", "pipe", "-i", "pipe:0",
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-t", str(MAX_SECONDS + 1), "-f", "s16le", "pipe:1",
    ]
    try:
        done = subprocess.run(command, input=audio, capture_output=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise BadAudio("the recording could not be read") from exc
    except OSError as exc:
        raise STTUnavailable("ffmpeg_missing") from exc
    if done.returncode != 0 or not done.stdout:
        raise BadAudio("the recording could not be read")
    seconds = len(done.stdout) / (2 * SAMPLE_RATE)
    if seconds < MIN_SECONDS:
        raise BadAudio("the recording is too short")
    if seconds > MAX_SECONDS + 0.5:
        raise BadAudio(f"the recording is longer than {MAX_SECONDS} seconds")
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(done.stdout)
    return out.getvalue()


@lru_cache(maxsize=1)
def _sarvam():
    from sarvamai import SarvamAI
    return SarvamAI(api_subscription_key=settings.SARVAM_API_KEY, timeout=TIMEOUT_SECONDS)


def _with_sarvam(wav: bytes) -> Transcript:
    answer = _sarvam().speech_to_text.transcribe(
        file=("complaint.wav", wav, "audio/wav"), model=settings.SARVAM_STT_MODEL, mode="transcribe", language_code="unknown",
    )
    # Sarvam reports how sure it is of the language, not of the words; it is the only signal there is.
    return Transcript(answer.transcript.strip(), answer.language_probability, settings.SARVAM_STT_MODEL)


_whisper_lock = threading.Lock()


@lru_cache(maxsize=1)
def _whisper():
    if sys.platform == "win32" and (scripts := Path(sys.prefix) / "Scripts").is_dir():
        os.add_dll_directory(str(scripts))  # Visual C++ runtime, docs/DECISIONS.md #16
    from faster_whisper import WhisperModel
    return WhisperModel(settings.WHISPER_MODEL_SIZE, device="cpu", compute_type="int8", download_root=str(MODELS_DIR))


def _with_whisper(wav: bytes) -> Transcript:
    import numpy as np

    with wave.open(io.BytesIO(wav)) as w:
        # Samples, not a file: faster-whisper 1.2.1 cannot open files with the PyAV version it installs (19).
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    with _whisper_lock:  # one at a time: it uses every CPU core
        segments, _ = _whisper().transcribe(samples, language=None, beam_size=5, vad_filter=True)
        parts = list(segments)
    text = " ".join(s.text.strip() for s in parts).strip()
    confidence = exp(sum(s.avg_logprob for s in parts) / len(parts)) if parts else None
    return Transcript(text, confidence, f"faster-whisper-{settings.WHISPER_MODEL_SIZE}")


def transcribe(audio: bytes) -> Transcript:
    if status() != "ok":
        raise STTUnavailable("not_configured")
    wav = to_wav(audio)
    try:
        result = _with_sarvam(wav) if settings.STT_PROVIDER == "sarvam" else _with_whisper(wav)
    except Exception as exc:  # noqa: BLE001 - network, quota, key or model problems: the citizen can still type
        log.warning("speech to text failed: %s", type(exc).__name__)
        raise STTUnavailable(type(exc).__name__) from exc
    if not result.text:
        raise BadAudio("no speech was heard")
    return result
