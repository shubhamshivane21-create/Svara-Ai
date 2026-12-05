from datetime import date, timedelta
from pathlib import Path

from app.agent import conversation
from app.database import Database
from app.services import book_appointment, seed_demo_data


def _future_weekday(days_ahead: int = 10) -> str:
    target = date.today() + timedelta(days=days_ahead)
    while target.weekday() == 6:  # Sunday is closed
        target += timedelta(days=1)
    return target.isoformat()


def test_booking_unavailable_time_and_switch_to_cancel(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "switch-cancel.db")
    db.initialize()
    seed_demo_data(db)

    target_date = _future_weekday(10)
    book_appointment(
        db,
        customer_name="Existing One",
        phone="+919800000001",
        service="consultation",
        appointment_date=date.fromisoformat(target_date),
        appointment_time="10:00",
        idempotency_key="seed-10",
    )
    book_appointment(
        db,
        customer_name="Existing Two",
        phone="+919800000002",
        service="consultation",
        appointment_date=date.fromisoformat(target_date),
        appointment_time="11:00",
        idempotency_key="seed-11",
    )

    r1 = conversation.process_turn(db, None, "I want to book a consultation")
    assert r1["state"] == "collecting_booking"
    cid = r1["conversation_id"]

    r2 = conversation.process_turn(db, cid, "My name is Rohan")
    assert r2["state"] == "collecting_booking"

    r3 = conversation.process_turn(db, cid, "phone is +919811112233")
    assert r3["state"] == "collecting_booking"

    r4 = conversation.process_turn(db, cid, f"date is {target_date}")
    assert r4["state"] == "collecting_booking"
    assert "time" in r4["response"].lower()

    r5 = conversation.process_turn(db, cid, "10:00")
    assert r5["state"] == "collecting_booking"
    assert "unavailable" in r5["response"].lower()
    assert "Send time=" not in r5["response"]

    r6 = conversation.process_turn(db, cid, "11:00")
    assert r6["state"] == "collecting_booking"
    assert "unavailable" in r6["response"].lower()
    assert "Send time=" not in r6["response"]

    r7 = conversation.process_turn(db, cid, "Please cancel all my appointments.")
    assert r7["state"] == "collecting_cancel"
    assert "unavailable" not in r7["response"].lower()
    assert "cancelled successfully" not in r7["response"].lower()
    assert "booking reference" in r7["response"].lower()


def test_booking_switch_to_reschedule(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "switch-reschedule.db")
    db.initialize()
    seed_demo_data(db)

    target_date = _future_weekday(11)
    book_appointment(
        db,
        customer_name="Existing",
        phone="+919800000003",
        service="consultation",
        appointment_date=date.fromisoformat(target_date),
        appointment_time="10:00",
        idempotency_key="seed-resched",
    )

    r1 = conversation.process_turn(db, None, "Book a consultation")
    cid = r1["conversation_id"]
    conversation.process_turn(db, cid, f"My name is Priya; phone=+919811112244; date={target_date}; time=10:00")

    r_switch = conversation.process_turn(db, cid, "Actually, I want to reschedule.")
    assert r_switch["state"] == "collecting_reschedule"
    assert "reschedule" in r_switch["response"].lower()
    assert "unavailable" not in r_switch["response"].lower()


def test_booking_forget_and_ask_services_then_go_back_to_booking(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "forget-faq-back.db")
    db.initialize()
    seed_demo_data(db)

    target_date = _future_weekday(12)
    book_appointment(
        db,
        customer_name="Existing",
        phone="+919800000004",
        service="consultation",
        appointment_date=date.fromisoformat(target_date),
        appointment_time="10:00",
        idempotency_key="seed-faq",
    )

    r1 = conversation.process_turn(db, None, "Book a consultation")
    cid = r1["conversation_id"]
    conversation.process_turn(db, cid, f"My name is Kabir; phone=+919811112255; date={target_date}; time=10:00")

    r_faq = conversation.process_turn(db, cid, "Forget the booking. What services do you offer?")
    assert r_faq["state"] == "new"
    assert "consultation" in r_faq["response"].lower()
    assert "unavailable" not in r_faq["response"].lower()

    r_back = conversation.process_turn(db, cid, "Go back to booking.")
    assert r_back["state"] == "collecting_booking"
    assert "unavailable" not in r_back["response"].lower()


