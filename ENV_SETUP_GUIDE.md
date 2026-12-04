# SVARA environment setup

Create a local `.env` beside this file; never commit it. Provider secrets belong
in the backend environment only. The repository currently has no `.env.example`
because Google sign-in and ElevenLabs TTS are not implemented end-to-end.

| Provider | Variable | Current behavior |
|---|---|---|
| Google Gemini | `GEMINI_API_KEY` | Optional intent classification; deterministic conversation and business services remain authoritative. |
| Deepgram | `DEEPGRAM_API_KEY` | Used by backend `POST /speech/transcribe` for Nova-3 English (India) transcription. |
| ElevenLabs | `ELEVENLABS_API_KEY` | Not used for TTS in the current build; browser speech synthesis remains active. A voice ID and protected server adapter are still required. |

Get provider keys only from their official dashboards: [Gemini](https://aistudio.google.com/), [Deepgram](https://console.deepgram.com/), and [ElevenLabs](https://elevenlabs.io/). Keep the values in `.env`; do not put them in `VITE_*` variables, source files, screenshots, logs, or chat messages. Restart the backend after changing environment values.

`GET /providers/status` reports provider names, configuration state, and
fallback modes only; it never returns secret values. Configuration status
means a value is present, not that a live provider request has been validated.

Google OAuth is not implemented yet. Do not expect `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, or a session secret to enable sign-in in this build.
The sign-in and sign-up pages intentionally collect no credentials.
