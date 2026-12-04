# SVARA audit report

Last verified: 2026-12-04 (`python -m pytest backend/tests -q` -> 56 passed; `npm run build` in `frontend/` passes).

## Implemented and tested

- FastAPI + SQLite appointment API: availability, atomic booking, idempotency, reschedule, cancellation, identity verification, and audit events.
- Persisted conversation state, grounded lexical FAQ retrieval with an out-of-knowledge-base threshold, simulated persisted handoff queue, MCP stdio adapter, and metrics endpoint.
- Deepgram Nova-3 transcription (`POST /speech/transcribe`) and ElevenLabs synthesis (`POST /speech/synthesize`) with browser fallbacks. Provider calls are mocked in tests; live behaviour needs keys and manual checks.
- Email/password and Google OAuth authentication (Argon2id, opaque hashed sessions, CSRF + origin checks, PKCE/state/browser binding, ID-token validation).
- React/Vite landing page, public demo, sign-in/sign-up and dashboard.

## Fixed in this audit

- Cancelling a second booking in a slot that already had a cancelled booking crashed with an `IntegrityError`; replaced the table-level unique constraint with a partial unique index on booked rows, with an automatic migration for existing databases.
- FAQ retrieval answered almost any question that shared one word with the FAQ; it now requires real overlap and coverage.
- Linking a Google account to an existing password account now revokes the unverified password and sessions (account pre-hijacking defence).

## Known limitations

- Conversation routing is rule-based (Gemini only classifies intent); slot filling expects `key: value` style phrasing and ISO dates.
- Hindi/Marathi/Hinglish support is limited to a few keywords in FAQ retrieval; the intent classifier is English-only unless Gemini is configured.
- `GET /appointments`, `/handoffs`, `/metrics/summary` are public because the demo is public and uses synthetic data; do not put real customer data behind this build.
- No rate limiting on verification or conversation endpoints.
- The MCP adapter is a hand-written stdio JSON-RPC server, not the official MCP SDK.
- Tokens, voice usage and cost per resolved call are not measured.
- No live staffed transfer; handoff is honestly labelled simulated.
