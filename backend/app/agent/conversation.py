from datetime import date, datetime, timedelta
import json
import logging
import re
import secrets
from time import perf_counter

from ..database import Database
from ..services import (BusinessRuleError, NotFoundOrUnauthorizedError, book_appointment,
                         cancel_appointment, check_availability, reschedule_appointment,
                         verify_customer, TIMEZONE)
from .handoff import request_handoff
from .knowledge import grounded_answer
from .provider import classify_intent, extract_natural_fields

logger = logging.getLogger(__name__)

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


def _human_helpful_reply(message: str) -> str | None:
    """Handle ordinary conversational turns without inventing business facts."""
    text = message.strip().lower()
    if re.fullmatch(r"(?:thanks|thank you|thankyou|thx)[!. ]*", text):
        return "You're welcome. I can help with studio hours, services, availability, bookings, or a human handoff."
    if re.fullmatch(r"(?:bye|goodbye|see you|that is all)[!. ]*", text):
        return "You're welcome. Take care, and feel free to return whenever you need help with an appointment."
    if re.search(r"\b(who are you|what can you do|how can you help)\b", text):
        return (
            "I am SVARA, the SVARA Service Studio receptionist. I can answer documented studio questions, "
            "check availability, help book an appointment, and safely manage an existing booking after verification."
        )
    if re.search(r"\b(urgent\w*|emergency|as soon as possible|right away)\b", text):
        return (
            "I understand this is urgent. I can check the earliest available appointment now. "
            "For a repair quote, the studio needs to diagnose the device first."
        )
    return None


def _id() -> str:
    return f"conv_{secrets.token_urlsafe(12)}"


def _new(database: Database, owner_user_id: int | None) -> str:
    identifier = _id()
    with database.connect() as connection:
        connection.execute("INSERT INTO conversations (id, state, context_json, owner_user_id) VALUES (?, 'new', '{}', ?)", (identifier, owner_user_id))
    return identifier


def _load(database: Database, identifier: str, owner_user_id: int | None) -> tuple[str, dict]:
    with database.connect() as connection:
        row = connection.execute("SELECT state, context_json FROM conversations WHERE id = ? AND owner_user_id IS ?", (identifier, owner_user_id)).fetchone()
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


def _details(message: str, *, use_llm: bool = True) -> dict:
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
    if "appointment_time" not in found:
        bare_time = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", message)
        if bare_time:
            found["appointment_time"] = f"{int(bare_time.group(1)):02d}:{bare_time.group(2)}"
        else:
            bare_hour = re.fullmatch(r"\s*(1[0-7]|[1-5])[.]?\s*", message)
            if bare_hour:
                hour = int(bare_hour.group(1))
                if 1 <= hour <= 5:
                    hour += 12
                found["appointment_time"] = f"{hour:02d}:00"
    normalized = message.lower().replace("-", " ")
    for service in ("consultation", "device_diagnostic", "express_repair"):
        if service.replace("_", " ") in normalized:
            found["service"] = service
            break
    direct_reference = re.search(r"\bSVR-[A-Z0-9]+\b", message, re.I)
    if direct_reference:
        found["booking_reference"] = direct_reference.group(0).upper()
    if "appointment_date" not in found:
        iso_date = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", message)
        if iso_date:
            try:
                found["appointment_date"] = date.fromisoformat(iso_date.group(1)).isoformat()
            except ValueError:
                pass
    if "appointment_date" not in found:
        compact_date = re.search(r"(?<![+\d])(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", message)
        if compact_date:
            try:
                found["appointment_date"] = date(
                    int(compact_date.group(1)), int(compact_date.group(2)), int(compact_date.group(3))
                ).isoformat()
            except ValueError:
                pass
    if "appointment_date" not in found and re.search(r"\btomorrow\b", message, re.I):
        found["appointment_date"] = (today + timedelta(days=1)).isoformat()
    elif "appointment_date" not in found and re.search(r"\btoday\b", message, re.I):
        found["appointment_date"] = today.isoformat()
    # Supplement with Gemini natural-language extraction only when needed
    if use_llm and len(found) < 5:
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
        context.pop("appointment_time", None)
        return _reply(database, identifier, "collecting_booking", context, f"I could not check that request: {error}")
    if not result["available"]:
        bad_date = context.get("appointment_date")
        context.pop("appointment_time", None)
        alternatives = result.get("alternatives") or []
        if alternatives:
            options = ", ".join(alternatives)
            return _reply(
                database,
                identifier,
                "collecting_booking",
                context,
                f"That time is unavailable. Available times on {bad_date} include: {options}. Which time would you like?",
            )
        reason = result.get("reason") or ""
        if "closed on sundays" in reason.lower() or "in the past" in reason.lower():
            context.pop("appointment_date", None)
            return _reply(
                database,
                identifier,
                "collecting_booking",
                context,
                f"{bad_date} is unavailable: {reason} Please choose another date, Monday through Saturday.",
            )
        return _reply(
            database,
            identifier,
            "collecting_booking",
            context,
            f"That time is unavailable, and there are no remaining slots on {bad_date}. Please choose another date.",
        )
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
            context.pop("appointment_time", None)
            return _reply(database, identifier, state, context, f"I could not check that request: {error}")
        if not result["available"]:
            context.pop("appointment_time", None)
            alternatives = result.get("alternatives") or []
            if alternatives:
                options = ", ".join(alternatives)
                return _reply(
                    database,
                    identifier,
                    state,
                    context,
                    f"That new slot is unavailable. Available times on {context['appointment_date']} include: {options}. Which time would you like?",
                )
            return _reply(
                database,
                identifier,
                state,
                context,
                f"That new slot is unavailable, and there are no remaining slots on {context['appointment_date']}. Please choose another date.",
            )
        text = f"Identity verified. Move the appointment to {context['appointment_date']} at {context['appointment_time']}? Reply yes to confirm."
    else:
        text = "Identity verified. Reply yes to cancel this appointment."
    return _reply(database, identifier, f"awaiting_{action}_confirmation", context, text, action)


