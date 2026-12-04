import { FormEvent, useEffect, useRef, useState } from "react";
import { Appointment, AuthUser, getAppointments, getAuthSession, getHandoffs, getMetrics, getProviderStatus, Handoff, MetricsSummary, ProviderStatus, sendConversationTurn, synthesizeSpeech, transcribeAudio } from "./api";
import SidebarLayout from "./components/SidebarLayout";
import AccessPage from "./pages/AccessPage";
import DashboardPage from "./pages/DashboardPage";
import LandingPage from "./pages/LandingPage";

type VoiceState = "idle" | "listening" | "transcribing" | "review" | "processing" | "speaking" | "error" | "text_fallback";
type Message = { role: "customer" | "assistant"; text: string };

const starter: Message = {
  role: "assistant",
  text: "Hello, I am SVARA, the AI receptionist. I can answer service questions or help with appointments.",
};

function speak(
  text: string,
  setVoiceState: (state: VoiceState) => void,
  setError: (message: string | null) => void,
  rate: number,
  volume: number,
  voiceURI: string,
  voices: SpeechSynthesisVoice[],
) {
  if (!("speechSynthesis" in window)) {
    setVoiceState("idle");
    setError("Spoken playback is unavailable in this browser. The reply is still shown above.");
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-IN";
    utterance.rate = rate;
    utterance.volume = volume;
    utterance.voice = voices.find((voice) => voice.voiceURI === voiceURI) ?? null;
    utterance.onstart = () => setVoiceState("speaking");
    utterance.onend = () => setVoiceState("idle");
    utterance.onerror = (event) => {
      setVoiceState("idle");
      if (event.error !== "interrupted" && event.error !== "canceled") {
        setError("Spoken playback failed. You can still read the displayed reply.");
      }
    };
    window.speechSynthesis.speak(utterance);
  } catch {
    setVoiceState("idle");
    setError("Spoken playback failed. You can still read the displayed reply.");
  }
}

function stopAudio(audio: HTMLAudioElement | null, audioUrl: string | null) {
  if (audio) {
    audio.onended = null;
    audio.onerror = null;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
  }
  if (audioUrl) URL.revokeObjectURL(audioUrl);
}

