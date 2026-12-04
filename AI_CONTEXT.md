# SVARA AI Context

Last updated: 2026-12-03 (Milestone 5 MCP and metrics slice).

## Current state

The workspace contains a FastAPI + SQLite backend with deterministic appointment workflows, a persisted conversation API, local lexical FAQ retrieval, a simulated persisted handoff queue, a React frontend, a stdio MCP adapter, and persisted backend metrics. Gemini may classify intent when configured; it does not author task decisions. Deepgram is integrated for request-based speech transcription. Google OAuth and server-side ElevenLabs TTS are implemented (see README).

## Implemented files

- `backend/app/main.py`: FastAPI endpoints for health, availability, booking, verification, rescheduling, and cancellation.
- `backend/app/database.py`: SQLite schema with transactional connections and a uniqueness constraint for active date/time slots.
- `backend/app/services.py`: validated business logic, idempotency handling, ownership checks, audit events, and synthetic demo seed data.
- `backend/app/schemas.py`: request validation; mutation APIs require `explicit_confirmation: true`.
- `backend/tests/test_appointments.py`: repeatable API tests.
- `knowledge/business_faq.md`: fictional SVARA Service Studio facts to be used by the later retrieval milestone.

## Milestone 2 conversation API

POST /conversations/turn persists short conversation state in SQLite. It begins
with book, reschedule, or cancel, then currently accepts labelled details such
as name, phone, service, date in YYYY-MM-DD, and time in HH:MM. It checks
availability before seeking confirmation, verifies booking reference plus phone
before a change, and reports a mutation as successful only after the existing
backend service succeeds.

The intent provider in backend/app/agent/provider.py is deliberately
credential-free and rule-based. It provides a replaceable boundary and a
system-prompt contract for a future LLM adapter; it must not be described as
an LLM-enabled implementation yet.

Milestone 2 verification completed on 2026-12-03: 5 tests passed in 0.93
seconds. The suite now covers a booking that stays uncommitted until a separate
affirmative turn and an unverified cancellation attempt that fails identity
checks. The non-failing Starlette/httpx deprecation warning remains.

## Milestone 3 retrieval and handoff

The curated knowledge source is knowledge/business_faq.md. The retrieval module
in backend/app/agent/knowledge.py splits it into heading-based chunks and ranks
them with token-overlap lexical scoring. This is lexical retrieval, not vector
or embedding search. It returns source IDs for traceability.

Conversation questions that retrieve a relevant chunk receive an answer
constructed only from that FAQ chunk. Questions with no relevant chunk receive
an explicit unknown-answer response and offer a human handoff. On request, the
system stores a handoff request plus a concise conversation summary in SQLite.
The reply truthfully labels this as a simulated queue, not a live transfer.

Milestone 3 verification completed on 2026-12-03: 7 tests passed in 1.16
seconds. New coverage verifies FAQ retrieval, a grounded hours response,
unknown-answer fallback, and handoff creation.

## Commands

From the repository root in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r .\backend\requirements.txt
$env:PYTHONPATH = (Resolve-Path .\backend)
pytest .\backend\tests -q
uvicorn app.main:app --app-dir .\backend --reload
```

Swagger UI: `http://127.0.0.1:8000/docs`.

## Milestone 4 frontend

The frontend is in frontend/ and uses React, TypeScript, and Vite. It sends
text turns to the real conversation endpoint, refreshes the SQLite-backed
appointment dashboard after every turn, and uses browser speech synthesis.
Microphone input is recorded with MediaRecorder and transcribed through the
backend Deepgram adapter; the user reviews and can edit every transcript.
Text input remains usable when microphone permission or transcription fails.

The backend now exposes GET /appointments for the dashboard. It returns
authoritative stored appointment records and the frontend never inserts mock
appointments. Backend CORS is limited to the local Vite development origins.

From the project root, run the backend in one terminal:
python -m uvicorn app.main:app --app-dir .\backend --reload

In a second terminal, run the frontend:
Set-Location .\frontend
npm run dev

