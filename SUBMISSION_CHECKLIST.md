# SVARA Submission Checklist

## Verified before submission

- [x] `main` matches `origin/main` before this final pass.
- [x] 82 backend tests passed on 2026-12-05.
- [x] Frontend production build passed on 2026-12-05.
- [x] Judge Walkthrough and backend-confirmed action indicator added.
- [x] Forest is the default theme; Forest/Navy/Paper switcher remains available.
- [x] Documentation distinguishes automated evidence, manual checks and known limits.

## Manual checks before recording

- [ ] Restart backend with `.venv\\Scripts\\python.exe` and open only `http://localhost:5173`.
- [ ] Allow microphone permission and test one English voice turn.
- [ ] Confirm Google OAuth only if the configured Google project is available.
- [ ] Record the text-input backup route as well.
- [ ] Use only synthetic booking details in screenshots/video.
- [ ] Submit repository link, video and required portal fields before the deadline.

## Safe claims

- Validated, explicit-confirmation appointment flows with SQLite persistence and account isolation.
- Real-time WebSocket microphone streaming with Deepgram Nova-3 and TTS fallback.
- Lexical grounded knowledge search and simulated persisted human-follow-up queue.
- 29/30 (96.7%) result on the included English rule-based intent dataset.

## Claims to avoid

- Vector/embedding RAG, tool-calling LLM, live human call transfer, measured speech WER, measured end-to-end latency, provider cost figures or full Hindi/Marathi conversation support.
