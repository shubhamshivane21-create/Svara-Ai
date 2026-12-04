"""Replaceable intent-provider boundary. No cloud model is enabled by default."""
from dataclasses import dataclass
import re
import httpx

from ..config import get_settings

SYSTEM_PROMPT = """You are SVARA, an AI receptionist. Use validated tools only.
Never claim a mutation succeeded until the backend succeeds. Verify identity
before changing records and require explicit confirmation for every mutation."""


@dataclass(frozen=True)
class Intent:
    name: str


class RuleBasedProvider:
    """Offline intent provider; replace this with an LLM adapter later."""
    def classify_intent(self, message: str) -> Intent:
        text = message.lower()
        if re.search(r"\b(human|handoff|person|agent|representative)\b", text):
            return Intent("handoff")
        if re.search(r"\b(reschedule|move|change)\b", text):
            return Intent("reschedule")
        if re.search(r"\b(cancel|cancellation)\b", text):
            return Intent("cancel")
        if re.search(r"\b(book|appointment|schedule|reserve)\b", text):
            return Intent("book")
        return Intent("faq")


class GeminiIntentProvider:
    """Optional Gemini classifier. It never commits business actions itself."""
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

    def classify_intent(self, message: str) -> Intent | None:
        key = get_settings().gemini_api_key
        if not key:
            return None
        prompt = ("Classify the customer message for an appointment receptionist. Reply with exactly one word: "
                  "book, reschedule, cancel, handoff, or faq. Do not explain. Message: " + message)
        try:
            response = httpx.post(self.endpoint, params={"key": key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=8.0)
            response.raise_for_status()
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip().lower()
            return Intent(text) if text in {"book", "reschedule", "cancel", "handoff", "faq"} else None
        except (httpx.HTTPError, KeyError, IndexError, TypeError):
            return None


def classify_intent(message: str) -> Intent:
    """Use Gemini only when configured; retain the deterministic safe fallback."""
    return GeminiIntentProvider().classify_intent(message) or RuleBasedProvider().classify_intent(message)
