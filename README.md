# SVARA — Smart Voice Assistant for Reception & Appointments

SVARA is a voice-first AI receptionist prototype for the fictional SVARA
Service Studio. It answers grounded business questions and performs appointment
booking, rescheduling, and cancellation through validated backend services.

Tagline: Understand. Respond. Take action.

## What works

- Responsive React experience with an interactive FAQ preview, public demo,
  microphone/text assistant, and accessible navigation.
- Microphone capture uses mono audio with browser echo cancellation, noise
  suppression, and automatic gain control where supported. Audio is streamed
  over WebSocket to Deepgram Nova-3; live interim transcripts feed the
  persisted conversation workflow.
- Spoken replies use server-side ElevenLabs TTS (`POST /speech/synthesize`)
  when `ELEVENLABS_API_KEY` is configured, and fall back to browser
  `speechSynthesis` (adjustable voice, pace, volume) if it is unavailable.
- Live SQLite-backed appointment dashboard with no mock appointment records.
- Deterministic booking, rescheduling, and cancellation workflows.
- Explicit confirmation before every booking, reschedule, or cancellation.
- Booking-reference plus registered-phone verification before changes.
- Duplicate-slot protection and idempotent booking requests.
- Local lexical retrieval from the curated FAQ with source-oriented grounding.
- Honest unknown-answer fallback and a saved simulated human handoff queue.
- Stdio JSON-RPC MCP adapter that uses the same validated business functions.
- Stored backend latency/outcome metrics and an honest performance report.

## Architecture

Browser microphone -> WebSocket PCM stream -> Deepgram Nova-3 -> persisted
conversation orchestration -> Gemini-assisted NLU when configured -> validated
business services -> SQLite -> ElevenLabs TTS or browser speech fallback.

The browser never receives provider API keys. Appointment state is confirmed
by the backend database, not by generated text. The microphone path is
continuous real-time streaming; the text conversation API is a separate
fallback path.

## Routes and access

- `/`: Product landing page with an interactive FAQ preview connected to the
  live conversation API.
- `/signin` and `/signup`: Server-backed email/password registration and
  sign-in plus Google OAuth. Passwords are Argon2id-hashed, and authentication
  uses opaque SQLite sessions in HttpOnly cookies.
- `/demo`: Public judge/demo workspace using synthetic records. It does not
  imply that a visitor is a signed-in customer.

The public demo remains unauthenticated and synthetic; signing in does not
change its access or make its demo records customer data.

### Google OAuth configuration

The backend reads `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from the
project-root `.env`; do not put either credential in frontend code or a
`VITE_*` variable. The OAuth callback path is `/auth/google/callback`, derived
from the implemented FastAPI callback route. With the documented local
development URLs, set these values in Google Cloud Console on a **Web
application** OAuth client:

- Authorized JavaScript origin: `http://localhost:5173`
- Authorized redirect URI: `http://localhost:8000/auth/google/callback`

The backend defaults `SVARA_PUBLIC_BASE_URL` to `http://localhost:8000` and
`SVARA_FRONTEND_URL` to `http://localhost:5173`. For deployment, set them to
the public HTTPS backend and frontend origins, and set
`SVARA_FRONTEND_ORIGINS` to the comma-separated allowed frontend origins. Add
the redirect URI formed from that public backend origin plus
`/auth/google/callback` and the frontend origin to the Google OAuth client.
Cookies are `Secure` automatically when the configured public backend uses
HTTPS.

## Local run

Requirements: Python 3.12+ and Node.js 20+.

From the repository root, start the backend:

    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    .\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
    $env:PYTHONPATH = (Resolve-Path .\backend)
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --reload

In a second PowerShell terminal, start the frontend:

    Set-Location .\frontend
    npm install
    npm run dev

Keep both terminals running. Open the Vite URL shown in the second terminal,
normally http://localhost:5173. API documentation is at
http://localhost:8000/docs.

## Vercel Services deployment

