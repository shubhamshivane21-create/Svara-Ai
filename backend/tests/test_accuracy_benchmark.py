from pathlib import Path
from fastapi.testclient import TestClient

from app.agent.conversation import _details
from app.agent.provider import RuleBasedProvider
from app.database import Database
from app.dependencies import get_database
from app.main import app
from app.services import seed_demo_data


INTENT_DATASET = [
    ("Hello", "greeting"),
    ("Hi there", "greeting"),
    ("Good morning", "greeting"),
    ("What are your opening hours?", "faq"),
    ("Are you open on Sundays?", "faq"),
    ("Where are you located?", "faq"),
    ("What services do you offer?", "faq"),
    ("How much does a consultation cost?", "faq"),
    ("How much is a device diagnostic?", "faq"),
    ("What is your cancellation policy?", "faq"),
    ("Do you offer a warranty on repairs?", "faq"),
    ("Is there parking near the studio?", "faq"),
    ("Is 4 PM available?", "availability"),
    ("Check availability for tomorrow at 11:00", "availability"),
    ("Do you have any free slots tomorrow?", "availability"),
    ("I want to book an appointment.", "book"),
    ("Book a consultation tomorrow at 4 PM.", "book"),
    ("Schedule an express repair on 2031-08-15 at 15:00", "book"),
    ("Reserve a device diagnostic slot for me", "book"),
    ("Reschedule my appointment.", "reschedule"),
    ("Can I move my booking to Friday?", "reschedule"),
    ("Change my appointment time to 5 PM", "reschedule"),
    ("Cancel my appointment.", "cancel"),
    ("Please cancel booking SVR-DEMO01", "cancel"),
    ("I want to speak to a human.", "handoff"),
    ("Connect me to an agent please", "handoff"),
    ("human handoff", "handoff"),
    ("I need a person to help me", "handoff"),
    ("How long is an express repair?", "faq"),
    ("Can I pay by UPI?", "faq"),
]


def test_intent_accuracy_meets_target_on_30_phrase_dataset():
    provider = RuleBasedProvider()
    correct = sum(1 for phrase, expected in INTENT_DATASET if provider.classify_intent(phrase).name == expected)
    accuracy = correct / len(INTENT_DATASET)
    assert len(INTENT_DATASET) == 30
    assert accuracy >= 0.90, f"Intent accuracy {accuracy:.1%} below 90%"


def test_entity_extraction_and_multiturn_correction_workflow(tmp_path: Path):
    db = Database(tmp_path / "bench.db")
    db.initialize()
    seed_demo_data(db)
    app.dependency_overrides[get_database] = lambda: db
    try:
        with TestClient(app) as client:
            r1 = client.post("/conversations/turn", json={"message": "My name is Shubham."}).json()
            assert "Shubham" in r1["response"]
            cid = r1["conversation_id"]

            r2 = client.post("/conversations/turn", json={
                "conversation_id": cid,
                "message": "Book a consultation on 2031-09-10 at 4 PM; phone=+919811112222",
            }).json()
            assert r2["state"] == "awaiting_booking_confirmation"
            assert "16:00" in r2["response"]

            # Correction mid-confirmation
            r3 = client.post("/conversations/turn", json={
                "conversation_id": cid,
                "message": "Actually, make it 5 PM",
            }).json()
            assert r3["state"] == "awaiting_booking_confirmation"
            assert "17:00" in r3["response"]

            r4 = client.post("/conversations/turn", json={"conversation_id": cid, "message": "yes"}).json()
            assert r4["completed"] is True
            assert "Booked successfully" in r4["response"]
    finally:
        app.dependency_overrides.clear()


def test_entity_extraction_details():
    d = _details("My name is Asha Patel; phone +919811112222; express repair on 2031-09-10 at 4:30 pm")
    assert d["customer_name"] == "Asha Patel"
    assert d["service"] == "express_repair"
    assert d["appointment_date"] == "2031-09-10"
    assert d["appointment_time"] == "16:30"
