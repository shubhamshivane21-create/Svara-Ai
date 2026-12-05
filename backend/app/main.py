from contextlib import asynccontextmanager
from time import perf_counter
import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, status
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agent.conversation import process_turn
from .agent.handoff import list_handoffs
from .agent.knowledge import list_knowledge_documents, save_uploaded_document, search_knowledge_base
from .agent.realtime_voice import handle_voice_websocket
from .agent.speech import close_persistent_tts_client, ensure_shared_voice, synthesize_speech, transcribe_audio
from .agent.telephony import build_twilio_stream_twiml, handle_twilio_media_stream
from .config import get_settings, provider_status
from .database import Database
from .dependencies import database, get_database
from .schemas import (AvailabilityRequest, BookingRequest, CancellationRequest, ConversationTurnRequest,
                      ConversationTurnResponse, KnowledgeDocumentUploadRequest, KnowledgeSearchRequest,
                      RescheduleRequest, SpeechSynthesisRequest, VerificationRequest)
from .services import (BusinessRuleError, NotFoundOrUnauthorizedError, book_appointment, cancel_appointment,
                       check_availability, list_appointments, reschedule_appointment, seed_demo_data, verify_customer)
from .metrics import elapsed_ms, metrics_summary, record_event
from .auth import optional_current_user, router as auth_router, websocket_current_user_id
from .api_prefix import ApiPrefixMiddleware

MAX_AUDIO_BYTES = 15 * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize()
    seed_demo_data(database)
    try:
        yield
    finally:
        await close_persistent_tts_client()


app = FastAPI(title="SVARA Appointment API", version="0.1.0", lifespan=lifespan)
app.add_middleware(ApiPrefixMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().frontend_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router)


@app.exception_handler(RequestValidationError)
async def authentication_validation_error(request: Request, error: RequestValidationError) -> Response:
    if request.url.path.startswith("/auth/"):
        for item in error.errors():
            location = item.get("loc", ())
            error_type = item.get("type")
            if location[-1:] == ("password",) and error_type == "string_too_short":
                return JSONResponse(status_code=422, content={"detail": "Password must be at least 12 characters."})
            if location[-1:] == ("password",) and error_type == "string_too_long":
                return JSONResponse(status_code=422, content={"detail": "Password must be 128 characters or fewer."})
        return JSONResponse(status_code=422, content={"detail": "Invalid authentication request."})
    return await request_validation_exception_handler(request, error)


def bad_request(error: ValueError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "SVARA Appointment API"}


@app.websocket("/ws/voice")
async def realtime_voice_socket(websocket: WebSocket) -> None:
    await handle_voice_websocket(websocket, database, websocket_current_user_id(websocket, database))


@app.post("/telephony/twilio/voice")
async def twilio_inbound_voice(request: Request) -> Response:
    return build_twilio_stream_twiml(request)


@app.websocket("/ws/telephony/twilio")
async def twilio_media_stream(websocket: WebSocket) -> None:
    await handle_twilio_media_stream(websocket, database)


@app.get("/providers/status")
def providers() -> dict:
    """Expose configuration state only; never expose provider credentials."""
    return {"providers": provider_status()}


@app.post("/speech/transcribe")
async def speech_transcription(request: Request) -> dict:
    api_key = get_settings().deepgram_api_key
    if not api_key:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Speech transcription is not configured. Use text input instead.")

    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if not content_type.startswith("audio/"):
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            detail="Send a supported audio recording.")

    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail="Audio recordings must be 15 MB or smaller.")

    audio = bytearray()
    async for chunk in request.stream():
        audio.extend(chunk)
        if len(audio) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                                detail="Audio recordings must be 15 MB or smaller.")
    if not audio:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The audio recording is empty.")

    try:
        settings = get_settings()
        result = await transcribe_audio(bytes(audio), content_type, api_key, settings.speech_language)
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                            detail="Speech transcription timed out. Please try again or use text input.") from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="The speech provider could not process this recording. Please try again.") from error
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="The speech provider returned an invalid response.") from error
    if not result["transcript"]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="No clear speech was detected. Please try again or use text input.")
    return result


