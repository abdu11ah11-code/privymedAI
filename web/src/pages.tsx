// Pages. Every capability is labelled Implemented / Planned; every number comes from a
// committed evaluation report (docs/EXPERIMENTS.md) — nothing here is invented.
import { ArrowRight, ClipboardCheck, Download, FileSearch, FileText, Lock, ScanSearch, ShieldCheck, Users } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { AuditPage, ChangePassword, PolicyPage, SignIn, UsersPage } from "./Account";
import { type AuditRow, getActivity, getSummary, type Summary } from "./api";
import { useAuth } from "./auth";
import { IS_STATIC } from "./backend";
import { REPO } from "./layouts";
import { segments } from "./offsets";
import RedactTool, { LABELS } from "./RedactTool";
import { Alert, Empty, PageHead, StatusTag, type Status } from "./ui";

// ------------------------------------------------------------------ public: home
const PREVIEW = "Pt Ayesha Khan (DOB 14/08/1979) seen at Margalla Teaching Hospital by Dr. Imran Malik. Follow-up on 16 March 2025; call 0321-7784512.";
const PREVIEW_SPANS: Array<[string, string]> = [
  ["Ayesha Khan", "PATIENT"], ["14/08/1979", "DATE"], ["Margalla Teaching Hospital", "HOSPITAL"],
  ["Imran Malik", "STAFF"], ["16 March 2025", "DATE"], ["0321-7784512", "PHONE"],
];

function Preview() {
  const spans = useMemo(() => PREVIEW_SPANS.map(([s, label]) => {
    const start = PREVIEW.indexOf(s);
    return { start, end: start + s.length, label };
  }), []);
  const redacted = useMemo(() => {
    let out = PREVIEW;
    for (const [s, label] of [...PREVIEW_SPANS].reverse()) out = out.replace(s, `[${label}]`);
    return out;
  }, []);
  return (
    <div className="card" aria-label="Product preview with a synthetic note" style={{ padding: 0, overflow: "hidden" }}>
      <div className="row" style={{ padding: "10px 14px", borderBottom: "1px solid var(--border)", justifyContent: "space-between" }}>
        <span className="muted">Synthetic example · Hybrid system · label mode</span>
        <span className="badge info">Illustration</span>
      </div>
      <div style={{ padding: 16, display: "grid", gap: 12 }}>
        <div>
          <div className="hint" style={{ marginBottom: 6 }}>Detected</div>
          <pre className="output" style={{ minHeight: 0 }}>
            {segments(PREVIEW, spans).map((s, i) => s.label ? <mark key={i} className={`ent ent-${s.label}`} title={s.label}>{s.text}</mark> : <span key={i}>{s.text}</span>)}
          </pre>
        </div>
        <div>
          <div className="hint" style={{ marginBottom: 6 }}>Redacted output</div>
          <pre className="output" style={{ minHeight: 0 }}>{redacted}</pre>
        </div>
      </div>
    </div>
  );
}

const CAPABILITIES: Array<{ title: string; text: string; status: Status; icon: ReactNode }> = [
  { title: "Entity detection", text: "Nine types: patient and staff names, dates, phone numbers, emails, CNICs, record IDs, addresses and hospitals.", status: "implemented", icon: <ScanSearch size={18} /> },
  { title: "Hybrid detection engine", text: "A fine-tuned RoBERTa token classifier refined by three rules, each justified by a measured error pattern.", status: "implemented", icon: <FileSearch size={18} /> },
  { title: "Automated redaction", text: "Mask, label or realistic surrogate values — text outside detected entities is preserved byte for byte.", status: "implemented", icon: <FileText size={18} /> },
  { title: "Transparent evaluation", text: "Five systems compared on the same synthetic benchmark; every number reproducible from the repository.", status: "implemented", icon: <ClipboardCheck size={18} /> },
  { title: "Institutional workspaces", text: "Isolated institutes, five roles from owner to viewer, policies enforced on the server; institutions apply online.", status: "implemented", icon: <Users size={18} /> },
  { title: "Auditability", text: "Every signed-in redaction and admin action is logged — counts only, never document text.", status: "implemented", icon: <ShieldCheck size={18} /> },
  { title: "Human review & correction", text: "Inspect detections, mark false positives and add missed entities before export, in one session.", status: "planned", icon: <ClipboardCheck size={18} /> },
  { title: "Research workflow support", text: "Batch processing and export profiles for approved research pipelines.", status: "planned", icon: <Download size={18} /> },
];

