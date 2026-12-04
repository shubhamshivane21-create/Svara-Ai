import { FormEvent, useEffect, useState } from "react";
import Brand from "../Brand";
import GoogleIcon from "../components/GoogleIcon";
import ThemeSwitcher from "../components/ThemeSwitcher";
import { AuthUser, getAuthSession, googleSignInUrl, loginWithEmail, logout, registerWithEmail, sendConversationTurn } from "../api";

const previewQuestions = [
  "What are your opening hours?",
  "Which services do you offer?",
  "What is your cancellation policy?",
];

export default function LandingPage() {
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
    let active = true;
    getAuthSession()
      .then((session) => {
        if (!active) return;
        setCsrfToken(session.csrf_token);
        setUser(session.user);
      })
      .catch(() => {
        if (!active) return;
      })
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
      setAnswer("The live preview could not reach SVARA. The full demo remains available to retry.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="marketing">
      <header className="site-nav">
        <Brand />
        <nav className="site-links" aria-label="Main navigation">
          <a href="#capabilities">Capabilities</a>
          <a href="#how-it-works">How it works</a>
          <ThemeSwitcher compact />
          {user ? (
            <>
              <a href="/dashboard">Dashboard</a>
              <span className="user-pill">{user.name || user.email}</span>
              <button className="button button-small button-light" type="button" onClick={() => void handleSignOut()} disabled={authBusy}>
                Sign out
              </button>
              <a className="button button-small button-dark" href="/demo">Open workspace <span aria-hidden="true">↗</span></a>
            </>
          ) : (
            <>
              <a href="#home-signin">Sign in</a>
              <a href="/signup">Create account</a>
              <a className="button button-small button-dark" href="/demo">Try the demo <span aria-hidden="true">↗</span></a>
            </>
          )}
        </nav>
      </header>

      <main>
        <section className="hero-section">
          <div className="hero-copy">
            <p className="eyebrow"><span className="eyebrow-dot" /> Meet SVARA AI</p>
            <h1>A calmer voice at the <em>front desk.</em></h1>
            <p className="hero-description">
              A voice-first receptionist for everyday service questions and appointment requests, with clear safeguards before anything changes.
            </p>
            <div className="hero-actions">
              <a className="button button-dark" href={user ? "/demo" : "#home-signin"}>
                {user ? "Open SVARA receptionist" : "Sign in to SVARA"} <span aria-hidden="true">↗</span>
              </a>
              <a className="button button-light" href="/demo">Explore public demo</a>
            </div>
            <div className="hero-proof"><span className="proof-check">✓</span> Explore the synthetic demo without an account</div>
          </div>

          <div className="hero-visual">
            <div className="visual-orbit orbit-one" />
            <div className="visual-orbit orbit-two" />
            <div className="preview-card">
              <div className="preview-header">
                <div className="preview-brand"><img src="/svara-mark.svg" alt="" /><span><b>SVARA AI</b><small>VOICE RECEPTIONIST</small></span></div>
                <span className="preview-live"><i /> Live demo</span>
              </div>
              <div className="preview-message assistant-message">
                <span className="message-avatar">S</span>
                <p>Hello there. How can I make your visit easier today?</p>
              </div>
              <div className="preview-answer" aria-live="polite">
                <span className="answer-label">{loading ? "SVARA IS THINKING" : offline ? "PREVIEW OFFLINE" : "ASK THE RECEPTIONIST"}</span>
                <p>{answer}</p>
              </div>
              <div className="preview-prompts">
                {previewQuestions.map((question) => (
                  <button type="button" key={question} onClick={() => void askPreview(question)} disabled={loading}>
                    {question}
                  </button>
                ))}
                {offline && <button className="retry-link" type="button" onClick={() => void askPreview(previewQuestions[0])}>Retry connection</button>}
              </div>
              <div className="preview-footer"><span>Local studio FAQ · synthetic demo</span><span className="preview-wave" aria-hidden="true">〰 〰 〰</span></div>
            </div>
            <div className="visual-note"><span className="note-star">✳</span><span>Kind, capable, always clear.</span></div>
          </div>
        </section>

        <section className="trust-ribbon" aria-label="Product principles">
          <span>Designed for front-desk moments</span>
          <i />
          <span>Answers from a curated local FAQ</span>
          <i />
          <span>Changes confirmed by the backend</span>
        </section>

        <section className="content-section" id="capabilities">
          <div className="section-heading">
            <p className="eyebrow">MORE THAN A HELLO</p>
            <h2>Warm conversation.<br /><em>Real follow-through.</em></h2>
            <p>Designed to make common service interactions feel simple, while keeping important decisions in the right hands.</p>
          </div>
          <div className="feature-grid">
            <article className="feature-card feature-sage">
              <span className="feature-index">01</span><span className="feature-icon" aria-hidden="true">◌</span>
              <h3>Speak or type</h3><p>Use a microphone where supported, review the transcript, or switch to text at any time.</p>
            </article>
            <article className="feature-card feature-sand">
              <span className="feature-index">02</span><span className="feature-icon" aria-hidden="true">⌕</span>
              <h3>Answers with a source</h3><p>Business questions are answered from the studio’s curated FAQ. Unknowns stay unknown.</p>
            </article>
            <article className="feature-card feature-peach">
              <span className="feature-index">03</span><span className="feature-icon" aria-hidden="true">↗</span>
              <h3>Appointments, handled</h3><p>Check availability, then request a booking, reschedule, or cancellation with explicit confirmation.</p>
            </article>
            <article className="feature-card feature-lilac">
              <span className="feature-index">04</span><span className="feature-icon" aria-hidden="true">♡</span>
              <h3>Careful by design</h3><p>Verify ownership before a change. When the answer is unclear, offer a support handoff.</p>
            </article>
          </div>
        </section>

        <section className="how-section" id="how-it-works">
          <div className="how-intro">
            <p className="eyebrow">A BETTER KIND OF HANDOFF</p>
            <h2>From “hello” to<br /><em>handled.</em></h2>
            <p>SVARA brings the conversation and the next step together, without pretending that software should make every decision.</p>
            <a className="text-link" href="/demo">Try the receptionist <span aria-hidden="true">→</span></a>
          </div>
          <ol className="steps-list">
            <li><span>1</span><div><h3>Start naturally</h3><p>Ask a question or tell SVARA what you need in plain language.</p></div></li>
            <li><span>2</span><div><h3>Get a grounded response</h3><p>FAQ answers use local business information; unsupported requests get a clear fallback.</p></div></li>
            <li><span>3</span><div><h3>Confirm before action</h3><p>Availability is checked first. Booking changes require the right verification and your confirmation.</p></div></li>
            <li><span>4</span><div><h3>See what happened</h3><p>Completed actions appear in the live demo dashboard, backed by SQLite records.</p></div></li>
          </ol>
        </section>

        <section className="privacy-section">
          <div className="privacy-mark" aria-hidden="true">✳</div>
          <div><p className="eyebrow">A CLEAR PROMISE</p><h2>Voice input, on your terms.<br /><em>Choices stay clear.</em></h2></div>
          <p>Microphone use is optional. If you choose voice input, the recording is sent to Deepgram through the backend for transcription. This fictional service-centre demo uses synthetic data only—please do not enter real customer information.</p>
        </section>

        <section className="home-auth-section" id="home-signin" aria-labelledby="home-auth-heading">
          <div className="home-auth-copy">
            <p className="eyebrow">ACCOUNT ACCESS</p>
            <h2 id="home-auth-heading">
              {user ? <>Welcome back, <em>{user.name || user.email}.</em></> : <>Sign in with Google or <em>email.</em></>}
            </h2>
            <p>
              {user
                ? "Your SVARA account is active. Jump straight into the voice receptionist or review appointments and analytics in your dashboard."
                : "Sign in to open your SVARA voice receptionist workspace and appointment dashboard immediately."}
            </p>
          </div>
          <div className="access-card home-auth-card">
            {user ? (
              <div className="auth-options">
                <p className="signed-in-user">Signed in as <strong>{user.email}</strong></p>
                <a className="button button-dark access-demo-button" href="/demo">Open Voice Receptionist <span aria-hidden="true">↗</span></a>
                <a className="button button-light access-demo-button" href="/dashboard">Open Dashboard</a>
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

        <section className="closing-cta">
          <div><p className="eyebrow">TAKE A LOOK AROUND</p><h2>See SVARA in its element.</h2><p>Explore the receptionist and appointment workflows without creating an account.</p></div>
          <a className="button button-paper" href="/demo">Open the live demo <span aria-hidden="true">↗</span></a>
        </section>
      </main>

      <footer className="site-footer">
        <Brand />
        <p>SVARA is a hackathon prototype for a fictional service studio. Not for real customer or emergency use.</p>
        <div><a href="/signin">Sign-in setup</a><a href="/signup">Account setup</a><a href="/demo">Try demo</a></div>
      </footer>
    </div>
  );
}
