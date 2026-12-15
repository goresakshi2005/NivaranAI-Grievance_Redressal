"""Voice input (spec 15): real audio conversion, the real Sarvam SDK over a fake server, and the chat endpoint."""
from __future__ import annotations

import io
import math
import struct
import subprocess
import wave

import httpx
import imageio_ffmpeg
import pytest
from sarvamai import SarvamAI
from sqlalchemy import select

from app.config import settings
from app.db.models import AuditLog, Ticket
from app.services import stt
from tests.test_intake import SCENARIO_A, chat, draft  # noqa: F401


def tone(seconds: float) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<hh", *[int(9000 * math.sin(i / 16))] * 2) for i in range(int(44100 * seconds))))
    return out.getvalue()


@pytest.fixture(scope="module")
def webm() -> bytes:
    """What a browser's MediaRecorder sends: opus in webm."""
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", "pipe:0", "-c:a", "libopus", "-f", "webm", "pipe:1"]
    return subprocess.run(command, input=tone(2), capture_output=True, check=True).stdout


@pytest.fixture
def sarvam(monkeypatch):
    """`install(transcript, probability)` or `install(status=500)`; returns the requests that were sent."""

    def install(transcript="", probability=0.95, status=200):
        seen = []

        def handler(request):
            seen.append(request.read())
            body = {"request_id": "r", "transcript": transcript, "language_code": "mr-IN", "language_probability": probability}
            return httpx.Response(status, json=body if status == 200 else {"error": {"message": "x"}})

        client = SarvamAI(api_subscription_key="x", httpx_client=httpx.Client(transport=httpx.MockTransport(handler)))
        monkeypatch.setattr(settings, "SARVAM_API_KEY", "x")
        monkeypatch.setattr(stt, "_sarvam", lambda: client)
        return seen

    return install


@pytest.fixture
def speak(client, webm):
    def _speak(c, audio=None):
        return client.post(f"/api/intake/{c.id}/message", files={"audio": ("a.webm", audio or webm, "audio/webm")}, headers=c.headers)
    return _speak


def test_browser_audio_becomes_16k_mono_wav(webm):
    with wave.open(io.BytesIO(stt.to_wav(webm))) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16000, 2)
        assert w.getnframes() / 16000 == pytest.approx(2, abs=0.2)


@pytest.mark.parametrize("audio", [b"not audio", tone(0.1), tone(33), b"#EXTM3U\nfile:///etc/passwd\n"])
def test_unusable_recordings_are_refused(audio):
    with pytest.raises(stt.BadAudio):
        stt.to_wav(audio)


def test_marathi_recording_becomes_a_draft_and_a_voice_ticket(chat, speak, sarvam, fake_llm, db):  # noqa: F811
    seen, calls = sarvam(SCENARIO_A), fake_llm(draft())
    c = chat()
    body = speak(c).json()
    assert body["transcript"] == SCENARIO_A and body["needs_transcript_check"] is False and body["draft"]["taluka"] == "Nanded"
    assert SCENARIO_A in calls[0][1]
    assert b"RIFF" in seen[0] and settings.SARVAM_STT_MODEL.encode() in seen[0] and b"transcribe" in seen[0] and b"unknown" in seen[0]
    ticket = db.get(Ticket, c.confirm().json()["ticket_id"])
    assert ticket.input_mode == "voice" and ticket.raw_input == SCENARIO_A
    row = db.scalar(select(AuditLog).where(AuditLog.ticket_id == ticket.ticket_id, AuditLog.action == "transcribed"))
    assert row.model == settings.SARVAM_STT_MODEL and float(row.confidence) == 0.95 and "खड्डा" not in str(row.as_dict())


@pytest.mark.parametrize(("text", "probability"), [("खड्डा आहे", 0.95), (SCENARIO_A, 0.3)])
def test_short_or_unsure_transcript_is_checked_first(chat, speak, sarvam, fake_llm, db, text, probability):  # noqa: F811
    sarvam(text, probability)
    calls = fake_llm(draft())
    c = chat()
    assert speak(c).json() == {"transcript": text, "needs_transcript_check": True}
    assert calls == [] and c.confirm().status_code == 409  # nothing was recorded
    r = c.say(SCENARIO_A)
    assert r.json()["draft"]


def test_checked_transcript_still_counts_as_voice(client, chat, fake_llm, db):  # noqa: F811
    fake_llm(draft())
    c = chat()
    client.post(f"/api/intake/{c.id}/message", json={"text": SCENARIO_A, "input_mode": "voice"}, headers=c.headers)
    assert db.get(Ticket, c.confirm().json()["ticket_id"]).input_mode == "voice"


def test_missing_probability_is_not_treated_as_doubt(chat, speak, sarvam, fake_llm):  # noqa: F811
    sarvam(SCENARIO_A, None), fake_llm(draft())
    assert speak(chat()).json()["needs_transcript_check"] is False


def test_failures_tell_the_citizen_to_type(client, chat, speak, sarvam, db):  # noqa: F811
    c = chat()
    r = speak(c)  # no key
    assert r.status_code == 503 and "please type" in r.json()["error"]["message"]
    sarvam(status=500)
    assert speak(c).status_code == 503
    sarvam("")
    assert speak(c).status_code == 422  # silence
    assert speak(c, b"junk").status_code == 422
    assert speak(c, b"x" * (stt.MAX_BYTES + 10)).status_code in (400, 413)
    assert client.post(f"/api/intake/{c.id}/message", files={"other": ("a", b"x")}, headers=c.headers).status_code == 422
    rows = db.scalars(select(AuditLog).where(AuditLog.affected_record == f"intake_sessions/{c.id}")).all()
    assert {r.action for r in rows} == {"transcription_failed"}


def test_no_transcription_for_someone_elses_session(client, chat, speak, sarvam):  # noqa: F811
    seen = sarvam(SCENARIO_A)
    a, b = chat(), chat()
    b.id = a.id
    assert speak(b).status_code == 404 and seen == []


def test_health_follows_the_provider(client, monkeypatch):
    get = lambda: client.get("/api/meta/health").json()["stt"]  # noqa: E731
    assert get() == "disabled"
    monkeypatch.setattr(settings, "SARVAM_API_KEY", "x")
    assert get() == "ok"
    monkeypatch.setattr(settings, "STT_PROVIDER", "disabled")
    assert get() == "disabled"
