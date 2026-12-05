"""Real-time WebSocket voice gateway: Deepgram streaming STT -> SVARA brain -> ElevenLabs TTS."""
import asyncio
import base64
import contextlib
import inspect
import json
import logging
import secrets
from time import perf_counter
from urllib.parse import urlencode

import httpx
from fastapi import WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
import websockets

from ..config import get_settings
from ..database import Database
from ..metrics import elapsed_ms, record_event
from .conversation import process_turn
from .speech import ensure_shared_voice, synthesize_speech

logger = logging.getLogger(__name__)

DEEPGRAM_WS_URL = "wss://api.deepgram.com/v1/listen"
DEEPGRAM_LANGUAGE_MAP = {
    "en-IN": "en-IN",
    "hi-IN": "hi",
    "mr-IN": "mr",
}


def deepgram_stream_params(raw_language: str, settings) -> dict[str, str]:
    """Build a Nova-3 request for the locales exposed by the voice UI.

    Nova-3 supports en-IN, hi and mr.  Flux is not selected here because its
    conversational multilingual model does not support Marathi, which SVARA
    exposes as a first-class UI language.
    """
    requested = raw_language.strip()
    language = DEEPGRAM_LANGUAGE_MAP.get(requested)
    if language is None:
        raise ValueError(f"Unsupported voice language: {requested or 'empty'}")
    return {
        "model": "nova-3",
        "language": language,
        "encoding": "linear16",
        "sample_rate": "16000",
        "channels": "1",
        "interim_results": "true",
        "punctuate": "true",
        "smart_format": "true",
        "endpointing": str(settings.deepgram_endpointing_ms),
        "utterance_end_ms": str(settings.deepgram_utterance_end_ms),
        "vad_events": "true",
    }


async def connect_deepgram(url: str, api_key: str):
    """Open Deepgram on both current and older supported websockets packages."""
    options = {"ping_interval": 20, "ping_timeout": 20}
    headers = {"Authorization": f"Token {api_key}"}
    try:
        connection = websockets.connect(url, additional_headers=headers, **options)
    except TypeError:
        # websockets < 14 called this keyword ``extra_headers``.
        connection = websockets.connect(url, extra_headers=headers, **options)
    return await connection if inspect.isawaitable(connection) else connection