// From docs/EXPERIMENTS.md (dev split: 600 synthetic documents, 105,050 PII characters).
const RESULTS: Array<[string, string, string, string]> = [
  ["Hybrid (RoBERTa + rules)", "0.994", "8", "E-007"],
  ["DeBERTa-v3", "0.995", "4", "E-005"],
  ["RoBERTa (ONNX)", "0.984", "13", "E-009"],
  ["RoBERTa int8 + rule A (in browser)", "0.992", "22", "E-011"],
  ["Regex rules", "0.980", "2,414", "E-001"],
  ["Qwen 3.5 4B (local LLM)", "0.959", "2,619", "E-006"],
  ["Microsoft Presidio", "0.731", "14,163", "E-002"],
];

export function Home() {
  const [params] = useSearchParams();
  useEffect(() => {
    const id = params.get("s");
    if (id) document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  }, [params]);
  return (
    <>
      <section className="section" style={{ paddingTop: 72 }}>
        <div className="container grid" style={{ alignItems: "center", gap: 48 }}>
          <div className="stack" style={{ gap: 20 }}>
            <div className="eyebrow">Clinical text de-identification · research prototype</div>
            <h1 style={{ fontSize: 38, maxWidth: 560 }}>Protect sensitive information in clinical text before it is shared.</h1>
            <p style={{ fontSize: 17, color: "var(--text-2)", maxWidth: 540 }}>
              PrivyMed detects personal information in clinical-style text and redacts it under policies your institution sets —
              with an evaluation you can reproduce, not marketing numbers.
            </p>
            <div className="row" style={{ gap: 12 }}>
              <Link className="btn btn-primary btn-lg" to="/apply">Request institutional access <ArrowRight size={16} aria-hidden /></Link>
              <Link className="btn btn-secondary btn-lg" to="/demo">Try the demo</Link>
            </div>
            <p className="muted">For synthetic or approved test data. Automated de-identification does not guarantee anonymity.</p>
          </div>
          <Preview />
        </div>
      </section>

      <section className="section" id="problem">
        <div className="container">
          <div className="section-head">
            <div className="eyebrow">The problem</div>
            <h2>Clinical text hides identifiers in places structured tools do not look.</h2>
          </div>
          <div className="stat-grid">
            {[
              ["Unstructured documents", "Names, dates and numbers are buried in free-text notes, letters and messages."],
              ["Manual review", "Reading every document before it can be shared is slow and does not scale."],
              ["Inconsistent detection", "Different reviewers and tools disagree on what counts as an identifier."],
              ["Hard to audit", "It is difficult to show afterwards what was removed, by whom, and under which rules."],
            ].map(([t, d]) => (
              <div className="card" key={t}>
                <h3>{t}</h3>
                <p className="muted" style={{ marginTop: 6 }}>{d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" id="product">
        <div className="container">
          <div className="section-head">
            <div className="eyebrow">Capabilities</div>
            <h2>What PrivyMed does today — and what is still planned.</h2>
            <p>Each capability is labelled. Nothing marked “Planned” is available yet.</p>
          </div>
          <div className="stat-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
            {CAPABILITIES.map((c) => (
              <div className="card stack" key={c.title} style={{ gap: 8 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span style={{ color: "var(--accent)" }} aria-hidden>{c.icon}</span>
                  <StatusTag status={c.status} />
                </div>
                <h3>{c.title}</h3>
                <p className="muted">{c.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" id="how">
        <div className="container">
          <div className="section-head">
            <div className="eyebrow">How it works</div>
            <h2>Input → Detection → Review → De-identification → Export</h2>
          </div>
          <ol className="stat-grid" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {[
              ["1", "Input", "Paste text or upload a .txt file (synthetic or approved test data).", "implemented"],
              ["2", "Detection", "The selected system finds the nine entity types.", "implemented"],
              ["3", "Review", "Inspect, correct and approve detections in the same session.", "planned"],
              ["4", "De-identification", "Mask, label or replace with surrogates, under your institute's policy.", "implemented"],
              ["5", "Export", "Copy or download the redacted text. Nothing is stored on the server.", "implemented"],
            ].map(([n, t, d, s]) => (
              <li className="card stack" key={n} style={{ gap: 8 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="badge">Step {n}</span>
                  <StatusTag status={s as Status} />
                </div>
                <h3>{t}</h3>
                <p className="muted">{d}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="section" id="technology">
        <div className="container">
          <div className="section-head">
            <div className="eyebrow">Technology & evaluation</div>
            <h2>Five approaches, one benchmark, every number reproducible.</h2>
            <p>
              Strict F1 and leaked PII characters on the development split (600 synthetic documents, 105,050 PII characters).
              Held-out test results are pending the final evaluation.
            </p>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>System</th><th>Strict F1</th><th>PII characters missed</th><th>Experiment</th></tr>
              </thead>
              <tbody>
                {RESULTS.map(([s, f1, leak, e]) => (
                  <tr key={s}><td>{s}</td><td>{f1}</td><td>{leak}</td><td><a href={`${REPO}/blob/main/docs/EXPERIMENTS.md`} target="_blank" rel="noreferrer noopener">{e}</a></td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted" style={{ marginTop: 12 }}>
            Synthetic data only; performance on real clinical text is not measured and is expected to be lower.
          </p>
        </div>
      </section>

      <section className="section" id="security">
        <div className="container grid" style={{ gap: 40 }}>
          <div className="section-head" style={{ marginBottom: 0 }}>
            <div className="eyebrow">Security & privacy</div>
            <h2>Privacy-first by design, honest about its limits.</h2>
            <p>Document text is processed in memory and never stored or logged. The public demo runs the model inside your browser.</p>
            <Link className="btn btn-secondary" to="/security" style={{ marginTop: 16, width: "fit-content" }}>Read the details</Link>
          </div>
          <SecurityList compact />
        </div>
      </section>

      <section className="section" id="institutions">
        <div className="container card" style={{ padding: 40 }}>
          <div className="section-head" style={{ marginBottom: 20 }}>
            <h2>Bring privacy-aware clinical text processing to your institution.</h2>
            <p>An institutional workspace gives you administrators, users and a redaction policy that applies to everyone in your organisation.</p>
          </div>
          <div className="row" style={{ gap: 12 }}>
            <Link className="btn btn-primary btn-lg" to="/apply">Request institutional access</Link>
            <a className="btn btn-secondary btn-lg" href={`${REPO}/issues`} target="_blank" rel="noreferrer noopener">Contact the team</a>
          </div>
        </div>
      </section>
    </>
  );
}

// ------------------------------------------------------------------ public: security
const SECURITY: Array<[string, string, Status]> = [
  ["No document storage", "Text is processed in memory; no database column can hold it (tested on raw database bytes).", "implemented"],
  ["No text in logs or errors", "An exception firewall keeps request text out of server logs and error messages.", "implemented"],
  ["In-browser demo", "The public demo runs the model in your browser: text never leaves the device.", "implemented"],
  ["Institution-level isolation", "Every administrative query is scoped to the signed-in user's institute.", "implemented"],
  ["Role-based access", "Owner, administrator, reviewer, researcher and viewer roles; permissions enforced on the server.", "implemented"],
  ["First-login password change", "Accounts created with a temporary password must choose their own before anything else; changing it ends every other session.", "implemented"],
  ["Secure sessions", "Argon2id passwords, hashed session tokens, HttpOnly SameSite cookies, CSRF tokens, idle timeout.", "implemented"],
  ["Audit log", "Redactions and admin actions recorded as counts and fixed action names only.", "implemented"],
  ["Policy enforcement", "Entity types, mode and system set by the institute; names can never be switched off.", "implemented"],
  ["Multi-factor authentication / SSO", "Not available.", "planned"],
  ["Data retention controls", "Not needed today because nothing is retained; configurable retention would be required for a review queue.", "planned"],
  ["Compliance certification", "None. PrivyMed makes no HIPAA, GDPR or other compliance claim.", "planned"],
];

function SecurityList({ compact = false }: { compact?: boolean }) {
  const items = compact ? SECURITY.slice(0, 6) : SECURITY;
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 10 }}>
      {items.map(([t, d, s]) => (
        <li key={t} className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap", gap: 12 }}>
          <span style={{ color: "var(--accent)", marginTop: 2 }} aria-hidden><Lock size={16} /></span>
          <div style={{ flex: 1 }}>
            <div className="row"><strong style={{ fontSize: 14 }}>{t}</strong><StatusTag status={s} /></div>
            <p className="muted">{d}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Security() {
  return (
    <div className="container section">
      <div className="section-head">
        <div className="eyebrow">Security & privacy</div>
        <h1>How PrivyMed handles your text</h1>
        <p>A research prototype for synthetic data. This page lists what is implemented and tested, and what is not.</p>
      </div>
      <div className="grid" style={{ gap: 40 }}>
        <SecurityList />
        <div className="stack">
          <Alert tone="warning">
            Do not process real patient data with this prototype. It has no clinical validation and no certification.
          </Alert>
          <div className="card stack" style={{ gap: 8 }}>
            <h3>Read more</h3>
            <a href={`${REPO}/blob/main/docs/THREAT_MODEL.md`} target="_blank" rel="noreferrer noopener">Threat model and accepted risks</a>
            <a href={`${REPO}/blob/main/docs/WEB.md`} target="_blank" rel="noreferrer noopener">Web application privacy design</a>
            <a href={`${REPO}/blob/main/docs/REDACTION.md`} target="_blank" rel="noreferrer noopener">Redaction guarantees</a>
          </div>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ public: docs, demo, legal
export function Docs() {
  return (
    <div className="container section">
      <div className="section-head">
        <div className="eyebrow">Documentation</div>
        <h1>Getting started</h1>
      </div>
      <div className="stack" style={{ maxWidth: 820, gap: 28 }}>
        <section className="stack" style={{ gap: 8 }}>
          <h2>1. Try it</h2>
          <p>Open the <Link to="/demo">demo</Link>, load a synthetic example, choose a mode and press Redact. Institutions sign in to redact under their own policy.</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>2. Entity types</h2>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Type</th><th>Examples</th></tr></thead>
              <tbody>
                {[
                  ["PATIENT", "Patient and relatives' names (titles excluded)"], ["STAFF", "Doctors, nurses and other staff"],
                  ["DATE", "Full and partial calendar dates, dates of birth"], ["PHONE", "Mobile and landline numbers"],
                  ["EMAIL", "Email addresses"], ["CNIC", "Pakistani national identity numbers"], ["ID", "Medical record and other identifiers"],
                  ["ADDRESS", "Street addresses and localities"], ["HOSPITAL", "Named hospitals, clinics and laboratories"],
                ].map(([t, d]) => <tr key={t}><td><span className={`pill ent-${t}`}>{t}</span></td><td>{d}</td></tr>)}
              </tbody>
            </table>
          </div>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>3. Redaction modes</h2>
          <p><strong>Label</strong> replaces an entity with its type (optionally numbered). <strong>Mask</strong> replaces every character with █, keeping layout. <strong>Surrogate</strong> inserts realistic fake values, consistent within a note (server app only).</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>4. Supported input</h2>
          <p>Pasted text or .txt files, up to 10,000 characters per request. PDF and Word files are not supported.</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>5. Frequently asked questions</h2>
          <p><strong>Does redaction make data anonymous?</strong> No. It removes the nine identifier types; other details (a rare diagnosis, an age, a small town) can still identify a person.</p>
          <p><strong>Is my text stored?</strong> No. It is processed in memory and discarded; the demo runs entirely in your browser.</p>
          <p><strong>How accurate is it?</strong> See the <Link to="/?s=technology">evaluation</Link> — measured on synthetic data only.</p>
        </section>
        <p className="muted">Full technical documentation is in the <a href={REPO} target="_blank" rel="noreferrer noopener">repository</a> (docs/).</p>
      </div>
    </div>
  );
}

export function Demo() {
  return (
    <div className="page">
      <PageHead
        title="Demo"
        sub={IS_STATIC ? "Runs entirely in your browser — your text is never sent anywhere." : "Text is processed in memory and never stored or logged."}
      />
      <div className="disclaimer">Use synthetic text only. Research prototype — not a certified de-identification tool.</div>
      <RedactTool />
    </div>
  );
}

const LEGAL: Record<string, string> = { privacy: "Privacy policy", terms: "Terms of service", "data-handling": "Data handling policy" };

export function Legal() {
  const { doc = "" } = useParams();
  const title = LEGAL[doc] ?? "Policy";
  return (
    <div className="container section" style={{ maxWidth: 760 }}>
      <h1>{title}</h1>
      <div style={{ marginTop: 20 }}>
        <Alert tone="warning">
          <strong>Draft placeholder — no policy is in force.</strong> PrivyMed is a research prototype. Until a reviewed policy is published here,
          do not submit real personal or patient data.
        </Alert>
      </div>
      <p style={{ marginTop: 20 }} className="muted">
        What the software does today is documented factually on the <Link to="/security">Security &amp; Privacy</Link> page.
      </p>
    </div>
  );
}

export function NotFound() {
  return (
    <div className="container section">
      <Empty title="Page not found"><Link to="/">Back to the home page</Link></Empty>
    </div>
  );
}

// ------------------------------------------------------------------ auth pages
export function SignInPage() {
  const { signedIn, notice } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  if (IS_STATIC) {
    return (
      <div className="narrow card stack">
        <h1 style={{ fontSize: 22 }}>Sign in</h1>
        <p className="muted">
          This public site is a static demo without a server, so it has no accounts. Institutional workspaces run on an
          institution's own PrivyMed deployment.
        </p>
        <Link className="btn btn-primary" to="/apply">Request institutional access</Link>
        <Link className="btn btn-secondary" to="/demo">Use the demo instead</Link>
      </div>
    );
  }
  const from = (location.state as { from?: string } | null)?.from ?? "/workspace";
  return (
    <div className="narrow stack">
      {notice && <Alert tone="warning">{notice}</Alert>}
      <SignIn onSignedIn={async (m) => { if (await signedIn(m)) navigate(from); }} />
      <p className="muted" style={{ textAlign: "center" }}>
        No account? <Link to="/apply">Request institutional access</Link>
      </p>
    </div>
  );
}

interface Totals {
  docs: number;
  entities: number;
  chars: number;
  byLabel: Record<string, number>;
}

function totals(rows: AuditRow[]): Totals {
  const byLabel: Record<string, number> = {};
  for (const r of rows) for (const [k, v] of Object.entries(r.counts)) byLabel[k] = (byLabel[k] ?? 0) + v;
  return { docs: rows.length, entities: Object.values(byLabel).reduce((a, b) => a + b, 0), chars: rows.reduce((a, r) => a + r.chars, 0), byLabel };
}

function fromSummary(s: Summary): Totals {
  return { docs: s.documents, chars: s.chars, byLabel: s.by_label, entities: Object.values(s.by_label).reduce((a, b) => a + b, 0) };
}

/** Institute totals for roles with view_reports, the user's own activity otherwise. */
function useTotals(institute: boolean) {
  const [t, setT] = useState<Totals | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true; // ignore a late answer after unmount
    (institute ? getSummary().then(fromSummary) : getActivity().then(totals))
      .then((v) => live && setT(v))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [institute]);
  return { t, error };
}

export function Overview() {
  const { me } = useAuth();
  const institute = Boolean(me?.user.permissions.includes("view_reports"));
  const canProcess = Boolean(me?.user.permissions.includes("process"));
  const { t, error } = useTotals(institute);
  return (
    <>
      <PageHead
        title="Overview"
        sub={institute ? "Totals across your institute (recorded events, counts only)." : "Your recent activity (recorded events, counts only)."}
        actions={canProcess ? <Link className="btn btn-primary" to="/workspace/process">Process a document</Link> : undefined}
      />
      {error && <Alert tone="danger">{error}</Alert>}
      {t && (
        <div className="stat-grid">
          <div className="card stat"><div className="k">Documents processed</div><div className="v">{t.docs}</div></div>
          <div className="card stat"><div className="k">Entities redacted</div><div className="v">{t.entities}</div></div>
          <div className="card stat"><div className="k">Characters processed</div><div className="v">{t.chars.toLocaleString()}</div></div>
          <div className="card stat"><div className="k">Policy mode</div><div className="v" style={{ textTransform: "capitalize" }}>{me?.policy.mode}</div></div>
        </div>
      )}
      <div className="card" style={{ marginTop: 20 }}>
        <h2 style={{ fontSize: 16, marginBottom: 12 }}>Entities by type</h2>
        {t && t.entities > 0 ? (
          <div className="legend">
            {LABELS.filter((l) => t.byLabel[l]).map((l) => <span key={l} className={`pill ent-${l}`}>{l} <b>{t.byLabel[l]}</b></span>)}
          </div>
        ) : (
          <Empty title="No redactions yet">{canProcess ? "Process a document to see a summary here." : "Totals appear here once your institute processes documents."}</Empty>
        )}
      </div>
    </>
  );
}

export function Process() {
  return (
    <>
      <PageHead title="Process document" sub="Redacted under your institute's policy. Text is processed in memory and never stored." />
      <div className="disclaimer">Use synthetic or approved test data only.</div>
      <RedactTool />
    </>
  );
}

export function Activity() {
  return <AuditPage mine />;
}

export function Audit() {
  return <AuditPage mine={false} />;
}

export function UsersRoles() {
  const { me } = useAuth();
  return me ? <UsersPage me={me} /> : null;
}

export function Settings() {
  const { me, setMe } = useAuth();
  if (!me) return null;
  return (
    <>
      <PageHead title="Settings" sub={`${me.user.username} · ${me.institute.name}`} />
      <div className="stack">
        <div style={{ maxWidth: 480 }}>
          <ChangePassword forced={false} onChanged={setMe} />
        </div>
        {me.user.permissions.includes("manage_policy") && <PolicyPage onSaved={(policy) => setMe({ ...me, policy })} />}
      </div>
    </>
  );
}

export function Reports() {
  const { t, error } = useTotals(true);
  return (
    <>
      <PageHead title="Privacy reports" sub="Built only from recorded events in your institute, plus the published evaluation." />
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="grid">
        <div className="card">
          <h2 style={{ fontSize: 16, marginBottom: 12 }}>Your institute</h2>
          {t && t.docs > 0 ? (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Entity type</th><th>Redacted</th><th>Share</th></tr></thead>
                <tbody>
                  {LABELS.filter((l) => t.byLabel[l]).map((l) => (
                    <tr key={l}><td><span className={`pill ent-${l}`}>{l}</span></td><td>{t.byLabel[l]}</td><td>{((100 * t.byLabel[l]) / t.entities).toFixed(1)}%</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty title="No recorded redactions yet" />
          )}
        </div>
        <div className="card stack">
          <h2 style={{ fontSize: 16 }}>Detection performance</h2>
          <p className="muted">Measured on synthetic development data, not on your documents.</p>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>System</th><th>Strict F1</th><th>Missed chars</th></tr></thead>
              <tbody>{RESULTS.slice(0, 4).map(([s, f1, leak]) => <tr key={s}><td>{s}</td><td>{f1}</td><td>{leak}</td></tr>)}</tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  );
}

export function Help() {
  return (
    <>
      <PageHead title="Help" />
      <div className="grid">
        <div className="card stack">
          <h2 style={{ fontSize: 16 }}>Using the workspace</h2>
          <p className="muted"><strong>Process document</strong>: paste text or upload a .txt file and press Redact; the institute policy decides the entity types, mode and system.</p>
          <p className="muted"><strong>My activity</strong>: your redactions, as counts only.</p>
          <p className="muted"><strong>Administrators</strong> manage users, the policy and the audit log.</p>
        </div>
        <div className="card stack">
          <h2 style={{ fontSize: 16 }}>Support</h2>
          <Link to="/docs">Documentation</Link>
          <Link to="/security">Security &amp; privacy</Link>
          <a href={`${REPO}/issues`} target="_blank" rel="noreferrer noopener">Report a problem</a>
        </div>
      </div>
    </>
  );
}
