from datetime import date, datetime, timedelta, timezone
import json
import re
import secrets
import sqlite3
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .database import Database

try:
    TIMEZONE = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    # India has a fixed UTC+05:30 offset and no daylight-saving transition.
    # This keeps local Windows development functional before tzdata is installed.
    TIMEZONE = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
SERVICES = {
    "consultation": {"duration": 30, "label": "Device consultation"},
    "device_diagnostic": {"duration": 45, "label": "Device diagnostic"},
    "express_repair": {"duration": 60, "label": "Express repair"},
}
OPENING_HOUR = 10
CLOSING_HOUR = 18


class BusinessRuleError(ValueError):
    pass


class NotFoundOrUnauthorizedError(ValueError):
    pass


def normalize_service(service: str) -> str:
    normalized = service.strip().lower().replace(" ", "_")
    if normalized not in SERVICES:
        raise BusinessRuleError(f"Unsupported service. Choose one of: {', '.join(SERVICES)}.")
    return normalized


def validate_slot(appointment_date: date, appointment_time: str) -> str:
    if appointment_date < datetime.now(TIMEZONE).date():
        raise BusinessRuleError("Appointments cannot be scheduled in the past.")
    if appointment_date.weekday() == 6:
        raise BusinessRuleError("SVARA Service Studio is closed on Sundays.")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", appointment_time):
        raise BusinessRuleError("Time must use 24-hour HH:MM format.")
    hour, minute = map(int, appointment_time.split(":"))
    if minute not in (0, 30) or not (OPENING_HOUR <= hour < CLOSING_HOUR):
        raise BusinessRuleError("Choose a 30-minute slot between 10:00 and 17:30, Monday to Saturday.")
    return appointment_time


def available_times(database: Database, service: str, appointment_date: date) -> list[str]:
    normalize_service(service)
    day = appointment_date.isoformat()
    with database.connect() as connection:
        rows = connection.execute(
            "SELECT appointment_time FROM appointments WHERE appointment_date = ? AND status = 'booked'", (day,)
        ).fetchall()
    booked = {row["appointment_time"] for row in rows}
    times = [f"{hour:02d}:{minute:02d}" for hour in range(OPENING_HOUR, CLOSING_HOUR) for minute in (0, 30)]
    return [time for time in times if time not in booked]


def check_availability(database: Database, service: str, appointment_date: date, preferred_time: str | None) -> dict:
    normalize_service(service)
    if appointment_date < datetime.now(TIMEZONE).date():
        return {"available": False, "alternatives": [], "reason": "Appointments cannot be scheduled in the past."}
    if appointment_date.weekday() == 6:
        return {"available": False, "alternatives": [], "reason": "SVARA Service Studio is closed on Sundays."}
    alternatives = available_times(database, service, appointment_date)
    if preferred_time:
        validate_slot(appointment_date, preferred_time)
        return {
            "available": preferred_time in alternatives,
            "alternatives": alternatives[:5],
            "reason": None if preferred_time in alternatives else "That slot is already taken.",
        }
    return {"available": bool(alternatives), "alternatives": alternatives[:5], "reason": None}


def _customer_id(connection: sqlite3.Connection, name: str, phone: str) -> int:
    row = connection.execute("SELECT id FROM customers WHERE phone = ?", (phone,)).fetchone()
    if row:
        return row["id"]
    cursor = connection.execute("INSERT INTO customers (name, phone) VALUES (?, ?)", (name.strip(), phone))
    return cursor.lastrowid


def _reference() -> str:
    return f"SVR-{secrets.token_hex(3).upper()}"


def _event(connection: sqlite3.Connection, appointment_id: int, event_type: str, details: dict) -> None:
    connection.execute(
        "INSERT INTO appointment_events (appointment_id, event_type, details) VALUES (?, ?, ?)",
        (appointment_id, event_type, json.dumps(details, sort_keys=True)),
    )


