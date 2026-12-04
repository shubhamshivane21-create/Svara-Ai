# SVARA environment setup

Copy `.env.example` to a local `.env` beside this file; never commit `.env`.
Provider secrets belong in the backend environment only.

| Provider | Variable | Current behavior |
|---|---|---|
| Google Gemini | `GEMINI_API_KEY` | Optional intent classification; deterministic conversation and business services remain authoritative. |
| Deepgram | `DEEPGRAM_API_KEY` | Used by backend `POST /speech/transcribe` for Nova-3 English (India) transcription. |
| ElevenLabs | `ELEVENLABS_API_KEY` (optional `ELEVENLABS_VOICE_ID`) | Used by backend `POST /speech/synthesize`; the browser never sees the key. If it fails, the UI falls back to browser speech synthesis. |
| Google OAuth | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Enables Google sign-in; see the README for redirect URI setup. |

Get provider keys only from their official dashboards: [Gemini](https://aistudio.google.com/), [Deepgram](https://console.deepgram.com/), and [ElevenLabs](https://elevenlabs.io/). Keep the values in `.env`; do not put them in `VITE_*` variables, source files, screenshots, logs, or chat messages. Restart the backend after changing environment values.

`GET /providers/status` reports provider names, configuration state, and
fallback modes only; it never returns secret values. Configuration status
means a value is present, not that a live provider request has been validated.

Email/password sign-in works without any provider keys. Google sign-in needs
both Google variables above and the redirect URI from the README.
