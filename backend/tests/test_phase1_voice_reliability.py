import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.agent import conversation, realtime_voice, speech
from app.database import Database
from app.dependencies import get_database
from app.main import app
from app.services import seed_demo_data


def test_elevenlabs_402_is_cached_and_subsequent_calls_use_fallback_directly(monkeypatch):
    speech._paid_only_voices.clear()
    calls: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, content: bytes = b""):
            self.status_code = status_code
            self.content = content

        def raise_for_status(self):
            if self.status_code >= 400:
                raise speech.httpx.HTTPStatusError("err", request=None, response=self)

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, params, json, headers):
            calls.append(url.rsplit("/", 1)[-1])
            if url.endswith("/library-voice-id"):
                return FakeResponse(402)
            return FakeResponse(200, b"mp3-bytes")

    monkeypatch.setattr(speech.httpx, "AsyncClient", FakeClient)

    first = asyncio.run(speech.synthesize_speech("Hello", "key", "library-voice-id"))
    second = asyncio.run(speech.synthesize_speech("World", "key", "library-voice-id"))

    assert first == b"mp3-bytes"
    assert second == b"mp3-bytes"
    assert calls == ["library-voice-id", speech.ELEVENLABS_FREE_FALLBACK_VOICE_ID, speech.ELEVENLABS_FREE_FALLBACK_VOICE_ID]
    speech._paid_only_voices.clear()


def test_no_redundant_intent_classification_in_collection_and_confirmation_states(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "phase1-conv.db")
    db.initialize()
    seed_demo_data(db)

    classify_calls: list[str] = []

    def spy_classify(msg: str):
        classify_calls.append(msg)
        from app.agent.provider import RuleBasedProvider
        return RuleBasedProvider().classify_intent(msg)

    monkeypatch.setattr(conversation, "classify_intent", spy_classify)

    r1 = conversation.process_turn(db, None, "I want to book an appointment")
    assert r1["state"] == "collecting_booking"
    assert len(classify_calls) == 1

    # Collection state must NOT call classify_intent
    r2 = conversation.process_turn(db, r1["conversation_id"], "My name is Asha; phone=+919811112222; consultation; 2031-10-10 at 10:00")
    assert r2["state"] == "awaiting_booking_confirmation"
    assert len(classify_calls) == 1

    # Confirmation state must NOT call classify_intent
    r3 = conversation.process_turn(db, r1["conversation_id"], "yes")
    assert r3["completed"] is True
    assert len(classify_calls) == 1


class _FakeDeepgramWS:
    def __init__(self, events: list[str]):
        self._events = list(events)
        self._closed = asyncio.Event()
        self.sent: list[bytes | str] = []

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


def test_ws_rapid_speech_final_events_do_not_drop_responses(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "ws-rapid.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")

    events = [
        json.dumps({
            "type": "Results",
            "is_final": True,
            "speech_final": True,
            "channel": {"alternatives": [{"transcript": "Hello", "confidence": 0.99}]},
        }),
        json.dumps({
            "type": "Results",
            "is_final": True,
            "speech_final": True,
            "channel": {"alternatives": [{"transcript": "What are your opening hours?", "confidence": 0.99}]},
        }),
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

    texts = [m["text"] for m in received if m.get("type") == "assistant_text"]
    assert len(texts) >= 1
    assert any("Monday through Saturday" in t or "SVARA" in t for t in texts)


def test_ws_barge_in_cancels_active_tts_and_prevents_stale_audio(tmp_path: Path, monkeypatch):
    db = Database(tmp_path / "ws-bargein.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-dg-key")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-el-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL")

    async def slow_tts(*args, **kwargs):
        await asyncio.sleep(0.35)
        return b"stale-audio-bytes"

    monkeypatch.setattr(realtime_voice, "synthesize_speech", slow_tts)
    monkeypatch.setattr(realtime_voice, "ensure_shared_voice", lambda *a, **kw: asyncio.sleep(0))
    monkeypatch.setattr(realtime_voice.websockets, "connect", lambda *a, **kw: _FakeDeepgramWS([]))

    received: list[dict] = []
    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=en-IN") as ws:
                received.append(ws.receive_json())  # listening
                ws.send_json({"type": "text_turn", "text": "What are your opening hours?"})
                while True:
                    msg = ws.receive_json()
                    received.append(msg)
                    if msg.get("type") == "assistant_text":
                        break
                ws.send_json({"type": "barge_in"})
                received.append(ws.receive_json())  # listening after barge_in
    finally:
        app.dependency_overrides.clear()

    assert not any(m.get("type") == "audio" for m in received)


def test_lifespan_closes_persistent_tts_client():
    created_clients: list = []

    async def _create():
        client = speech._get_persistent_tts_client()
        created_clients.append(client)
        assert not client.is_closed

    with TestClient(app):
        asyncio.run(_create())

    assert len(created_clients) == 1
    assert created_clients[0].is_closed
    assert speech._persistent_tts_client is None
