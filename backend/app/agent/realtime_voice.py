"""Real-time WebSocket voice gateway: Deepgram streaming STT -> SVARA brain -> ElevenLabs TTS."""
import asyncio
import base64
import contextlib
import json
import logging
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


async def handle_voice_websocket(websocket: WebSocket, database: Database) -> None:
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

    language = websocket.query_params.get("language") or settings.speech_language or "en-IN"
    conversation_id: str | None = websocket.query_params.get("conversation_id") or None
    params = urlencode({
        "model": "nova-3",
        "language": language,
        "encoding": "linear16",
        "sample_rate": "16000",
        "channels": "1",
        "interim_results": "true",
        "punctuate": "true",
        "smart_format": "true",
        "endpointing": "350",
        "utterance_end_ms": "1000",
        "vad_events": "true",
    })
    dg_url = f"{DEEPGRAM_WS_URL}?{params}"

    active_turn_task: asyncio.Task | None = None
    transcript_parts: list[str] = []

    async def cancel_active_turn() -> None:
        nonlocal active_turn_task
        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await active_turn_task
        active_turn_task = None

    async def run_turn(utterance: str) -> None:
        nonlocal conversation_id
        clean = utterance.strip()
        if not clean:
            return
        started = perf_counter()
        await websocket.send_json({"type": "state", "state": "thinking"})
        try:
            reply = await run_in_threadpool(process_turn, database, conversation_id, clean)
            conversation_id = reply["conversation_id"]
            record_event(
                database,
                event_type="conversation_turn",
                conversation_id=conversation_id,
                action=reply.get("pending_action"),
                outcome="success",
                duration_ms=elapsed_ms(started),
            )
            await websocket.send_json({
                "type": "assistant_text",
                "conversation_id": conversation_id,
                "state": reply["state"],
                "text": reply["response"],
                "pending_action": reply.get("pending_action"),
                "completed": reply.get("completed", False),
            })

            current_settings = get_settings()
            if current_settings.elevenlabs_api_key and current_settings.elevenlabs_voice_id:
                try:
                    await ensure_shared_voice(current_settings.elevenlabs_api_key, current_settings.elevenlabs_voice_id)
                    audio = await synthesize_speech(
                        reply["response"],
                        current_settings.elevenlabs_api_key,
                        current_settings.elevenlabs_voice_id,
                    )
                    await websocket.send_json({
                        "type": "audio",
                        "mime": "audio/mpeg",
                        "data": base64.b64encode(audio).decode("ascii"),
                    })
                    return
                except (httpx.HTTPError, ValueError) as exc:
                    logger.warning("Realtime TTS failed (%s); falling back to browser speech.", type(exc).__name__)
            await websocket.send_json({"type": "speak_browser", "text": reply["response"]})
        except asyncio.CancelledError:
            raise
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
            )
            await websocket.send_json({"type": "error", "detail": str(exc)})
            await websocket.send_json({"type": "state", "state": "listening"})

    def trigger_turn(text: str) -> None:
        nonlocal active_turn_task
        if active_turn_task and not active_turn_task.done():
            active_turn_task.cancel()
        active_turn_task = asyncio.create_task(run_turn(text))

    try:
        async with websockets.connect(
            dg_url,
            additional_headers={"Authorization": f"Token {settings.deepgram_api_key}"},
            ping_interval=20,
            ping_timeout=20,
        ) as dg_ws:
            await websocket.send_json({"type": "state", "state": "listening"})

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
                            await cancel_active_turn()
                            await websocket.send_json({"type": "state", "state": "listening"})
                        elif msg_type == "reset":
                            await cancel_active_turn()
                            conversation_id = None
                            transcript_parts.clear()
                            await websocket.send_json({"type": "state", "state": "listening"})
                        elif msg_type == "text_turn" and isinstance(payload.get("text"), str):
                            trigger_turn(payload["text"])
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
                        await cancel_active_turn()
                        await websocket.send_json({"type": "speech_started"})
                        continue
                    if msg_type == "UtteranceEnd":
                        if transcript_parts:
                            final_text = " ".join(transcript_parts).strip()
                            transcript_parts.clear()
                            if final_text:
                                await websocket.send_json({"type": "transcript", "text": final_text, "is_final": True})
                                trigger_turn(final_text)
                        continue
                    if msg_type == "Results":
                        alt = (data.get("channel") or {}).get("alternatives") or [{}]
                        transcript = (alt[0].get("transcript") or "").strip()
                        is_final = bool(data.get("is_final"))
                        speech_final = bool(data.get("speech_final"))
                        if transcript:
                            if is_final:
                                transcript_parts.append(transcript)
                                await websocket.send_json({
                                    "type": "transcript",
                                    "text": " ".join(transcript_parts).strip(),
                                    "is_final": False,
                                })
                            else:
                                preview = " ".join(transcript_parts + [transcript]).strip()
                                await websocket.send_json({
                                    "type": "transcript",
                                    "text": preview,
                                    "is_final": False,
                                })
                        if speech_final and transcript_parts:
                            final_text = " ".join(transcript_parts).strip()
                            transcript_parts.clear()
                            if final_text:
                                await websocket.send_json({"type": "transcript", "text": final_text, "is_final": True})
                                trigger_turn(final_text)

            done, pending = await asyncio.wait(
                [asyncio.create_task(client_to_deepgram()), asyncio.create_task(deepgram_to_client())],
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
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "detail": "Real-time voice connection closed. Use text fallback or reconnect."})
    finally:
        await cancel_active_turn()
