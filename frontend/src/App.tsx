import { FormEvent, useEffect, useRef, useState } from "react";
import { Appointment, AuthUser, getAppointments, getAuthSession, getHandoffs, getMetrics, getProviderStatus, Handoff, MetricsSummary, ProviderStatus, sendConversationTurn, synthesizeSpeech, wsBase } from "./api";
import { CheckIcon, MicIcon, MicOffIcon, StopIcon } from "./components/Icons";
import SidebarLayout from "./components/SidebarLayout";
import AccessPage from "./pages/AccessPage";
import DashboardPage from "./pages/DashboardPage";
import LandingPage from "./pages/LandingPage";

type VoiceState = "idle" | "connecting" | "listening" | "thinking" | "speaking" | "interrupted" | "error";
type Message = { role: "customer" | "assistant"; text: string };

function downsampleTo16kPcm(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  const targetRate = 16000;
  const ratio = inputSampleRate / targetRate;
  const outputLength = Math.max(1, Math.floor(input.length / ratio));
  const buffer = new ArrayBuffer(outputLength * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < outputLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
      count++;
    }
    const sample = count > 0 ? sum / count : input[start] || 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return buffer;
}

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
  const [speechRate, setSpeechRate] = useState(0.95);
  const [speechVolume, setSpeechVolume] = useState(0.9);
  const [selectedVoice, setSelectedVoice] = useState("");
  const [browserVoices, setBrowserVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [language, setLanguage] = useState("en-IN");
  const [voiceActive, setVoiceActive] = useState(false);
  const [muted, setMuted] = useState(false);
  const [interimTranscript, setInterimTranscript] = useState("");
  const [audioLevel, setAudioLevel] = useState(0);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [csrfToken, setCsrfToken] = useState("");
  const elevenLabsAudioRef = useRef<HTMLAudioElement | null>(null);
  const elevenLabsAudioUrlRef = useRef<string | null>(null);
  const speechRequestIdRef = useRef(0);
  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const keepaliveTimerRef = useRef<number | null>(null);
  const mutedRef = useRef(false);
  const voiceActiveRef = useRef(false);
  const voiceStateRef = useRef<VoiceState>("idle");
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    voiceActiveRef.current = voiceActive;
  }, [voiceActive]);

  useEffect(() => {
    voiceStateRef.current = voiceState;
  }, [voiceState]);

  const stopSpeech = () => {
    speechRequestIdRef.current += 1;
    window.speechSynthesis?.cancel();
    stopAudio(elevenLabsAudioRef.current, elevenLabsAudioUrlRef.current);
    elevenLabsAudioRef.current = null;
    elevenLabsAudioUrlRef.current = null;
  };

  const playAudioBlob = async (audioBlob: Blob) => {
    stopSpeech();
    const requestId = speechRequestIdRef.current;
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
      setVoiceState(voiceActiveRef.current ? "listening" : "idle");
    };
    audio.onerror = () => {
      if (requestId !== speechRequestIdRef.current) return;
      stopAudio(audio, audioUrl);
      elevenLabsAudioRef.current = null;
      elevenLabsAudioUrlRef.current = null;
      setVoiceState(voiceActiveRef.current ? "listening" : "error");
    };
    await audio.play();
    if (requestId === speechRequestIdRef.current) setVoiceState("speaking");
  };

  const speakReply = async (
    text: string,
    providerState: ProviderStatus | null = providers,
    preferBrowser = false,
  ) => {
    stopSpeech();
    const requestId = speechRequestIdRef.current;
    const finishState = () => setVoiceState(voiceActiveRef.current ? "listening" : "idle");
    if (preferBrowser) {
      speak(text, (st) => setVoiceState(st === "idle" && voiceActiveRef.current ? "listening" : st), setError, speechRate, speechVolume, selectedVoice, browserVoices);
      return;
    }
    const textToSpeech = providerState?.providers.text_to_speech;
    if (textToSpeech?.provider === "elevenlabs" && textToSpeech.configured) {
      try {
        setVoiceState("thinking");
        const audioBlob = await synthesizeSpeech(text);
        if (requestId !== speechRequestIdRef.current) return;
        await playAudioBlob(audioBlob);
      } catch (playbackError) {
        if (requestId !== speechRequestIdRef.current) return;
        stopAudio(elevenLabsAudioRef.current, elevenLabsAudioUrlRef.current);
        elevenLabsAudioRef.current = null;
        elevenLabsAudioUrlRef.current = null;
        const message = playbackError instanceof Error ? playbackError.message : "Server speech generation failed.";
        setError(`${message} Using browser speech fallback.`);
        speak(text, (st) => setVoiceState(st === "idle" && voiceActiveRef.current ? "listening" : st), setError, speechRate, speechVolume, selectedVoice, browserVoices);
      }
      return;
    }
    speak(text, (st) => setVoiceState(st === "idle" && voiceActiveRef.current ? "listening" : st), setError, speechRate, speechVolume, selectedVoice, browserVoices);
    void finishState;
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

  const stopVoiceSession = () => {
    stopSpeech();
    if (keepaliveTimerRef.current !== null) {
      window.clearInterval(keepaliveTimerRef.current);
      keepaliveTimerRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current.onaudioprocess = null;
      processorRef.current = null;
    }
    if (audioContextRef.current) {
      void audioContextRef.current.close();
      audioContextRef.current = null;
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (wsRef.current) {
      if (wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "flush" }));
      }
      wsRef.current.onclose = null;
      wsRef.current.close();
      wsRef.current = null;
    }
    setVoiceActive(false);
    setMuted(false);
    setInterimTranscript("");
    setAudioLevel(0);
    setVoiceState("idle");
  };

  const interruptAssistant = () => {
    stopSpeech();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "barge_in" }));
    }
    setVoiceState(voiceActiveRef.current ? "interrupted" : "idle");
    if (voiceActiveRef.current) {
      window.setTimeout(() => {
        if (voiceActiveRef.current && voiceStateRef.current === "interrupted") {
          setVoiceState("listening");
        }
      }, 450);
    }
  };

  const resetConversation = () => {
    stopSpeech();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "reset" }));
    }
    setConversationId(null);
    setMessages([starter]);
    setInput("");
    setInterimTranscript("");
    setError(null);
    setVoiceState(voiceActiveRef.current ? "listening" : "idle");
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
      stopVoiceSession();
      window.speechSynthesis?.removeEventListener("voiceschanged", loadVoices);
    };
  }, []);

  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, voiceState, interimTranscript]);

  const submitTurn = async (rawMessage: string) => {
    const message = rawMessage.trim();
    if (!message || voiceState === "thinking") return;
    stopSpeech();
    setError(null);
    setMessages((current) => [...current, { role: "customer", text: message }]);
    setInput("");
    setVoiceState("thinking");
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

  const toggleVoiceSession = async () => {
    if (voiceActive) {
      stopVoiceSession();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setVoiceState("error");
      setError("Microphone access is unavailable in this browser. Use the text box below.");
      return;
    }
    setError(null);
    setInterimTranscript("");
    setVoiceState("connecting");

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;

      const audioContext = new AudioContext();
      if (audioContext.state === "suspended") {
        await audioContext.resume();
      }
      audioContextRef.current = audioContext;

      const params = new URLSearchParams({ language });
      if (conversationId) params.set("conversation_id", conversationId);
      const ws = new WebSocket(`${wsBase}/ws/voice?${params.toString()}`);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setVoiceActive(true);
        setVoiceState("listening");
        const source = audioContext.createMediaStreamSource(stream);
        const processor = audioContext.createScriptProcessor(4096, 1, 1);
        const silentGain = audioContext.createGain();
        silentGain.gain.value = 0;
        processorRef.current = processor;

        processor.onaudioprocess = (event) => {
          const channel = event.inputBuffer.getChannelData(0);
          let sum = 0;
          for (let i = 0; i < channel.length; i++) sum += channel[i] * channel[i];
          const rms = Math.sqrt(sum / channel.length);
          const normalizedLevel = mutedRef.current ? 0 : Math.min(1, rms * 8);
          setAudioLevel(normalizedLevel);

          // Client-side barge-in when user speaks clearly while AI is speaking
          if (!mutedRef.current && voiceStateRef.current === "speaking" && rms > 0.045) {
            interruptAssistant();
          }
          if (!mutedRef.current && ws.readyState === WebSocket.OPEN) {
            ws.send(downsampleTo16kPcm(channel, audioContext.sampleRate));
          }
        };

        source.connect(processor);
        processor.connect(silentGain);
        silentGain.connect(audioContext.destination);

        keepaliveTimerRef.current = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "keepalive" }));
          }
        }, 8000);
      };

      ws.onmessage = async (event) => {
        try {
          const data = JSON.parse(event.data as string);
          if (data.type === "speech_started") {
            if (voiceStateRef.current === "speaking") {
              stopSpeech();
              setVoiceState("interrupted");
            }
          } else if (data.type === "state") {
            if (data.state === "thinking") setVoiceState("thinking");
            else if (data.state === "listening" && voiceStateRef.current !== "speaking") setVoiceState("listening");
          } else if (data.type === "transcript") {
            if (data.is_final) {
              setInterimTranscript("");
              setMessages((current) => [...current, { role: "customer", text: data.text }]);
            } else {
              setInterimTranscript(data.text);
            }
          } else if (data.type === "assistant_text") {
            if (data.conversation_id) setConversationId(data.conversation_id);
            setMessages((current) => [...current, { role: "assistant", text: data.text }]);
            void refreshAppointments();
          } else if (data.type === "audio") {
            const binary = atob(data.data as string);
            const bytes = new Uint8Array(binary.length);
            for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
            const blob = new Blob([bytes], { type: data.mime || "audio/mpeg" });
            await playAudioBlob(blob);
          } else if (data.type === "speak_browser") {
            speak(
              data.text,
              (st) => setVoiceState(st === "idle" && voiceActiveRef.current ? "listening" : st),
              setError,
              speechRate,
              speechVolume,
              selectedVoice,
              browserVoices,
            );
          } else if (data.type === "error") {
            setError(data.detail || "Real-time voice encountered an error.");
          }
        } catch {
          // Ignore malformed control frames
        }
      };

      ws.onerror = () => {
        setError("Real-time voice WebSocket failed to connect. Use text input or try again.");
      };

      ws.onclose = () => {
        if (voiceActiveRef.current) {
          stopVoiceSession();
        }
      };
    } catch (microphoneError) {
      const name = microphoneError instanceof DOMException ? microphoneError.name : "";
      setVoiceState("error");
      setError(
        name === "NotAllowedError" || name === "SecurityError"
          ? "Microphone permission was denied. Allow microphone access or use the text box below."
          : name === "NotFoundError"
            ? "No microphone was found. Connect a microphone or use the text box below."
            : "Could not start the microphone. Check browser permissions or use the text box below.",
      );
    }
  };

  const stateLabel: Record<VoiceState, string> = {
    idle: "Ready",
    connecting: "Connecting",
    listening: muted ? "Muted" : "Listening",
    thinking: "Thinking",
    speaking: "Speaking",
    interrupted: "Interrupted",
    error: "Needs attention",
  };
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
            <h1>AI Voice Receptionist</h1>
          </div>
          <span className={"connection " + (backendOnline === false ? "connection-offline" : "")}>
            <i /> {backendOnline === null ? "Connecting" : backendOnline ? "Live backend" : "Backend offline"}
          </span>
        </header>

        <section className="quick-actions-compact" aria-label="Quick actions">
          <button type="button" onClick={() => void submitTurn("I want to book an appointment")}>Book appointment</button>
          <button type="button" onClick={() => void submitTurn("I want to check availability")}>Check availability</button>
          <button type="button" onClick={() => void submitTurn("I want to reschedule my appointment")}>Manage booking</button>
          <button type="button" onClick={() => void submitTurn("I need a human agent")}>Human handoff</button>
        </section>

      <section className="grid">
        <section className="assistant-card" id="receptionist" aria-label="SVARA AI receptionist">
          <div className="card-heading">
            <div>
              <p className="eyebrow">AI RECEPTIONIST</p>
              <h2>Talk to SVARA</h2>
            </div>
            <div className="heading-actions">
              <select
                className="voice-lang-select"
                value={language}
                onChange={(event) => setLanguage(event.target.value)}
                disabled={voiceActive}
                aria-label="Voice language"
              >
                <option value="en-IN">English (IN)</option>
                <option value="hi">Hindi</option>
                <option value="mr-IN">Marathi</option>
              </select>
              <span className={"state state-" + voiceState}>{stateLabel[voiceState]}</span>
              {latestAssistantReply && (
                <button
                  className="quiet-button"
                  type="button"
                  onClick={() => {
                    if (voiceState === "speaking") {
                      interruptAssistant();
                    } else {
                      void speakReply(latestAssistantReply, providers);
                    }
                  }}
                  disabled={voiceState === "thinking" || voiceState === "connecting"}
                >
                  {voiceState === "speaking" ? "Interrupt AI" : "Speak reply"}
                </button>
              )}
              <button className="quiet-button" type="button" onClick={resetConversation}>New</button>
            </div>
          </div>

          <div className="voice-orb-stage">
            <button
              type="button"
              className={"voice-orb voice-orb-" + voiceState}
              onClick={() => void toggleVoiceSession()}
              disabled={voiceState === "connecting"}
              style={{ "--orb-level": audioLevel } as React.CSSProperties}
            >
              <span className="voice-orb-ring" aria-hidden="true" />
              <span className="voice-orb-core">
                {voiceActive ? <><StopIcon /> End Voice</> : voiceState === "connecting" ? "Connecting…" : <><MicIcon /> Start Voice</>}
              </span>
            </button>
            <div className="voice-stage-meta">
              <div className="waveform-bars" aria-hidden="true">
                {[0.4, 0.75, 1, 0.85, 0.55, 0.9, 0.6].map((mult, idx) => (
                  <span
                    key={idx}
                    style={{
                      height: `${Math.max(18, Math.round((voiceActive ? (0.2 + audioLevel * 0.8) : 0.15) * mult * 100))}%`,
                    }}
                  />
                ))}
              </div>
              <div className="voice-stage-controls">
                {voiceActive && (
                  <button
                    type="button"
                    className="quiet-button icon-inline-button"
                    onClick={() => setMuted((m) => !m)}
                  >
                    {muted ? <><MicIcon width={15} height={15} /> Unmute mic</> : <><MicOffIcon width={15} height={15} /> Mute mic</>}
                  </button>
                )}
                <span className="voice-live-caption" aria-live="polite">
                  {interimTranscript
                    ? `Hearing: “${interimTranscript}”`
                    : voiceActive
                      ? "Continuous listening active — speak naturally or interrupt anytime."
                      : "Click Start Voice for hands-free streaming conversation."}
                </span>
              </div>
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

          <form className="composer" onSubmit={submitText}>
            <label htmlFor="message">Type a message</label>
            <div>
              <textarea
                id="message"
                rows={2}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void submitTurn(input);
                  }
                }}
                placeholder="Ask about hours, or say you want to book… (Press Enter to send)"
                disabled={voiceState === "thinking"}
              />
              <button type="submit" disabled={!input.trim() || voiceState === "thinking"}>Send</button>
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
          <div className="trust-list">
            <span><CheckIcon /> SQLite-backed records</span>
            <span><CheckIcon /> Identity checks before changes</span>
            <span><CheckIcon /> MCP-ready tools</span>
          </div>
          <p className="dashboard-note">These records are loaded from SQLite. The dashboard refreshes after every conversation turn.</p>
        </aside>
      </section>
      <section className="handoff-panel" id="support">
        <div className="card-heading">
          <div>
            <p className="eyebrow">SUPPORT QUEUE</p>
            <h2>Escalations</h2>
          </div>
          <span className="queue-status">{handoffs.filter((h) => h.status === "queued").length} pending · {handoffs.length} total</span>
        </div>
        <div className="handoff-list">
          {handoffs.length === 0 ? (
            <p className="empty">No support requests queued.</p>
          ) : (
            handoffs.slice(0, 3).map((handoff) => (
              <article className="handoff" key={handoff.handoff_reference}>
                <div>
                  <b>{handoff.handoff_reference}</b>
                  <span>{handoff.reason}</span>
                </div>
                <em>{handoff.status}</em>
              </article>
            ))
          )}
        </div>
      </section>

      <details className="system-health-panel">
        <summary>System Health &amp; Provider Diagnostics</summary>
        <div className="provider-list" style={{ marginTop: 14 }}>
          {providers ? Object.entries(providers.providers).map(([name, provider]) => {
            const browserSpeechFallback = name === "text_to_speech" && provider.provider.toLowerCase().includes("browser");
            return (
              <article key={name}>
                <span className={provider.configured && !browserSpeechFallback ? "provider-on" : "provider-off"}>
                  <i className="provider-dot" aria-hidden="true" />
                  {browserSpeechFallback ? "Browser fallback" : provider.configured ? "Configured" : "Fallback"}
                </span>
                <b>{browserSpeechFallback ? "Browser speech synthesis" : name.replace(/_/g, " ")}</b>
                <small>{browserSpeechFallback ? provider.mode : `${provider.provider} · ${provider.mode}`}</small>
              </article>
            );
          }) : <p className="empty">Checking provider configuration…</p>}
        </div>
      </details>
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
