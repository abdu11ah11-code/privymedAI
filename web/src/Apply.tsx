// Institutional application (plan 002): a 6-step wizard and a status page. The steps are
// presentation only; the server validates the whole application again on submission.
// Nothing is kept in browser storage: the reference and status token are shown once.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { type ApplicationIn, applicationStatus, submitApplication } from "./api";
import { IS_STATIC } from "./backend";
import { REPO } from "./layouts";
import { Alert, StatusTag } from "./ui";

const STEPS = ["Institution", "Contact", "Intended use", "Data", "Owner account", "Review"] as const;
const USERNAME = /^[a-z0-9][a-z0-9_.-]{2,31}$/;
const EMAIL = /^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}$/;

const KINDS: Record<string, string> = {
  hospital: "Hospital",
  clinic: "Clinic",
  research: "Research institute",
  university: "University",
  other: "Other",
};
const PURPOSES: Record<string, string> = {
  research: "Research",
  teaching: "Teaching",
  evaluation: "Evaluating de-identification methods",
  pilot: "Internal pilot on test data",
};
const DATA_KINDS: Record<string, string> = {
  synthetic: "Synthetic data only",
  approved_test: "Approved, non-identifying test data",
};

const EMPTY: ApplicationIn = {
  institution: { name: "", kind: "", country: "", city: "" },
  contact: { full_name: "", job_title: "", email: "", phone: "" },
  use: { purpose: "", description: "", expected_users: "" },
  data: { data_kind: "", no_real_patient_data: false },
  account: { username: "" },
  declarations: { information_accurate: false, research_prototype_understood: false },
};

const short = (v: string) => v.trim().length >= 2 && v.trim().length <= 80;

/** The problems on one step, mirroring the server's rules (which remain authoritative). */
export function stepProblems(step: number, a: ApplicationIn): string[] {
  const p: string[] = [];
  if (step === 0) {
    if (!short(a.institution.name)) p.push("Institution name: 2–80 characters.");
    if (!a.institution.kind) p.push("Choose the type of institution.");
    if (!short(a.institution.country)) p.push("Country: 2–80 characters.");
    if (!short(a.institution.city)) p.push("City: 2–80 characters.");
  } else if (step === 1) {
    if (!short(a.contact.full_name)) p.push("Full name: 2–80 characters.");
    if (!short(a.contact.job_title)) p.push("Job title: 2–80 characters.");
    if (!EMAIL.test(a.contact.email.trim().toLowerCase())) p.push("Enter a valid work email address.");
    if (!/^[0-9+()\- ]{0,32}$/.test(a.contact.phone.trim())) p.push("Phone: digits, spaces and + ( ) - only.");
  } else if (step === 2) {
    if (!a.use.purpose) p.push("Choose the purpose.");
    const n = a.use.description.trim().length;
    if (n < 20 || n > 1000) p.push("Describe the intended use in 20–1000 characters.");
    if (!a.use.expected_users) p.push("Choose the expected number of users.");
  } else if (step === 3) {
    if (!a.data.data_kind) p.push("Choose the kind of data.");
    if (!a.data.no_real_patient_data) p.push("Confirm that no real patient data will be processed.");
  } else if (step === 4) {
    if (!USERNAME.test(a.account.username.trim().toLowerCase()))
      p.push("Username: 3–32 lowercase letters, digits, . _ - (starting with a letter or digit).");
  } else if (step === 5) {
    if (!a.declarations.information_accurate || !a.declarations.research_prototype_understood)
      p.push("Tick both declarations to submit.");
  }
  return p;
}

function Text({ label, value, onChange, type = "text", hint, autoComplete }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
  hint?: string;
  autoComplete?: string;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} />
      {hint && <small>{hint}</small>}
    </label>
  );
}