def _confirm(database: Database, identifier: str, state: str, context: dict, message: str, owner_user_id: int | None) -> dict:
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
                                      appointment_time=context["appointment_time"], idempotency_key=context["idempotency_key"], owner_user_id=owner_user_id)
            text = f"Booked successfully. Your booking reference is {result['booking_reference']}."
        elif state == "awaiting_reschedule_confirmation":
            result = reschedule_appointment(database, booking_reference=context["booking_reference"], phone=context["phone"],
                                            new_date=date.fromisoformat(context["appointment_date"]), new_time=context["appointment_time"], owner_user_id=owner_user_id)
            text = f"Rescheduled successfully to {result['appointment_date']} at {result['appointment_time']}."
        else:
            result = cancel_appointment(database, booking_reference=context["booking_reference"], phone=context["phone"], owner_user_id=owner_user_id)
            text = f"Cancelled successfully. Booking reference: {result['booking_reference']}."
        return _reply(database, identifier, "completed", context, text, completed=True)
    except (BusinessRuleError, NotFoundOrUnauthorizedError, ValueError) as error:
        return _reply(database, identifier, "action_error", context,
                      f"I could not complete that request: {error}. No success has been confirmed.")


def _start_action(database: Database, identifier: str, context: dict, message: str, intent: str, owner_user_id: int | None) -> dict:
    """Route a new actionable request, including one made after an FAQ fallback."""
    if intent == "greeting":
        intro = _details(message, use_llm=False)
        if intro.get("customer_name"):
            context["customer_name"] = intro["customer_name"]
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
            alternatives = result.get("alternatives") or []
            if alternatives:
                options = ", ".join(alternatives)
                return _reply(
                    database,
                    identifier,
                    "new",
                    context,
                    f"{target_time} on {target_date} is unavailable. Available times include: {options}.",
                )
            return _reply(
                database,
                identifier,
                "new",
                context,
                f"{target_time} on {target_date} is unavailable, and there are no remaining slots on {target_date}. Would you like to check another date?",
            )
        alternatives = result.get("alternatives") or []
        if alternatives:
            options = ", ".join(alternatives[:6])
            return _reply(
                database,
                identifier,
                "new",
                context,
                f"Available {target_service} slots on {target_date} include: {options}.",
            )
        return _reply(
            database,
            identifier,
            "new",
            context,
            f"There are no available {target_service} slots on {target_date}. Would you like to check another date?",
        )
    if intent in {"reschedule", "cancel"}:
        return _reply(database, identifier, f"collecting_{intent}", {"action": intent},
                      f"I can help {intent}. Please provide your booking reference and registered phone" +
                      (", then the new date and time." if intent == "reschedule" else "."))
    if intent == "handoff":
        handoff = request_handoff(database, conversation_id=identifier, reason="Customer requested a human handoff.", owner_user_id=owner_user_id)
        return _reply(database, identifier, "completed", {},
                      f"I created handoff request {handoff['handoff_reference']}. This is a simulated queue, not a live call transfer.",
                      completed=True)
    intro_details = _details(message, use_llm=False)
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
    helpful_reply = _human_helpful_reply(message)
    if helpful_reply:
        return _reply(database, identifier, "new", context, helpful_reply)
    return _reply(database, identifier, "handoff_offered", context,
                  "I do not have confirmed information about that, so I do not want to guess. I can help with hours, services, availability, bookings, or a human handoff.")


_ABANDON_PATTERN = re.compile(
    r"^\s*(?:forget(?:\s+(?:the|this|my))?\s+(?:booking|appointment|reschedule|cancel(?:lation)?|it)|"
    r"never\s*mind(?:\s+(?:the|this|my)\s+(?:booking|appointment|reschedule|cancel(?:lation)?|it))?|"
    r"drop\s+(?:the|this|my)\s+(?:booking|appointment|reschedule|cancel(?:lation)?|it)|"
    r"stop\s+(?:the|this|my)\s+(?:booking|appointment|reschedule|cancel(?:lation)?)|"
    r"start\s+over)[.,!?\s]*",
    re.I,
)