@app.post("/speech/synthesize")
async def speech_synthesis(request: SpeechSynthesisRequest) -> Response:
    settings = get_settings()
    if not settings.elevenlabs_api_key or not settings.elevenlabs_voice_id:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="ElevenLabs speech is not configured. Browser speech remains available.")
    try:
        await ensure_shared_voice(settings.elevenlabs_api_key, settings.elevenlabs_voice_id)
        audio = await synthesize_speech(request.text, settings.elevenlabs_api_key, settings.elevenlabs_voice_id)
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                            detail="ElevenLabs speech generation timed out. The reply is still available as text.") from error
    except httpx.HTTPStatusError as error:
        provider_status = error.response.status_code
        if provider_status in (401, 403):
            detail = "ElevenLabs rejected the server API key or voice access. Check the key and shared-voice permissions."
        elif provider_status == 402:
            detail = "ElevenLabs requires a paid plan for Voice Library voices via API. Set ELEVENLABS_VOICE_ID to a premade ElevenLabs voice (such as EXAVITQu4vr4xnSDxMaL) or upgrade your plan."
        elif provider_status == 404:
            detail = "ElevenLabs could not find this shared voice. Check that the voice is still shared and available."
        elif provider_status == 422:
            detail = "ElevenLabs rejected the voice or speech settings for this account."
        elif provider_status == 429:
            detail = "ElevenLabs rate limit or usage quota was reached. Try again later or check the account plan."
        else:
            detail = f"ElevenLabs returned HTTP {provider_status}. Check the server configuration and try again."
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="ElevenLabs could not generate speech. Check the server configuration and try again.") from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="ElevenLabs returned an invalid audio response.") from error
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@app.post("/conversations/turn", response_model=ConversationTurnResponse)
def conversation_turn(request: ConversationTurnRequest, db: Database = Depends(get_database),
                      user: dict | None = Depends(optional_current_user)) -> dict:
    started = perf_counter()
    try:
        owner_user_id = user["id"] if user else None
        reply = process_turn(db, request.conversation_id, request.message, owner_user_id=owner_user_id)
        record_event(db, event_type="conversation_turn", conversation_id=reply["conversation_id"],
                     action=reply.get("pending_action"), outcome="success", duration_ms=elapsed_ms(started), owner_user_id=owner_user_id)
        return reply
    except ValueError as error:
        record_event(db, event_type="conversation_turn", conversation_id=request.conversation_id,
                     action=None, outcome="failure", duration_ms=elapsed_ms(started), error_category="validation", owner_user_id=user["id"] if user else None)
        raise bad_request(error)


@app.post("/knowledge/search")
def knowledge_search(request: KnowledgeSearchRequest) -> dict:
    results = search_knowledge_base(request.query)
    return {"results": [{"source_id": item.source_id, "content": item.content, "score": item.score} for item in results]}


@app.get("/knowledge/documents")
def knowledge_documents() -> dict:
    return {"documents": list_knowledge_documents()}


@app.post("/knowledge/documents", status_code=status.HTTP_201_CREATED)
def upload_knowledge_document(request: KnowledgeDocumentUploadRequest) -> dict:
    try:
        return save_uploaded_document(request.filename, request.content)
    except ValueError as error:
        raise bad_request(error)


@app.get("/appointments")
def appointment_dashboard(db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    return {"appointments": list_appointments(db, user["id"] if user else None)}


@app.get("/metrics/summary")
def performance_metrics(db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    return metrics_summary(db, user["id"] if user else None)


@app.get("/handoffs")
def handoffs(db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    return {"handoffs": list_handoffs(db, user["id"] if user else None), "mode": "simulated queue"}


@app.post("/appointments/availability")
def availability(request: AvailabilityRequest, db: Database = Depends(get_database)) -> dict:
    try:
        return check_availability(db, request.service, request.appointment_date, request.preferred_time)
    except BusinessRuleError as error:
        raise bad_request(error)


@app.post("/appointments", status_code=status.HTTP_201_CREATED)
def create_appointment(request: BookingRequest, db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    try:
        return book_appointment(db, customer_name=request.customer_name, phone=request.phone, service=request.service,
                                appointment_date=request.appointment_date, appointment_time=request.appointment_time,
                                idempotency_key=request.idempotency_key, owner_user_id=user["id"] if user else None)
    except BusinessRuleError as error:
        raise bad_request(error)


@app.post("/appointments/verify")
def verify(request: VerificationRequest, db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    return {"verified": verify_customer(db, request.booking_reference, request.phone, user["id"] if user else None)}


@app.post("/appointments/reschedule")
def reschedule(request: RescheduleRequest, db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    try:
        return reschedule_appointment(db, booking_reference=request.booking_reference, phone=request.phone,
                                       new_date=request.new_date, new_time=request.new_time, owner_user_id=user["id"] if user else None)
    except (BusinessRuleError, NotFoundOrUnauthorizedError) as error:
        raise bad_request(error)


@app.post("/appointments/cancel")
def cancel(request: CancellationRequest, db: Database = Depends(get_database), user: dict | None = Depends(optional_current_user)) -> dict:
    try:
        return cancel_appointment(db, booking_reference=request.booking_reference, phone=request.phone, owner_user_id=user["id"] if user else None)
    except NotFoundOrUnauthorizedError as error:
        raise bad_request(error)

