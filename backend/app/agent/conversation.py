from datetime import date, datetime, timedelta
import json
import re
import secrets

from ..database import Database
from ..services import (BusinessRuleError, NotFoundOrUnauthorizedError, book_appointment,
                         cancel_appointment, check_availability, reschedule_appointment,
                         verify_customer, TIMEZONE)
from .handoff import request_handoff
from .knowledge import grounded_answer
from .provider import classify_intent, extract_natural_fields

CONFIRMATIONS = {"yes", "yes please", "confirm", "confirmed", "i confirm", "i confirm it"}
PATTERNS = {
    "customer_name": re.compile(r"(?:name\s*(?:is)?\s*[:=]?|i am|i'm)\s*([^;,\n]+)", re.I),
    "phone": re.compile(r"(?:phone|number)\s*(?:is)?\s*[:=]?\s*([+\d\s-]{8,25})", re.I),
    "service": re.compile(r"service\s*(?:is)?\s*[:=]?\s*([a-z_ ]+)", re.I),
    "appointment_date": re.compile(r"(?:date|on)\s*(?:is)?\s*[:=]?\s*(\d{4}-\d{2}-\d{2})", re.I),
    "appointment_time": re.compile(r"(?:time|at)\s*(?:is)?\s*[:=]?\s*(\d{1,2}:\d{2})", re.I),
    "booking_reference": re.compile(r"(?:reference|booking)\s*(?:is)?\s*[:=]?\s*(SVR-[A-Z0-9]+)", re.I),
}
LABELS = {
    "customer_name": "Of course—may I know your name?",
    "phone": "Could you share your registered phone number?",
    "service": "Which service would you like—consultation, device diagnostic, or express repair?",
    "appointment_date": "Which date works best for you (for example, tomorrow or YYYY-MM-DD)?",
    "appointment_time": "What time between 10:00 AM and 6:00 PM would you prefer?",
    "booking_reference": "Could you share your booking reference (such as SVR-DEMO01)?",
}


def _id() -> str:
    return f"conv_{secrets.token_urlsafe(12)}"


def _new(database: Database) -> str:
    identifier = _id()
    with database.connect() as connection:
        connection.execute("INSERT INTO conversations (id, state, context_json) VALUES (?, 'new', '{}')", (identifier,))
    return identifier


def _load(database: Database, identifier: str) -> tuple[str, dict]:
    with database.connect() as connection:
        row = connection.execute("SELECT state, context_json FROM conversations WHERE id = ?", (identifier,)).fetchone()
    if not row:
        raise ValueError("Conversation not found. Start a new conversation.")
    return row["state"], json.loads(row["context_json"])


def _event(database: Database, identifier: str, role: str, content: str) -> None:
    with database.connect() as connection:
        connection.execute("INSERT INTO conversation_events (conversation_id, role, content) VALUES (?, ?, ?)",
                           (identifier, role, content))


