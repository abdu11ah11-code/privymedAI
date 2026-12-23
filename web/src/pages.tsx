// Pages. Every capability is labelled Implemented / Planned; every number comes from a
// committed evaluation report (docs/EXPERIMENTS.md) — nothing here is invented.
import { FileSearch, Lock, ShieldCheck } from "lucide-react";
import { type CSSProperties } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { AuditPage, ChangePassword, PolicyPage, PolicyView, SignIn, UsersPage } from "./Account";
import { useAuth } from "./auth";
import { IS_STATIC } from "./backend";
import { REPO } from "./layouts";
import RedactTool, { LABELS } from "./RedactTool";
import { useTotals } from "./totals";
import { Alert, Empty, PageHead, Panel, Skeleton, StatusTag, type Status } from "./ui";

export { Overview } from "./Overview";

export { Home } from "./Landing";

// From docs/EXPERIMENTS.md (dev split: 600 synthetic documents, 105,050 PII characters).
const RESULTS: Array<[string, string, string, string]> = [
  ["Hybrid (RoBERTa + rules)", "0.994", "8", "E-007"],
  ["DeBERTa-v3", "0.995", "4", "E-005"],
  ["RoBERTa (ONNX)", "0.984", "13", "E-009"],
  ["RoBERTa int8 + rule A (in browser)", "0.992", "22", "E-011"],
];

// ------------------------------------------------------------------ public: security
const SECURITY: Array<[string, string, Status]> = [
  ["No storage of redacted text", "Text sent for redaction is processed in memory and never written to the database (tested on raw database bytes).", "implemented"],
  ["Dataset library stores uploads", "Files that institutes upload to the dataset library are stored on the server's disk until deleted. They must be synthetic: the publisher declares it, but PrivyMed cannot verify it. File names and contents are never logged.", "implemented"],
  ["No text in logs or errors", "An exception firewall keeps request text out of server logs and error messages.", "implemented"],
  ["In-browser demo", "The static demo build (Hugging Face Space) runs the model in your browser: text never leaves the device. The server app processes text on its server.", "implemented"],
  ["Institution-level isolation", "Every administrative query is scoped to the signed-in user's institute.", "implemented"],
  ["Role-based access", "Owner, administrator, reviewer, researcher and viewer roles; permissions enforced on the server.", "implemented"],
  ["First-login password change", "Accounts created with a temporary password must choose their own before anything else; changing it ends every other session.", "implemented"],
  ["Secure sessions", "Argon2id passwords, hashed session tokens, HttpOnly SameSite cookies, CSRF tokens, idle timeout.", "implemented"],
  ["Audit log", "Redactions and admin actions recorded as counts and fixed action names only.", "implemented"],
  ["Policy enforcement", "Entity types, mode and system set by the institute; the policy cannot switch names off (a reviewer can still remove a detected name during review).", "implemented"],
  ["Multi-factor authentication / SSO", "Not available.", "planned"],
  ["Data retention", "Redacted text is never retained. Uploaded dataset files are kept until an owner or administrator deletes them; there is no automatic retention period.", "implemented"],
];

