from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import Database
from app.main import app, get_database
from app.mcp.tools import TOOL_DEFINITIONS, call_tool
from app.services import BusinessRuleError, TIMEZONE, seed_demo_data


def client_for(tmp_path: Path) -> TestClient:
    database = Database(tmp_path / "test.db")
    database.initialize()
    seed_demo_data(database)
    app.dependency_overrides[get_database] = lambda: database
    return TestClient(app)


def booking_payload(key: str = "request-0001") -> dict:
    return {
        "customer_name": "Asha Patel",
        "phone": "+919811112222",
        "service": "consultation",
        "appointment_date": "2030-01-16",
        "appointment_time": "10:00",
        "explicit_confirmation": True,
        "idempotency_key": key,
    }


def test_booking_conflict_and_idempotency(tmp_path):
    with client_for(tmp_path) as client:
        first = client.post("/appointments", json=booking_payload())
        assert first.status_code == 201
        replay = client.post("/appointments", json=booking_payload())
        assert replay.status_code == 201
        assert replay.json()["booking_reference"] == first.json()["booking_reference"]
        conflict = client.post("/appointments", json={**booking_payload("request-0002"), "phone": "+919822223333"})
        assert conflict.status_code == 400


def test_reschedule_requires_verified_owner_and_updates_slot(tmp_path):
    with client_for(tmp_path) as client:
        created = client.post("/appointments", json=booking_payload()).json()
        denied = client.post("/appointments/reschedule", json={
            "booking_reference": created["booking_reference"], "phone": "+919800000000", "new_date": "2030-01-16", "new_time": "11:00", "explicit_confirmation": True,
        })
        assert denied.status_code == 400
        updated = client.post("/appointments/reschedule", json={
            "booking_reference": created["booking_reference"], "phone": "+919811112222", "new_date": "2030-01-16", "new_time": "11:00", "explicit_confirmation": True,
        })
        assert updated.status_code == 200
        assert updated.json()["appointment_time"] == "11:00"


def test_cancellation_requires_confirmation_and_changes_status(tmp_path):
    with client_for(tmp_path) as client:
        created = client.post("/appointments", json=booking_payload()).json()
        invalid = client.post("/appointments/cancel", json={"booking_reference": created["booking_reference"], "phone": "+919811112222", "explicit_confirmation": False})
        assert invalid.status_code == 422
        cancelled = client.post("/appointments/cancel", json={"booking_reference": created["booking_reference"], "phone": "+919811112222", "explicit_confirmation": True})
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"


def test_conversation_booking_requires_explicit_confirmation(tmp_path):
    with client_for(tmp_path) as client:
        started = client.post("/conversations/turn", json={"message": "I want to book an appointment"})
        conversation_id = started.json()["conversation_id"]
        details = client.post("/conversations/turn", json={
            "conversation_id": conversation_id,
            "message": "name=Asha Patel; phone=+919811112222; service=consultation; date=2030-01-16; time=10:00",
        })
        assert details.json()["state"] == "awaiting_booking_confirmation"
        not_confirmed = client.post("/conversations/turn", json={"conversation_id": conversation_id, "message": "not yet"})
        assert not_confirmed.json()["completed"] is False
        confirmed = client.post("/conversations/turn", json={"conversation_id": conversation_id, "message": "yes"})
        assert confirmed.json()["completed"] is True
        assert "Booked successfully" in confirmed.json()["response"]


def test_conversation_rejects_unverified_cancellation(tmp_path):
    with client_for(tmp_path) as client:
        started = client.post("/conversations/turn", json={"message": "Please cancel my appointment"})
        conversation_id = started.json()["conversation_id"]
        result = client.post("/conversations/turn", json={
            "conversation_id": conversation_id,
            "message": "reference=SVR-DEMO01; phone=+919800000000",
        })
        assert result.json()["state"] == "collecting_cancel"
        assert "could not verify" in result.json()["response"]


def test_knowledge_search_and_grounded_faq_answer(tmp_path):
    with client_for(tmp_path) as client:
        search = client.post("/knowledge/search", json={"query": "What are your opening hours?"})
        assert search.status_code == 200
        assert search.json()["results"][0]["source_id"] == "hours-and-booking-policy"
        conversation = client.post("/conversations/turn", json={"message": "What are your opening hours?"})
        assert "Monday through Saturday" in conversation.json()["response"]
        assert "FAQ" in conversation.json()["response"]


def test_unknown_question_offers_and_creates_simulated_handoff(tmp_path):
    with client_for(tmp_path) as client:
        unknown = client.post("/conversations/turn", json={"message": "Do you sell home insurance?"})
        assert unknown.json()["state"] == "handoff_offered"
        assert "do not have" in unknown.json()["response"]
        handoff = client.post("/conversations/turn", json={
            "conversation_id": unknown.json()["conversation_id"],
            "message": "human handoff",
        })
        assert handoff.json()["completed"] is True
        assert "HND-" in handoff.json()["response"]
        assert "simulated queue" in handoff.json()["response"]
        queue = client.get("/handoffs")
        assert queue.status_code == 200
        assert queue.json()["mode"] == "simulated queue"
        assert queue.json()["handoffs"][0]["handoff_reference"].startswith("HND-")