def _reset_flow_context(context: dict) -> dict:
    return {k: v for k, v in context.items() if k in {"customer_name", "phone"}}


def _detect_intent_switch(state: str, message: str) -> tuple[str, str] | None:
    """Detect explicit intent switches during active collection/confirmation states."""
    lower = message.lower().strip()
    if state.startswith("awaiting_"):
        cleaned_confirm = re.sub(r"[.!]", "", lower)
        if cleaned_confirm in CONFIRMATIONS:
            return None

    abandon_match = _ABANDON_PATTERN.match(message)
    if abandon_match:
        remainder = message[abandon_match.end():].strip()
        if not remainder:
            return ("reset", message)
        rem_lower = remainder.lower()
        if re.search(r"\b(human|handoff|representative)\b", rem_lower) or re.search(
            r"\b(speak|talk|connect)\b.*\b(person|agent|human)\b", rem_lower
        ):
            return ("handoff", remainder)
        if re.search(r"\b(cancel|cancellation)\b", rem_lower) and not re.search(r"\bpolicy\b", rem_lower):
            return ("cancel", remainder)
        if re.search(r"\b(reschedule|postpone)\b", rem_lower):
            return ("reschedule", remainder)
        if re.search(r"\b(go back to booking|back to booking|new appointment|book|booking|reserve)\b", rem_lower):
            return ("book", remainder)
        return ("faq", remainder)

    if re.search(r"\b(human|handoff|representative)\b", lower) or re.search(
        r"\b(speak|talk|connect)\b.*\b(person|agent|human)\b", lower
    ):
        return ("handoff", message)

    if state not in {"collecting_cancel", "awaiting_cancel_confirmation"}:
        if re.search(r"\b(cancel|cancellation)\b", lower) and not re.search(r"\bpolicy\b", lower):
            return ("cancel", message)

    if state not in {"collecting_reschedule", "awaiting_reschedule_confirmation"}:
        if re.search(r"\b(reschedule|postpone)\b", lower):
            return ("reschedule", message)

    if state not in {"collecting_booking", "awaiting_booking_confirmation"}:
        if re.search(r"\b(go back to booking|back to booking|new appointment|book|booking|reserve)\b", lower):
            return ("book", message)

    looks_like_question = "?" in message or bool(
        re.match(r"^\s*(?:what|which|where|when|who|how|do\s+you|are\s+you|can\s+i|is\s+there|tell\s+me)\b", lower)
    )
    if looks_like_question and not _details(message, use_llm=False) and grounded_answer(message) is not None:
        return ("faq", message)

    return None


def process_turn(database: Database, conversation_id: str | None, message: str, turn_id: str | None = None, owner_user_id: int | None = None) -> dict:
    started = perf_counter()
    identifier = conversation_id or _new(database, owner_user_id)
    state, context = _load(database, identifier, owner_user_id)
    _event(database, identifier, "user", message)
    t_cls_start = perf_counter()
    if state in {"new", "handoff_offered", "completed", "action_error"}:
        # A user may ask an unrelated FAQ question and then ask to book. Do not
        # trap that request in the handoff fallback or force a browser refresh.
        intent = classify_intent(message).name
        classify_ms = (perf_counter() - t_cls_start) * 1000
        result = _start_action(database, identifier, context, message, intent, owner_user_id)
    elif state in {
        "collecting_booking",
        "collecting_reschedule",
        "collecting_cancel",
        "awaiting_booking_confirmation",
        "awaiting_reschedule_confirmation",
        "awaiting_cancel_confirmation",
    }:
        classify_ms = 0.0
        switched = _detect_intent_switch(state, message)
        if switched is not None:
            new_intent, target_message = switched
            intent = f"switch:{new_intent}"
            if new_intent == "reset":
                result = _reply(
                    database,
                    identifier,
                    "new",
                    _reset_flow_context(context),
                    "No problem, I have cleared that request. How can I help you today?",
                )
            else:
                clean_context = _reset_flow_context(context) if new_intent == "faq" else context
                result = _start_action(database, identifier, clean_context, target_message, new_intent, owner_user_id)
        elif state == "collecting_booking":
            intent = state
            result = _collect_booking(database, identifier, context, message)
        elif state == "collecting_reschedule":
            intent = state
            result = _collect_change(database, identifier, context, message, "reschedule")
        elif state == "collecting_cancel":
            intent = state
            result = _collect_change(database, identifier, context, message, "cancel")
        else:
            intent = state
            result = _confirm(database, identifier, state, context, message, owner_user_id)
    else:
        intent = state
        classify_ms = 0.0
        result = _reply(database, identifier, state, context, "This conversation is complete. Start a new conversation.", completed=True)
    total_ms = (perf_counter() - started) * 1000
    logger.info(
        "turn_timing turn_id=%s conv=%s prev_state=%s intent=%s next_state=%s classify_ms=%.1f total_ms=%.1f",
        turn_id or "-",
        identifier,
        state,
        intent,
        result.get("state"),
        classify_ms,
        total_ms,
    )
    return result
