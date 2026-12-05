"""Replaceable LLM intent & structured-extraction provider boundary."""
from dataclasses import dataclass
import json
import re
import httpx

from ..config import get_settings

SYSTEM_PROMPT = """You are SVARA, an AI receptionist for SVARA Service Studio.
Use validated tools only. Never claim a booking, reschedule, or cancellation
succeeded until the backend confirms it. Verify identity before changing
records and require explicit confirmation for every mutation."""

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent"
_HTTP_CLIENT = httpx.Client(timeout=8.0)


@dataclass(frozen=True)
class Intent:
    name: str


class RuleBasedProvider:
    """Offline deterministic intent provider."""

    def classify_intent(self, message: str) -> Intent:
        text = message.lower().strip()
        if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|namaste)[!. ]*", text):
            return Intent("greeting")
        if re.search(r"\b(human|handoff|person|agent|representative)\b", text):
            return Intent("handoff")
        if re.search(r"\bpolicy\b", text):
            return Intent("faq")
        if re.search(r"\b(reschedule|move|change|postpone)\b", text):
            return Intent("reschedule")
        if re.search(r"\b(cancel|cancellation)\b", text):
            return Intent("cancel")
        if re.search(r"\b(forget|never mind|nevermind|drop|stop)\b.*\b(book|booking|appointment)\b", text):
            return Intent("faq")
        if re.search(r"\b(book|booking|appointment|schedule|reserve|slot)\b", text):
            return Intent("book")
        if re.search(r"\b(available|availability|free|open at)\b", text):
            return Intent("availability")
        return Intent("faq")


class GeminiIntentProvider:
    """Gemini NLU adapter for intent classification and natural-language slot extraction."""

    endpoint = GEMINI_ENDPOINT

    def classify_intent(self, message: str) -> Intent | None:
        key = get_settings().gemini_api_key
        if not key:
            return None
        lowered = message.lower().strip()
        if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|good evening|namaste)[!. ]*", lowered):
            return Intent("greeting")
        if re.search(r"\bpolicy\b", lowered):
            return Intent("faq")
        prompt = (
            "Classify the customer message for an appointment receptionist. Reply with exactly one word: "
            "greeting, availability, book, reschedule, cancel, handoff, or faq. Do not explain. Message: " + message
        )
        try:
            response = _HTTP_CLIENT.post(
                self.endpoint,
                params={"key": key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            response.raise_for_status()
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip().lower()
            valid = {"greeting", "availability", "book", "reschedule", "cancel", "handoff", "faq"}
            if text == "greeting" and len(lowered.split()) > 4:
                return Intent("faq")
            return Intent(text) if text in valid else None
        except (httpx.HTTPError, KeyError, IndexError, TypeError):
            return None

    def extract_fields(self, message: str, current_date_iso: str) -> dict[str, str]:
        """Extract structured appointment fields from natural speech using Gemini JSON output."""
        key = get_settings().gemini_api_key
        if not key:
            return {}
        prompt = (
            f"Today's date in Asia/Kolkata is {current_date_iso}. "
            "Extract any explicitly stated fields from this customer message as a JSON object with optional keys: "
            "customer_name, phone, service (one of consultation, device_diagnostic, express_repair), "
            "appointment_date (YYYY-MM-DD), appointment_time (HH:MM 24-hour), booking_reference (SVR-...). "
            "Only include keys clearly present in the message. Return ONLY valid JSON.\n"
            f"Message: {message}"
        )
        try:
            response = _HTTP_CLIENT.post(
                self.endpoint,
                params={"key": key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
                },
            )
            response.raise_for_status()
            raw = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                return {}
            allowed = {"customer_name", "phone", "service", "appointment_date", "appointment_time", "booking_reference"}
            return {
                k: str(v).strip()
                for k, v in parsed.items()
                if k in allowed and isinstance(v, (str, int)) and str(v).strip()
            }
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return {}


def classify_intent(message: str) -> Intent:
    """Use Gemini when configured; retain deterministic safe fallback."""
    return GeminiIntentProvider().classify_intent(message) or RuleBasedProvider().classify_intent(message)


def extract_natural_fields(message: str, current_date_iso: str) -> dict[str, str]:
    """Use Gemini structured extraction when configured; return empty dict on offline/error."""
    return GeminiIntentProvider().extract_fields(message, current_date_iso)
