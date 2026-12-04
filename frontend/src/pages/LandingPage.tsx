import { FormEvent, useEffect, useState } from "react";
import Brand from "../Brand";
import GoogleIcon from "../components/GoogleIcon";
import ThemeSwitcher from "../components/ThemeSwitcher";
import { AuthUser, getAuthSession, googleSignInUrl, loginWithEmail, logout, registerWithEmail, sendConversationTurn } from "../api";

const PIPELINE_STAGES = [
  { step: "01", title: "Voice Capture & VAD", desc: "Continuous streaming audio with instant barge-in detection" },
  { step: "02", title: "Deepgram Nova-3 STT", desc: "Real-time speech-to-text tuned for natural English & Hinglish" },
  { step: "03", title: "Gemini AI Brain", desc: "Multi-turn intent understanding, context memory & tool selection" },
  { step: "04", title: "Validated Business Tools", desc: "Atomic SQLite booking, rescheduling, cancellation & FAQ RAG" },
  { step: "05", title: "ElevenLabs Voice Reply", desc: "Natural low-latency spoken confirmation with browser fallback" },
];

const CAPABILITIES = [
  { index: "01", title: "Real-time voice conversation", desc: "Speak naturally without pressing stop on every turn, with instant interruption support." },
  { index: "02", title: "Appointment automation", desc: "Check availability, prevent double bookings, and confirm slots atomically in SQLite." },
  { index: "03", title: "Intelligent knowledge retrieval", desc: "Answer business questions strictly from grounded FAQ & uploaded studio documents." },
  { index: "04", title: "Natural AI responses", desc: "Warm, concise receptionist replies with multi-turn memory and natural slot filling." },
  { index: "05", title: "CRM & MCP integration", desc: "Expose validated booking and knowledge tools over JSON-RPC MCP and REST APIs." },
  { index: "06", title: "Human handoff queue", desc: "Escalate unsupported requests with a concise conversation summary for team follow-up." },
  { index: "07", title: "Security & verification", desc: "Argon2id passwords, Google OAuth PKCE, CSRF checks, and phone-verified booking changes." },
  { index: "08", title: "Live analytics & latency", desc: "Track turn latency (average & P95), booking outcomes, and support escalations." },
];

const previewQuestions = [
  "What are your opening hours?",
  "Which services do you offer?",
  "Where are you located?",
];

