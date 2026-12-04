# SVARA Demo Runbook

## Start

Terminal 1 from the repository root:

python -m uvicorn app.main:app --app-dir .\backend --reload

Terminal 2 from the repository root:

Set-Location .\frontend
npm run dev

Open the Vite address shown in Terminal 2, normally localhost:5173.

## Two-minute walkthrough

1. Ask about opening hours to show the FAQ answer.

2. Book a real appointment:
   - Send: I want to book an appointment
   - Then send labelled name, phone, service, date, and time details.
   - Review the summary, then send: yes
   - Point out the generated booking reference and refreshed dashboard row.

3. Reschedule the new booking:
   - Send: I want to reschedule
   - Then send the returned SVR reference, the registered phone, a new date,
     and a new time.
   - Send: yes
   - Show the dashboard refresh.

4. Error safety:
   - Send a booking for an already occupied time, or try the wrong phone for
     the seeded SVR-DEMO01 record.
   - Show that SVARA offers alternatives or denies the request without
     revealing customer data or claiming success.

5. Handoff:
   - Ask an unsupported question such as home-insurance availability.
   - Then send: human handoff
   - Point out the HND reference and the simulated-queue disclosure.

6. Optional integration proof:
   - Open the backend docs at localhost:8000/docs.
   - Mention the MCP command from the README and metrics summary endpoint.

## Honest disclosure

- Browser speech recognition and speech playback depend on browser support and
  microphone permission; the visible text input is the fallback.
- Handoff is a saved simulated queue, not a live staffed transfer.
- The current provider is deterministic and local; no cloud LLM, paid voice
  usage, or cost figure is claimed.
