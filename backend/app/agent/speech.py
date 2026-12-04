import asyncio

import httpx


DEEPGRAM_ENDPOINT = "https://api.deepgram.com/v1/listen"
ELEVENLABS_ENDPOINT = "https://api.elevenlabs.io/v1/text-to-speech"
ELEVENLABS_VOICES_ENDPOINT = "https://api.elevenlabs.io/v2/voices"
ELEVENLABS_SHARED_VOICE_OWNER_ID = "7398804d9eaf2f463899a907587c33a390591775784f87857b6d0e1e4e3e66f6"
ELEVENLABS_SHARED_VOICE_ID = "W7iR5kTNHozpIl2Jqq15"
ELEVENLABS_SHARED_VOICE_NAME = "SVARA receptionist"
ELEVENLABS_FREE_FALLBACK_VOICE_ID = "EXAVITQu4vr4xnSDxMaL"
_shared_voice_ready: set[str] = set()
_shared_voice_lock = asyncio.Lock()


async def transcribe_audio(audio: bytes, content_type: str, api_key: str, language: str) -> dict:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            DEEPGRAM_ENDPOINT,
            params={"model": "nova-3", "language": language, "smart_format": "true"},
            content=audio,
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": content_type,
            },
        )
        response.raise_for_status()
    payload = response.json()
    alternative = payload["results"]["channels"][0]["alternatives"][0]
    transcript = alternative["transcript"]
    if not isinstance(transcript, str):
        raise ValueError("Speech provider returned an invalid transcript.")
    confidence = alternative.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        confidence = None
    return {"transcript": transcript.strip(), "confidence": confidence}


async def ensure_shared_voice(api_key: str, voice_id: str) -> None:
    if voice_id != ELEVENLABS_SHARED_VOICE_ID or voice_id in _shared_voice_ready:
        return
    async with _shared_voice_lock:
        if voice_id in _shared_voice_ready:
            return
        headers = {"xi-api-key": api_key}
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                ELEVENLABS_VOICES_ENDPOINT,
                params={"voice_ids": voice_id, "page_size": 1},
                headers=headers,
            )
            if response.status_code in (401, 403):
                _shared_voice_ready.add(voice_id)
                return
            response.raise_for_status()
            payload = response.json()
            voices = payload.get("voices") if isinstance(payload, dict) else None
            available = isinstance(voices, list) and any(
                isinstance(voice, dict) and voice.get("voice_id") == voice_id for voice in voices
            )
            if not available:
                response = await client.post(
                    f"{ELEVENLABS_ENDPOINT.rsplit('/text-to-speech', 1)[0]}/v1/voices/add/"
                    f"{ELEVENLABS_SHARED_VOICE_OWNER_ID}/{voice_id}",
                    json={"new_name": ELEVENLABS_SHARED_VOICE_NAME, "bookmarked": True},
                    headers=headers,
                )
                response.raise_for_status()
                added = response.json()
                if not isinstance(added, dict) or added.get("voice_id") != voice_id:
                    raise ValueError("ElevenLabs did not confirm the shared voice.")
        _shared_voice_ready.add(voice_id)


async def synthesize_speech(text: str, api_key: str, voice_id: str) -> bytes:
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(
            f"{ELEVENLABS_ENDPOINT}/{voice_id}",
            params={"output_format": "mp3_44100_128"},
            json={"text": text, "model_id": "eleven_multilingual_v2"},
            headers={"xi-api-key": api_key},
        )
        if getattr(response, "status_code", 200) == 402 and voice_id != ELEVENLABS_FREE_FALLBACK_VOICE_ID:
            response = await client.post(
                f"{ELEVENLABS_ENDPOINT}/{ELEVENLABS_FREE_FALLBACK_VOICE_ID}",
                params={"output_format": "mp3_44100_128"},
                json={"text": text, "model_id": "eleven_multilingual_v2"},
                headers={"xi-api-key": api_key},
            )
        response.raise_for_status()
    if not response.content:
        raise ValueError("Speech provider returned an empty audio response.")
    return response.content