Milestone 4 verification completed on 2026-12-03: TypeScript type checking
passed and the expanded backend suite passed 8 tests in 1.12 seconds. The full
Vite production bundle could not run in this environment because Windows
Application Control blocked Rollup's native binary. Do not bypass that policy;
try the same npm run build command in the user's VS Code terminal.

The user visually verified the running frontend at localhost:5173 on
2026-12-03. The SVARA assistant screen rendered correctly, reported a live
backend connection, and displayed the real seeded Demo Customer appointment
from SQLite. This confirms local frontend-backend integration in the user's
browser. It does not yet confirm microphone or end-to-end booking interaction.

## Actual verification

- `python -m compileall -q .\\backend` completed successfully on 2026-12-03.
- An offline service-level workflow verification completed successfully on 2026-12-03: booking, idempotent replay, duplicate-slot rejection, failed ownership verification, rescheduling, and cancellation all passed against a temporary SQLite database.
- Dependencies were installed in the local `.venv` on 2026-12-03 using `python -m pip install -r .\\backend\\requirements.txt`.
- `python -m pytest .\\backend\\tests -q` passed: **3 passed** in 0.54 seconds. Coverage includes idempotent booking/conflict rejection, verified reschedule, and confirmed cancellation. Pytest emitted one non-failing Starlette/httpx deprecation warning.
- `tzdata` is included for Windows installs; the business layer also uses the fixed UTC+05:30 India offset if the system timezone database is unavailable.

## Demo data

`SVR-DEMO01` belongs to synthetic customer phone `+919876543210`; it is scheduled for `2030-01-15 11:00`. It is safe only for the demo.

## Important boundaries

- Do not replace the backend business rules with model-generated decisions.
- Keep secrets in `.env`, never in browser code. Do not commit `.env`; there is
  currently no `.env.example`.
- The only supported services are `consultation`, `device_diagnostic`, and `express_repair`.
- The unique active-slot constraint covers a start time, not service durations; expand it only after preserving existing correctness tests.

## Milestone 5 MCP and metrics

The stdio MCP adapter is backend/app/mcp/server.py. Tool definitions and
handlers are backend/app/mcp/tools.py; handlers call existing business services
and enforce confirmation for every mutation. Available tools:
search_knowledge_base, check_availability, verify_customer, book_appointment,
reschedule_appointment, cancel_appointment, and request_human_handoff.

Metrics are stored in the SQLite metrics_events table and served by
GET /metrics/summary. They record non-sensitive turn duration, outcome, action
when known, and error category. Provider token/audio usage and cost are not
instrumented. The report is in reports/performance_report.md.

Milestone 5 verification completed on 2026-12-03: 10 backend tests passed in
1.33 seconds. The stdio MCP server successfully handled initialize, tools/list,
and a real check_availability call. The Starlette/httpx warning remains
non-failing.

## Next milestone

Milestone 6 final verification completed on 2026-12-03: 14 backend tests
passed in 1.79 seconds. The test evidence is recorded in tests/scenarios.md
and reports/performance_report.md. The relative date word tomorrow now resolves
from the Asia/Kolkata date. DEMO_RUNBOOK.md contains the local startup commands
and the two-minute walkthrough. Browser microphone permission and speech
interruption remain manual checks; no claim is made that they were automated.

## Receptionist routing repair (2026-12-03)

The text receptionist did have persisted tools and appointment services, but
the conversation router trapped a customer in `handoff_offered` after an
unanswered FAQ. A later message such as "Please book my appointment" was
therefore incorrectly answered with the FAQ fallback instead of entering the
booking flow. This is now fixed in `backend/app/agent/conversation.py`:

- Booking, rescheduling, cancellation, FAQ, and human-handoff intents can be
  started after an FAQ fallback, a completed action, or a recoverable action
  error without reloading the page.
- The text parser accepts ordinary details such as "My name is Asha", "my
  phone is +919811112222", "consultation", "on 2030-01-16 at 10:00", a bare
  `SVR-...` booking reference, and "yes please" confirmation. The original
  labelled input format still works.
- Booking still checks availability before asking for confirmation; all
  bookings, reschedules, cancellations, and handoff requests remain persisted
  in SQLite and success messages are produced only after their backend action
  succeeds.
