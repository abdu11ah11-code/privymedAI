// Shared UI primitives (design system). Styling lives in styles.css.
import { AlertTriangle, CheckCircle2, Eye, EyeOff, Info, XCircle } from "lucide-react";
import { type CSSProperties, type ReactNode, useId, useState } from "react";

export type Status = "implemented" | "planned" | "demo";

/** Honest capability label: everything on the site says whether it exists. */
export function StatusTag({ status }: { status: Status }) {
  const text = { implemented: "Implemented", planned: "Planned", demo: "Demo data" }[status];
  return <span className={`badge ${status === "implemented" ? "ok" : status === "planned" ? "planned" : "info"}`}>{text}</span>;
}

export function Alert({ tone = "info", children }: { tone?: "info" | "warning" | "danger" | "success"; children: ReactNode }) {
  const Icon = { info: Info, warning: AlertTriangle, danger: XCircle, success: CheckCircle2 }[tone];
  return (
    <div className={`alert ${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <Icon size={16} aria-hidden />
      <div>{children}</div>
    </div>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  error?: string | null;
  required?: boolean;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string; required?: boolean }) => ReactNode;
}

/** Label + control + hint + error, wired for screen readers. */
export function Field({ label, hint, error, required, children }: FieldProps) {
  const id = useId();
  const describedBy = [hint ? `${id}-hint` : "", error ? `${id}-err` : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className="field">
      <label htmlFor={id} className="label">
        {label}
        {required && <span aria-hidden> *</span>}
      </label>
      {children({ id, "aria-invalid": Boolean(error), "aria-describedby": describedBy, required })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
      {error && (
        <span id={`${id}-err`} className="err">
          {error}
        </span>
      )}
    </div>
  );
}

export function PasswordInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  return (
    <div className="pw">
      <input {...props} type={show ? "text" : "password"} />
      <button type="button" className="btn btn-quiet btn-sm" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}>
        {show ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
      </button>
    </div>
  );
}

export function PageHead({ title, sub, actions, eyebrow }: { title: string; sub?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}

/** One level of containment: a header strip (title, optional description and actions) and a body. */
export function Panel({ title, sub, actions, flush, children, id }: { title: string; sub?: ReactNode; actions?: ReactNode; flush?: boolean; children: ReactNode; id?: string }) {
  const headingId = useId();
  return (
    <section className="panel" id={id}>
      <div className="panel-head">
        <div>
          <h2 id={headingId}>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {actions && <div className="row">{actions}</div>}
      </div>
      <div className={`panel-body${flush ? " flush" : ""}`}>{children}</div>
    </section>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty">
      {icon && <div className="icon" aria-hidden>{icon}</div>}
      <strong>{title}</strong>
      {children && <div>{children}</div>}
    </div>
  );
}

/** Placeholder rows while a list loads; announced once for screen readers. */
export function Skeleton({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div className="skeleton" role="status" aria-live="polite">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, i) => <span key={i} aria-hidden />)}
    </div>
  );
}

export const ENTITY_ORDER = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];

/** Entity-type chips: the type's colour sits in a small square, the label stays readable ink.
 * With `counts`, only types that occurred are shown; with `off`, those types are struck through. */
export function EntityChips({ counts, labels, off = [] }: { counts?: Record<string, number>; labels?: string[]; off?: string[] }) {
  const shown = labels ?? ENTITY_ORDER.filter((l) => counts?.[l]);
  return (
    <span className="ent-chips">
      {shown.map((l) => {
        const isOff = off.includes(l);
        return (
          <span key={l} className={`ent-chip${isOff ? " off" : ""}`} style={{ "--c": `var(--${l}-b)` } as CSSProperties}>
            <i aria-hidden />
            {l}
            {counts?.[l] !== undefined && <b>{counts[l]}</b>}
            {isOff && <span className="sr-only"> (not redacted)</span>}
          </span>
        );
      })}
    </span>
  );
}

/** Splits an ISO timestamp into date and time for tables (UTC, as stored). */
export function When({ iso }: { iso: string }) {
  const [date, time] = iso.replace("T", " ").slice(0, 19).split(" ");
  return <>{date} <span>{time?.slice(0, 5)}</span></>;
}

/** Brand mark: a line of text with one word redacted (a solid block), the product in one glyph. */
export function Logo() {
  return (
    <span className="brand">
      <span className="brand-mark" aria-hidden>
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
          <rect x="2" y="3" width="14" height="1.8" rx="0.9" fill="#c7d2e3" />
          <rect x="2" y="8.1" width="3.5" height="1.8" rx="0.9" fill="#c7d2e3" />
          <rect x="7" y="7" width="9" height="4" rx="1" fill="#8ab4f8" />
          <rect x="2" y="13.2" width="9" height="1.8" rx="0.9" fill="#c7d2e3" />
        </svg>
      </span>
      PrivyMed
    </span>
  );
}
