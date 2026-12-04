# SVARA Performance Report

## Method

The backend records one conversation_turn metric after each HTTP conversation
turn. Each event stores total backend duration, outcome, pending action when
known, and a non-sensitive error category. Metrics live in SQLite and are
available at the metrics summary endpoint.

Conversation decisions and task execution are deterministic, with local
lexical FAQ retrieval. Gemini can classify intent when configured, and the
backend can call Deepgram for request-based speech transcription. Spoken
replies use server-side ElevenLabs TTS when configured, with browser speech
synthesis as the fallback.

## Current evidence

Use the live metrics summary response for current latency and outcome counts.
Do not claim a target is achieved until a representative judge-style sample has
been recorded.

| Measure | Current status |
| --- | --- |
| Workflow regression tests | Run the backend test suite after each change |
| LLM tokens | Not measured; provider usage is not instrumented |
| Voice usage | Not measured; browser speech APIs do not report usage here |
| Estimated cost | Not measured; provider usage and pricing are not instrumented |
| P95 turn latency | Available after conversation-turn samples are recorded |

## Verified automated scenarios

On 2026-12-04, the backend suite passed 56 tests. It covers
FAQ grounding, unknown-answer handoff, confirmation-gated booking, dashboard
persistence, unavailable-slot recovery, duplicate prevention, verified
rescheduling and cancellation, privacy denial, simulated backend failure with
no false success, Asia/Kolkata tomorrow resolution, MCP tool safety, metrics
summary output, a mocked Deepgram transcription request/response contract,
repeat cancellation of a slot, legacy database migration, out-of-knowledge-base
questions that must not be answered, and Google account linking.

This is functional regression evidence, not a production latency benchmark.
The browser microphone-permission and speech-interruption checks remain manual.

## Limits

- Backend timing excludes browser capture and speech-synthesis time, and
  external transcription-provider latency is not included in conversation-turn
  metrics.
- The MCP adapter uses stdio JSON-RPC and shares normal service functions.
- This report intentionally makes no claim against the hackathon target metrics.
