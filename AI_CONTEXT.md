# SVARA AI — Current Architecture & Context

## Stack
- **Frontend**: React 18, TypeScript, Vite (`frontend/src/`), multi-theme CSS (`forest`, `navy`, `light`) in `frontend/src/styles.css`.
- **Backend**: FastAPI + SQLite (`backend/app/`), Python 3.12, `websockets`, `httpx`, `argon2-cffi`, `google-auth`.

## Key Routes & Modules
- **Frontend Pages**:
  - `/`: `frontend/src/pages/LandingPage.tsx` — SaaS hero, animated AI voice-agent pipeline, live FAQ preview, architecture flow, and inline Google + Email sign-in/sign-up.
  - `/signin`, `/signup`: `frontend/src/pages/AccessPage.tsx` — Email/password and Google OAuth, redirecting to `/demo` on success.
  - `/demo`: `frontend/src/App.tsx` (`ReceptionistDemo`) — Real-time WebSocket voice orb (`WS /ws/voice`), live interim transcript, client+server barge-in, mute/unmute, English (India) voice plus experimental Hindi/Marathi transcription options, text fallback, backend-confirmed action badges, Judge Walkthrough, and live appointment/handoff panels.
  - `/dashboard`, `/profile`: `frontend/src/pages/DashboardPage.tsx` — Appointment Management (search, status/service filters, view, verified reschedule/cancel, new booking), support handoffs, and Knowledge Base document upload.
  - `frontend/src/components/SidebarLayout.tsx`: Collapsible & hover-expandable workspace sidebar with `ThemeSwitcher`.
- **Backend Endpoints (`backend/app/main.py`)**:
  - Auth: `GET /auth/session`, `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/google`, `GET /auth/google/callback` (`backend/app/auth.py`).
  - Real-time Voice: `WS /ws/voice` (`backend/app/agent/realtime_voice.py` -> Deepgram live streaming STT -> `process_turn` -> ElevenLabs TTS / browser fallback).
  - Telephony: `POST /telephony/twilio/voice`, `WS /ws/telephony/twilio` (`backend/app/agent/telephony.py`).
  - Conversation & Knowledge: `POST /conversations/turn`, `POST /knowledge/search`, `GET /knowledge/documents`, `POST /knowledge/documents`.
  - Appointments & Metrics: `GET /appointments`, `POST /appointments/availability`, `POST /appointments`, `POST /appointments/verify`, `POST /appointments/reschedule`, `POST /appointments/cancel`, `GET /handoffs`, `GET /metrics/summary`, `GET /providers/status`.
  - MCP Adapter: `backend/app/mcp/server.py` (stdio JSON-RPC).

## Honest Current Boundaries
- Real-time browser voice uses WebSocket PCM streaming to Deepgram Nova-3 + ElevenLabs TTS (with automatic premade-voice fallback `EXAVITQu4vr4xnSDxMaL` when a free account hits `402` on Voice Library voices). English (India) is fully supported; Hindi/Marathi are experimental recognition modes and do not claim localized response or matching TTS.
- Twilio Media Streams endpoints are implemented as an adapter; live carrier testing requires an external Twilio number + public HTTPS/WSS URL.
- Knowledge retrieval uses deterministic lexical matching with stemming, synonyms, and uploaded `.md`/`.txt` document indexing (`knowledge/uploads/`).
- Human handoff is a persisted simulated queue (`handoff_requests`), not a live staffed call transfer.
