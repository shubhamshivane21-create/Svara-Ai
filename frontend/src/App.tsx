import { FormEvent, useEffect, useRef, useState } from "react";
import { Analytics } from "@vercel/analytics/react";
import { Appointment, AuthUser, getAppointments, getAuthSession, getHandoffs, getMetrics, getProviderStatus, Handoff, MetricsSummary, ProviderStatus, sendConversationTurn, synthesizeSpeech, wsBase } from "./api";
import { computeRms, DEFAULT_VAD_CONFIG, downsampleTo16kPcm } from "./audio/pcmResampler";
import { CheckIcon, MicIcon, MicOffIcon, StopIcon } from "./components/Icons";
import SidebarLayout from "./components/SidebarLayout";
import AccessPage from "./pages/AccessPage";
import DashboardPage from "./pages/DashboardPage";
import LandingPage from "./pages/LandingPage";

type VoiceState = "idle" | "connecting" | "listening" | "thinking" | "speaking" | "interrupted" | "error";
type Message = { role: "customer" | "assistant"; text: string; confirmed?: boolean };

const AUDIO_LEVEL_THROTTLE_MS = 65;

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
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const silentGainRef = useRef<GainNode | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const keepaliveTimerRef = useRef<number | null>(null);
  const activeTurnIdRef = useRef<string | null>(null);
  const cancelledTurnIdsRef = useRef<Set<string>>(new Set());
  const mutedRef = useRef(false);
  const voiceActiveRef = useRef(false);
  const voiceStateRef = useRef<VoiceState>("idle");
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    mutedRef.current = muted;
    workletNodeRef.current?.port.postMessage({ type: "mute", muted });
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
    if (language !== "en-IN") {
      setError("Experimental transcription mode keeps replies as text because a matching browser voice is not guaranteed.");
      setVoiceState(voiceActiveRef.current ? "listening" : "idle");
      return;
    }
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

  const stopVoiceSession = (nextState: VoiceState = "idle") => {
    stopSpeech();
    if (keepaliveTimerRef.current !== null) {
      window.clearInterval(keepaliveTimerRef.current);
      keepaliveTimerRef.current = null;
    }
    if (workletNodeRef.current) {
      workletNodeRef.current.port.onmessage = null;
      workletNodeRef.current.disconnect();
      workletNodeRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current.onaudioprocess = null;
      processorRef.current = null;
    }
    if (sourceRef.current) {
      sourceRef.current.disconnect();
      sourceRef.current = null;
    }
    if (silentGainRef.current) {
      silentGainRef.current.disconnect();
      silentGainRef.current = null;
    }
    if (audioContextRef.current) {
      const ctx = audioContextRef.current;
      audioContextRef.current = null;
      if (ctx.state !== "closed") {
        void ctx.close().catch(() => {});
      }
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (wsRef.current) {
      if (wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "flush" }));
      }
      wsRef.current.onopen = null;
      wsRef.current.onmessage = null;
      wsRef.current.onerror = null;
      wsRef.current.onclose = null;
      wsRef.current.close();
      wsRef.current = null;
    }
    setVoiceActive(false);
    setMuted(false);
    setInterimTranscript("");
    setAudioLevel(0);
    setVoiceState(nextState);
  };

  const interruptAssistant = () => {
    stopSpeech();
    if (activeTurnIdRef.current) {
      cancelledTurnIdsRef.current.add(activeTurnIdRef.current);
      activeTurnIdRef.current = null;
    }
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
      setMessages((current) => [...current, { role: "assistant", text: reply.response, confirmed: reply.completed }]);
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

  const populateComposer = (prompt: string) => {
    setInput(prompt);
    composerRef.current?.focus();
  };

  const toggleVoiceSession = async () => {
    if (voiceActive) {
      stopVoiceSession();
      return;
    }
    if (voiceState === "connecting" || wsRef.current) {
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

      ws.onopen = async () => {
        if (wsRef.current !== ws) return;
        setVoiceActive(true);
        setVoiceState("listening");
        const source = audioContext.createMediaStreamSource(stream);
        const silentGain = audioContext.createGain();
        silentGain.gain.value = 0;
        sourceRef.current = source;
        silentGainRef.current = silentGain;

        let noiseFloor = 0.008;
        let bargeInFrames = 0;
        let lastLevelUpdate = 0;
        let lastLevelValue = 0;
        let turnSpeechFrames = 0;
        let localTurnActive = false;
        let lastTurnSpeechAt = 0;
        let lastFlushAt = 0;
        const recentRoomLevels: number[] = [];

        const handleAudioFrame = (rms: number, pcm: ArrayBuffer | null) => {
          // Learn a conservative room-noise floor from the quietest recent
          // frames. Do not keep raising it while a person is talking: doing so
          // would make ordinary speech look like permanent background noise.
          if (!localTurnActive && !mutedRef.current) {
            recentRoomLevels.push(rms);
            if (recentRoomLevels.length > 30) recentRoomLevels.shift();
            const sortedLevels = [...recentRoomLevels].sort((a, b) => a - b);
            const lowPercentile = sortedLevels[Math.floor((sortedLevels.length - 1) * 0.2)] ?? rms;
            noiseFloor = noiseFloor * 0.82 + lowPercentile * 0.18;
          }

          const speechThreshold = Math.max(DEFAULT_VAD_CONFIG.minSpeechRms, noiseFloor * DEFAULT_VAD_CONFIG.noiseMultiplier);
          const isSpeechFrame = !mutedRef.current && rms >= speechThreshold;
          const turnSpeechThreshold = speechThreshold;
          const isTurnSpeech = !mutedRef.current && rms >= turnSpeechThreshold;
          const now = performance.now();

          // Deepgram remains the transcription authority. This local VAD only
          // provides a reliable end-of-turn nudge when room noise prevents the
          // remote endpoint detector from observing a clean silence boundary.
          if (isTurnSpeech) {
            turnSpeechFrames += 1;
            if (turnSpeechFrames >= 2) {
              localTurnActive = true;
              lastTurnSpeechAt = now;
            }
          } else {
            turnSpeechFrames = 0;
            if (localTurnActive && now - lastTurnSpeechAt >= 800 && now - lastFlushAt >= 1000) {
              localTurnActive = false;
              lastFlushAt = now;
              recentRoomLevels.length = 0;
              if (ws.readyState === WebSocket.OPEN) {
                ws.send(JSON.stringify({ type: "flush" }));
              }
            }
          }

          const normalizedLevel = mutedRef.current ? 0 : isSpeechFrame ? Math.min(1, rms * 8) : Math.min(0.18, rms * 3);
          if (
            (now - lastLevelUpdate >= AUDIO_LEVEL_THROTTLE_MS && Math.abs(normalizedLevel - lastLevelValue) >= 0.02) ||
            (normalizedLevel === 0 && lastLevelValue !== 0)
          ) {
            lastLevelUpdate = now;
            lastLevelValue = normalizedLevel;
            setAudioLevel(normalizedLevel);
          }

          // Smart Barge-In: require sustained speech across multiple frames (ignores clicks & spikes)
          const bargeInThreshold = Math.max(
            DEFAULT_VAD_CONFIG.bargeInMinRms,
            noiseFloor * DEFAULT_VAD_CONFIG.bargeInNoiseMultiplier,
          );
          if (!mutedRef.current && voiceStateRef.current === "speaking") {
            if (rms >= bargeInThreshold) {
              bargeInFrames += 1;
              if (bargeInFrames >= DEFAULT_VAD_CONFIG.bargeInConsecutiveFrames) {
                bargeInFrames = 0;
                interruptAssistant();
              }
            } else {
              bargeInFrames = 0;
            }
          } else {
            bargeInFrames = 0;
          }

          // Stream continuous real 16 kHz PCM audio so Deepgram's neural VAD and endpointing
          // receive natural speech boundaries without destructive digital zero-gating.
          if (ws.readyState === WebSocket.OPEN && !mutedRef.current && pcm) {
            ws.send(pcm);
          }
        };

        let usingWorklet = false;
        if (typeof AudioWorkletNode !== "undefined" && audioContext.audioWorklet) {
          try {
            await audioContext.audioWorklet.addModule("/audio/svara-capture-processor.js");
            if (ws.readyState === WebSocket.OPEN && audioContext.state !== "closed") {
              const workletNode = new AudioWorkletNode(audioContext, "svara-capture-processor", {
                numberOfInputs: 1,
                numberOfOutputs: 1,
                channelCount: 1,
              });
              workletNodeRef.current = workletNode;
              workletNode.port.postMessage({ type: "mute", muted: mutedRef.current });
              workletNode.port.onmessage = (event: MessageEvent<{ type: string; pcm: ArrayBuffer | null; rms: number }>) => {
                if (event.data?.type === "audio") {
                  handleAudioFrame(event.data.rms, event.data.pcm);
                }
              };
              source.connect(workletNode);
              workletNode.connect(silentGain);
              silentGain.connect(audioContext.destination);
              usingWorklet = true;
            }
          } catch (workletError) {
            console.warn("AudioWorklet unavailable; falling back to ScriptProcessorNode.", workletError);
          }
        }

        if (!usingWorklet && ws.readyState === WebSocket.OPEN && audioContext.state !== "closed") {
          const processor = audioContext.createScriptProcessor(2048, 1, 1);
          processorRef.current = processor;
          processor.onaudioprocess = (event) => {
            const channel = event.inputBuffer.getChannelData(0);
            const rms = computeRms(channel);
            const pcm = mutedRef.current ? null : downsampleTo16kPcm(channel, audioContext.sampleRate);
            handleAudioFrame(rms, pcm);
          };
          source.connect(processor);
          processor.connect(silentGain);
          silentGain.connect(audioContext.destination);
        }

        keepaliveTimerRef.current = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "keepalive" }));
          }
        }, 8000);
      };

      ws.onmessage = async (event) => {
        let data: Record<string, unknown>;
        try {
          data = JSON.parse(event.data as string) as Record<string, unknown>;
        } catch (parseError) {
          console.warn("Malformed WebSocket frame ignored.", parseError);
          return;
        }
        const turnId = typeof data.turn_id === "string" ? data.turn_id : null;
        if (data.type === "speech_started") {
          if (voiceStateRef.current === "speaking") {
            interruptAssistant();
          }
        } else if (data.type === "state") {
          if (data.state === "thinking") setVoiceState("thinking");
          else if (data.state === "listening" && voiceStateRef.current !== "speaking") setVoiceState("listening");
        } else if (data.type === "transcript") {
          if (data.is_final) {
            setInterimTranscript("");
            setMessages((current) => [...current, { role: "customer", text: String(data.text || "") }]);
          } else {
            setInterimTranscript(String(data.text || ""));
          }
        } else if (data.type === "assistant_text") {
          if (turnId) activeTurnIdRef.current = turnId;
          if (typeof data.conversation_id === "string") setConversationId(data.conversation_id);
          setMessages((current) => [...current, {
            role: "assistant",
            text: String(data.text || ""),
            confirmed: data.completed === true,
          }]);
          void refreshAppointments();
        } else if (data.type === "audio") {
          if (turnId && cancelledTurnIdsRef.current.has(turnId)) return;
          try {
            const binary = atob(String(data.data || ""));
            const bytes = new Uint8Array(binary.length);
            for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
            const blob = new Blob([bytes], { type: String(data.mime || "audio/mpeg") });
            await playAudioBlob(blob);
          } catch (playbackError) {
            console.warn("Audio playback failed; recovering voice state.", playbackError);
            setError("Audio playback was blocked or failed. The reply text is shown above.");
            setVoiceState(voiceActiveRef.current ? "listening" : "idle");
          }
        } else if (data.type === "speak_browser") {
          if (turnId && cancelledTurnIdsRef.current.has(turnId)) return;
          speak(
            String(data.text || ""),
            (st) => setVoiceState(st === "idle" && voiceActiveRef.current ? "listening" : st),
            setError,
            speechRate,
            speechVolume,
            selectedVoice,
            browserVoices,
          );
        } else if (data.type === "error") {
          setError(String(data.detail || "Real-time voice encountered an error."));
          setVoiceState(voiceActiveRef.current ? "listening" : "error");
        }
      };

      ws.onerror = () => {
        stopVoiceSession("error");
        setError("Real-time voice WebSocket failed to connect. Use text input or try again.");
      };

      ws.onclose = () => {
        if (voiceActiveRef.current || voiceStateRef.current === "connecting") {
          stopVoiceSession();
        }
      };
    } catch (microphoneError) {
      const name = microphoneError instanceof DOMException ? microphoneError.name : "";
      stopVoiceSession("error");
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
                <option value="en-IN">English (India)</option>
                <option value="hi-IN">Hindi transcription (experimental)</option>
                <option value="mr-IN">Marathi transcription (experimental)</option>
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

          <section className="judge-walkthrough" aria-labelledby="judge-walkthrough-title">
            <div className="judge-walkthrough-heading">
              <div>
                <p className="eyebrow">JUDGE WALKTHROUGH</p>
                <h3 id="judge-walkthrough-title">Try SVARA in under two minutes</h3>
              </div>
              <span>Safe guided scenarios</span>
            </div>
            <div className="judge-scenarios">
              <button type="button" onClick={() => void submitTurn("What are your opening hours?")}><b>1. Knowledge</b><small>Ask a grounded business question</small></button>
              <button type="button" onClick={() => void submitTurn("Can you check the available appointment slots for tomorrow?")}><b>2. Availability</b><small>Uses the live availability service</small></button>
              <button type="button" onClick={() => populateComposer("I would like to book an appointment.")}><b>3. Book</b><small>Provide details, then explicitly confirm</small></button>
              <button type="button" onClick={() => populateComposer("I want to reschedule an appointment.")}><b>4. Manage</b><small>Reference + registered phone required</small></button>
              <button type="button" onClick={() => void submitTurn("I need to speak to a human.")}><b>5. Escalate</b><small>Creates a simulated follow-up request</small></button>
            </div>
            <p>For management, use the booking reference and registered phone from an appointment you create in this session. Sign in to view only your own saved dashboard records.</p>
            <p className="judge-disclosure">The handoff is a saved simulated queue for human follow-up, not a live staffed call transfer.</p>
          </section>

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

          <div className={"messages" + (messages.length === 1 ? " messages-compact" : "")} ref={messagesContainerRef} aria-live="polite">
            {messages.map((message, index) => (
              <article className={"message " + message.role} key={index}>
                <span>{message.role === "assistant" ? "SVARA" : "YOU"}</span>
                {message.role === "assistant" && message.confirmed && <em className="action-confirmed">Backend confirmed</em>}
                <p>{message.text}</p>
              </article>
            ))}
          </div>

          <form className="composer" onSubmit={submitText}>
            <label htmlFor="message">Type a message</label>
            <div>
              <textarea
                id="message"
                ref={composerRef}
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
          <p className="hint">{language === "en-IN"
            ? "English (India) is the fully supported voice experience. Audio is sent to Deepgram through the backend; text input is always available."
            : "Experimental transcription mode: replies remain text-first, and browser speech may not have a matching Hindi or Marathi voice."}</p>
          <details className="speech-controls">
            <summary>Spoken reply settings <span>{language !== "en-IN" ? "Text-first experimental mode" : elevenLabsActive ? "Configured ElevenLabs voice" : "Browser voice · English (India)"}</span></summary>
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
          <div className="metrics-strip"><span><b>{appointments.filter((item) => item.status === "booked").length}</b> active bookings</span><span><b>{metrics?.p95_turn_latency_ms ?? "—"}{metrics?.p95_turn_latency_ms ? "ms" : ""}</b> backend turn P95</span></div>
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
  if (path === "/demo") return (
    <>
      <ReceptionistDemo />
      <Analytics />
    </>
  );
  if (path === "/dashboard" || path === "/profile") return (
    <>
      <DashboardPage />
      <Analytics />
    </>
  );
  if (path === "/signin") return (
    <>
      <AccessPage mode="signin" />
      <Analytics />
    </>
  );
  if (path === "/signup") return (
    <>
      <AccessPage mode="signup" />
      <Analytics />
    </>
  );
  return (
    <>
      <LandingPage />
      <Analytics />
    </>
  );
}
