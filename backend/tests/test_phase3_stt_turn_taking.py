from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agent.realtime_voice import deepgram_stream_params
from app.config import get_settings
from app.database import Database
from app.dependencies import get_database
from app.main import app
from app.services import seed_demo_data


def test_deepgram_uses_explicit_supported_locale_mapping():
    settings = SimpleNamespace(deepgram_endpointing_ms=750, deepgram_utterance_end_ms=1300)

    assert deepgram_stream_params("en-IN", settings)["language"] == "en-IN"
    assert deepgram_stream_params("hi-IN", settings)["language"] == "hi"
    assert deepgram_stream_params("mr-IN", settings)["language"] == "mr"


def test_deepgram_turn_timing_is_configurable_and_bounded(monkeypatch):
    monkeypatch.setenv("SVARA_DEEPGRAM_ENDPOINTING_MS", "550")
    monkeypatch.setenv("SVARA_DEEPGRAM_UTTERANCE_END_MS", "1600")
    settings = get_settings()
    params = deepgram_stream_params("en-IN", settings)

    assert params["endpointing"] == "550"
    assert params["utterance_end_ms"] == "1600"

    monkeypatch.setenv("SVARA_DEEPGRAM_ENDPOINTING_MS", "not-a-number")
    monkeypatch.setenv("SVARA_DEEPGRAM_UTTERANCE_END_MS", "99999")
    settings = get_settings()
    assert settings.deepgram_endpointing_ms == 750
    assert settings.deepgram_utterance_end_ms == 1300


def test_unsupported_voice_locale_returns_safe_websocket_error(tmp_path, monkeypatch):
    database = Database(tmp_path / "unsupported-locale.db")
    database.initialize()
    seed_demo_data(database)
    app.dependency_overrides[get_database] = lambda: database
    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-only-key")

    try:
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice?language=fr-FR") as websocket:
                response = websocket.receive_json()
                assert response == {
                    "type": "error",
                    "code": "stt_language_unsupported",
                    "detail": "This voice language is not supported. Choose English, Hindi, or Marathi.",
                }
    finally:
        app.dependency_overrides.clear()
