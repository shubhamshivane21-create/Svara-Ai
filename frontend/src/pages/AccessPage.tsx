import { FormEvent, useEffect, useState } from "react";
import { AuthUser, getAuthSession, googleSignInUrl, loginWithEmail, logout, registerWithEmail } from "../api";
import Brand from "../Brand";
import GoogleIcon from "../components/GoogleIcon";
import ThemeSwitcher from "../components/ThemeSwitcher";

type AccessMode = "signin" | "signup";

type AccessPageProps = {
  mode: AccessMode;
};

export default function AccessPage({ mode }: AccessPageProps) {
  const signingUp = mode === "signup";
  const params = new URLSearchParams(window.location.search);
  const queryError = params.get("error");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [csrfToken, setCsrfToken] = useState("");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const querySuccess = params.get("success");
    if (queryError === "cancelled") setError("Google sign-in was cancelled.");
    else if (queryError) setError("Google sign-in could not be completed. Check the server configuration and try again.");
    else if (querySuccess === "google") setNotice("Verifying your Google session…");

    if (queryError || querySuccess) {
      window.history.replaceState({}, "", window.location.pathname);
    }

    getAuthSession()
      .then((session) => {
        if (!active) return;
        setCsrfToken(session.csrf_token);
        setUser(session.user);
        if (session.user) {
          setError(null);
          if (querySuccess === "google") {
            setNotice("Google sign-in completed successfully. Redirecting…");
          }
          window.location.replace("/demo");
        } else if (querySuccess === "google") {
          setNotice(null);
          setError(
            "Google sign-in returned, but no active session was confirmed. Ensure cookies are enabled for 127.0.0.1:8000 and try again.",
          );
        }
      })
      .catch((sessionError: unknown) => {
        if (!active) return;
        setNotice(null);
        setError(sessionError instanceof Error ? sessionError.message : "The authentication service is unavailable.");
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const submitEmail = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!csrfToken || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = signingUp
        ? await registerWithEmail(email, password, csrfToken)
        : await loginWithEmail(email, password, csrfToken);
      setUser(result.user);
      setCsrfToken(result.csrf_token);
      setPassword("");
      setNotice(signingUp ? "Your account has been created. Redirecting…" : "You are signed in. Redirecting…");
      window.location.assign("/demo");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Authentication could not be completed.");
    } finally {
      setBusy(false);
    }
  };

  const signOut = async () => {
    if (!csrfToken || busy) return;
    setBusy(true);
    setError(null);
    try {
      await logout(csrfToken);
      setUser(null);
      setPassword("");
      const session = await getAuthSession();
      setCsrfToken(session.csrf_token);
      setNotice("You have been signed out.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Sign-out could not be completed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="access-page">
      <header className="access-nav">
        <Brand />
        <div className="access-nav-actions">
          <ThemeSwitcher compact />
          <a href="/demo">Explore demo <span aria-hidden="true">↗</span></a>
        </div>
      </header>
      <div className="access-layout">
        <section className="access-story">
          <p className="eyebrow">A WARMER FRONT DESK</p>
          <h1>{signingUp ? "A better hello starts here." : "A calmer front desk starts here."}</h1>
          <p>SVARA AI helps service teams answer everyday questions and handle appointment requests with clear safeguards.</p>
          <div className="access-quote"><span aria-hidden="true">“</span><p>Simple for the customer. Thoughtful for the team.</p></div>
        </section>
        <section className="access-card" aria-labelledby="access-heading">
          <div className="access-icon"><img src="/svara-mark.svg" alt="" /></div>
          <p className="eyebrow">{signingUp ? "ACCOUNT SETUP" : "SECURE SIGN-IN"}</p>
          <h2 id="access-heading">{user ? "You’re signed in." : signingUp ? "Create your SVARA account." : "Welcome back."}</h2>
          {error && <p className="access-error" role="alert">{error}</p>}
          {notice && <p className="access-success" role="status">{notice}</p>}
          {user ? (
            <div className="auth-options">
              <p className="signed-in-user">Signed in as <strong>{user.email}</strong></p>
              <button className="auth-email" type="button" onClick={() => void signOut()} disabled={busy}>
                {busy ? "Signing out…" : "Sign out"}
              </button>
            </div>
          ) : (
            <div className="auth-options">
              <button
                className="auth-google"
                type="button"
                onClick={() => {
                  if (busy) return;
                  setBusy(true);
                  window.location.assign(googleSignInUrl());
                }}
                disabled={busy}
              >
                <GoogleIcon />
                <span>Continue with Google</span>
              </button>
              <div className="auth-divider"><span>or use email</span></div>
              <form onSubmit={submitEmail}>
                <label htmlFor="access-email">Email address
                  <input id="access-email" type="email" autoComplete="email" placeholder="you@example.com" value={email}
                    onChange={(event) => setEmail(event.target.value)} required maxLength={254} disabled={busy} />
                </label>
                <label htmlFor="access-password">Password
                  <input id="access-password" type="password" autoComplete={signingUp ? "new-password" : "current-password"}
                    placeholder={signingUp ? "At least 12 characters" : "Your password"} value={password}
                    onChange={(event) => setPassword(event.target.value)} required minLength={signingUp ? 12 : 1}
                    maxLength={128} disabled={busy} />
                </label>
                <button className="auth-email" type="submit" disabled={busy || !csrfToken}>
                  {busy ? "Please wait…" : signingUp ? "Create account with email" : "Sign in with email"}
                </button>
              </form>
              {signingUp && <p>Passwords are securely hashed on the server. Use at least 12 characters.</p>}
              {!csrfToken && !busy && <p className="access-error">The security token could not be loaded. Refresh the page to try again.</p>}
            </div>
          )}
          <a className="button button-dark access-demo-button" href="/demo">Explore the public demo <span aria-hidden="true">↗</span></a>
          <p className="access-footnote">You can also explore the live receptionist workspace directly without signing in.</p>
          <div className="access-switch">
            {signingUp ? <>Already have an account? <a href="/signin">Sign in</a></> : <>New to SVARA? <a href="/signup">Create an account</a></>}
          </div>
        </section>
      </div>
      <footer className="access-footer"><span>SVARA AI · Service Reception Platform</span><a href="/">Back to home</a></footer>
    </main>
  );
}
