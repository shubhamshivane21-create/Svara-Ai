# SVARA Demo Runbook

## Start

Start the FastAPI backend from the repository root with the project virtual environment, then start Vite in `frontend/`. Open `http://localhost:5173` and use the **Forest** theme.

## Two-to-three minute judge walkthrough

1. Open `/demo` and point out the **Judge Walkthrough** panel.
2. Click **Knowledge** or type: `What are your opening hours?` Show the grounded answer.
3. Click **Availability** or type: `Can you check the available appointment slots for tomorrow?` Explain that availability comes from the backend service; do not claim fixed slots.
4. Click **Book** to fill the composer. Send it, provide the requested synthetic name, phone, service, date and time, then explicitly answer `yes`. Show the generated reference, **Backend confirmed** badge and refreshed appointment record for the signed-in account.
5. Use that newly created reference and registered phone to demonstrate rescheduling or cancellation. State that both are verified server-side.
6. Click **Escalate**. Show the handoff reference and saved simulated support queue. Say clearly: “This creates a follow-up request; it is not a live staffed call transfer.”
7. Summarize: Browser microphone → WebSocket audio → Deepgram Nova-3 → persisted conversation orchestration → validated SQLite operations → ElevenLabs or browser speech fallback.

## Voice notes and backup plan

- English (India) is the supported end-to-end voice path.
- Hindi/Marathi are experimental transcription modes; keep the response text visible when there is no matching playback voice.
- If microphone permission or a provider is unavailable, use the text composer. It executes the same conversation and validated backend flows.

## Honest claims

- Knowledge search is lexical grounding over curated/uploaded text, not vector RAG.
- Gemini may assist intent/field extraction when configured; it does not execute business tools.
- Backend Turn P95 is backend processing time, not complete microphone-to-audio latency.
