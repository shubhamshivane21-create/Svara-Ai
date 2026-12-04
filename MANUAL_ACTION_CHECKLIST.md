# SVARA AI — Manual Action Checklist

Keep all secrets in your local project-root `.env` file. Never commit `.env` or paste keys into frontend code (`VITE_*`), screenshots, or chat.

## 1. Environment Variables (`.env`)

| Variable | Purpose | Provider Signup URL | Free-Tier / Notes | How to Verify |
| --- | --- | --- | --- | --- |
| `GEMINI_API_KEY` | Intent classification & natural-language field extraction | https://aistudio.google.com/ | Free tier has per-minute rate limits; deterministic fallback stays active on errors | `GET /providers/status` shows `llm.configured: true` |
| `DEEPGRAM_API_KEY` | Real-time streaming STT (`/ws/voice`) & batch STT (`/speech/transcribe`) | https://console.deepgram.com/ | Free credit tier; supports `nova-3` streaming | Click **Start Voice** on `/demo` and speak |
| `ELEVENLABS_API_KEY` | Server-side ElevenLabs TTS (`/speech/synthesize` & `/ws/voice`) | https://elevenlabs.io/app/settings/api-keys | Free tier restricts Voice Library voices (`402`); SVARA automatically falls back to premade voice `EXAVITQu4vr4xnSDxMaL` | `POST /speech/synthesize` returns `200 audio/mpeg` |
| `ELEVENLABS_VOICE_ID` | Preferred ElevenLabs voice ID | https://elevenlabs.io/voice-library | Use a premade voice ID on free plans (e.g. `EXAVITQu4vr4xnSDxMaL`) | Hear voice reply on `/demo` |
| `GOOGLE_CLIENT_ID` | Google OAuth Web client ID | https://console.cloud.google.com/auth/clients | Authorized JS origin: `http://localhost:5173`; Redirect URI: `http://localhost:8000/auth/google/callback` | Click **Continue with Google** on `/` or `/signin` |
| `GOOGLE_CLIENT_SECRET` | Google OAuth Web client secret | https://console.cloud.google.com/auth/clients | Server-side code exchange only | Complete Google sign-in and land on `/demo` |

## 2. Optional Telephony Setup (Twilio Media Streams)

SVARA includes a Twilio Media Streams adapter (`POST /telephony/twilio/voice` and `WS /ws/telephony/twilio`). To receive real phone calls:
1. Create a Twilio account and purchase/verify a voice-enabled phone number.
2. Expose your local backend (`127.0.0.1:8000`) over a public HTTPS/WSS tunnel (for example, `ngrok http 8000` or a deployed HTTPS domain).
3. Set `SVARA_PUBLIC_BASE_URL` in `.env` to that public HTTPS URL and restart the backend.
4. In Twilio Console → Phone Numbers → Active Numbers → Voice Configuration, set **A Call Comes In** webhook to `POST https://<your-public-host>/telephony/twilio/voice`.
