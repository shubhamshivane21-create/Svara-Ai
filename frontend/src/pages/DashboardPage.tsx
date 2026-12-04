import { useEffect, useState } from "react";
import { Appointment, AuthUser, getAppointments, getAuthSession, getHandoffs, getMetrics, Handoff, MetricsSummary } from "../api";
import SidebarLayout from "../components/SidebarLayout";

type DashboardData = {
  appointments: Appointment[];
  handoffs: Handoff[];
  metrics: MetricsSummary;
};

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [csrfToken, setCsrfToken] = useState("");

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const [appointments, handoffs, metrics] = await Promise.all([
        getAppointments(),
        getHandoffs(),
        getMetrics(),
      ]);
      setData({ appointments, handoffs, metrics });
    } catch (requestError) {
      setError(requestError instanceof Error
        ? requestError.message
        : "Dashboard data is unavailable. Check the backend connection.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
    void getAuthSession()
      .then((session) => {
        setUser(session.user);
        setCsrfToken(session.csrf_token);
      })
      .catch(() => {});
  }, []);

  const upcoming = (data?.appointments ?? [])
    .filter((appointment) => appointment.status === "booked")
    .sort((left, right) => `${left.appointment_date}T${left.appointment_time}`.localeCompare(`${right.appointment_date}T${right.appointment_time}`));
  const activeCount = upcoming.length;
  const queuedHandoffs = (data?.handoffs ?? []).filter((handoff) => handoff.status === "queued").length;

  return (
    <SidebarLayout activePage="dashboard" user={user} csrfToken={csrfToken}>
      <main className="dashboard-page">
        <div className="demo-disclosure">
          <span>{user ? "SIGNED IN" : "DEMO WORKSPACE"}</span>
          {user ? `Signed in as ${user.name ? `${user.name} (${user.email})` : user.email} · Personal overview` : "Overview of synthetic demo records · no account required"}
        </div>

        <section className="dashboard-welcome">
          <div>
            <p className="eyebrow">SVARA AI · SERVICE STUDIO</p>
            <h1>Reception overview</h1>
            <p>Live appointment and support activity from the SQLite workspace database.</p>
          </div>
          <div className="dashboard-welcome-actions">
            <a className="button button-dark button-small" href="/demo">Open receptionist ↗</a>
            <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={loading}>
              {loading ? "Refreshing…" : "Refresh data"}
            </button>
          </div>
        </section>

      {error && (
        <div className="dashboard-error" role="alert">
          <p>{error}</p>
          <button type="button" onClick={() => void refresh()} disabled={loading}>Try again</button>
        </div>
      )}

      <section className="dashboard-stats" aria-label="Reception summary">
        <article className="dashboard-stat"><span>ACTIVE APPOINTMENTS</span><strong>{data ? activeCount : "—"}</strong><small>Confirmed and not cancelled</small></article>
        <article className="dashboard-stat"><span>SUPPORT QUEUE</span><strong>{data ? queuedHandoffs : "—"}</strong><small>Saved simulated handoffs</small></article>
        <article className="dashboard-stat"><span>TURN LATENCY P95</span><strong>{data?.metrics.p95_turn_latency_ms != null ? `${Math.round(data.metrics.p95_turn_latency_ms)} ms` : "—"}</strong><small>{data ? `${data.metrics.sample_size} measured turns` : "Waiting for backend"}</small></article>
        <article className="dashboard-stat"><span>TURN SUCCESS RATE</span><strong>{data?.metrics.success_rate != null ? `${Math.round(data.metrics.success_rate * 100)}%` : "—"}</strong><small>{data ? "Observed demo turns; not an accuracy claim" : "Waiting for backend"}</small></article>
      </section>

      <section className="dashboard-content-grid">
        <section className="dashboard-table-card" aria-labelledby="dashboard-appointments-title">
          <div className="dashboard-section-heading">
            <div><p className="eyebrow">SCHEDULE</p><h2 id="dashboard-appointments-title">Appointments</h2></div>
            <a href="/demo#appointments">Open receptionist view <span aria-hidden="true">↗</span></a>
          </div>
          {!data && !error && <p className="dashboard-empty">Loading saved appointments…</p>}
          {data && upcoming.length === 0 && <p className="dashboard-empty">No active appointments are saved yet.</p>}
          {data && upcoming.length > 0 && (
            <div className="dashboard-records">
              {upcoming.slice(0, 8).map((appointment) => (
                <article className="dashboard-record" key={appointment.booking_reference}>
                  <div className="dashboard-record-date">
                    <strong>{appointment.appointment_date}</strong>
                    <span>{appointment.appointment_time}</span>
                  </div>
                  <div className="dashboard-record-customer">
                    <strong>{appointment.customer_name}</strong>
                    <span>{appointment.service.replace(/_/g, " ")}</span>
                  </div>
                  <div className="dashboard-record-ref">
                    <span className="status booked">Booked</span>
                    <small>{appointment.booking_reference}</small>
                  </div>
                </article>
              ))}
            </div>
          )}
          {data && upcoming.length > 8 && <p className="dashboard-footnote">Showing the next 8 of {upcoming.length} active appointments.</p>}
        </section>

        <aside className="dashboard-handoff-card" aria-labelledby="dashboard-support-title">
          <div className="dashboard-section-heading">
            <div><p className="eyebrow">ESCALATIONS</p><h2 id="dashboard-support-title">Support handoffs</h2></div>
            <span className="queue-status">{queuedHandoffs} queued</span>
          </div>
          <p className="dashboard-handoff-note">A persisted demo queue, not a live-agent transfer.</p>
          {!data && !error && <p className="dashboard-empty">Loading support requests…</p>}
          {data && data.handoffs.length === 0 && <p className="dashboard-empty">No support requests have been saved.</p>}
          {data && data.handoffs.length > 0 && (
            <div className="dashboard-handoffs">
              {data.handoffs.slice(0, 4).map((handoff) => (
                <article className="dashboard-handoff" key={handoff.handoff_reference}>
                  <div><strong>{handoff.handoff_reference}</strong><span>{handoff.reason}</span><small>{handoff.conversation_summary}</small></div>
                  <em>{handoff.status}</em>
                </article>
              ))}
            </div>
          )}
          <a className="dashboard-support-link" href="/demo#support">Open support view <span aria-hidden="true">→</span></a>
        </aside>
      </section>

      <footer className="dashboard-page-footer">
        <span>SVARA AI · Fictional business · Synthetic data only</span>
        <a href="/demo#receptionist">Return to receptionist</a>
      </footer>
      </main>
    </SidebarLayout>
  );
}
