# 🎙️ SVARA AI — Voice Receptionist

> A real-time AI receptionist that listens naturally, answers grounded service questions, manages appointments with verification, and speaks its response back to the customer.

![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Deepgram](https://img.shields.io/badge/Deepgram-Nova--3-13EF93?style=for-the-badge)
![Gemini](https://img.shields.io/badge/Google_Gemini-AI-4285F4?style=for-the-badge&logo=google)
![Vercel](https://img.shields.io/badge/Deployed_on-Vercel-black?style=for-the-badge&logo=vercel)

## 🌐 Live Demo

[https://svara-ai-pi.vercel.app](https://svara-ai-pi.vercel.app)

## ✨ What SVARA Can Do

- Listen continuously through the browser microphone with noise-aware turn detection.
- Convert speech to text using Deepgram Nova-3 streaming speech recognition.
- Answer grounded questions about hours, services, prices, address, and policies.
- Check availability and guide a customer through an appointment booking.
- Require explicit confirmation before booking, rescheduling, or cancelling.
- Verify booking reference and phone number before changing an appointment.
- Speak responses with ElevenLabs TTS, with browser speech as a fallback.
- Support English (India), with experimental Hindi and Marathi transcription.
- Offer a safe simulated human-handoff queue when a request is unsupported.
- Keep signed-in users isolated from each other’s saved appointment records.

## 🔄 How It Works

1. The customer speaks or types a request.
2. The frontend streams 16 kHz PCM audio over WebSocket.
3. Deepgram transcribes the speech and detects the completed turn.
4. SVARA retrieves relevant studio knowledge or runs a validated appointment workflow.
5. The backend returns an answer and, when configured, ElevenLabs reads it aloud.

```text
Browser microphone → Deepgram STT → SVARA conversation engine
                         ↓                    ↓
                    live transcript     FAQ + validated booking tools
                                              ↓
                                   SQLite demo data → ElevenLabs / browser TTS
```

## 🛠 Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, CSS |
| Backend | FastAPI, Python 3.12, WebSockets |
| Speech to Text | Deepgram Nova-3 streaming API |
| AI / NLU | Google Gemini with deterministic fallback |
| Speech Output | ElevenLabs with browser speech fallback |
| Authentication | Email/password, Google OAuth, Argon2id, HttpOnly sessions |
| Data | SQLite for local and demo use |
| Deployment | Vercel Services |

## 📁 Project Structure

```text
Svara-Ai/
├── frontend/                 # React voice-receptionist UI
│   ├── src/
│   └── public/audio/          # AudioWorklet microphone capture
├── backend/                   # FastAPI service
│   ├── app/agent/             # Conversation, STT, TTS, FAQ logic
│   ├── app/mcp/               # Local MCP adapter
│   ├── knowledge/             # Runtime FAQ bundled with the backend
│   └── tests/                 # Backend reliability and security tests
├── tests/                     # Demo scenarios
├── .env.example               # Safe environment-variable template
└── vercel.json                # Vercel multi-service routing
```

## ⚙️ Local Setup

### 1. Clone

```bash
git clone https://github.com/shubhamshivane21-create/Svara-Ai.git
cd Svara-Ai
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and provide only the services you want to use.

```env
GEMINI_API_KEY=your_gemini_key
DEEPGRAM_API_KEY=your_deepgram_key
ELEVENLABS_API_KEY=your_elevenlabs_key
ELEVENLABS_VOICE_ID=your_elevenlabs_voice_id
GOOGLE_CLIENT_ID=your_google_oauth_client_id
GOOGLE_CLIENT_SECRET=your_google_oauth_client_secret
SVARA_SESSION_SECRET=replace_with_a_long_random_value
```

### 3. Start the backend

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
$env:PYTHONPATH = (Resolve-Path .\backend)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir .\backend --reload
```

### 4. Start the frontend

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). API docs are available at [http://localhost:8000/docs](http://localhost:8000/docs).

## 🔐 Google OAuth Setup

For local development, register:

- Origin: `http://localhost:5173`
- Callback: `http://localhost:8000/auth/google/callback`

For the live deployment, register:

- Origin: `https://svara-ai-pi.vercel.app`
- Callback: `https://svara-ai-pi.vercel.app/api/auth/google/callback`

## 🚀 Vercel Deployment

The project deploys as two Vercel Services:

- `frontend` is public at `/`.
- `backend` is reached only through `/api/*`.

Add the environment variables above in Vercel Project Settings. Also set:

```env
SVARA_PUBLIC_BASE_URL=https://your-domain.vercel.app
SVARA_FRONTEND_URL=https://your-domain.vercel.app
SVARA_FRONTEND_ORIGINS=https://your-domain.vercel.app
SVARA_DB_PATH=/tmp/svara.db
```

`/tmp` keeps the demo running on Vercel but is not permanent storage. Connect a managed PostgreSQL database such as Neon before using SVARA for persistent customer data.

## ✅ Safety and Reliability

- No appointment action succeeds until the backend confirms the database change.
- Confirmation is required for every booking, reschedule, and cancellation.
- Appointment updates require booking-reference and phone verification.
- Each account sees only its own saved records.
- Unknown requests do not receive invented studio information.
- Provider keys stay on the backend and never reach browser code.

## 🧪 Verification

```powershell
$env:PYTHONPATH = (Resolve-Path .\backend)
python -m pytest .\backend\tests -q

Set-Location .\frontend
npm run build
```

---

Built for a voice-agent hackathon using React, FastAPI, Deepgram, Gemini, ElevenLabs, and Vercel.