export default function LandingPage() {
  const [activeStage, setActiveStage] = useState(2);
  const [answer, setAnswer] = useState("Ask a question to preview a grounded answer from the live receptionist.");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [offline, setOffline] = useState(false);
  const [authMode, setAuthMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [csrfToken, setCsrfToken] = useState("");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authBusy, setAuthBusy] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setActiveStage((prev) => (prev + 1) % PIPELINE_STAGES.length);
    }, 2400);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    getAuthSession()
      .then((session) => {
        if (!active) return;
        setCsrfToken(session.csrf_token);
        setUser(session.user);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setAuthBusy(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const submitHomeAuth = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!csrfToken || authBusy) return;
    setAuthBusy(true);
    setAuthError(null);
    try {
      const result = authMode === "signup"
        ? await registerWithEmail(email, password, csrfToken)
        : await loginWithEmail(email, password, csrfToken);
      setUser(result.user);
      setCsrfToken(result.csrf_token);
      window.location.assign("/demo");
    } catch (requestError) {
      setAuthError(requestError instanceof Error ? requestError.message : "Authentication could not be completed.");
      setAuthBusy(false);
    }
  };

  const handleSignOut = async () => {
    if (!csrfToken || authBusy) return;
    setAuthBusy(true);
    try {
      await logout(csrfToken);
      setUser(null);
      const session = await getAuthSession();
      setCsrfToken(session.csrf_token);
    } catch (requestError) {
      setAuthError(requestError instanceof Error ? requestError.message : "Sign-out could not be completed.");
    } finally {
      setAuthBusy(false);
    }
  };

  const askPreview = async (question: string) => {
    setLoading(true);
    setOffline(false);
    try {
      const response = await sendConversationTurn(question, conversationId);
      setConversationId(response.conversation_id);
      setAnswer(response.response);
    } catch {
      setOffline(true);
      setAnswer("The live preview could not reach SVARA. Open the workspace to retry.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="marketing saas-landing">
      <header className="site-nav saas-nav">
        <Brand />
        <nav className="saas-center-links" aria-label="Main navigation">
          <a href="#features">Features</a>
          <a href="#how-it-works">How it works</a>
          <a href="#technology">Technology</a>
          <a href="#about">About</a>
        </nav>
        <div className="saas-nav-actions">
          <ThemeSwitcher compact />
          {user ? (
            <>
              <a className="button button-small button-light" href="/dashboard">Dashboard</a>
              <button className="button button-small button-light" type="button" onClick={() => void handleSignOut()} disabled={authBusy}>
                Sign out
              </button>
              <a className="button button-small button-dark" href="/demo">Open Workspace →</a>
            </>
          ) : (
            <>
              <a className="button button-small button-light" href="/signin">Sign In</a>
              <a className="button button-small button-dark" href="/signup">Try Free →</a>
            </>
          )}
        </div>
      </header>

      <main>
        <section className="saas-hero">
          <div className="saas-hero-copy">
            <p className="saas-eyebrow"><span className="eyebrow-dot" /> POWERED BY REAL-TIME VOICE AI</p>
            <h1>
              Your AI receptionist.
              <br />
              <span className="hero-highlight">Always ready to answer.</span>
            </h1>
            <p className="hero-description">
              SVARA understands natural conversations, answers business questions, and completes appointments through intelligent voice interactions.
            </p>
            <div className="hero-actions">
              <a className="button button-dark saas-cta-primary" href={user ? "/demo" : "/signup"}>
                {user ? "Open Voice Receptionist →" : "Try SVARA Free →"}
              </a>
              <a className="button button-light" href="/demo">Explore Live Demo</a>
              {!user && (
                <button
                  type="button"
                  className="button saas-google-cta"
                  onClick={() => {
                    if (authBusy) return;
                    setAuthBusy(true);
                    window.location.assign(googleSignInUrl());
                  }}
                  disabled={authBusy}
                >
                  <GoogleIcon />
                  <span>Sign in with Google</span>
                </button>
              )}
            </div>
            <div className="saas-pill-strip" aria-label="Included capabilities">
              <span>• Real-time Voice</span>
              <span>• Smart Scheduling</span>
              <span>• Knowledge RAG</span>
              <span>• Identity Verified</span>
              <span>• Live Analytics</span>
            </div>
          </div>

          <aside className="pipeline-card" aria-label="SVARA AI voice-agent pipeline">
            <div className="pipeline-header">
              <span>AI VOICE-AGENT PIPELINE</span>
              <small>Streaming · Confirmation-gated</small>
            </div>
            <div className="pipeline-steps">
              {PIPELINE_STAGES.map((stage, idx) => (
                <button
                  key={stage.step}
                  type="button"
                  className={"pipeline-step" + (activeStage === idx ? " active" : "")}
                  onClick={() => setActiveStage(idx)}
                >
                  <span className="pipeline-num">{stage.step}</span>
                  <div>
                    <strong>{stage.title}</strong>
                    <small>{stage.desc}</small>
                  </div>
                  <i className="pipeline-dot" aria-hidden="true" />
                </button>
              ))}
            </div>

            <div className="pipeline-live-preview">
              <div className="preview-answer" aria-live="polite">
                <span className="answer-label">{loading ? "SVARA IS THINKING" : offline ? "PREVIEW OFFLINE" : "LIVE FAQ PREVIEW"}</span>
                <p>{answer}</p>
              </div>
              <div className="preview-prompts">
                {previewQuestions.map((question) => (
                  <button type="button" key={question} onClick={() => void askPreview(question)} disabled={loading}>
                    {question}
                  </button>
                ))}
              </div>
            </div>
          </aside>
        </section>

        <section className="content-section" id="features">
          <div className="section-heading">
            <p className="eyebrow">CORE CAPABILITIES</p>
            <h2>Built like a real front desk.<br /><em>Engineered for reliability.</em></h2>
            <p>Every response is grounded in business documents and every booking change is validated by SQLite before confirmation.</p>
          </div>
          <div className="saas-feature-grid">
            {CAPABILITIES.map((item) => (
              <article className="saas-feature-card" key={item.index}>
                <span className="feature-index">{item.index}</span>
                <h3>{item.title}</h3>
                <p>{item.desc}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="architecture-section" id="technology">
          <div className="section-heading">
            <p className="eyebrow">SYSTEM ARCHITECTURE</p>
            <h2>From voice to <em>verified action.</em></h2>
          </div>
          <div className="architecture-flow" aria-label="Voice agent architecture">
            <div className="arch-node"><span>01</span><strong>Customer</strong><small>Browser Voice / Text</small></div>
            <span className="arch-arrow" aria-hidden="true">→</span>
            <div className="arch-node"><span>02</span><strong>Voice Processing</strong><small>WebSocket + VAD + Deepgram</small></div>
            <span className="arch-arrow" aria-hidden="true">→</span>
            <div className="arch-node"><span>03</span><strong>AI Brain</strong><small>Gemini Tool Calling</small></div>
            <span className="arch-arrow" aria-hidden="true">→</span>
            <div className="arch-node"><span>04</span><strong>Business Tools</strong><small>SQLite + Knowledge RAG</small></div>
            <span className="arch-arrow" aria-hidden="true">→</span>
            <div className="arch-node"><span>05</span><strong>Completed Action</strong><small>ElevenLabs Spoken Reply</small></div>
          </div>
        </section>

        <section className="how-section" id="how-it-works">
          <div className="how-intro">
            <p className="eyebrow">WORKFLOW</p>
            <h2>From “hello” to<br /><em>handled.</em></h2>
            <p>SVARA listens continuously, checks real availability, verifies customer identity before changes, and records every outcome.</p>
            <a className="text-link" href="/demo">Open live receptionist <span aria-hidden="true">→</span></a>
          </div>
          <ol className="steps-list">
            <li><span>1</span><div><h3>Speak or type naturally</h3><p>Start a live voice session or type your request—interrupt anytime to change details.</p></div></li>
            <li><span>2</span><div><h3>Grounded answers</h3><p>Questions are answered strictly from your studio knowledge base with source attribution.</p></div></li>
            <li><span>3</span><div><h3>Confirm before action</h3><p>Bookings, reschedules, and cancellations check slot availability and require explicit confirmation.</p></div></li>
            <li><span>4</span><div><h3>Manage in one dashboard</h3><p>Track appointments, support escalations, and live latency metrics in real time.</p></div></li>
          </ol>
        </section>

        <section className="home-auth-section" id="home-signin" aria-labelledby="home-auth-heading">
          <div className="home-auth-copy">
            <p className="eyebrow">ACCOUNT ACCESS</p>
            <h2 id="home-auth-heading">
              {user ? <>Welcome back, <em>{user.name || user.email}.</em></> : <>Sign in with Google or <em>email.</em></>}
            </h2>
            <p>
              {user
                ? "Your SVARA account is active. Open the live voice receptionist or manage scheduled appointments in your dashboard."
                : "Sign in or create an account to launch your SVARA voice receptionist workspace and appointment dashboard."}
            </p>
          </div>
          <div className="access-card home-auth-card">
            {user ? (
              <div className="auth-options">
                <p className="signed-in-user">Signed in as <strong>{user.email}</strong></p>
                <a className="button button-dark access-demo-button" href="/demo">Open Voice Receptionist →</a>
                <a className="button button-light access-demo-button" href="/dashboard">Appointment Management</a>
                <button className="auth-email" type="button" onClick={() => void handleSignOut()} disabled={authBusy}>
                  {authBusy ? "Signing out…" : "Sign out"}
                </button>
              </div>
            ) : (
              <div className="auth-options">
                <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={authMode === "signin"}
                    className={authMode === "signin" ? "active" : ""}
                    onClick={() => { setAuthMode("signin"); setAuthError(null); }}
                  >
                    Sign in
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={authMode === "signup"}
                    className={authMode === "signup" ? "active" : ""}
                    onClick={() => { setAuthMode("signup"); setAuthError(null); }}
                  >
                    Create account
                  </button>
                </div>
                {authError && <p className="access-error" role="alert">{authError}</p>}
                <button
                  className="auth-google"
                  type="button"
                  onClick={() => {
                    if (authBusy) return;
                    setAuthBusy(true);
                    window.location.assign(googleSignInUrl());
                  }}
                  disabled={authBusy}
                >
                  <GoogleIcon />
                  <span>Continue with Google</span>
                </button>
                <div className="auth-divider"><span>or use email</span></div>
                <form onSubmit={submitHomeAuth}>
                  <label htmlFor="home-email">Email address
                    <input
                      id="home-email"
                      type="email"
                      autoComplete="email"
                      placeholder="you@example.com"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      required
                      maxLength={254}
                      disabled={authBusy}
                    />
                  </label>
                  <label htmlFor="home-password">Password
                    <input
                      id="home-password"
                      type="password"
                      autoComplete={authMode === "signup" ? "new-password" : "current-password"}
                      placeholder={authMode === "signup" ? "At least 12 characters" : "Your password"}
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      required
                      minLength={authMode === "signup" ? 12 : 1}
                      maxLength={128}
                      disabled={authBusy}
                    />
                  </label>
                  <button className="auth-email" type="submit" disabled={authBusy || !csrfToken}>
                    {authBusy ? "Please wait…" : authMode === "signup" ? "Create account with email" : "Sign in with email"}
                  </button>
                </form>
              </div>
            )}
          </div>
        </section>

        <section className="closing-cta" id="about">
          <div>
            <p className="eyebrow">READY TO TEST SVARA</p>
            <h2>Experience real-time AI reception.</h2>
            <p>Launch the voice receptionist or manage scheduled appointments in one clean console.</p>
          </div>
          <a className="button button-paper" href="/demo">Launch SVARA Workspace →</a>
        </section>
      </main>

      <footer className="site-footer">
        <Brand />
        <p>SVARA AI · Smart Voice Assistant for Reception and Appointments.</p>
        <div><a href="/signin">Sign in</a><a href="/signup">Create account</a><a href="/dashboard">Dashboard</a></div>
      </footer>
    </div>
  );
}
