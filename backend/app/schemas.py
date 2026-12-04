from datetime import date
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class AvailabilityRequest(BaseModel):
    service: str
    appointment_date: date
    preferred_time: str | None = None


class BookingRequest(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=8, max_length=20)
    service: str
    appointment_date: date
    appointment_time: str
    explicit_confirmation: Literal[True]
    idempotency_key: str = Field(min_length=8, max_length=100)

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, value: str) -> str:
        normalized = "".join(character for character in value if character.isdigit() or character == "+")
        if len(normalized.replace("+", "")) < 8:
            raise ValueError("Enter a valid phone number.")
        return normalized


class VerificationRequest(BaseModel):
    booking_reference: str = Field(min_length=5, max_length=30)
    phone: str = Field(min_length=8, max_length=20)


class RescheduleRequest(VerificationRequest):
    new_date: date
    new_time: str
    explicit_confirmation: Literal[True]


class CancellationRequest(VerificationRequest):
    explicit_confirmation: Literal[True]


class ConversationTurnRequest(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=1000)


class ConversationTurnResponse(BaseModel):
    conversation_id: str
    state: str
    response: str
    pending_action: str | None = None
    completed: bool = False


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)


class KnowledgeDocumentUploadRequest(BaseModel):
    filename: str = Field(min_length=3, max_length=70)
    content: str = Field(min_length=1, max_length=102400)


class SpeechSynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2500)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Speech text cannot be blank.")
        return value

