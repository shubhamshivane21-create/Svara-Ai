export type Appointment = {
  booking_reference: string;
  customer_name: string;
  service: string;
  appointment_date: string;
  appointment_time: string;
  status: "booked" | "cancelled";
};

export type ConversationReply = {
  conversation_id: string;
  state: string;
  response: string;
  pending_action: string | null;
  completed: boolean;
};

export type MetricsSummary = {
  sample_size: number;
  success_count: number;
  failure_count: number;
  success_rate: number | null;
  average_turn_latency_ms: number | null;
  p95_turn_latency_ms: number | null;
  tokens_used: string;
  voice_usage: string;
  estimated_cost: string;
};
export type Handoff = { handoff_reference: string; reason: string; conversation_summary: string; status: string; created_at: string };
export type Provider = { provider: string; configured: boolean; mode: string };
export type ProviderStatus = { providers: Record<string, Provider> };
export type TranscriptionResult = { transcript: string; confidence: number | null };
export type AuthUser = { id: number; email: string; name: string | null };
export type AuthSession = { user: AuthUser | null; csrf_token: string };
export type AuthResult = { user: AuthUser; csrf_token: string };

// Vite may listen on IPv6 localhost while the FastAPI development server listens
// on IPv4. Use the loopback address for the local API to keep HTTP and WebSocket
// voice connections on the same reachable stack.
const browserHost = window.location.hostname;
const backendHost = ["localhost", "::1", "127.0.0.1"].includes(browserHost) ? "127.0.0.1" : browserHost;
const useSameOriginDevProxy = import.meta.env.DEV && !import.meta.env.VITE_API_BASE_URL;
const apiBase = useSameOriginDevProxy
  ? ""
  : import.meta.env.VITE_API_BASE_URL || `${window.location.protocol}//${backendHost}:8000`;
export const wsBase = useSameOriginDevProxy
  ? `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`
  : apiBase.replace(/^http/, "ws");

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiBase + path, {
      credentials: "include",
      ...options,
      headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    });
  } catch {
    throw new Error(`Could not reach the SVARA backend at ${apiBase}. Start it in a terminal and keep it running.`);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "The SVARA service is unavailable. Please try again.");
  }
  return response.json() as Promise<T>;
}

let inFlightAuthSession: Promise<AuthSession> | null = null;

function readCookie(name: string): string {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return "";
}

function resolveCsrfToken(fallback: string): string {
  return readCookie("svara_csrf") || fallback;
}

export function getAuthSession() {
  if (!inFlightAuthSession) {
    inFlightAuthSession = request<AuthSession>("/auth/session").finally(() => {
      inFlightAuthSession = null;
    });
  }
  return inFlightAuthSession;
}

export function registerWithEmail(email: string, password: string, csrfToken: string) {
  return request<AuthResult>("/auth/register", {
    method: "POST",
    headers: { "X-CSRF-Token": resolveCsrfToken(csrfToken) },
    body: JSON.stringify({ email, password }),
  });
}

export function loginWithEmail(email: string, password: string, csrfToken: string) {
  return request<AuthResult>("/auth/login", {
    method: "POST",
    headers: { "X-CSRF-Token": resolveCsrfToken(csrfToken) },
    body: JSON.stringify({ email, password }),
  });
}

export async function logout(csrfToken: string): Promise<void> {
  const response = await fetch(apiBase + "/auth/logout", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": resolveCsrfToken(csrfToken) },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "Sign-out could not be completed. Please try again.");
  }
}

export function googleSignInUrl() {
  return apiBase + "/auth/google";
}

export function sendConversationTurn(message: string, conversationId: string | null) {
  return request<ConversationReply>("/conversations/turn", {
    method: "POST",
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
}

export async function transcribeAudio(audio: Blob): Promise<TranscriptionResult> {
  let response: Response;
  try {
    response = await fetch(apiBase + "/speech/transcribe", {
      method: "POST",
      headers: { "Content-Type": audio.type || "audio/webm" },
      body: audio,
    });
  } catch {
    throw new Error(`Could not reach the SVARA backend at ${apiBase}. Start it in a terminal and keep it running.`);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "Speech transcription failed. Use the text box below.");
  }
  const payload = await response.json() as { transcript: string; confidence?: number | null };
  return { transcript: payload.transcript, confidence: payload.confidence ?? null };
}

export async function synthesizeSpeech(text: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(apiBase + "/speech/synthesize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
  } catch {
    throw new Error(`Could not reach the SVARA backend at ${apiBase}. Start it in a terminal and keep it running.`);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || "ElevenLabs speech generation failed.");
  }
  if (!response.headers.get("content-type")?.startsWith("audio/")) {
    throw new Error("The speech service returned an unsupported audio response.");
  }
  return response.blob();
}

export async function getAppointments(): Promise<Appointment[]> {
  const response = await request<{ appointments: Appointment[] }>("/appointments");
  return response.appointments;
}

export function getMetrics() {
  return request<MetricsSummary>("/metrics/summary");
}

export function getHealth() {
  return request<{ status: string; service: string }>("/health");
}
export async function getHandoffs() { return (await request<{ handoffs: Handoff[] }>("/handoffs")).handoffs; }
export function getProviderStatus() { return request<ProviderStatus>("/providers/status"); }

export function bookAppointmentApi(payload: {
  customer_name: string;
  phone: string;
  service: string;
  appointment_date: string;
  appointment_time: string;
}) {
  const key = typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `ui-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return request<{ booking_reference: string; status: string }>("/appointments", {
    method: "POST",
    body: JSON.stringify({ ...payload, explicit_confirmation: true, idempotency_key: key }),
  });
}

export function rescheduleAppointmentApi(payload: {
  booking_reference: string;
  phone: string;
  new_date: string;
  new_time: string;
}) {
  return request<{ booking_reference: string; appointment_date: string; appointment_time: string; status: string }>("/appointments/reschedule", {
    method: "POST",
    body: JSON.stringify({ ...payload, explicit_confirmation: true }),
  });
}

export function cancelAppointmentApi(payload: {
  booking_reference: string;
  phone: string;
}) {
  return request<{ booking_reference: string; status: string }>("/appointments/cancel", {
    method: "POST",
    body: JSON.stringify({ ...payload, explicit_confirmation: true }),
  });
}

export type KnowledgeDocument = { filename: string; chunks: number; builtin: boolean };

export async function getKnowledgeDocuments(): Promise<KnowledgeDocument[]> {
  const res = await request<{ documents: KnowledgeDocument[] }>("/knowledge/documents");
  return res.documents;
}

export function uploadKnowledgeDocument(filename: string, content: string) {
  return request<KnowledgeDocument>("/knowledge/documents", {
    method: "POST",
    body: JSON.stringify({ filename, content }),
  });
}
