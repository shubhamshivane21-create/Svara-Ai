# SVARA Judge Scenario Checklist

Run these against the same local build used for the demo. Record pass or fail,
date, and any issue found. Do not mark an unchecked scenario as passing.

- [x] FAQ hours answer is grounded in the local FAQ (automated).
- [x] Unsupported question refuses to invent an answer and offers simulated handoff (automated).
- [x] Available booking is confirmed only after a separate affirmative turn and appears in the dashboard (automated).
- [x] Unavailable slot offers alternatives and creates no booking (automated).
- [x] Duplicate attempts for one slot allow only one booking (automated).
- [x] Verified reschedule updates the saved appointment (automated).
- [x] Wrong phone/reference cannot expose or modify an appointment (automated).
- [x] Cancellation without explicit confirmation changes nothing (automated).
- [x] Confirmed verified cancellation marks the appointment cancelled (automated).
- [x] Simulated handoff creates a HND reference and summary (automated).
- [ ] Browser microphone denial leaves text input usable.
- [ ] Browser interruption stops current speech playback where speech synthesis is supported.
- [x] MCP initialize, tool listing, and one safe tool call succeed (automated).
- [x] Metrics summary displays a sample count after live conversation turns (automated).
- [x] Relative date tomorrow resolves using Asia/Kolkata (automated).
- [x] Simulated backend failure never returns a success confirmation (automated).
