import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.agent import realtime_voice
from app.database import Database
from app.dependencies import get_database
from app.main import app
from app.services import seed_demo_data


class _FakeDeepgramWS:
    def __init__(self, events: list[str], captured_urls: list[str] | None = None, url: str = ""):
        self._events = list(events)
        self._closed = asyncio.Event()
        self.sent: list[bytes | str] = []
        if captured_urls is not None and url:
            captured_urls.append(url)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self._closed.set()
        return None

    async def send(self, data):
        self.sent.append(data)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._events:
            await asyncio.sleep(0.01)
            return self._events.pop(0)
        await self._closed.wait()
        raise StopAsyncIteration


def _dg_result(transcript: str, *, confidence: float = 0.95, is_final: bool = True, speech_final: bool = True) -> str:
    return json.dumps({
        "type": "Results",
        "is_final": is_final,
        "speech_final": speech_final,
        "channel": {"alternatives": [{"transcript": transcript, "confidence": confidence}]},
    })


def test_deepgram_config_uses_en_in_nova3_linear16_16khz_and_endpointing_750(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "dg-cfg.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    captured_urls: list[str] = []
    monkeypatch.setattr(
        realtime_voice.websockets,
        "connect",
        lambda url, *a, **kw: _FakeDeepgramWS([], captured_urls=captured_urls, url=url),
    )

    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws:
                assert ws.receive_json()["type"] == "state"
    finally:
        app.dependency_overrides.clear()

    assert len(captured_urls) == 1
    qs = parse_qs(urlparse(captured_urls[0]).query)
    assert qs["model"] == ["nova-3"]
    assert qs["language"] == ["en-IN"]
    assert qs["encoding"] == ["linear16"]
    assert qs["sample_rate"] == ["16000"]
    assert qs["channels"] == ["1"]
    assert qs["endpointing"] == ["750"]
    assert qs["utterance_end_ms"] == ["1300"]
    assert qs["vad_events"] == ["true"]
    assert qs["smart_format"] == ["true"]


def test_quiet_speech_and_soft_initial_consonants_are_preserved(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "quiet-speech.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")

    events = [
        _dg_result("Shekhar", confidence=0.34, is_final=True, speech_final=False),
        _dg_result("book a consultation at 12:30 PM", confidence=0.42, is_final=True, speech_final=True),
    ]
    monkeypatch.setattr(realtime_voice.websockets, "connect", lambda *a, **kw: _FakeDeepgramWS(events))

    received: list[dict] = []
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws:
                for _ in range(10):
                    msg = ws.receive_json()
                    received.append(msg)
                    if msg.get("type") == "speak_browser":
                        break
    finally:
        app.dependency_overrides.clear()

    finals = [m["text"] for m in received if m.get("type") == "transcript" and m.get("is_final")]
    assert finals == ["Shekhar book a consultation at 12:30 PM"]
    assert any(m.get("type") == "assistant_text" for m in received)


def test_short_pauses_and_utterance_end_assemble_complete_sentence(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "pauses.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")

    events = [
        _dg_result("My phone is", confidence=0.88, is_final=True, speech_final=False),
        _dg_result("+91 98111 12233", confidence=0.91, is_final=True, speech_final=False),
        json.dumps({"type": "UtteranceEnd"}),
    ]
    monkeypatch.setattr(realtime_voice.websockets, "connect", lambda *a, **kw: _FakeDeepgramWS(events))

    received: list[dict] = []
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws:
                for _ in range(10):
                    msg = ws.receive_json()
                    received.append(msg)
                    if msg.get("type") == "speak_browser":
                        break
    finally:
        app.dependency_overrides.clear()

    finals = [m["text"] for m in received if m.get("type") == "transcript" and m.get("is_final")]
    assert finals == ["My phone is +91 98111 12233"]


def test_background_noise_low_confidence_does_not_trigger_false_turn(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "noise.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")

    events = [
        _dg_result("uh", confidence=0.15, is_final=True, speech_final=True),
        _dg_result("What are your opening hours?", confidence=0.95, is_final=True, speech_final=True),
    ]
    monkeypatch.setattr(realtime_voice.websockets, "connect", lambda *a, **kw: _FakeDeepgramWS(events))

    received: list[dict] = []
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws:
                for _ in range(8):
                    msg = ws.receive_json()
                    received.append(msg)
                    if msg.get("type") == "speak_browser":
                        break
    finally:
        app.dependency_overrides.clear()

    finals = [m["text"] for m in received if m.get("type") == "transcript" and m.get("is_final")]
    assert finals == ["What are your opening hours?"]


def test_websocket_disconnect_and_reconnect_preserves_conversation(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "reconnect.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")

    monkeypatch.setattr(realtime_voice.websockets, "connect", lambda *a, **kw: _FakeDeepgramWS([]))

    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws1:
                assert ws1.receive_json()["type"] == "state"
                ws1.send_json({"type": "text_turn", "text": "Book a consultation"})
                conv_id = None
                while True:
                    msg = ws1.receive_json()
                    if msg.get("type") == "assistant_text":
                        conv_id = msg["conversation_id"]
                        break
            assert conv_id is not None

            # Reconnect with the same conversation_id and continue
            with client.websocket_connect(f"/ws/voice?language=en-IN&conversation_id={conv_id}") as ws2:
                assert ws2.receive_json()["type"] == "state"
                ws2.send_json({"type": "text_turn", "text": "My name is Vikram"})
                reply = None
                while True:
                    msg = ws2.receive_json()
                    if msg.get("type") == "assistant_text":
                        reply = msg
                        break
                assert reply["conversation_id"] == conv_id
                assert reply["state"] == "collecting_booking"
                assert "phone" in reply["text"].lower()
    finally:
        app.dependency_overrides.clear()