def book_appointment(database: Database, *, customer_name: str, phone: str, service: str, appointment_date: date, appointment_time: str, idempotency_key: str, owner_user_id: int | None = None) -> dict:
    service = normalize_service(service)
    appointment_time = validate_slot(appointment_date, appointment_time)
    with database.connect() as connection:
        existing = connection.execute(
            "SELECT booking_reference, status FROM appointments WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {"booking_reference": existing["booking_reference"], "status": existing["status"], "idempotent_replay": True}
        customer_id = _customer_id(connection, customer_name, phone)
        reference = _reference()
        try:
            cursor = connection.execute(
                """INSERT INTO appointments
                (booking_reference, customer_id, service, appointment_date, appointment_time, status, idempotency_key, owner_user_id)
                VALUES (?, ?, ?, ?, ?, 'booked', ?, ?)""",
                (reference, customer_id, service, appointment_date.isoformat(), appointment_time, idempotency_key, owner_user_id),
            )
        except sqlite3.IntegrityError as error:
            raise BusinessRuleError("That slot was just taken. Please choose another available time.") from error
        _event(connection, cursor.lastrowid, "booked", {"service": service, "date": appointment_date.isoformat(), "time": appointment_time})
    return {"booking_reference": reference, "status": "booked", "idempotent_replay": False}


def verify_customer(database: Database, booking_reference: str, phone: str, owner_user_id: int | None = None) -> bool:
    with database.connect() as connection:
        row = connection.execute(
            """SELECT 1 FROM appointments a JOIN customers c ON c.id = a.customer_id
            WHERE a.booking_reference = ? AND c.phone = ? AND a.status = 'booked'
              AND a.owner_user_id IS ?""",
            (booking_reference.strip().upper(), phone, owner_user_id),
        ).fetchone()
    return bool(row)


def _owned_appointment(connection: sqlite3.Connection, booking_reference: str, phone: str, owner_user_id: int | None) -> sqlite3.Row:
    row = connection.execute(
        """SELECT a.* FROM appointments a JOIN customers c ON c.id = a.customer_id
        WHERE a.booking_reference = ? AND c.phone = ? AND a.status = 'booked'
          AND a.owner_user_id IS ?""",
        (booking_reference.strip().upper(), phone, owner_user_id),
    ).fetchone()
    if not row:
        raise NotFoundOrUnauthorizedError("We could not verify that booking reference and phone number.")
    return row


def reschedule_appointment(database: Database, *, booking_reference: str, phone: str, new_date: date, new_time: str, owner_user_id: int | None = None) -> dict:
    new_time = validate_slot(new_date, new_time)
    with database.connect() as connection:
        appointment = _owned_appointment(connection, booking_reference, phone, owner_user_id)
        if appointment["appointment_date"] == new_date.isoformat() and appointment["appointment_time"] == new_time:
            raise BusinessRuleError("The new slot is the same as the current appointment.")
        try:
            connection.execute(
                "UPDATE appointments SET appointment_date = ?, appointment_time = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_date.isoformat(), new_time, appointment["id"]),
            )
        except sqlite3.IntegrityError as error:
            raise BusinessRuleError("That slot was just taken. Please choose another available time.") from error
        _event(connection, appointment["id"], "rescheduled", {"new_date": new_date.isoformat(), "new_time": new_time})
    return {"booking_reference": appointment["booking_reference"], "status": "booked", "appointment_date": new_date.isoformat(), "appointment_time": new_time}


def cancel_appointment(database: Database, *, booking_reference: str, phone: str, owner_user_id: int | None = None) -> dict:
    with database.connect() as connection:
        appointment = _owned_appointment(connection, booking_reference, phone, owner_user_id)
        connection.execute("UPDATE appointments SET status = 'cancelled', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (appointment["id"],))
        _event(connection, appointment["id"], "cancelled", {})
    return {"booking_reference": appointment["booking_reference"], "status": "cancelled"}


def list_appointments(database: Database, owner_user_id: int | None) -> list[dict]:
    """Return only records owned by the signed-in account, never global demo data."""
    if owner_user_id is None:
        return []
    with database.connect() as connection:
        rows = connection.execute(
            """SELECT a.booking_reference, c.name AS customer_name, a.service,
                      a.appointment_date, a.appointment_time, a.status
               FROM appointments a
               JOIN customers c ON c.id = a.customer_id
               WHERE a.owner_user_id = ?
               ORDER BY a.appointment_date, a.appointment_time""",
            (owner_user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def seed_demo_data(database: Database) -> None:
    with database.connect() as connection:
        existing = connection.execute("SELECT 1 FROM appointments WHERE booking_reference = 'SVR-DEMO01'").fetchone()
        if existing:
            return
        customer_id = _customer_id(connection, "Demo Customer", "+919876543210")
        cursor = connection.execute(
            """INSERT INTO appointments (booking_reference, customer_id, service, appointment_date, appointment_time, status, idempotency_key)
            VALUES ('SVR-DEMO01', ?, 'consultation', '2030-01-15', '11:00', 'booked', 'seed-demo-0001')""",
            (customer_id,),
        )
        _event(connection, cursor.lastrowid, "seeded", {"purpose": "demo reschedule/cancellation"})