async def handle_voice_websocket(websocket: WebSocket, database: Database, owner_user_id: int | None = None) -> None:
    await websocket.accept()
    settings = get_settings()
    if not settings.deepgram_api_key:
        await websocket.send_json({
            "type": "error",
            "code": "stt_unconfigured",
            "detail": "Deepgram API key is not configured on the server. Use text input instead.",
        })
        await websocket.close(code=1008)
        return

    raw_language = websocket.query_params.get("language") or settings.speech_language or "en-IN"
    try:
        params = deepgram_stream_params(raw_language, settings)
    except ValueError:
        await websocket.send_json({
            "type": "error",
            "code": "stt_language_unsupported",
            "detail": "This voice language is not supported. Choose English, Hindi, or Marathi.",
        })
        await websocket.close(code=1008)
        return
    language = params["language"]
    conversation_id: str | None = websocket.query_params.get("conversation_id") or None
    dg_url = f"{DEEPGRAM_WS_URL}?{urlencode(params)}"

    utterance_queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
    active_tts_task: asyncio.Task | None = None
    active_tts_turn_id: str | None = None
    cancelled_turns: set[str] = set()
    transcript_parts: list[str] = []
    last_submitted_text = ""
    last_submitted_at = 0.0

    async def safe_send(payload: dict) -> None:
        with contextlib.suppress(Exception):
            await websocket.send_json(payload)

    async def cancel_active_tts() -> None:
        nonlocal active_tts_task, active_tts_turn_id
        if active_tts_turn_id:
            cancelled_turns.add(active_tts_turn_id)
        if active_tts_task and not active_tts_task.done():
            active_tts_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await active_tts_task
        active_tts_task = None
        active_tts_turn_id = None

    async def run_tts(text: str, turn_id: str, started: float) -> None:
        try:
            if turn_id in cancelled_turns:
                return
            current_settings = get_settings()
            if current_settings.elevenlabs_api_key and current_settings.elevenlabs_voice_id:
                tts_started = perf_counter()
                try:
                    await ensure_shared_voice(current_settings.elevenlabs_api_key, current_settings.elevenlabs_voice_id)
                    audio = await synthesize_speech(
                        text,
                        current_settings.elevenlabs_api_key,
                        current_settings.elevenlabs_voice_id,
                        output_format="mp3_22050_32",
                        model_id="eleven_flash_v2_5",
                    )
                    if turn_id in cancelled_turns:
                        logger.info("Discarded stale TTS audio for interrupted turn_id=%s", turn_id)
                        return
                    tts_ms = elapsed_ms(tts_started)
                    logger.info(
                        "Realtime TTS ready: turn_id=%s conv=%s bytes=%d tts_ms=%.1f total_ws_ms=%.1f",
                        turn_id,
                        conversation_id,
                        len(audio),
                        tts_ms,
                        elapsed_ms(started),
                    )
                    await safe_send({
                        "type": "audio",
                        "turn_id": turn_id,
                        "mime": "audio/mpeg",
                        "data": base64.b64encode(audio).decode("ascii"),
                    })
                    return
                except (httpx.HTTPError, ValueError) as exc:
                    logger.warning("Realtime TTS failed turn_id=%s (%s); falling back to browser speech.", turn_id, type(exc).__name__)
            if turn_id not in cancelled_turns:
                await safe_send({"type": "speak_browser", "turn_id": turn_id, "text": text})
        except asyncio.CancelledError:
            logger.info("Cancelled active TTS task for turn_id=%s", turn_id)
            raise

    async def run_turn(utterance: str, turn_id: str) -> None:
        nonlocal conversation_id, active_tts_task, active_tts_turn_id
        clean = utterance.strip()
        if not clean or turn_id in cancelled_turns:
            return
        started = perf_counter()
        logger.info("Voice turn started: turn_id=%s conv=%s chars=%d", turn_id, conversation_id, len(clean))
        await safe_send({"type": "state", "state": "thinking", "turn_id": turn_id})
        try:
            reply = await run_in_threadpool(process_turn, database, conversation_id, clean, turn_id, owner_user_id)
            conversation_id = reply["conversation_id"]
            duration = elapsed_ms(started)
            record_event(
                database,
                event_type="conversation_turn",
                conversation_id=conversation_id,
                action=reply.get("pending_action"),
                outcome="success",
                duration_ms=duration,
                owner_user_id=owner_user_id,
            )
            logger.info("Voice turn text ready: turn_id=%s conv=%s state=%s turn_ms=%.1f", turn_id, conversation_id, reply["state"], duration)
            await safe_send({
                "type": "assistant_text",
                "turn_id": turn_id,
                "conversation_id": conversation_id,
                "state": reply["state"],
                "text": reply["response"],
                "pending_action": reply.get("pending_action"),
                "completed": reply.get("completed", False),
            })

            await cancel_active_tts()
            if turn_id in cancelled_turns:
                return
            active_tts_turn_id = turn_id
            active_tts_task = asyncio.create_task(run_tts(reply["response"], turn_id, started))
        except Exception as exc:
            logger.warning("Realtime voice turn failed (%s): %s", type(exc).__name__, exc)
            record_event(
                database,
                event_type="conversation_turn",
                conversation_id=conversation_id,
                action=None,
                outcome="failure",
                duration_ms=elapsed_ms(started),
                error_category="realtime_error",
                owner_user_id=owner_user_id,
            )
            await safe_send({"type": "error", "detail": f"Voice processing error: {exc}"})
            await safe_send({"type": "state", "state": "listening"})

    async def turn_worker() -> None:
        while True:
            turn_id, text = await utterance_queue.get()
            # Each submitted final is one user turn.  Do not merge a genuine
            # second utterance merely because it arrived while the first ran.
            await run_turn(text, turn_id)
            utterance_queue.task_done()

    async def submit_final_utterance(text: str) -> None:
        nonlocal last_submitted_text, last_submitted_at
        clean = text.strip()
        if not clean:
            return
        now = perf_counter()
        if clean.casefold() == last_submitted_text.casefold() and (now - last_submitted_at) < 1.5:
            return
        last_submitted_text = clean
        last_submitted_at = now
        turn_id = f"turn_{secrets.token_hex(4)}"
        await safe_send({"type": "transcript", "turn_id": turn_id, "text": clean, "is_final": True})
        await utterance_queue.put((turn_id, clean))

    try:
        async with await connect_deepgram(dg_url, settings.deepgram_api_key) as dg_ws:
            logger.info("Deepgram streaming WS connected (lang=%s)", language)
            await safe_send({"type": "state", "state": "listening"})

            async def client_to_deepgram() -> None:
                nonlocal conversation_id
                while True:
                    message = await websocket.receive()
                    if message["type"] == "websocket.disconnect":
                        break
                    raw_bytes = message.get("bytes")
                    if raw_bytes:
                        await dg_ws.send(raw_bytes)
                        continue
                    raw_text = message.get("text")
                    if raw_text:
                        try:
                            payload = json.loads(raw_text)
                        except json.JSONDecodeError:
                            continue
                        msg_type = payload.get("type")
                        if msg_type == "barge_in":
                            await cancel_active_tts()
                            await safe_send({"type": "state", "state": "listening"})
                        elif msg_type == "reset":
                            await cancel_active_tts()
                            while not utterance_queue.empty():
                                utterance_queue.get_nowait()
                                utterance_queue.task_done()
                            conversation_id = None
                            transcript_parts.clear()
                            await safe_send({"type": "state", "state": "listening"})
                        elif msg_type == "flush":
                            # Explicitly ask Deepgram to close the current audio
                            # segment. This is needed when steady background noise
                            # prevents its endpoint detector from finding silence.
                            await dg_ws.send(json.dumps({"type": "Finalize"}))
                            if transcript_parts:
                                buffered = " ".join(transcript_parts).strip()
                                transcript_parts.clear()
                                await submit_final_utterance(buffered)
                        elif msg_type == "text_turn" and isinstance(payload.get("text"), str):
                            await submit_final_utterance(payload["text"])
                        elif msg_type == "keepalive":
                            await dg_ws.send(json.dumps({"type": "KeepAlive"}))

            async def deepgram_to_client() -> None:
                async for raw in dg_ws:
                    if not isinstance(raw, str):
                        continue
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    msg_type = data.get("type")
                    if msg_type == "SpeechStarted":
                        await safe_send({"type": "speech_started"})
                        continue
                    if msg_type == "UtteranceEnd":
                        if transcript_parts:
                            final_text = " ".join(transcript_parts).strip()
                            transcript_parts.clear()
                            await submit_final_utterance(final_text)
                        continue
                    if msg_type == "Results":
                        alt = (data.get("channel") or {}).get("alternatives") or [{}]
                        transcript = (alt[0].get("transcript") or "").strip()
                        confidence = alt[0].get("confidence")
                        is_final = bool(data.get("is_final"))
                        speech_final = bool(data.get("speech_final"))
                        low_conf = isinstance(confidence, (int, float)) and (
                            (is_final and confidence < 0.20) or (not is_final and confidence < 0.25 and len(transcript) < 3)
                        )
                        if transcript and not low_conf:
                            if is_final and (not transcript_parts or transcript_parts[-1].casefold() != transcript.casefold()):
                                transcript_parts.append(transcript)
                            preview = (
                                " ".join(transcript_parts).strip()
                                if is_final
                                else " ".join(transcript_parts + [transcript]).strip()
                            )
                            await safe_send({
                                "type": "transcript",
                                "text": preview,
                                "is_final": False,
                            })
                        if speech_final and transcript_parts:
                            final_text = " ".join(transcript_parts).strip()
                            transcript_parts.clear()
                            if any(ch.isalnum() for ch in final_text) and len(final_text) >= 2:
                                await submit_final_utterance(final_text)

            async def keepalive_deepgram() -> None:
                while True:
                    await asyncio.sleep(5.0)
                    await dg_ws.send(json.dumps({"type": "KeepAlive"}))

            done, pending = await asyncio.wait(
                [
                    asyncio.create_task(client_to_deepgram()),
                    asyncio.create_task(deepgram_to_client()),
                    asyncio.create_task(turn_worker()),
                    asyncio.create_task(keepalive_deepgram()),
                ],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            for task in done:
                with contextlib.suppress(WebSocketDisconnect, asyncio.CancelledError):
                    task.result()
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("Voice WebSocket closed with error (%s): %s", type(exc).__name__, exc)
        await safe_send({"type": "error", "detail": "Real-time voice connection closed. Use text fallback or reconnect."})
    finally:
        await cancel_active_tts()
