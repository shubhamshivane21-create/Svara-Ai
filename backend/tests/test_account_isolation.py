from pathlib import Path

from fastapi.testclient import TestClient

from app.database import Database
from app.dependencies import get_database
from app.main import app


ORIGIN = "http://localhost:5173"


def _signup(client: TestClient, email: str) -> None:
    csrf = client.get("/auth/session").json()["csrf_token"]
    response = client.post(
        "/auth/register",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
        json={"email": email, "password": "correct horse battery"},
    )
    assert response.status_code == 201


def test_accounts_cannot_read_or_change_each_others_records(tmp_path: Path):
    database = Database(tmp_path / "account-isolation.db")
    database.initialize()
    app.dependency_overrides[get_database] = lambda: database
    try:
        with TestClient(app) as account_a, TestClient(app) as account_b:
            _signup(account_a, "a@example.com")
            _signup(account_b, "b@example.com")

            created = account_a.post("/appointments", json={
                "customer_name": "Asha Patel",
                "phone": "+919811112222",
                "service": "consultation",
                "appointment_date": "2030-01-16",
                "appointment_time": "10:00",
                "explicit_confirmation": True,
                "idempotency_key": "account-a-booking",
            })
            assert created.status_code == 201
            reference = created.json()["booking_reference"]

            assert len(account_a.get("/appointments").json()["appointments"]) == 1
            assert account_b.get("/appointments").json()["appointments"] == []
            assert account_b.get("/metrics/summary").json()["sample_size"] == 0

            conversation = account_a.post("/conversations/turn", json={
                "message": "What are your opening hours?",
            })
            assert conversation.status_code == 200
            blocked_conversation = account_b.post("/conversations/turn", json={
                "conversation_id": conversation.json()["conversation_id"],
                "message": "Continue that chat",
            })
            assert blocked_conversation.status_code == 400

            denied = account_b.post("/appointments/cancel", json={
                "booking_reference": reference,
                "phone": "+919811112222",
                "explicit_confirmation": True,
            })
            assert denied.status_code == 400
            assert account_a.get("/appointments").json()["appointments"][0]["status"] == "booked"

            anonymous = TestClient(app)
            try:
                assert anonymous.get("/appointments").json()["appointments"] == []
            finally:
                anonymous.close()
    finally:
        app.dependency_overrides.clear()
