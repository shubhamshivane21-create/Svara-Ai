# SVARA Submission Checklist

## Before recording or submitting

- [x] Backend test suite passed: 14 tests on 2026-12-03.
- [x] Frontend was visually verified against the live local backend.
- [x] Text fallback and speech-interruption checks were completed manually by
  the user.
- [x] Grounded FAQ, three appointment workflows, confirmation, identity
  verification, handoff, MCP, and metrics are documented.
- [ ] Create a short backup screen recording using DEMO_RUNBOOK.md.
- [ ] Capture the final local URL or deployed URL required by the portal.
- [ ] Verify submission portal requirements, team-size rule, and deadline
  directly in the official portal.
- [ ] Submit source repository, demo video, and required form fields.

## Claims that are safe to make

- SVARA is a local end-to-end prototype with a React voice/text interface and
  FastAPI/SQLite backend.
- Appointment writes are backend-confirmed and protected by confirmation,
  ownership verification, idempotency, and slot-conflict checks.
- FAQ answers use local lexical retrieval; unknown questions offer simulated
  handoff.
- 14 backend regression tests passed on 2026-12-03.

## Claims to avoid

- Do not call lexical retrieval vector or embedding RAG.
- Do not call the handoff a real staffed transfer.
- Do not claim cloud LLM, multilingual accuracy, true full-duplex voice,
  latency target achievement, cost measurement, or production readiness.
