# SVARA Audit Report

Last verified: 2026-12-05.

## Confirmed implementation

- FastAPI + SQLite performs validated appointment mutations with explicit confirmation, idempotency and active-slot protection.
- Booking changes require a booking reference plus registered phone number.
- Conversations, appointments, handoffs and metrics are scoped to the signed-in account; anonymous/demo dashboards do not expose stored account records.
- Deepgram Nova-3 receives real-time WebSocket PCM audio. ElevenLabs is used when configured, otherwise browser speech is the playback fallback.
- Knowledge search is deterministic lexical retrieval over curated/uploaded text. It is not vector or embedding RAG.
- Gemini can assist intent classification and field extraction when configured. It does not call tools or directly mutate records.
- A handoff writes a persisted simulated support request and conversation summary. It is not a live staffed transfer.

## Judge-facing safeguards

- The workspace labels completed operations only from the backend `completed` signal, then refreshes dashboard data.
- The Judge Walkthrough starts safe prompts or fills the composer; it never silently completes a booking.
- English (India) is the supported end-to-end voice path. Hindi/Marathi labels disclose experimental transcription-only behavior.

## Remaining limitations

- No rate limiting is implemented for public conversation/verification requests.
- Browser microphone, Google OAuth and paid-provider behavior require manual verification with live credentials.
- Token use, voice usage and rupee cost are not instrumented.
