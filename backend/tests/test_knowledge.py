import pytest

from app.agent.knowledge import grounded_answer
from app.agent.conversation import _human_helpful_reply

OUT_OF_KB = [
    "What is the capital of France?",
    "Do you repair iPhone screens for free?",
    "What is the price of a laptop battery replacement?",
    "Who is the owner of this studio?",
    "Do you offer a warranty on repairs?",
    "Can I pay by credit card or UPI?",
    "Is there parking near the studio?",
    "Do you provide home pickup service?",
]

IN_KB = [
    ("What time do you open on Sunday?", "hours-and-booking-policy"),
    ("What are your opening hours?", "hours-and-booking-policy"),
    ("what are your hours", "hours-and-booking-policy"),
    ("Are you open on Sundays?", "hours-and-booking-policy"),
    ("mujhe batao studio kab khula hai", "hours-and-booking-policy"),
    ("How much does a consultation cost?", "services"),
    ("How much is a device diagnostic?", "services"),
    ("How long is an express repair?", "services"),
]


@pytest.mark.parametrize("question", OUT_OF_KB)
def test_out_of_knowledge_base_questions_are_not_answered(question):
    assert grounded_answer(question) is None


@pytest.mark.parametrize("question,source", IN_KB)
def test_in_knowledge_base_questions_are_grounded_in_the_right_section(question, source):
    answer = grounded_answer(question)
    assert answer is not None
    assert answer["sources"][0]["id"] == source


def test_uploaded_knowledge_document_is_indexed_and_searchable(tmp_path, monkeypatch):
    import app.agent.knowledge as kb

    monkeypatch.setattr(kb, "UPLOADS_DIR", tmp_path)
    saved = kb.save_uploaded_document(
        "holiday_hours.md",
        "## Holiday Schedule\n\nThe studio is closed on Republic Day and Diwali.",
    )
    assert saved["filename"] == "holiday_hours.md"
    assert saved["chunks"] == 1

    answer = grounded_answer("Are you open on Diwali?")
    assert answer is not None
    assert "Republic Day and Diwali" in answer["answer"]
    assert answer["sources"][0]["id"] == "holiday_hours:holiday-schedule"


def test_twilio_twiml_endpoint_returns_stream_xml():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        response = client.post("/telephony/twilio/voice")
    assert response.status_code == 200
    assert "application/xml" in response.headers["content-type"]
    assert "<Stream" in response.text
    assert "/ws/telephony/twilio" in response.text


def test_receptionist_handles_small_talk_without_making_up_studio_details():
    assert "You're welcome" in (_human_helpful_reply("Thanks!") or "")
    assert "earliest available appointment" in (_human_helpful_reply("I need help urgently") or "")
    assert _human_helpful_reply("Do you offer overnight repair?") is None
