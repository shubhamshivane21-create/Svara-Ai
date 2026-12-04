# SVARA audit report

## Implemented and tested

- FastAPI + SQLite appointment API: availability, atomic booking, idempotency, reschedule, cancellation, identity verification, and audit events.
- Persisted conversation state, grounded lexical FAQ retrieval, simulated persisted handoff queue, MCP stdio adapter, and metrics endpoint.
- React/Vite receptionist interface, text fallback, browser speech recognition/synthesis fallback, appointment dashboard, guided action prompts, and live metrics display.
- Verification: backend suite passes 16 tests; frontend TypeScript build check passes.

## Partially implemented

- Conversation routing is a local rule-based provider in `backend/app/agent/provider.py`, not an LLM provider with tool calling.
- Voice uses browser APIs in `frontend/src/App.tsx`; it has no verified cloud STT/TTS provider or multilingual accuracy evidence.
- Dashboard exposes appointments and metrics, but lacks dedicated handoff, conversation, FAQ-administration, search, and filter views.

## Missing or blocked

- Gemini/other LLM, Deepgram STT, and ElevenLabs TTS adapters are not configured because no credentials were supplied.
- Cloud provider status checks, provider setup guide, and full admin analytics remain incomplete.
- No live staffed transfer is configured; handoff is honestly labelled simulated.