function ReceptionistDemo() {
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([starter]);
  const [input, setInput] = useState("");
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);
  const [handoffs, setHandoffs] = useState<Handoff[]>([]);
  const [providers, setProviders] = useState<ProviderStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [transcriptConfidence, setTranscriptConfidence] = useState<number | null>(null);
  const [speechRate, setSpeechRate] = useState(0.9);
  const [speechVolume, setSpeechVolume] = useState(0.8);
  const [selectedVoice, setSelectedVoice] = useState("");
  const [browserVoices, setBrowserVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [csrfToken, setCsrfToken] = useState("");
  const elevenLabsAudioRef = useRef<HTMLAudioElement | null>(null);
  const elevenLabsAudioUrlRef = useRef<string | null>(null);
  const speechRequestIdRef = useRef(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const recordingSessionRef = useRef(0);
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);

  const stopSpeech = () => {
    speechRequestIdRef.current += 1;
    window.speechSynthesis?.cancel();
    stopAudio(elevenLabsAudioRef.current, elevenLabsAudioUrlRef.current);
    elevenLabsAudioRef.current = null;
    elevenLabsAudioUrlRef.current = null;
  };

  const speakReply = async (
    text: string,
    providerState: ProviderStatus | null = providers,
    preferBrowser = false,
  ) => {
    stopSpeech();
    const requestId = speechRequestIdRef.current;
    if (preferBrowser) {
      speak(text, setVoiceState, setError, speechRate, speechVolume, selectedVoice, browserVoices);
      return;
    }
    const textToSpeech = providerState?.providers.text_to_speech;
    if (textToSpeech?.provider === "elevenlabs" && textToSpeech.configured) {
      try {
        setVoiceState("processing");
        const audioBlob = await synthesizeSpeech(text);
        if (requestId !== speechRequestIdRef.current) return;
        const audioUrl = URL.createObjectURL(audioBlob);
        const audio = new Audio(audioUrl);
        elevenLabsAudioRef.current = audio;
        elevenLabsAudioUrlRef.current = audioUrl;
        audio.playbackRate = speechRate;
        audio.volume = speechVolume;
        audio.onended = () => {
          if (requestId !== speechRequestIdRef.current) return;
          stopAudio(audio, audioUrl);
          elevenLabsAudioRef.current = null;
          elevenLabsAudioUrlRef.current = null;
          setVoiceState("idle");
        };
        audio.onerror = () => {
          if (requestId !== speechRequestIdRef.current) return;
          stopAudio(audio, audioUrl);
          elevenLabsAudioRef.current = null;
          elevenLabsAudioUrlRef.current = null;
          setVoiceState("error");
          setError("ElevenLabs audio playback failed. The reply is still available as text.");
        };
        await audio.play();
        if (requestId === speechRequestIdRef.current) setVoiceState("speaking");
      } catch (playbackError) {
        if (requestId !== speechRequestIdRef.current) return;
        stopAudio(elevenLabsAudioRef.current, elevenLabsAudioUrlRef.current);
        elevenLabsAudioRef.current = null;
        elevenLabsAudioUrlRef.current = null;
        const message = playbackError instanceof Error
          ? playbackError.message
          : "Server speech generation failed.";
        setError(`${message} Select “Speak reply” to play it with your browser voice.`);
        speak(text, setVoiceState, setError, speechRate, speechVolume, selectedVoice, browserVoices);
      }
      return;
    }
    speak(text, setVoiceState, setError, speechRate, speechVolume, selectedVoice, browserVoices);
  };

  const refreshAppointments = async () => {
    try {
      const [saved, performance, pendingHandoffs, providerState] = await Promise.all([getAppointments(), getMetrics(), getHandoffs(), getProviderStatus()]);
      setAppointments(saved);
      setMetrics(performance);
      setHandoffs(pendingHandoffs);
      setProviders(providerState);
      setBackendOnline(true);
      return providerState;
    } catch (requestError) {
      setBackendOnline(false);
      setError(requestError instanceof Error
        ? requestError.message
        : "Dashboard data is unavailable. Check that the backend is running.");
      return null;
    }
  };

  const resetConversation = () => {
    stopSpeech();
    recordingSessionRef.current += 1;
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    recorderRef.current = null;
    streamRef.current = null;
    setConversationId(null);
    setMessages([starter]);
    setInput("");
    setError(null);
    setVoiceState("idle");
  };

  useEffect(() => {
    void refreshAppointments();
    void getAuthSession()
      .then((session) => {
        setUser(session.user);
        setCsrfToken(session.csrf_token);
      })
      .catch(() => {});
    const loadVoices = () => setBrowserVoices(window.speechSynthesis?.getVoices() ?? []);
    loadVoices();
    window.speechSynthesis?.addEventListener("voiceschanged", loadVoices);
    return () => {
      recordingSessionRef.current += 1;
      if (recorderRef.current?.state === "recording") recorderRef.current.stop();
      streamRef.current?.getTracks().forEach((track) => track.stop());
      stopSpeech();
      window.speechSynthesis?.removeEventListener("voiceschanged", loadVoices);
    };
  }, []);

  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, voiceState]);

  const submitTurn = async (rawMessage: string) => {
    const message = rawMessage.trim();
    if (!message || voiceState === "processing") return;
    stopSpeech();
    setError(null);
    setMessages((current) => [...current, { role: "customer", text: message }]);
    setInput("");
    setVoiceState("processing");
    try {
      const reply = await sendConversationTurn(message, conversationId);
      setConversationId(reply.conversation_id);
      setMessages((current) => [...current, { role: "assistant", text: reply.response }]);
      const providerState = await refreshAppointments();
      await speakReply(reply.response, providerState);
    } catch (requestError) {
      const text = requestError instanceof Error ? requestError.message : "Something went wrong.";
      setError(text);
      setVoiceState("error");
    }
  };

  const submitText = (event: FormEvent) => {
    event.preventDefault();
    void submitTurn(input);
  };

  const beginListening = async () => {
    stopSpeech();
    if (voiceState === "listening") {
      setVoiceState("transcribing");
      recorderRef.current?.stop();
      return;
    }
    if (voiceState === "processing" || voiceState === "transcribing") return;
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceState("text_fallback");
      setError("Microphone recording is unavailable in this browser. Use the text box below.");
      return;
    }
    const session = ++recordingSessionRef.current;
    setError(null);
    setInput("");
    setTranscriptConfidence(null);
    try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
      if (session !== recordingSessionRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const supportedTypes = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
      const mimeType = supportedTypes.find((type) => MediaRecorder.isTypeSupported(type));
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      streamRef.current = stream;
      recorderRef.current = recorder;
      audioChunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) audioChunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        stream.getTracks().forEach((track) => track.stop());
        if (session === recordingSessionRef.current) {
          recordingSessionRef.current += 1;
          setVoiceState("text_fallback");
          setError("Microphone recording failed. Use the text box below.");
        }
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        if (session !== recordingSessionRef.current) return;
        const recording = new Blob(audioChunksRef.current, { type: recorder.mimeType || "audio/webm" });
        if (!recording.size) {
          setVoiceState("text_fallback");
          setError("No audio was recorded. Tap to speak and try again.");
          return;
        }
        setVoiceState("transcribing");
        void transcribeAudio(recording)
          .then((result) => {
            if (session !== recordingSessionRef.current) return;
            if (!result.transcript.trim()) {
              setVoiceState("text_fallback");
              setError("No clear speech was detected. Please try again or use text input.");
              return;
            }
            setTranscriptConfidence(result.confidence ?? null);
            setInput(result.transcript);
            setVoiceState("review");
          })
          .catch((transcriptionError) => {
            if (session !== recordingSessionRef.current) return;
            setVoiceState("text_fallback");
            setError(transcriptionError instanceof Error
              ? transcriptionError.message
              : "Speech transcription failed. Use the text box below.");
          });
      };
      recorder.start();
      setVoiceState("listening");
    } catch (microphoneError) {
      if (session !== recordingSessionRef.current) return;
      const name = microphoneError instanceof DOMException ? microphoneError.name : "";
      setVoiceState("text_fallback");
      setError(name === "NotAllowedError" || name === "SecurityError"
        ? "Microphone permission was denied. Allow microphone access or use the text box below."
        : name === "NotFoundError"
          ? "No microphone was found. Connect a microphone or use the text box below."
          : "The microphone could not start. Check browser permissions or use the text box below.");
    }
  };

  const stateLabel = {
    idle: "Ready",
    listening: "Listening",
    transcribing: "Transcribing",
    review: "Review transcript",
    processing: "Thinking",
    speaking: "Speaking",
    error: "Needs attention",
    text_fallback: "Text mode",
  }[voiceState];
  const textToSpeech = providers?.providers.text_to_speech;
  const elevenLabsActive = textToSpeech?.provider === "elevenlabs" && textToSpeech.configured;
  const latestAssistantReply = [...messages].reverse().find((message) => message.role === "assistant")?.text;

  return (
    <SidebarLayout
      activePage="receptionist"
      user={user}
      csrfToken={csrfToken}
      headerRight={
        <span className={"connection " + (backendOnline === false ? "connection-offline" : "")}>
          <i /> {backendOnline === null ? "Connecting" : backendOnline ? "Live" : "Offline"}
        </span>
      }
    >
      <main className="shell">
        <div className="demo-disclosure">
          <span>{user ? "SIGNED IN" : "LIVE WORKSPACE"}</span>
          {user ? `Signed in as ${user.name ? `${user.name} (${user.email})` : user.email} · SVARA Receptionist` : "SVARA Service Studio · Voice & chat appointment desk"}
        </div>
        <header className="topbar">
          <div>
            <p className="eyebrow">SVARA SERVICE STUDIO</p>
            <h1>Understand. Respond. Take action.</h1>
          </div>
          <span className={"connection " + (backendOnline === false ? "connection-offline" : "")}>
            <i /> {backendOnline === null ? "Connecting" : backendOnline ? "Live backend" : "Backend offline"}
          </span>
        </header>

      <section className="product-hero">
        <div><p className="eyebrow">RELIABLE · CONVERSATIONAL · VERIFIED</p><h2>Your front desk, reimagined for voice.</h2><p>Grounded answers and backend-confirmed appointment actions in one live console.</p></div>
        <div className="safety-proof"><span>SAFETY LAYER</span><strong>Confirmation-first actions</strong><small>Appointment changes require identity verification and explicit confirmation.</small></div>
      </section>

      <section className="quick-actions" aria-label="Start a task">
        <button onClick={() => void submitTurn("I want to book an appointment")}>01 <b>Book appointment</b><small>Find and confirm a slot</small></button>
        <button onClick={() => void submitTurn("I want to book an appointment and check availability")}>02 <b>Check availability</b><small>See real available times</small></button>
        <button onClick={() => void submitTurn("I want to reschedule my appointment")}>03 <b>Manage booking</b><small>Verify before any change</small></button>
        <button onClick={() => void submitTurn("I need a human agent")}>04 <b>Human handoff</b><small>Save a support request</small></button>
      </section>

      <section className="grid">
        <section className="assistant-card" id="receptionist" aria-label="SVARA AI receptionist">
          <div className="card-heading">
            <div>
              <p className="eyebrow">AI RECEPTIONIST</p>
              <h2>Talk to SVARA</h2>
            </div>
            <div className="heading-actions">
              <span className={"state state-" + voiceState}>{stateLabel}</span>
              {latestAssistantReply && <button className="quiet-button" type="button"
                onClick={() => {
                  if (voiceState === "speaking") {
                    stopSpeech();
                    setVoiceState("idle");
                  } else {
                    void speakReply(latestAssistantReply, providers);
                  }
                }}
                disabled={voiceState === "processing" || voiceState === "listening" || voiceState === "transcribing"}>
                {voiceState === "speaking" ? "Stop voice" : "Speak reply"}
              </button>}
              <button className="quiet-button" type="button" onClick={resetConversation}>New</button>
            </div>
          </div>

          <div className="messages" ref={messagesContainerRef} aria-live="polite">
            {messages.map((message, index) => (
              <article className={"message " + message.role} key={index}>
                <span>{message.role === "assistant" ? "SVARA" : "YOU"}</span>
                <p>{message.text}</p>
              </article>
            ))}
          </div>

          <button className={"mic " + (voiceState === "listening" ? "active" : "")}
            onClick={() => void beginListening()} disabled={voiceState === "processing" || voiceState === "transcribing"} type="button">
            <span className="mic-icon">〰 ● 〰</span>
            {voiceState === "listening" ? "Stop recording" : voiceState === "transcribing" ? "Transcribing…" : voiceState === "review" ? "Try again" : "Tap to speak"}
          </button>

          {voiceState === "review" && (
            <div className="transcript-review" role="status">
              <b>Review the recognized words before sending</b>
              <span>{transcriptConfidence !== null && transcriptConfidence < 0.55
                ? "This transcript may be uncertain. Edit it below or try recording again."
                : transcriptConfidence === null
                  ? "The current backend does not provide a confidence score. Double-check names, dates, and times."
                  : "You can edit the transcript below, or record again."}</span>
            </div>
          )}

          <form className="composer" onSubmit={submitText}>
            <label htmlFor="message">{voiceState === "review" ? "Edit transcript" : "Type a message"}</label>
            <div>
              <textarea
                id="message"
                rows={voiceState === "review" ? 3 : 2}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void submitTurn(input);
                  }
                }}
                placeholder="Ask about hours, or say you want to book… (Press Enter to send)"
                disabled={voiceState === "processing" || voiceState === "listening" || voiceState === "transcribing"}
              />
              <button type="submit" disabled={!input.trim() || voiceState === "processing" || voiceState === "listening" || voiceState === "transcribing"}>Send</button>
            </div>
          </form>
          {error && <p className="notice">{error}</p>}
          {backendOnline === false && <button className="retry-button" type="button" onClick={() => void refreshAppointments()}>Retry backend connection</button>}
          <div className="faq-chips"><button onClick={() => void submitTurn("What are your opening hours?")}>Opening hours</button><button onClick={() => void submitTurn("Which services do you offer?")}>Services</button><button onClick={() => void submitTurn("What is your cancellation policy?")}>Cancellation policy</button></div>
          <p className="hint">Language: English (India). Your recording is sent to Deepgram via the backend for transcription. Text input is always available.</p>
          <details className="speech-controls">
            <summary>Spoken reply settings <span>{elevenLabsActive ? "Configured ElevenLabs voice" : "Browser voice · English (India)"}</span></summary>
            {elevenLabsActive
              ? <p className="hint">Replies use the ElevenLabs voice selected by the server’s ELEVENLABS_VOICE_ID setting.</p>
              : <label>Browser voice
                <select value={selectedVoice} onChange={(event) => setSelectedVoice(event.target.value)} disabled={browserVoices.length === 0}>
                  <option value="">System default</option>
                  {browserVoices.filter((voice) => voice.lang.toLowerCase().startsWith("en")).map((voice) => (
                    <option value={voice.voiceURI} key={voice.voiceURI}>{voice.name} ({voice.lang})</option>
                  ))}
                </select>
              </label>}
            <label>Speaking pace <output>{speechRate.toFixed(1)}×</output>
              <input type="range" min="0.7" max="1.1" step="0.1" value={speechRate} onChange={(event) => setSpeechRate(Number(event.target.value))} />
            </label>
            <label>Playback volume <output>{Math.round(speechVolume * 100)}%</output>
              <input type="range" min="0.3" max="1" step="0.1" value={speechVolume} onChange={(event) => setSpeechVolume(Number(event.target.value))} />
            </label>
          </details>
        </section>

        <aside className="dashboard-card" id="appointments">
          <div className="card-heading">
            <div>
              <p className="eyebrow">LIVE RECORDS</p>
              <h2>Appointments</h2>
            </div>
            <button className="quiet-button" type="button" onClick={() => void refreshAppointments()}>Refresh</button>
          </div>
          <div className="appointment-list">
            {appointments.length === 0 && <p className="empty">No saved appointments yet.</p>}
            {appointments.map((appointment) => (
              <article className="appointment" key={appointment.booking_reference}>
                <div>
                  <strong>{appointment.customer_name}</strong>
                  <span>{appointment.service.replace(/_/g, " ")}</span>
                </div>
                <div className="appointment-meta">
                  <span>{appointment.appointment_date} · {appointment.appointment_time}</span>
                  <span className={"status " + appointment.status}>{appointment.status}</span>
                  <small>{appointment.booking_reference}</small>
                </div>
              </article>
            ))}
          </div>
          <div className="metrics-strip"><span><b>{appointments.filter((item) => item.status === "booked").length}</b> active bookings</span><span><b>{metrics?.p95_turn_latency_ms ?? "—"}{metrics?.p95_turn_latency_ms ? "ms" : ""}</b> P95 latency</span></div>
          <div className="trust-list"><span>✓ SQLite-backed records</span><span>✓ Identity checks before changes</span><span>✓ MCP-ready tools</span></div>
          <p className="dashboard-note">These records are loaded from SQLite. The dashboard refreshes after every conversation turn.</p>
        </aside>
      </section>
      <section className="handoff-panel" id="support">
        <div className="card-heading"><div><p className="eyebrow">HUMAN SUPPORT QUEUE</p><h2>Escalations with context</h2></div><span className="queue-status">{handoffs.length} saved</span></div>
        <p className="handoff-intro">This is a persisted simulated queue—not a live-agent connection. Each request includes a concise conversation summary for follow-up.</p>
        <div className="handoff-list">{handoffs.length === 0 ? <p className="empty">No handoff requests yet. Ask for a human agent to test the flow.</p> : handoffs.slice(0, 3).map((handoff) => <article className="handoff" key={handoff.handoff_reference}><div><b>{handoff.handoff_reference}</b><span>{handoff.reason}</span><small>{handoff.conversation_summary}</small></div><em>{handoff.status}</em></article>)}</div>
      </section>
      <section className="provider-panel"><div><p className="eyebrow">PROVIDER READINESS</p><h2>What is active now</h2><p>Configuration status only—credentials never leave the backend.</p></div><div className="provider-list">{providers ? Object.entries(providers.providers).map(([name, provider]) => {
        const browserSpeechFallback = name === "text_to_speech" && provider.provider.toLowerCase().includes("browser");
        return <article key={name}>
          <span className={provider.configured && !browserSpeechFallback ? "provider-on" : "provider-off"}>{browserSpeechFallback ? "○ Browser fallback" : provider.configured ? "● Configured" : "○ Fallback"}</span>
          <b>{browserSpeechFallback ? "Browser speech synthesis" : name.replace(/_/g, " ")}</b>
          <small>{browserSpeechFallback ? provider.mode : `${provider.provider} · ${provider.mode}`}</small>
        </article>;
      }) : <p className="empty">Checking provider configuration…</p>}</div></section>
      <section className="capability-banner"><div><p className="eyebrow">PRODUCTION RELIABILITY</p><h2>Reliable by design.</h2></div><p>Grounded FAQ retrieval <b>•</b> confirmation gates <b>•</b> conflict-safe scheduling <b>•</b> support escalation <b>•</b> latency monitoring</p></section>
      </main>
    </SidebarLayout>
  );
}

export default function App() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  useEffect(() => {
    document.title = path === "/demo" ? "SVARA — Receptionist" :
      path === "/dashboard" || path === "/profile" ? "Dashboard — SVARA" :
        path === "/signin" ? "Sign in — SVARA" :
          path === "/signup" ? "Create account — SVARA" :
            "SVARA AI — A thoughtful first hello";
  }, [path]);
  if (path === "/demo") return <ReceptionistDemo />;
  if (path === "/dashboard" || path === "/profile") return <DashboardPage />;
  if (path === "/signin") return <AccessPage mode="signin" />;
  if (path === "/signup") return <AccessPage mode="signup" />;
  return <LandingPage />;
}
