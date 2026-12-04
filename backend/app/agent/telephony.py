"""Twilio Media Streams telephony adapter (inbound call audio -> Deepgram -> SVARA)."""
import asyncio
import base64
import contextlib
import json
import logging
from urllib.parse import urlencode

from fastapi import Request, Response, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
import websockets

from ..config import get_settings
from ..database import Database
from .conversation import process_turn

logger = logging.getLogger(__name__)
DEEPGRAM_WS_URL = "wss://api.deepgram.com/v1/listen"


def build_twilio_stream_twiml(request: Request) -> Response:
    """Return TwiML instructing Twilio to open a bidirectional Media Stream to SVARA."""
    settings = get_settings()
    ws_base = settings.public_base_url.replace("https://", "wss://").replace("http://", "ws://")
    stream_url = f"{ws_base}/ws/telephony/twilio"
    twiml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        "<Say>Connecting you to SVARA, the AI receptionist.</Say>"
        f'<Connect><Stream url="{stream_url}" /></Connect>'
        "</Response>"
    )
    return Response(content=twiml, media_type="application/xml")


async def handle_twilio_media_stream(websocket: WebSocket, database: Database) -> None:
    """Bridge Twilio mulaw 8kHz Media Stream frames to Deepgram STT and SVARA conversation."""
    await websocket.accept()
    settings = get_settings()
    if not settings.deepgram_api_key:
        await websocket.close(code=1008)
        return

    params = urlencode({
        "model": "nova-3",
        "language": settings.speech_language or "en-IN",
        "encoding": "mulaw",
        "sample_rate": "8000",
        "channels": "1",
        "interim_results": "false",
        "endpointing": "400",
    })
    dg_url = f"{DEEPGRAM_WS_URL}?{params}"
    conversation_id: str | None = None
    stream_sid: str | None = None

    try:
        async with websockets.connect(
            dg_url,
            additional_headers={"Authorization": f"Token {settings.deepgram_api_key}"},
            ping_interval=20,
            ping_timeout=20,
        ) as dg_ws:
            async def twilio_to_dg() -> None:
                nonlocal stream_sid
                while True:
                    raw = await websocket.receive_text()
                    event = json.loads(raw)
                    kind = event.get("event")
                    if kind == "start":
                        stream_sid = (event.get("start") or {}).get("streamSid")
                    elif kind == "media":
                        payload = (event.get("media") or {}).get("payload")
                        if payload:
                            await dg_ws.send(base64.b64decode(payload))
                    elif kind == "stop":
                        break

            async def dg_to_sv() -> None:
                nonlocal conversation_id
                async for raw in dg_ws:
                    if not isinstance(raw, str):
                        continue
                    data = json.loads(raw)
                    if data.get("type") != "Results" or not data.get("is_final"):
                        continue
                    alt = (data.get("channel") or {}).get("alternatives") or [{}]
                    transcript = (alt[0].get("transcript") or "").strip()
                    if not transcript:
                        continue
                    reply = await run_in_threadpool(process_turn, database, conversation_id, transcript)
                    conversation_id = reply["conversation_id"]
                    logger.info("Twilio stream=%s turn completed state=%s", stream_sid, reply["state"])

            done, pending = await asyncio.wait(
                [asyncio.create_task(twilio_to_dg()), asyncio.create_task(dg_to_sv())],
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
        logger.warning("Twilio telephony stream closed (%s): %s", type(exc).__name__, exc)