- Added regression tests for leaving the FAQ fallback to book an appointment
  and for beginning a new FAQ request after a completed handoff.

Verification after the repair:

```powershell
$env:PYTHONPATH = (Resolve-Path .\backend)
.\.venv\Scripts\python.exe -m pytest .\backend\tests -q
```

Result: **16 passed** in 1.56 seconds. The only output was the pre-existing,
non-failing Starlette/httpx deprecation warning. `python -m compileall -q
.\backend` and `npm exec -- tsc -b` from `frontend/` also passed. The running
backend health endpoint returned `{"status":"ok"}`.

At the end of this repair session, the existing backend responded at
`http://127.0.0.1:8000/health` and the Vite frontend was started successfully
at `http://127.0.0.1:5173` (HTTP 200). This only confirms local serving; use
the manual flow below to verify browser input and optional microphone behavior.

Remaining manual checks: start the backend and Vite frontend, then try the
text booking flow in the browser. Microphone permission, browser speech
recognition, and speech interruption have not been automatically verified.
No cloud LLM, paid voice provider, live call-transfer service, or external API
credentials are configured or claimed to work; text mode and the persisted
simulated handoff queue are the verified fallback.

## Judge-ready interface upgrade (2026-12-03)

The React interface now makes existing verified capabilities visible rather
than presenting SVARA as a single basic chat card. It adds guided entry points
for booking, availability, booking management, and human handoff; FAQ prompt
chips; a clear new-conversation control; live appointment count and P95 latency
from `/metrics/summary`; and transparent reliability indicators. All actions
still route through the existing conversation API and SQLite-backed services.

Verified after the UI change: `npm exec -- tsc -b` passed from `frontend/` and
the backend suite remains **16 passed**. Voice is still browser-provided speech
recognition/synthesis, not a verified real-time cloud voice pipeline.

## Handoff operations view (2026-12-03)

The backend now exposes persisted handoff records through `GET /handoffs` and
the interface displays the latest simulated queue entries with their reference,
reason, status, and bounded conversation summary. This is intentionally labelled
as a simulated support queue, never as a live-agent connection. A regression
test verifies the queue API after a handoff request.

## Final handoff

Before submission, run the local application, execute the two manual browser
checks in tests/scenarios.md, record a short backup screen capture, and only
then mark those two checklist items as passed.

## Submission materials

README.md was refreshed into a judge-ready project overview on 2026-12-03.
SUBMISSION_CHECKLIST.md records verified claims, remaining portal actions, and
claims to avoid. No source repository URL, deployed URL, backup recording, or
portal submission has been created by this project context.

## Backend speech transcription repair (2026-12-03)

The browser's built-in SpeechRecognition API failed to start in the user's
browser. The microphone flow now records audio with MediaRecorder, sends it
to `POST /speech/transcribe`, and has the FastAPI backend call Deepgram Nova-3
with `en-IN`. The API key remains server-side; audio is sent to Deepgram for
transcription. The endpoint enforces audio content type and a 15 MB limit,
returns explicit provider errors, and preserves text input as a fallback.

`GET /providers/status` now reports backend transcription mode when the
Deepgram key is configured. Focused API tests mock the external provider so
they validate the request/response path without sending sample audio to a
third party. Browser microphone permission and a real provider transcription
still need manual verification in the user's browser.

## Current landing, access, and speech state (2026-12-03)

The public routes are `/` (landing page with a live FAQ preview), `/signin`,
`/signup`, and `/demo`. Sign-in and sign-up are honest setup states: they do not
collect passwords or claim authentication. Google OAuth, a customer session,
and protected customer routes are not implemented. Demo records are synthetic.

The browser captures mono audio with echo cancellation, noise suppression, and
automatic gain control where supported, then sends it to the backend for
Deepgram Nova-3 transcription using `en-IN`. The API returns transcript text
but no confidence score; the interface explicitly tells users to double-check
names, dates, and times. Spoken replies use ElevenLabs when configured, else
browser `speechSynthesis`. Real recognition accuracy and microphone
permissions have not been verified; see `tests/speech_scenarios.md`.

