import sqlite3
from datetime import date

import pytest

from app.database import Database, SCHEMA
from app.services import BusinessRuleError, book_appointment, cancel_appointment, reschedule_appointment

DAY = date(2030, 2, 4)  # a Monday


def _db(tmp_path):
    database = Database(tmp_path / "t.db")
    database.initialize()
    return database


def _book(database, name, phone, key, time="10:00"):
    return book_appointment(database, customer_name=name, phone=phone, service="consultation",
                            appointment_date=DAY, appointment_time=time, idempotency_key=key)


def test_two_cancellations_in_the_same_slot_do_not_crash(tmp_path):
    database = _db(tmp_path)
    first = _book(database, "Asha", "+911111111111", "key-aaaa-0001")
    cancel_appointment(database, booking_reference=first["booking_reference"], phone="+911111111111")
    second = _book(database, "Ravi", "+912222222222", "key-aaaa-0002")
    result = cancel_appointment(database, booking_reference=second["booking_reference"], phone="+912222222222")
    assert result["status"] == "cancelled"


def test_double_booking_of_an_active_slot_is_still_blocked(tmp_path):
    database = _db(tmp_path)
    _book(database, "Asha", "+911111111111", "key-bbbb-0001")
    with pytest.raises(BusinessRuleError):
        _book(database, "Ravi", "+912222222222", "key-bbbb-0002")


def test_reschedule_into_taken_slot_is_rejected(tmp_path):
    database = _db(tmp_path)
    _book(database, "Asha", "+911111111111", "key-cccc-0001", "10:00")
    other = _book(database, "Ravi", "+912222222222", "key-cccc-0002", "11:00")
    with pytest.raises(BusinessRuleError):
        reschedule_appointment(database, booking_reference=other["booking_reference"], phone="+912222222222",
                               new_date=DAY, new_time="10:00")


def test_legacy_database_is_migrated_without_losing_rows(tmp_path):
    path = tmp_path / "legacy.db"
    legacy = SCHEMA.replace(
        "    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP\n);\n\nCREATE TABLE IF NOT EXISTS appointment_events",
        "    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,\n    UNIQUE (appointment_date, appointment_time, status)\n);\n\nCREATE TABLE IF NOT EXISTS appointment_events", 1)
    assert "UNIQUE (appointment_date, appointment_time, status)" in legacy
    connection = sqlite3.connect(path)
    connection.executescript(legacy)
    connection.execute("INSERT INTO customers (name, phone) VALUES ('Old', '+910000000000')")
    connection.execute("INSERT INTO appointments (booking_reference, customer_id, service, appointment_date, appointment_time, status, idempotency_key) VALUES ('SVR-OLD001', 1, 'consultation', '2030-02-04', '12:00', 'booked', 'legacy-key-1')")
    connection.commit()
    connection.close()

    database = Database(path)
    database.initialize()
    with database.connect() as conn:
        assert conn.execute("SELECT status FROM appointments WHERE booking_reference = 'SVR-OLD001'").fetchone()[0] == "booked"
    assert cancel_appointment(database, booking_reference="SVR-OLD001", phone="+910000000000")["status"] == "cancelled"
    second = _book(database, "New", "+913333333333", "key-dddd-0001", "12:00")
    assert cancel_appointment(database, booking_reference=second["booking_reference"], phone="+913333333333")["status"] == "cancelled"