def test_booking_request_escapes_faq_fallback_and_accepts_natural_details(tmp_path):
    with client_for(tmp_path) as client:
        unknown = client.post("/conversations/turn", json={"message": "Do you sell home insurance?"}).json()
        started = client.post("/conversations/turn", json={
            "conversation_id": unknown["conversation_id"], "message": "Please book my appointment",
        }).json()
        assert started["state"] == "collecting_booking"
        details = client.post("/conversations/turn", json={
            "conversation_id": unknown["conversation_id"],
            "message": "My name is Asha Patel; my phone is +919811112222; consultation; on 2030-01-16 at 10:00",
        }).json()
        assert details["state"] == "awaiting_booking_confirmation"
        completed = client.post("/conversations/turn", json={
            "conversation_id": unknown["conversation_id"], "message": "yes please",
        }).json()
        assert completed["completed"] is True
        assert "Booked successfully" in completed["response"]


def test_completed_conversation_can_start_a_new_faq_or_handoff_request(tmp_path):
    with client_for(tmp_path) as client:
        handoff = client.post("/conversations/turn", json={"message": "I need a human"}).json()
        assert handoff["completed"] is True
        faq = client.post("/conversations/turn", json={
            "conversation_id": handoff["conversation_id"], "message": "What are your opening hours?",
        }).json()
        assert "Monday through Saturday" in faq["response"]


def test_dashboard_returns_authoritative_saved_appointments(tmp_path):
    with client_for(tmp_path) as client:
        response = client.get("/appointments")
        assert response.status_code == 200
        appointment = response.json()["appointments"][0]
        assert appointment["booking_reference"] == "SVR-DEMO01"
        assert appointment["status"] == "booked"


def test_mcp_tools_share_service_rules_and_require_confirmation(tmp_path):
    database = Database(tmp_path / "mcp.db")
    database.initialize()
    seed_demo_data(database)
    names = {tool["name"] for tool in TOOL_DEFINITIONS}
    assert {"check_availability", "book_appointment", "cancel_appointment"}.issubset(names)
    rejected = call_tool(database, "book_appointment", {
        "customer_name": "MCP User", "phone": "+919833334444", "service": "consultation",
        "date": "2030-01-16", "time": "10:00", "idempotency_key": "mcp-book-0001",
        "explicit_confirmation": False,
    })
    assert "Explicit confirmation" in rejected["error"]
    booked = call_tool(database, "book_appointment", {
        "customer_name": "MCP User", "phone": "+919833334444", "service": "consultation",
        "date": "2030-01-16", "time": "10:00", "idempotency_key": "mcp-book-0001",
        "explicit_confirmation": True,
    })
    assert booked["status"] == "booked"


def test_metrics_summary_records_conversation_turns(tmp_path):
    with client_for(tmp_path) as client:
        client.post("/conversations/turn", json={"message": "What are your opening hours?"})
        summary = client.get("/metrics/summary")
        assert summary.status_code == 200
        assert summary.json()["sample_size"] == 1
        assert summary.json()["average_turn_latency_ms"] is not None
        assert "not measured" in summary.json()["estimated_cost"]


def test_conversation_resolves_tomorrow_in_asia_kolkata(tmp_path):
    with client_for(tmp_path) as client:
        started = client.post("/conversations/turn", json={"message": "I want to book an appointment"})
        tomorrow = (datetime.now(TIMEZONE).date() + timedelta(days=1)).isoformat()
        details = client.post("/conversations/turn", json={
            "conversation_id": started.json()["conversation_id"],
            "message": "name=Asha Patel; phone=+919811112222; service=consultation; tomorrow; time=10:00",
        })
        assert tomorrow in details.json()["response"] or "unavailable" in details.json()["response"].lower()


def test_judge_booking_persists_to_dashboard_only_after_confirmation(tmp_path):
    with client_for(tmp_path) as client:
        start = client.post("/conversations/turn", json={"message": "book an appointment"}).json()
        details = client.post("/conversations/turn", json={
            "conversation_id": start["conversation_id"],
            "message": "name=Judge Customer; phone=+919855556666; service=consultation; date=2030-01-17; time=10:00",
        }).json()
        assert details["state"] == "awaiting_booking_confirmation"
        before = client.get("/appointments").json()["appointments"]
        assert not any(item["customer_name"] == "Judge Customer" for item in before)
        complete = client.post("/conversations/turn", json={
            "conversation_id": start["conversation_id"], "message": "yes",
        }).json()
        assert complete["completed"] is True
        after = client.get("/appointments").json()["appointments"]
        assert any(item["customer_name"] == "Judge Customer" and item["status"] == "booked" for item in after)