The repository declares two Vercel Services in the root `vercel.json`:
`frontend` (Vite) is public at `/`; `backend` (FastAPI) is public only through
`/api/*`. The frontend uses same-domain `/api` requests in production, while
local development continues to use `localhost:8000`.

Before a production deployment, configure these Vercel environment variables
for the backend service only: `GEMINI_API_KEY`, `DEEPGRAM_API_KEY`,
`ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `SVARA_SESSION_SECRET`, `SVARA_PUBLIC_BASE_URL` as
`https://<your-domain>`, `SVARA_FRONTEND_URL` as
`https://<your-domain>`, and `SVARA_FRONTEND_ORIGINS` as
`https://<your-domain>`. Google OAuth must allow the callback
`https://<your-domain>/api/auth/google/callback`. Never commit their values.

The current SQLite implementation is suitable for local development only.
Use a managed Postgres provider such as Neon before treating a Vercel
deployment as durable, because function-local files are not shared or
persistent across Vercel instances.

## Test

From the repository root:

    .\.venv\Scripts\Activate.ps1
    $env:PYTHONPATH = (Resolve-Path .\backend)
    python -m pytest .\backend\tests -q

Backend tests: `python -m pytest .\backend\tests -q`. The suite covers
appointment workflows, mocked speech and Google OAuth contracts, password
registration/login, and session invalidation; it does not measure real-world
transcription accuracy. See
`tests/scenarios.md`, `tests/speech_scenarios.md`, and
`reports/performance_report.md` for the verification boundaries.

## Safety guarantees

- No success message is returned until the SQLite mutation succeeds.
- Active slots are protected by a partial unique index on (date, time) for `booked` rows, so cancelled history never blocks a slot.
- Booking retries with the same idempotency key do not create a second record.
- Existing appointments require reference-plus-phone ownership verification.
- A true explicit confirmation is required at every mutation boundary.
- Unknown FAQ questions are not answered from invented information.
- Passwords are stored only as Argon2id hashes. Session identifiers are
  random, stored as hashes in SQLite, and invalidated on sign-out.
- Authentication mutations require a same-site CSRF token and an allowed
  browser origin. Google authorization state is one-time and browser-bound;
  Google ID tokens are verified server-side for signature, audience, issuer,
  expiry, and verified email.

## MCP adapter

The dependency-free local stdio JSON-RPC server is backend/app/mcp/server.py.
It supports initialize, tools/list, and tools/call for FAQ search,
availability, verification, booking, rescheduling, cancellation, and simulated
handoff.

Run it from the repository root:

    $env:PYTHONPATH = (Resolve-Path .\backend)
    python -m app.mcp.server

## Demo

Use DEMO_RUNBOOK.md for the two-minute walkthrough. The seeded synthetic
booking is SVR-DEMO01, registered to +919876543210. It is demo-only data.

## Honest limitations

- Conversation state is persisted. When configured, Gemini assists intent
  classification and field extraction; it does not generate tool calls or
  commit appointment changes. Validated backend functions perform every
  appointment mutation.
- FAQ retrieval is lexical token-overlap retrieval with light stemming, a small synonym map (including a few Hinglish words) and a minimum-overlap/coverage threshold so unrelated questions fall through to the handoff offer. It is not embedding/vector RAG, and Hindi/Marathi understanding is limited to those few keywords.
- English (India) is the fully supported voice experience. Hindi and Marathi
  are experimental transcription choices; replies remain text-first when a
  matching playback voice is unavailable. Browser microphone support depends
  on permission; text input remains the fallback. Audio is streamed to
  Deepgram through the backend, and provider keys never reach the browser.
- Real speech accuracy has not been measured. The test plan uses synthetic
  phrases and does not claim an accuracy percentage.
- ElevenLabs TTS depends on the account plan; on a 402 response the backend
  retries with a free premade voice, and the UI falls back to browser speech.
- Human handoff is a persisted simulated queue, not a staffed live transfer.
- Token, paid-voice usage, and cost are not measured because no metered
  usage accounting is connected to the provider calls.
