# SVARA AI — Verification Report

Last automated run: 2026-12-05.

## Automated evidence

- Backend: `PYTHONPATH=backend .venv\\Scripts\\python.exe -m pytest backend\\tests -q`
  - **82 passed, 0 failed**.
  - One upstream Starlette `TestClient` deprecation warning was emitted.
- Frontend production build: `npm run build` in `frontend/`
  - **Passed**: TypeScript compilation and Vite production build.
- Frontend unit tests: no supported frontend test script is currently configured. The repository contains the PCM resampler test source, but no configured runner is claimed as evidence here.

## Coverage represented by the backend suite

Appointment confirmation, idempotency, duplicate-slot protection, reference-plus-phone verification, rescheduling, cancellation, lexical knowledge grounding, unknown-question handoff, persisted conversations, account isolation, email/Google session contracts, Deepgram WebSocket turn handling, barge-in/stale-audio guards, and the 30-phrase rule-based intent benchmark.

## Measured benchmark

- Rule-based intent dataset: **29/30 (96.7%)** on the repository's 30 English text phrases.
- This is not speech-recognition accuracy, WER, microphone accuracy, or an end-to-end production quality score.

## Manual checks still required

- Browser microphone permission and real speech on the target device.
- Google OAuth credentials/callback in the configured Google Cloud project.
- ElevenLabs playback under the account's live quota/voice permissions.
- Responsive visual check at the final recording viewport.

## Known boundaries

Backend Turn P95 measures backend conversation processing only. It excludes browser capture, external transcription, network, and spoken-playback time. Hindi and Marathi are experimental transcription options; English (India) is the fully supported voice path.