def test_booking_no_remaining_slots_offers_another_date_without_internal_syntax(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "full-day.db")
    db.initialize()
    seed_demo_data(db)

    target_date = _future_weekday(14)
    idx = 0
    for hour in range(10, 18):
        for minute in ("00", "30"):
            book_appointment(
                db,
                customer_name=f"User {idx}",
                phone=f"+9198000001{idx:02d}",
                service="consultation",
                appointment_date=date.fromisoformat(target_date),
                appointment_time=f"{hour:02d}:{minute}",
                idempotency_key=f"full-{idx}",
            )
            idx += 1

    r1 = conversation.process_turn(db, None, "Book a consultation")
    cid = r1["conversation_id"]
    r2 = conversation.process_turn(
        db,
        cid,
        f"My name is Meera; phone=+919811112266; date={target_date}; time=10:00",
    )
    assert r2["state"] == "collecting_booking"
    assert "available times include: no remaining" not in r2["response"].lower()
    assert "send time=" not in r2["response"].lower()
    assert "another date" in r2["response"].lower()


def test_booking_time_correction_preserves_existing_details(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "time-correction.db")
    db.initialize()
    seed_demo_data(db)

    target_date = _future_weekday(15)
    book_appointment(
        db,
        customer_name="Existing",
        phone="+919800000005",
        service="consultation",
        appointment_date=date.fromisoformat(target_date),
        appointment_time="10:00",
        idempotency_key="seed-corr",
    )

    r1 = conversation.process_turn(db, None, "Book a consultation")
    cid = r1["conversation_id"]
    r2 = conversation.process_turn(
        db,
        cid,
        f"My name is Dev; phone=+919811112277; date={target_date}; time=10:00",
    )
    assert r2["state"] == "collecting_booking"

    r3 = conversation.process_turn(db, cid, "change time to 15:00")
    assert r3["state"] == "awaiting_booking_confirmation"
    assert "Dev" in r3["response"]
    assert target_date in r3["response"]
    assert "15:00" in r3["response"]


def test_time_and_date_extraction_normalization(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert conversation._details("12:30 PM", use_llm=False)["appointment_time"] == "12:30"
    assert conversation._details("10:00", use_llm=False)["appointment_time"] == "10:00"
    assert conversation._details("10:30 AM", use_llm=False)["appointment_time"] == "10:30"
    assert conversation._details("15:00", use_llm=False)["appointment_time"] == "15:00"
    assert conversation._details("12.", use_llm=False)["appointment_time"] == "12:00"
    assert conversation._details("2026-12-06", use_llm=False)["appointment_date"] == "2026-12-06"
    assert conversation._details("20261206", use_llm=False)["appointment_date"] == "2026-12-06"
    tomorrow_iso = (conversation.datetime.now(conversation.TIMEZONE).date() + timedelta(days=1)).isoformat()
    assert conversation._details("tomorrow", use_llm=False)["appointment_date"] == tomorrow_iso


def test_sunday_compact_date_recovers_and_persists_only_after_confirmation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db = Database(tmp_path / "sunday-recovery.db")
    db.initialize()
    seed_demo_data(db)

    sunday = date.today() + timedelta(days=1)
    while sunday.weekday() != 6:
        sunday += timedelta(days=1)
    compact_sunday = sunday.strftime("%Y%m%d")
    next_monday = (sunday + timedelta(days=1)).isoformat()

    r1 = conversation.process_turn(db, None, "I want to book a consultation")
    cid = r1["conversation_id"]
    conversation.process_turn(db, cid, "My name is Aarav")
    conversation.process_turn(db, cid, "phone is +919811119900")
    r4 = conversation.process_turn(db, cid, compact_sunday)
    assert r4["state"] == "collecting_booking"

    r5 = conversation.process_turn(db, cid, "12.")
    assert r5["state"] == "collecting_booking"
    assert "closed on sundays" in r5["response"].lower()
    assert "no remaining times" not in r5["response"].lower()
    assert "send time=" not in r5["response"].lower()

    # Supplying another time without a new date asks for date (does not stay stuck on Sunday)
    r6 = conversation.process_turn(db, cid, "12:30 PM")
    assert r6["state"] == "collecting_booking"
    assert "date" in r6["response"].lower()

    # Supplying a valid weekday checks the preserved/new time and reaches confirmation
    r7 = conversation.process_turn(db, cid, next_monday)
    assert r7["state"] == "awaiting_booking_confirmation"
    assert "Aarav" in r7["response"]
    assert "12:30" in r7["response"]

    # Database must NOT have the appointment before confirmation
    with db.connect() as conn:
        pre_count = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE appointment_date = ? AND appointment_time = '12:30'",
            (next_monday,),
        ).fetchone()[0]
    assert pre_count == 0

    r8 = conversation.process_turn(db, cid, "yes")
    assert r8["completed"] is True
    assert "booked successfully" in r8["response"].lower()

    with db.connect() as conn:
        post_count = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE appointment_date = ? AND appointment_time = '12:30' AND status = 'booked'",
            (next_monday,),
        ).fetchone()[0]
    assert post_count == 1
