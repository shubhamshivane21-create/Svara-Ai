# SVARA AI — Test & Accuracy Report

## 1. Automated Test Suite
- **Backend `pytest`** (`python -m pytest .\backend\tests -q`):
  - **61 passed, 0 failed** (`1` Starlette `TestClient` httpx deprecation warning) in `332.59s`.
  - Covers appointment booking/rescheduling/cancellation, slot conflict & partial unique index regression, identity verification, explicit confirmation, knowledge retrieval & document upload, Google OAuth & email auth, config loading, MCP tools, Twilio TwiML, and the 30-phrase accuracy benchmark.
- **Frontend Build** (`npm run build` in `frontend/`):
  - `tsc -b && vite build` passed (`40` modules transformed, `464ms`).

## 2. Accuracy Measurements (30-Phrase Dataset)
- **Rule-Based Intent Accuracy** (`backend/tests/test_accuracy_benchmark.py`, 30 phrases): **29/30 (96.7%)**
- **Entity Extraction & Multi-Turn Correction**: Passed (`customer_name`, `service`, `appointment_date`, `appointment_time` including `4:30 pm -> 16:30`, and mid-confirmation update `4 PM -> 5 PM -> Booked successfully`).
- **Word Error Rate (WER) & Live Noisy-Room Mic Accuracy**: Not measured in an automated physical-microphone test (requires live human microphone recording in the browser).

## 3. Live End-to-End Voice WebSocket Verification (`WS /ws/voice`)
- Connected to `ws://127.0.0.1:8000/ws/voice?language=en-IN` and executed 3 sequential turns (`"Hello"`, `"What are your opening hours?"`, `"Is 4 PM available?"`):
  - Initial state: `{'type': 'state', 'state': 'listening'}`
  - All 3 turns returned `assistant_text` and ElevenLabs `audio` (`197,336`, `922,912`, and `138,264` base64 bytes of `audio/mpeg`) with zero WebSocket disconnects.
- Live Deepgram `nova-3` WebSocket handshake verified for `en-IN`, `hi` (Hindi), and `mr-IN` (Marathi).
- Live Gemini `gemini-flash-lite-latest` verified for intent classification (`Book`) and JSON field extraction.
