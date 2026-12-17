// Shared UI primitives (design system). Styling lives in styles.css.
import { AlertTriangle, CheckCircle2, Eye, EyeOff, Info, XCircle } from "lucide-react";
import { type CSSProperties, type ReactNode, useId, useState } from "react";
import { chipSplit } from "./chips";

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

// v1 types, then the PKLI P2 types (docs/CATEGORIES_V2.md); the order matches the Python schema.
export const ENTITY_ORDER = [
  "PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL",
  "AGE", "GOV_ID", "FINANCIAL", "VEHICLE", "WEB", "DEVICE_ID", "LOCATION", "OCCUPATION", "EMPLOYER", "GROUP",
];

/** Entity-type chips: the type's colour sits in a small square, the label stays readable ink.
 * With `counts`, only types that occurred are shown; with `off`, those types are struck through. */
export function EntityChips({ counts, labels, off = [], max }: { counts?: Record<string, number>; labels?: string[]; off?: string[]; max?: number }) {
  // With `max` (tables, release 1.2.5), the most frequent types come first and the rest wait behind "+N more".
  const [all, setAll] = useState(false);
  const split = counts && !labels && max !== undefined ? chipSplit(counts, ENTITY_ORDER, max) : null;
  const shown = labels ?? (split ? (all ? [...split.shown, ...split.hidden] : split.shown) : ENTITY_ORDER.filter((l) => counts?.[l]));
  const hidden = split ? split.hidden.length : 0;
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
      {hidden > 0 && (
        // A toggle, not a one-way reveal: the button stays, so keyboard focus is not lost after pressing it.
        <button type="button" className="ent-more" aria-expanded={all} onClick={() => setAll(!all)}
          aria-label={all ? "Show fewer entity types" : `Show ${hidden} more entity ${hidden === 1 ? "type" : "types"}`}>
          {all ? "Show fewer" : `+${hidden} more`}
        </button>
      )}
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
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M10 1.8 3.2 4.4v5.1c0 4.2 2.9 7.6 6.8 8.7 3.9-1.1 6.8-4.5 6.8-8.7V4.4L10 1.8Z" fill="#8ab4f8" />
          <rect x="8.6" y="5.6" width="2.8" height="8.4" rx="0.7" fill="#0f2744" />
          <rect x="5.8" y="8.4" width="8.4" height="2.8" rx="0.7" fill="#0f2744" />
        </svg>
      </span>
      PrivyMed
    </span>
  );
}