function SecurityList() {
  const items = SECURITY;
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
                  ["AGE", "Ages (not redacted unless the policy says so)"], ["GOV_ID", "Passport, NICOP, B-form, NTN, driving licence"],
                  ["FINANCIAL", "Bank accounts, IBANs, card numbers"], ["VEHICLE", "Vehicle registration numbers"],
                  ["WEB", "Web addresses and IP addresses"], ["DEVICE_ID", "Serial numbers of implants and devices"],
                  ["LOCATION", "Cities, villages, tehsils and districts outside an address"],
                  ["OCCUPATION", "Occupations (not redacted unless the policy says so)"], ["EMPLOYER", "Employers (not redacted unless the policy says so)"],
                  ["GROUP", "Religion, sect, caste or biradari, ethnicity"],
                ].map(([t, d]) => <tr key={t}><td><span className={`pill ent-${t}`}>{t}</span></td><td>{d}</td></tr>)}
              </tbody>
            </table>
          </div>
          <p className="muted">The current model (v2.0), on the server and in the in-browser demo, detects all nineteen types; the demo has no policy, so it redacts all of them. Model v1.2, still selectable on the server, detects the first nine.</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>3. Redaction modes</h2>
          <p><strong>Label</strong> replaces an entity with its type (optionally numbered; numbers follow the exact text, so one person written two ways gets two numbers). <strong>Mask</strong> replaces every character with █, keeping layout. <strong>Surrogate</strong> inserts realistic fake values, consistent within a note (server app only).</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>4. Supported input</h2>
          <p>Pasted text or .txt files, up to 10,000 characters per request. PDF and Word files are not supported.</p>
        </section>
        <section className="stack" style={{ gap: 8 }}>
          <h2>5. Frequently asked questions</h2>
          <p><strong>Does redaction make data anonymous?</strong> No. It removes the identifier types listed above; other details (a rare diagnosis, an unusual event) can still identify a person.</p>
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
      <h1 className="sr-only">Page not found</h1>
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
    <div className="auth">
      <div>
        <h1>Sign in to your workspace</h1>
        <p className="lede">For institute accounts. There is no public sign-up: accounts come from your institute's administrator or an approved application.</p>
        {notice && <div style={{ marginBottom: 16 }}><Alert tone="warning">{notice}</Alert></div>}
        <SignIn onSignedIn={async (m) => { if (await signedIn(m)) navigate(from); }} />
        <p className="muted" style={{ marginTop: 20 }}>
          No account? <Link to="/apply">Request institutional access</Link> or <Link to="/demo">try the public demo</Link>.
        </p>
      </div>
      <aside className="auth-aside" aria-label="What happens to your text">
        <h2>What happens to your text</h2>
        <div className="fact"><Lock size={16} aria-hidden /><span><strong>Processed in memory, never stored</strong>No database column can hold document text; only counts are recorded.</span></div>
        <div className="fact"><ShieldCheck size={16} aria-hidden /><span><strong>Your institute's policy decides</strong>Which entity types are removed, how they are replaced and which system detects them.</span></div>
        <div className="fact"><FileSearch size={16} aria-hidden /><span><strong>Every redaction is audited</strong>Who, when and how many entities, visible to your institute's reviewers.</span></div>
        <p className="hint">Synthetic or approved test data only. No regulatory compliance is claimed.</p>
      </aside>
    </div>
  );
}

export function Process() {
  return (
    <>
      <PageHead
        title="Process document"
        sub="Use synthetic or approved test data only. Text is redacted in memory and never stored; only counts are recorded."
      />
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
      <PageHead
        title="Settings & policy"
        sub="The redaction policy applies to everyone in your institute. Your password applies only to you."
      />
      <div className="stack-lg">
        {me.user.permissions.includes("manage_policy") ? (
          <PolicyPage onSaved={(policy) => setMe({ ...me, policy })} />
        ) : (
          <PolicyView policy={me.policy} />
        )}
        <Panel title="Your account" sub={`Signed in as ${me.user.username}.`}>
          <div style={{ maxWidth: 440 }}>
            <ChangePassword forced={false} onChanged={setMe} />
          </div>
        </Panel>
      </div>
    </>
  );
}

export function Reports() {
  const { t, error } = useTotals(true);
  return (
    <>
      <PageHead title="Privacy reports" sub="What your institute has redacted, from recorded events only, beside how the detection systems perform on the published benchmark." />
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="stack-lg">
        <Panel
          title="Redacted by entity type"
          sub={t && t.docs > 0 ? `${t.entities.toLocaleString()} entities across ${t.docs.toLocaleString()} documents (${t.chars.toLocaleString()} characters).` : "Counts only; document text is never stored."}
        >
          {!t && !error && <Skeleton rows={4} />}
          {t && t.docs === 0 && <Empty title="No recorded redactions yet">This report fills in as your institute processes documents.</Empty>}
          {t && t.docs > 0 && t.entities === 0 && <Empty title="No entities detected yet">Documents were processed, but none contained an entity type your policy redacts.</Empty>}
          {t && t.entities > 0 && (
            <ul className="dist" aria-label="Entities redacted by type" style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {LABELS.filter((l) => t.byLabel[l]).map((l) => {
                const share = (100 * t.byLabel[l]) / t.entities;
                return (
                  <li key={l} className="dist-row" style={{ "--c": `var(--${l}-b)` } as CSSProperties}>
                    <span style={{ fontWeight: 560 }}>{l}</span>
                    <span className="bar" aria-hidden><span style={{ width: `${share}%` }} /></span>
                    <span className="n"><span className="sr-only">: </span>{t.byLabel[l].toLocaleString()}</span>
                    <span className="p"><span className="sr-only">, </span>{share.toFixed(1)}%</span>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
        <Panel title="Detection performance" sub="Measured on 600 synthetic development documents, not on your institute's documents. Lower missed characters is better." flush>
          <div className="table-wrap">
            <table className="table stackable">
              <thead><tr><th>System</th><th className="num">Strict F1</th><th className="num">PII characters missed</th><th>Experiment</th></tr></thead>
              <tbody>
                {RESULTS.map(([s, f1, leak, exp]) => (
                  <tr key={s}>
                    <td className="wide who" data-label="System">{s}</td>
                    <td className="num" data-label="Strict F1">{f1}</td>
                    <td className="num" data-label="Missed">{leak}</td>
                    <td data-label="Experiment">{exp}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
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