def _reply(database: Database, identifier: str, state: str, context: dict, response: str,
           pending_action: str | None = None, completed: bool = False) -> dict:
    with database.connect() as connection:
        connection.execute("UPDATE conversations SET state=?, context_json=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (state, json.dumps(context, sort_keys=True), identifier))
        connection.execute("INSERT INTO conversation_events (conversation_id, role, content) VALUES (?, 'assistant', ?)",
                           (identifier, response))
    return {"conversation_id": identifier, "state": state, "response": response,
            "pending_action": pending_action, "completed": completed}


def _details(message: str) -> dict:
    today = datetime.now(TIMEZONE).date()
    found: dict[str, str] = {}
    for key, pattern in PATTERNS.items():
        matched = pattern.search(message)
        if matched:
            value = matched.group(1).strip()
            found[key] = value.upper() if key == "booking_reference" else value
    ampm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", message, re.I)
    if ampm:
        hour = int(ampm.group(1))
        minute = int(ampm.group(2) or "0")
        meridiem = ampm.group(3).lower()
        if meridiem == "pm" and hour != 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        found["appointment_time"] = f"{hour:02d}:{minute:02d}"
    if len(found.get("appointment_time", "")) == 4:
        found["appointment_time"] = f"0{found['appointment_time']}"
    normalized = message.lower().replace("-", " ")
    for service in ("consultation", "device_diagnostic", "express_repair"):
        if service.replace("_", " ") in normalized:
            found["service"] = service
            break
    direct_reference = re.search(r"\bSVR-[A-Z0-9]+\b", message, re.I)
    if direct_reference:
        found["booking_reference"] = direct_reference.group(0).upper()
    if "appointment_date" not in found and re.search(r"\btomorrow\b", message, re.I):
        found["appointment_date"] = (today + timedelta(days=1)).isoformat()
    elif "appointment_date" not in found and re.search(r"\btoday\b", message, re.I):
        found["appointment_date"] = today.isoformat()
    # Supplement with Gemini natural-language extraction when deterministic patterns leave gaps
    if len(found) < 5:
        for key, value in extract_natural_fields(message, today.isoformat()).items():
            found.setdefault(key, value.upper() if key == "booking_reference" else value)
    return found


def _missing(context: dict, fields: list[str]) -> str | None:
    return next((field for field in fields if not context.get(field)), None)


def _collect_booking(database: Database, identifier: str, context: dict, message: str) -> dict:
    context.update(_details(message))
    required = ["customer_name", "phone", "service", "appointment_date", "appointment_time"]
    absent = _missing(context, required)
    if absent:
        return _reply(database, identifier, "collecting_booking", context, LABELS[absent])
    try:
        result = check_availability(database, context["service"], date.fromisoformat(context["appointment_date"]),
                                    context["appointment_time"])
    except (BusinessRuleError, ValueError) as error:
        return _reply(database, identifier, "collecting_booking", context, f"I could not check that request: {error}")
    if not result["available"]:
        options = ", ".join(result["alternatives"]) or "no remaining times"
        return _reply(database, identifier, "collecting_booking", context,
                      f"That slot is unavailable. Available times include: {options}. Send time=HH:MM.")
    context["idempotency_key"] = f"conversation-{identifier}"
    return _reply(database, identifier, "awaiting_booking_confirmation", context,
                  f"I found availability for {context['service']} on {context['appointment_date']} at {context['appointment_time']} for {context['customer_name']}. Reply yes to confirm.",
                  "book")


def _collect_change(database: Database, identifier: str, context: dict, message: str, action: str) -> dict:
    context.update(_details(message))
    fields = ["booking_reference", "phone"] + ([] if action == "cancel" else ["appointment_date", "appointment_time"])
    absent = _missing(context, fields)
    state = f"collecting_{action}"
    if absent:
        return _reply(database, identifier, state, context, LABELS[absent])
    if not verify_customer(database, context["booking_reference"], context["phone"]):
        return _reply(database, identifier, state, context,
                      "I could not verify that booking reference and phone number. Please check them and try again.")
    if action == "reschedule":
        try:
            result = check_availability(database, "consultation", date.fromisoformat(context["appointment_date"]),
                                        context["appointment_time"])
        except (BusinessRuleError, ValueError) as error:
            return _reply(database, identifier, state, context, f"I could not check that request: {error}")
        if not result["available"]:
            return _reply(database, identifier, state, context, "That new slot is unavailable. Send another time=HH:MM.")
        text = f"Identity verified. Move the appointment to {context['appointment_date']} at {context['appointment_time']}? Reply yes to confirm."
    else:
        text = "Identity verified. Reply yes to cancel this appointment."
    return _reply(database, identifier, f"awaiting_{action}_confirmation", context, text, action)


def _confirm(database: Database, identifier: str, state: str, context: dict, message: str) -> dict:
    cleaned_message = re.sub(r"[.!]", "", message.strip().lower())
    if cleaned_message not in CONFIRMATIONS:
        updates = _details(message)
        if updates and state == "awaiting_booking_confirmation":
            context.update(updates)
            return _collect_booking(database, identifier, context, message)
        if updates and state == "awaiting_reschedule_confirmation":
            context.update(updates)
            return _collect_change(database, identifier, context, message, "reschedule")
        return _reply(database, identifier, state, context, "No change has been made. Reply yes only when you want to confirm.")
    try:
        if state == "awaiting_booking_confirmation":
            result = book_appointment(database, customer_name=context["customer_name"], phone=context["phone"],
                                      service=context["service"], appointment_date=date.fromisoformat(context["appointment_date"]),
                                      appointment_time=context["appointment_time"], idempotency_key=context["idempotency_key"])
            text = f"Booked successfully. Your booking reference is {result['booking_reference']}."
        elif state == "awaiting_reschedule_confirmation":
            result = reschedule_appointment(database, booking_reference=context["booking_reference"], phone=context["phone"],
                                            new_date=date.fromisoformat(context["appointment_date"]), new_time=context["appointment_time"])
            text = f"Rescheduled successfully to {result['appointment_date']} at {result['appointment_time']}."
        else:
            result = cancel_appointment(database, booking_reference=context["booking_reference"], phone=context["phone"])
            text = f"Cancelled successfully. Booking reference: {result['booking_reference']}."
        return _reply(database, identifier, "completed", context, text, completed=True)
    except (BusinessRuleError, NotFoundOrUnauthorizedError, ValueError) as error:
        return _reply(database, identifier, "action_error", context,
                      f"I could not complete that request: {error}. No success has been confirmed.")


def _start_action(database: Database, identifier: str, context: dict, message: str, intent: str) -> dict:
    """Route a new actionable request, including one made after an FAQ fallback."""
    if intent == "greeting":
        name = context.get("customer_name")
        greeting = f"Hello {name}! " if name else "Hello! "
        return _reply(
            database,
            identifier,
            "new",
            context,
            greeting + "I am SVARA, your AI receptionist. How can I help you today—would you like to check hours, ask about services, or book an appointment?",
        )
    if intent == "book":
        booking_context = {"action": "book"}
        if context.get("customer_name"):
            booking_context["customer_name"] = context["customer_name"]
        if context.get("phone"):
            booking_context["phone"] = context["phone"]
        return _collect_booking(database, identifier, booking_context, message)
    if intent == "availability":
        details = _details(message)
        target_date = details.get("appointment_date") or (datetime.now(TIMEZONE).date() + timedelta(days=1)).isoformat()
        target_service = details.get("service") or "consultation"
        target_time = details.get("appointment_time")
        try:
            result = check_availability(database, target_service, date.fromisoformat(target_date), target_time)
        except (BusinessRuleError, ValueError) as error:
            return _reply(database, identifier, "new", context, f"I could not check availability: {error}")
        if target_time:
            if result["available"]:
                return _reply(
                    database,
                    identifier,
                    "new",
                    context,
                    f"Yes, {target_time} on {target_date} is available for {target_service}. Would you like to book it?",
                )
            options = ", ".join(result["alternatives"]) or "no remaining slots"
            return _reply(
                database,
                identifier,
                "new",
                context,
                f"{target_time} on {target_date} is unavailable. Available times include: {options}.",
            )
        options = ", ".join(result["alternatives"][:6]) or "no remaining slots"
        return _reply(
            database,
            identifier,
            "new",
            context,
            f"Available {target_service} slots on {target_date} include: {options}.",
        )
    if intent in {"reschedule", "cancel"}:
        return _reply(database, identifier, f"collecting_{intent}", {"action": intent},
                      f"I can help {intent}. Please provide your booking reference and registered phone" +
                      (", then the new date and time." if intent == "reschedule" else "."))
    if intent == "handoff":
        handoff = request_handoff(database, conversation_id=identifier, reason="Customer requested a human handoff.")
        return _reply(database, identifier, "completed", {},
                      f"I created handoff request {handoff['handoff_reference']}. This is a simulated queue, not a live call transfer.",
                      completed=True)
    intro_details = _details(message)
    if intro_details.get("customer_name") and len(message.split()) <= 6:
        context["customer_name"] = intro_details["customer_name"]
        return _reply(
            database,
            identifier,
            "new",
            context,
            f"Nice to meet you, {context['customer_name']}! How can I assist you today?",
        )
    answer = grounded_answer(message)
    if answer:
        return _reply(database, identifier, "new", context, answer["answer"])
    return _reply(database, identifier, "handoff_offered", context,
                  "I do not have that information in the SVARA Service Studio FAQ. Reply human handoff to create a simulated support request.")


def process_turn(database: Database, conversation_id: str | None, message: str) -> dict:
    identifier = conversation_id or _new(database)
    state, context = _load(database, identifier)
    _event(database, identifier, "user", message)
    intent = classify_intent(message).name
    if state in {"new", "handoff_offered", "completed", "action_error"}:
        # A user may ask an unrelated FAQ question and then ask to book. Do not
        # trap that request in the handoff fallback or force a browser refresh.
        return _start_action(database, identifier, context, message, intent)
    if state == "collecting_booking":
        return _collect_booking(database, identifier, context, message)
    if state == "collecting_reschedule":
        return _collect_change(database, identifier, context, message, "reschedule")
    if state == "collecting_cancel":
        return _collect_change(database, identifier, context, message, "cancel")
    if state.startswith("awaiting_"):
        return _confirm(database, identifier, state, context, message)
    return _reply(database, identifier, state, context, "This conversation is complete. Start a new conversation.", completed=True)