function Choice({ label, value, options, onChange }: {
  label: string;
  value: string;
  options: Record<string, string>;
  onChange: (v: string) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Choose…</option>
        {Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
    </label>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

function Review({ a }: { a: ApplicationIn }) {
  const rows: Array<[string, string]> = [
    ["Institution", `${a.institution.name} (${KINDS[a.institution.kind] ?? "—"}), ${a.institution.city}, ${a.institution.country}`],
    ["Contact", `${a.contact.full_name}, ${a.contact.job_title}`],
    ["Email", a.contact.email],
    ["Phone", a.contact.phone || "—"],
    ["Purpose", PURPOSES[a.use.purpose] ?? "—"],
    ["Expected users", a.use.expected_users],
    ["Description", a.use.description],
    ["Data", DATA_KINDS[a.data.data_kind] ?? "—"],
    ["Owner username", a.account.username.trim().toLowerCase()],
  ];
  return (
    <div className="table-wrap">
      <table className="table">
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k}><th scope="row">{k}</th><td style={{ whiteSpace: "pre-wrap" }}>{v}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Submitted({ reference, token }: { reference: string; token: string }) {
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");
  const heading = useRef<HTMLHeadingElement>(null);
  // Review P002 (web I1/I2): announce the result, and warn before the one-time token is lost.
  useEffect(() => {
    heading.current?.focus();
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  const copyBoth = async () => {
    try {
      await navigator.clipboard.writeText(`Reference: ${reference}\nStatus token: ${token}`);
      setCopy("copied");
    } catch {
      setCopy("failed");
    }
  };
  return (
    <div className="narrow card stack">
      <h1 style={{ fontSize: 22 }} ref={heading} tabIndex={-1}>Application submitted</h1>
      <Alert tone="warning">
        Save the reference and status token now. The token is shown only once and cannot be recovered.
      </Alert>
      <div className="table-wrap">
        <table className="table">
          <tbody>
            <tr><th scope="row">Reference</th><td><code>{reference}</code></td></tr>
            <tr><th scope="row">Status token</th><td><code style={{ wordBreak: "break-all" }}>{token}</code></td></tr>
          </tbody>
        </table>
      </div>
      <button className="btn btn-secondary" type="button" onClick={() => void copyBoth()}>
        {copy === "copied" ? "Copied" : "Copy both"}
      </button>
      {copy === "failed" && <p className="error" role="alert">Copying failed. Select the text above and copy it manually.</p>}
      <p className="muted">
        The operator of this PrivyMed deployment reviews applications. If approved, they will give the owner account's
        temporary password to your contact person directly; it must be changed at first sign-in. Email notifications
        are <StatusTag status="planned" />.
      </p>
      <Link className="btn btn-primary" to="/apply/status">Check application status</Link>
    </div>
  );
}

export function Apply() {
  const [step, setStep] = useState(0);
  const [a, setA] = useState<ApplicationIn>(EMPTY);
  const [shown, setShown] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ reference: string; token: string } | null>(null);
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const firstRender = useRef(true);
  // Review P002 (web I3): move focus to the new step's heading, or to the problem summary.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    stepHeading.current?.focus();
  }, [step]);
  useEffect(() => {
    if (shown.length) summary.current?.focus();
  }, [shown]);

  if (IS_STATIC) {
    return (
      <div className="narrow card stack">
        <h1 style={{ fontSize: 22 }}>Request institutional access</h1>
        <p className="muted">
          This public site is a static demo without a server, so it cannot receive applications. Institutions apply on
          a PrivyMed server deployment, whose operator reviews them.
        </p>
        <a className="btn btn-secondary" href={`${REPO}/issues`} target="_blank" rel="noreferrer noopener">Contact the team</a>
      </div>
    );
  }
  if (done) return <Submitted {...done} />;

  const set = <K extends keyof ApplicationIn>(part: K, patch: Partial<ApplicationIn[K]>) =>
    setA((prev) => ({ ...prev, [part]: { ...prev[part], ...patch } }));
  const next = () => {
    const problems = stepProblems(step, a);
    setShown(problems);
    if (!problems.length) {
      setError(null);
      setStep((s) => s + 1);
    }
  };
  const submit = async () => {
    const problems = stepProblems(5, a);
    setShown(problems);
    if (problems.length) return;
    setBusy(true);
    setError(null);
    try {
      setDone(await submitApplication(a));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="container section" style={{ maxWidth: 720 }}>
      <h1 style={{ fontSize: 26, marginBottom: 8 }}>Request institutional access</h1>
      <p className="muted" style={{ marginBottom: 20 }}>
        For institutions evaluating de-identification on synthetic or approved test data. Six short steps; the
        operator of this deployment reviews every application.
      </p>
      <ol className="steps" aria-label="Application steps">
        {STEPS.map((s, i) => (
          <li key={s} className={i === step ? "on" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined}>
            <span className="n">{i + 1}</span> {s}
            {i < step && <span className="sr-only"> (completed)</span>}
          </li>
        ))}
      </ol>
      <form className="card form" onSubmit={(e) => { e.preventDefault(); if (step < 5) next(); else void submit(); }}>
        <h2 style={{ fontSize: 18 }} ref={stepHeading} tabIndex={-1}>
          Step {step + 1} of 6: {STEPS[step]}
        </h2>
        {step === 0 && (
          <>
            <Text label="Institution name" value={a.institution.name} onChange={(name) => set("institution", { name })} autoComplete="organization" />
            <Choice label="Type" value={a.institution.kind} options={KINDS} onChange={(kind) => set("institution", { kind })} />
            <div className="grid-2">
              <Text label="Country" value={a.institution.country} onChange={(country) => set("institution", { country })} autoComplete="country-name" />
              <Text label="City" value={a.institution.city} onChange={(city) => set("institution", { city })} autoComplete="address-level2" />
            </div>
          </>
        )}
        {step === 1 && (
          <>
            <Text label="Full name" value={a.contact.full_name} onChange={(full_name) => set("contact", { full_name })} autoComplete="name" />
            <Text label="Job title" value={a.contact.job_title} onChange={(job_title) => set("contact", { job_title })} autoComplete="organization-title" />
            <Text label="Work email" type="email" value={a.contact.email} onChange={(email) => set("contact", { email })} autoComplete="email"
              hint="Becomes the owner account's sign-in email." />
            <Text label="Phone (optional)" type="tel" value={a.contact.phone} onChange={(phone) => set("contact", { phone })} autoComplete="tel" />
          </>
        )}
        {step === 2 && (
          <>
            <Choice label="Purpose" value={a.use.purpose} options={PURPOSES} onChange={(purpose) => set("use", { purpose })} />
            <label className="field">
              <span>Describe the intended use</span>
              <textarea rows={5} maxLength={1000} value={a.use.description} onChange={(e) => set("use", { description: e.target.value })} />
              <small>{a.use.description.trim().length} / 1000 characters (at least 20). Do not include patient information.</small>
            </label>
            <Choice label="Expected number of users" value={a.use.expected_users}
              options={{ "1-5": "1–5", "6-20": "6–20", "21-100": "21–100", "100+": "More than 100" }}
              onChange={(expected_users) => set("use", { expected_users })} />
          </>
        )}
        {step === 3 && (
          <>
            <Alert tone="warning">
              PrivyMed is a research prototype. It is not certified for, and must not be used with, real patient data.
            </Alert>
            <Choice label="Data you will process" value={a.data.data_kind} options={DATA_KINDS} onChange={(data_kind) => set("data", { data_kind })} />
            <Check checked={a.data.no_real_patient_data} onChange={(v) => set("data", { no_real_patient_data: v })}>
              No real patient data will be processed with PrivyMed.
            </Check>
          </>
        )}
        {step === 4 && (
          <>
            <p className="muted">
              The owner account manages your institute: administrators, users and the redaction policy. It is created
              with a temporary password when the application is approved.
            </p>
            <Text label="Owner username" value={a.account.username} onChange={(username) => set("account", { username })}
              autoComplete="username" hint="3–32 lowercase letters, digits, . _ -. You can also sign in with the work email." />
          </>
        )}
        {step === 5 && (
          <>
            <Review a={a} />
            <Check checked={a.declarations.information_accurate} onChange={(v) => set("declarations", { information_accurate: v })}>
              The information above is accurate.
            </Check>
            <Check checked={a.declarations.research_prototype_understood}
              onChange={(v) => set("declarations", { research_prototype_understood: v })}>
              I understand PrivyMed is a research prototype with no certification or compliance claim.
            </Check>
          </>
        )}
        {shown.length > 0 && (
          <div className="error" role="alert" ref={summary} tabIndex={-1}>
            <ul style={{ margin: 0, paddingLeft: 18 }}>{shown.map((p) => <li key={p}>{p}</li>)}</ul>
          </div>
        )}
        {error && <Alert tone="danger">{error}</Alert>}
        <div className="row" style={{ justifyContent: "space-between" }}>
          <button className="btn btn-secondary" type="button" disabled={step === 0}
            onClick={() => { setShown([]); setError(null); setStep((s) => s - 1); }}>
            Back
          </button>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {step < 5 ? "Continue" : busy ? "Submitting…" : "Submit application"}
          </button>
        </div>
      </form>
      <p className="muted" style={{ marginTop: 16 }}>
        Already applied? <Link to="/apply/status">Check the status</Link>
      </p>
    </div>
  );
}

const STATUS_TEXT = {
  submitted: "Submitted: waiting for the operator's review.",
  approved: "Approved. The operator will give your contact person the owner account's temporary password directly.",
  rejected: "Not approved. Contact the operator of this deployment for details.",
};

export function ApplicationStatus() {
  const [reference, setReference] = useState("");
  const [token, setToken] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (IS_STATIC) return <Apply />;
  const check = async (e: React.FormEvent) => {
    e.preventDefault();
    setResult(null);
    setError(null);
    try {
      const { status } = await applicationStatus(reference.trim(), token.trim());
      setResult(STATUS_TEXT[status]);
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <div className="narrow card stack">
      <h1 style={{ fontSize: 22 }}>Application status</h1>
      <form className="form" onSubmit={check}>
        <label className="field">
          <span>Reference</span>
          <input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="APP-…" required />
        </label>
        <label className="field">
          <span>Status token</span>
          <input value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" required />
        </label>
        <button className="btn btn-primary" type="submit">Check status</button>
      </form>
      {result && <Alert tone="info">{result}</Alert>}
      {error && <Alert tone="danger">{error}</Alert>}
    </div>
  );
}
