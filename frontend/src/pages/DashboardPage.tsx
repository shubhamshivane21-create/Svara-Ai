import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  Appointment,
  AuthUser,
  bookAppointmentApi,
  cancelAppointmentApi,
  getAppointments,
  getAuthSession,
  getHandoffs,
  getKnowledgeDocuments,
  getMetrics,
  Handoff,
  KnowledgeDocument,
  MetricsSummary,
  rescheduleAppointmentApi,
  uploadKnowledgeDocument,
} from "../api";
import SidebarLayout from "../components/SidebarLayout";
import { CloseIcon } from "../components/Icons";

type DashboardData = {
  appointments: Appointment[];
  handoffs: Handoff[];
  metrics: MetricsSummary;
  documents: KnowledgeDocument[];
};

type ModalState =
  | { kind: "none" }
  | { kind: "new" }
  | { kind: "view"; appointment: Appointment }
  | { kind: "reschedule"; appointment: Appointment }
  | { kind: "cancel"; appointment: Appointment };

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [csrfToken, setCsrfToken] = useState("");

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "booked" | "cancelled">("all");
  const [serviceFilter, setServiceFilter] = useState<string>("all");
  const [modal, setModal] = useState<ModalState>({ kind: "none" });
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Action form fields
  const [customerName, setCustomerName] = useState("");
  const [phone, setPhone] = useState("");
  const [service, setService] = useState("consultation");
  const [apptDate, setApptDate] = useState("");
  const [apptTime, setApptTime] = useState("10:00");
  const [confirmed, setConfirmed] = useState(false);
  const [docFilename, setDocFilename] = useState("studio_policies.md");
  const [docContent, setDocContent] = useState("");
  const [docBusy, setDocBusy] = useState(false);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const [appointments, handoffs, metrics, documents] = await Promise.all([
        getAppointments(),
        getHandoffs(),
        getMetrics(),
        getKnowledgeDocuments(),
      ]);
      setData({ appointments, handoffs, metrics, documents });
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Appointment data is unavailable. Check the backend connection.",
      );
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

  const appointments = data?.appointments ?? [];
  const totalCount = appointments.length;
  const bookedCount = appointments.filter((a) => a.status === "booked").length;
  const cancelledCount = appointments.filter((a) => a.status === "cancelled").length;
  const queuedHandoffs = (data?.handoffs ?? []).filter((h) => h.status === "queued").length;

  const services = useMemo(
    () => Array.from(new Set(appointments.map((a) => a.service))).sort(),
    [appointments],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return appointments
      .filter((a) => (statusFilter === "all" ? true : a.status === statusFilter))
      .filter((a) => (serviceFilter === "all" ? true : a.service === serviceFilter))
      .filter((a) => {
        if (!q) return true;
        return (
          a.booking_reference.toLowerCase().includes(q) ||
          a.customer_name.toLowerCase().includes(q) ||
          a.service.toLowerCase().includes(q) ||
          a.appointment_date.includes(q)
        );
      })
      .sort((a, b) =>
        `${b.appointment_date}T${b.appointment_time}`.localeCompare(`${a.appointment_date}T${a.appointment_time}`),
      );
  }, [appointments, search, statusFilter, serviceFilter]);

  const openNewModal = () => {
    setActionError(null);
    setCustomerName("");
    setPhone("");
    setService("consultation");
    setApptDate("");
    setApptTime("10:00");
    setConfirmed(false);
    setModal({ kind: "new" });
  };

  const openRescheduleModal = (appointment: Appointment) => {
    setActionError(null);
    setPhone("");
    setApptDate(appointment.appointment_date);
    setApptTime(appointment.appointment_time);
    setConfirmed(false);
    setModal({ kind: "reschedule", appointment });
  };

  const openCancelModal = (appointment: Appointment) => {
    setActionError(null);
    setPhone("");
    setConfirmed(false);
    setModal({ kind: "cancel", appointment });
  };

  const submitModal = async (event: FormEvent) => {
    event.preventDefault();
    if (!confirmed) {
      setActionError("Please check the confirmation box before submitting.");
      return;
    }
    setActionBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      if (modal.kind === "new") {
        const res = await bookAppointmentApi({
          customer_name: customerName.trim(),
          phone: phone.trim(),
          service,
          appointment_date: apptDate,
          appointment_time: apptTime,
        });
        setNotice(`Booked ${res.booking_reference} (${res.status}).`);
      } else if (modal.kind === "reschedule") {
        const res = await rescheduleAppointmentApi({
          booking_reference: modal.appointment.booking_reference,
          phone: phone.trim(),
          new_date: apptDate,
          new_time: apptTime,
        });
        setNotice(`Rescheduled ${res.booking_reference} to ${res.appointment_date} at ${res.appointment_time}.`);
      } else if (modal.kind === "cancel") {
        const res = await cancelAppointmentApi({
          booking_reference: modal.appointment.booking_reference,
          phone: phone.trim(),
        });
        setNotice(`Cancelled ${res.booking_reference}.`);
      }
      setModal({ kind: "none" });
      await refresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Operation failed.");
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <SidebarLayout activePage="dashboard" user={user} csrfToken={csrfToken}>
      <main className="dashboard-page">
        <header className="dashboard-welcome">
          <div>
            <p className="eyebrow">SVARA SERVICE STUDIO</p>
            <h1>Appointment Management</h1>
            <p>Manage, track, and monitor all scheduled appointments.</p>
          </div>
          <div className="dashboard-welcome-actions">
            <button className="button button-dark button-small" type="button" onClick={openNewModal}>
              + New appointment
            </button>
            <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={loading}>
              {loading ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </header>

        {notice && (
          <div className="dashboard-notice" role="status">
            <span>{notice}</span>
            <button type="button" className="quiet-button" onClick={() => setNotice(null)}>Dismiss</button>
          </div>
        )}

        {error && (
          <div className="dashboard-error" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => void refresh()} disabled={loading}>Try again</button>
          </div>
        )}

        <section className="dashboard-stats" aria-label="Appointment summary">
          <article className="dashboard-stat">
            <span>TOTAL APPOINTMENTS</span>
            <strong>{data ? totalCount : "—"}</strong>
            <small>Stored in SQLite</small>
          </article>
          <article className="dashboard-stat">
            <span>UPCOMING (BOOKED)</span>
            <strong>{data ? bookedCount : "—"}</strong>
            <small>Confirmed active slots</small>
          </article>
          <article className="dashboard-stat">
            <span>CANCELLED</span>
            <strong>{data ? cancelledCount : "—"}</strong>
            <small>Released back to pool</small>
          </article>
          <article className="dashboard-stat">
            <span>BACKEND TURN P95</span>
            <strong>{data?.metrics.p95_turn_latency_ms != null ? `${Math.round(data.metrics.p95_turn_latency_ms)} ms` : "—"}</strong>
            <small>{data ? `${data.metrics.sample_size} backend turns` : "Waiting for backend"}</small>
          </article>
        </section>

        <section className="dashboard-table-card" aria-labelledby="appointments-table-title">
          <div className="dashboard-toolbar">
            <div>
              <p className="eyebrow">LIVE SCHEDULE</p>
              <h2 id="appointments-table-title">Appointments ({filtered.length})</h2>
            </div>
            <div className="dashboard-filters">
              <input
                type="search"
                className="dashboard-search"
                placeholder="Search reference, customer, service…"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                aria-label="Search appointments"
              />
              <div className="filter-pills" role="group" aria-label="Filter by status">
                {(["all", "booked", "cancelled"] as const).map((item) => (
                  <button
                    key={item}
                    type="button"
                    className={"filter-pill" + (statusFilter === item ? " active" : "")}
                    onClick={() => setStatusFilter(item)}
                  >
                    {item === "all" ? "All" : item === "booked" ? "Booked" : "Cancelled"}
                  </button>
                ))}
              </div>
              <select
                className="dashboard-select"
                value={serviceFilter}
                onChange={(event) => setServiceFilter(event.target.value)}
                aria-label="Filter by service"
              >
                <option value="all">All services</option>
                {services.map((srv) => (
                  <option key={srv} value={srv}>{srv.replace(/_/g, " ")}</option>
                ))}
              </select>
            </div>
          </div>

          {!data && !error && <p className="dashboard-empty">Loading appointments…</p>}
          {data && filtered.length === 0 && <p className="dashboard-empty">No matching appointments found.</p>}
          {data && filtered.length > 0 && (
            <div className="table-scroll">
              <table className="appt-table">
                <thead>
                  <tr>
                    <th>Reference</th>
                    <th>Customer</th>
                    <th>Service</th>
                    <th>Date</th>
                    <th>Time</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((appt) => (
                    <tr key={appt.booking_reference}>
                      <td><code className="ref-code">{appt.booking_reference}</code></td>
                      <td><strong>{appt.customer_name}</strong></td>
                      <td className="service-cell">{appt.service.replace(/_/g, " ")}</td>
                      <td>{appt.appointment_date}</td>
                      <td>{appt.appointment_time}</td>
                      <td><span className={"status " + appt.status}>{appt.status}</span></td>
                      <td>
                        <div className="table-actions">
                          <button type="button" className="quiet-button" onClick={() => setModal({ kind: "view", appointment: appt })}>
                            View
                          </button>
                          {appt.status === "booked" && (
                            <>
                              <button type="button" className="quiet-button" onClick={() => openRescheduleModal(appt)}>
                                Reschedule
                              </button>
                              <button type="button" className="quiet-button danger-button" onClick={() => openCancelModal(appt)}>
                                Cancel
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="dashboard-handoff-card" style={{ marginTop: 20 }} aria-labelledby="dashboard-support-title">
          <div className="dashboard-section-heading">
            <div><p className="eyebrow">ESCALATIONS</p><h2 id="dashboard-support-title">Support handoffs</h2></div>
            <span className="queue-status">{queuedHandoffs} queued</span>
          </div>
          <p className="dashboard-handoff-note">Simulated support handoff queue — saves a request and conversation summary for human follow-up; it does not place a live call transfer.</p>
          {!data && !error && <p className="dashboard-empty">Loading support requests…</p>}
          {data && data.handoffs.length === 0 && <p className="dashboard-empty">No support requests have been saved.</p>}
          {data && data.handoffs.length > 0 && (
            <div className="dashboard-handoffs">
              {data.handoffs.slice(0, 6).map((handoff) => (
                <article className="dashboard-handoff" key={handoff.handoff_reference}>
                  <div><strong>{handoff.handoff_reference}</strong><span>{handoff.reason}</span><small>{handoff.conversation_summary}</small></div>
                  <em>{handoff.status}</em>
                </article>
              ))}
            </div>
          )}
        </section>

        <section className="dashboard-handoff-card" style={{ marginTop: 20 }} aria-labelledby="kb-docs-title">
          <div className="dashboard-section-heading">
            <div><p className="eyebrow">KNOWLEDGE BASE</p><h2 id="kb-docs-title">Documents ({data?.documents.length ?? 0})</h2></div>
          </div>
          <div className="dashboard-handoffs" style={{ marginBottom: 14 }}>
            {(data?.documents ?? []).map((doc) => (
              <article className="dashboard-handoff" key={doc.filename}>
                <div>
                  <strong>{doc.filename}</strong>
                  <small>{doc.chunks} indexed section(s) · {doc.builtin ? "Built-in" : "Uploaded"}</small>
                </div>
                <em>active</em>
              </article>
            ))}
          </div>
          <form
            className="modal-form"
            onSubmit={async (e) => {
              e.preventDefault();
              setDocBusy(true);
              setError(null);
              try {
                const uploaded = await uploadKnowledgeDocument(docFilename, docContent);
                setDocContent("");
                setNotice(`Uploaded ${uploaded.filename} (${uploaded.chunks} section(s)).`);
                await refresh();
              } catch (err) {
                setError(err instanceof Error ? err.message : "Could not upload document.");
              } finally {
                setDocBusy(false);
              }
            }}
          >
            <label>Document filename (.md or .txt)
              <input type="text" required value={docFilename} onChange={(e) => setDocFilename(e.target.value)} placeholder="holiday_hours.md" />
            </label>
            <label>Markdown / FAQ content
              <textarea
                rows={3}
                required
                value={docContent}
                onChange={(e) => setDocContent(e.target.value)}
                placeholder="## Holiday Hours&#10;Closed on national holidays."
                style={{ padding: "10px 12px", borderRadius: 10, border: "1px solid var(--sv-border-strong)", background: "var(--sv-surface)", color: "var(--sv-text)" }}
              />
            </label>
            <div>
              <button type="submit" className="button button-dark button-small" disabled={docBusy || !docContent.trim()}>
                {docBusy ? "Uploading…" : "Upload Knowledge Document"}
              </button>
            </div>
          </form>
        </section>

        {modal.kind !== "none" && (
          <div className="modal-backdrop" role="dialog" aria-modal="true">
            <div className="modal-card">
              <div className="modal-header">
                <h3>
                  {modal.kind === "new" && "Book New Appointment"}
                  {modal.kind === "view" && `Booking ${modal.appointment.booking_reference}`}
                  {modal.kind === "reschedule" && `Reschedule ${modal.appointment.booking_reference}`}
                  {modal.kind === "cancel" && `Cancel ${modal.appointment.booking_reference}`}
                </h3>
                <button type="button" className="quiet-button icon-inline-button" onClick={() => setModal({ kind: "none" })} aria-label="Close modal">
                  <CloseIcon width={16} height={16} />
                </button>
              </div>

              {modal.kind === "view" ? (
                <div className="modal-details">
                  <p><span>Reference</span><strong>{modal.appointment.booking_reference}</strong></p>
                  <p><span>Customer</span><strong>{modal.appointment.customer_name}</strong></p>
                  <p><span>Service</span><strong>{modal.appointment.service.replace(/_/g, " ")}</strong></p>
                  <p><span>Date &amp; Time</span><strong>{modal.appointment.appointment_date} at {modal.appointment.appointment_time}</strong></p>
                  <p><span>Status</span><strong className={"status " + modal.appointment.status}>{modal.appointment.status}</strong></p>
                </div>
              ) : (
                <form className="modal-form" onSubmit={submitModal}>
                  {actionError && <p className="access-error" role="alert">{actionError}</p>}

                  {modal.kind === "new" && (
                    <>
                      <label>Customer name
                        <input type="text" required minLength={2} value={customerName} onChange={(e) => setCustomerName(e.target.value)} placeholder="Asha Patel" />
                      </label>
                      <label>Service
                        <select value={service} onChange={(e) => setService(e.target.value)}>
                          <option value="consultation">Consultation (30 min)</option>
                          <option value="device_diagnostic">Device diagnostic (45 min)</option>
                          <option value="express_repair">Express repair (60 min)</option>
                        </select>
                      </label>
                    </>
                  )}

                  <label>{modal.kind === "new" ? "Phone number" : "Registered phone number (verification)"}
                    <input type="tel" required minLength={8} value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+919811112222" />
                  </label>

                  {(modal.kind === "new" || modal.kind === "reschedule") && (
                    <div className="modal-row">
                      <label>Date
                        <input type="date" required value={apptDate} onChange={(e) => setApptDate(e.target.value)} />
                      </label>
                      <label>Time (10:00–17:30)
                        <input type="time" required step={1800} value={apptTime} onChange={(e) => setApptTime(e.target.value)} />
                      </label>
                    </div>
                  )}

                  <label className="confirm-checkbox">
                    <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                    <span>
                      {modal.kind === "cancel"
                        ? "I confirm cancelling this appointment."
                        : modal.kind === "reschedule"
                          ? "I confirm rescheduling this verified appointment."
                          : "I confirm booking this appointment slot."}
                    </span>
                  </label>

                  <div className="modal-actions">
                    <button type="button" className="quiet-button" onClick={() => setModal({ kind: "none" })}>Close</button>
                    <button type="submit" className="button button-dark button-small" disabled={actionBusy}>
                      {actionBusy ? "Processing…" : modal.kind === "cancel" ? "Confirm cancellation" : modal.kind === "reschedule" ? "Confirm reschedule" : "Confirm booking"}
                    </button>
                  </div>
                </form>
              )}
            </div>
          </div>
        )}

        <footer className="dashboard-page-footer">
          <span>SVARA AI · Service Reception Platform</span>
          <a href="/demo#receptionist">Return to receptionist</a>
        </footer>
      </main>
    </SidebarLayout>
  );
}
