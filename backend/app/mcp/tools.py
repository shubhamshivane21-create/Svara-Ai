"""Validated MCP tool handlers sharing the normal appointment services."""
from datetime import date

from ..agent.handoff import request_handoff
from ..agent.knowledge import search_knowledge_base
from ..database import Database
from ..services import (BusinessRuleError, NotFoundOrUnauthorizedError, book_appointment,
                        cancel_appointment, check_availability, reschedule_appointment,
                        verify_customer)


TOOL_DEFINITIONS = [
    {"name": "search_knowledge_base", "description": "Search SVARA's curated local FAQ.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "check_availability", "description": "Check an appointment slot before confirmation.",
     "inputSchema": {"type": "object", "properties": {
         "service": {"type": "string"}, "date": {"type": "string"}, "preferred_time": {"type": "string"}},
         "required": ["service", "date"]}},
    {"name": "verify_customer", "description": "Verify ownership using booking reference plus registered phone.",
     "inputSchema": {"type": "object", "properties": {
         "booking_reference": {"type": "string"}, "phone": {"type": "string"}},
         "required": ["booking_reference", "phone"]}},
    {"name": "book_appointment", "description": "Commit a confirmed booking with an idempotency key.",
     "inputSchema": {"type": "object", "properties": {
         "customer_name": {"type": "string"}, "phone": {"type": "string"}, "service": {"type": "string"},
         "date": {"type": "string"}, "time": {"type": "string"}, "idempotency_key": {"type": "string"},
         "explicit_confirmation": {"type": "boolean"}}, "required": [
         "customer_name", "phone", "service", "date", "time", "idempotency_key", "explicit_confirmation"]}},
    {"name": "reschedule_appointment", "description": "Commit a confirmed, verified reschedule.",
     "inputSchema": {"type": "object", "properties": {
         "booking_reference": {"type": "string"}, "phone": {"type": "string"}, "new_date": {"type": "string"},
         "new_time": {"type": "string"}, "explicit_confirmation": {"type": "boolean"}}, "required": [
         "booking_reference", "phone", "new_date", "new_time", "explicit_confirmation"]}},
    {"name": "cancel_appointment", "description": "Commit a confirmed, verified cancellation.",
     "inputSchema": {"type": "object", "properties": {
         "booking_reference": {"type": "string"}, "phone": {"type": "string"},
         "explicit_confirmation": {"type": "boolean"}}, "required": [
         "booking_reference", "phone", "explicit_confirmation"]}},
    {"name": "request_human_handoff", "description": "Create a simulated handoff request and summary.",
     "inputSchema": {"type": "object", "properties": {
         "reason": {"type": "string"}, "conversation_id": {"type": "string"},
         "contact_preference": {"type": "string"}}, "required": ["reason"]}},
]


def _confirmed(arguments: dict) -> None:
    if arguments.get("explicit_confirmation") is not True:
        raise BusinessRuleError("Explicit confirmation is required before this action.")


def call_tool(database: Database, name: str, arguments: dict) -> dict:
    try:
        if name == "search_knowledge_base":
            return {"results": [item.__dict__ for item in search_knowledge_base(arguments["query"])]}
        if name == "check_availability":
            return check_availability(database, arguments["service"], date.fromisoformat(arguments["date"]),
                                      arguments.get("preferred_time"))
        if name == "verify_customer":
            return {"verified": verify_customer(database, arguments["booking_reference"], arguments["phone"])}
        if name == "book_appointment":
            _confirmed(arguments)
            return book_appointment(database, customer_name=arguments["customer_name"], phone=arguments["phone"],
                                    service=arguments["service"], appointment_date=date.fromisoformat(arguments["date"]),
                                    appointment_time=arguments["time"], idempotency_key=arguments["idempotency_key"])
        if name == "reschedule_appointment":
            _confirmed(arguments)
            return reschedule_appointment(database, booking_reference=arguments["booking_reference"], phone=arguments["phone"],
                                          new_date=date.fromisoformat(arguments["new_date"]), new_time=arguments["new_time"])
        if name == "cancel_appointment":
            _confirmed(arguments)
            return cancel_appointment(database, booking_reference=arguments["booking_reference"], phone=arguments["phone"])
        if name == "request_human_handoff":
            return request_handoff(database, conversation_id=arguments.get("conversation_id"), reason=arguments["reason"],
                                   contact_preference=arguments.get("contact_preference"))
        raise ValueError(f"Unknown tool: {name}")
    except (BusinessRuleError, NotFoundOrUnauthorizedError, KeyError, ValueError) as error:
        return {"error": str(error)}