def test_judge_unavailable_slot_offers_alternatives_without_booking(tmp_path):
    with client_for(tmp_path) as client:
        client.post("/appointments", json={
            **booking_payload("occupied-slot-0001"), "appointment_date": "2030-01-17", "appointment_time": "10:00",
        })
        start = client.post("/conversations/turn", json={"message": "book an appointment"}).json()
        reply = client.post("/conversations/turn", json={
            "conversation_id": start["conversation_id"],
            "message": "name=Another Customer; phone=+919877778888; service=consultation; date=2030-01-17; time=10:00",
        }).json()
        assert reply["state"] == "collecting_booking"
        assert "unavailable" in reply["response"].lower()
        assert "10:30" in reply["response"]


def test_judge_backend_error_never_returns_false_success(tmp_path, monkeypatch):
    import app.agent.conversation as conversation

    with client_for(tmp_path) as client:
        start = client.post("/conversations/turn", json={"message": "book an appointment"}).json()
        client.post("/conversations/turn", json={
            "conversation_id": start["conversation_id"],
            "message": "name=Error Case; phone=+919899990000; service=consultation; date=2030-01-18; time=10:00",
        })

        def fail_booking(*args, **kwargs):
            raise BusinessRuleError("Simulated backend timeout.")

        monkeypatch.setattr(conversation, "book_appointment", fail_booking)
        failed = client.post("/conversations/turn", json={
            "conversation_id": start["conversation_id"], "message": "yes",
        }).json()
        assert failed["state"] == "action_error"
        assert "No success has been confirmed" in failed["response"]
        assert "Booked successfully" not in failed["response"]


def test_speech_transcription_uses_backend_provider_without_exposing_key(tmp_path, monkeypatch):
    import app.agent.speech as speech

    monkeypatch.setenv("DEEPGRAM_API_KEY", "test-only-private-key")
    forwarded = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": {"channels": [{"alternatives": [{
                "transcript": "Book an appointment", "confidence": 0.88,
            }]}]}}

    class FakeClient:
        def __init__(self, timeout):
            assert timeout == 30.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, params, content, headers):
            forwarded.update(url=url, params=params, content=content, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(speech.httpx, "AsyncClient", FakeClient)
    with client_for(tmp_path) as client:
        response = client.post("/speech/transcribe", content=b"sample audio",
                               headers={"content-type": "audio/webm;codecs=opus"})

    assert response.status_code == 200
    assert response.json() == {"transcript": "Book an appointment", "confidence": 0.88}
    assert forwarded["url"] == speech.DEEPGRAM_ENDPOINT
    assert forwarded["params"]["language"] == "en-IN"
    assert forwarded["content"] == b"sample audio"
    assert forwarded["headers"]["Authorization"] == "Token test-only-private-key"
    assert "test-only-private-key" not in response.text


def test_speech_transcription_requires_provider_and_audio_content_type(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    with client_for(tmp_path) as client:
        missing_provider = client.post("/speech/transcribe", content=b"audio",
                                       headers={"content-type": "audio/webm"})
        monkeypatch.setenv("DEEPGRAM_API_KEY", "test-only-private-key")
        invalid_type = client.post("/speech/transcribe", content=b"audio",
                                   headers={"content-type": "text/plain"})

    assert missing_provider.status_code == 503
    assert "text input" in missing_provider.json()["detail"]
    assert invalid_type.status_code == 415


def test_elevenlabs_speech_uses_server_credentials_and_selected_voice(tmp_path, monkeypatch):
    import app.agent.speech as speech

    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-only-private-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "selected-test-voice")
    forwarded = {}

    class FakeResponse:
        content = b"fake-mp3-audio"

        def raise_for_status(self):
            pass

    class FakeClient:
        def __init__(self, timeout):
            assert timeout == 45.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, params, json, headers):
            forwarded.update(url=url, params=params, json=json, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(speech.httpx, "AsyncClient", FakeClient)
    with client_for(tmp_path) as client:
        response = client.post("/speech/synthesize", json={"text": "Hello from SVARA."})
        provider = client.get("/providers/status").json()["providers"]["text_to_speech"]

    assert response.status_code == 200
    assert response.content == b"fake-mp3-audio"
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["cache-control"] == "no-store"
    assert forwarded["url"] == f"{speech.ELEVENLABS_ENDPOINT}/selected-test-voice"
    assert forwarded["params"]["output_format"] == "mp3_44100_128"
    assert forwarded["json"]["text"] == "Hello from SVARA."
    assert forwarded["headers"]["xi-api-key"] == "test-only-private-key"
    assert provider["provider"] == "elevenlabs"
    assert provider["configured"] is True
    assert "test-only-private-key" not in str(provider)


def test_elevenlabs_speech_requires_both_credentials_and_valid_text(tmp_path, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    with client_for(tmp_path) as client:
        missing_provider = client.post("/speech/synthesize", json={"text": "Hello"})
        blank_text = client.post("/speech/synthesize", json={"text": "   "})

    assert missing_provider.status_code == 503
    assert "not configured" in missing_provider.json()["detail"]
    assert blank_text.status_code == 422

