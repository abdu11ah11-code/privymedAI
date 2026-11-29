import { useCallback, useEffect, useMemo, useState } from "react";
import { AuditPage, PolicyPage, PolicySummary, SignIn, UsersPage } from "./Account";
import type { Example, Me, Mode, RedactResponse, SystemsResponse } from "./api";
import { ApiError, getMe, logout, setCsrf } from "./api";
import { IS_STATIC, getExamples, getSystems, redact, subscribeStatus } from "./backend";
import { segments } from "./offsets";

const LABELS = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];
const MODE_HELP: Record<Mode, string> = {
  label: "Replace each entity with its type, e.g. [PATIENT].",
  mask: "Replace every character with █ — keeps layout and length.",
  surrogate: "Replace with realistic fake values, consistent within the note.",
};

type View = "highlighted" | "redacted";
type Page = "redact" | "signin" | "policy" | "users" | "audit" | "activity";
const VIEWS: View[] = ["highlighted", "redacted"];

interface RunKey {
  text: string;
  system: string;
  mode: Mode;
  indexed: boolean;
}

/** Arrow-key navigation for a radio group or tab list (WAI-ARIA pattern). */
function arrowNav<T>(items: T[], current: T, select: (v: T) => void) {
  return (e: React.KeyboardEvent) => {
    const i = items.indexOf(current);
    if (e.key === "ArrowRight" || e.key === "ArrowDown") select(items[(i + 1) % items.length]);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") select(items[(i - 1 + items.length) % items.length]);
    else return;
    e.preventDefault();
  };
}

export default function App() {
  const [meta, setMeta] = useState<SystemsResponse | null>(null);
  const [examples, setExamples] = useState<Example[]>([]);
  const [text, setText] = useState("");
  const [system, setSystem] = useState("hybrid");
  const [mode, setMode] = useState<Mode>("label");
  const [indexed, setIndexed] = useState(true);
  const [result, setResult] = useState<RedactResponse | null>(null);
  const [ran, setRan] = useState<RunKey | null>(null); // the inputs the result belongs to
  const [view, setView] = useState<View>("highlighted");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const [loadStatus, setLoadStatus] = useState<string | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [page, setPage] = useState<Page>("redact");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => subscribeStatus(setLoadStatus), []);

  useEffect(() => {
    if (IS_STATIC) return; // accounts need the server app
    getMe()
      .then((m) => {
        setMe(m);
        setCsrf(m.csrf);
      })
      .catch(() => undefined); // 401: not signed in
  }, []);

  const dropSession = (message: string | null) => {
    setMe(null);
    setCsrf(null);
    setResult(null);
    setRan(null);
    setNotice(message);
  };
  const signedIn = async (m: Me) => {
    setCsrf(m.csrf);
    try {
      // Review P001-M4: confirm the browser kept the session cookie (embedded frames and
      // strict privacy settings drop it), otherwise every request would be anonymous.
      const confirmed = await getMe();
      setMe(confirmed);
      setCsrf(confirmed.csrf);
      setNotice(null);
      setPage("redact");
      setResult(null);
      setRan(null);
    } catch {
      dropSession("Your browser did not keep the sign-in cookie. Open the app directly (not embedded in another page) and allow cookies for this site.");
    }
  };
  const signOut = async () => {
    try {
      await logout();
    } catch (e) {
      setError(`Sign-out failed: ${(e as Error).message}. You are still signed in.`);
      return;
    }
    dropSession(null);
    setText("");
    setPage("redact");
  };

  useEffect(() => {
    Promise.all([getSystems(), getExamples()])
      .then(([m, ex]) => {
        setMeta(m);
        setExamples(ex);
        const preferred = m.systems.find((s) => s.name === m.default && s.available);
        setSystem((preferred ?? m.systems.find((s) => s.available) ?? m.systems[0]).name);
      })
      .catch((e: Error) => setError(`Could not reach the API: ${e.message}`));
  }, []);

  const run = useCallback(async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const key = { text, system, mode, indexed };
      const r = await redact(key);
      if (me && !r.policy_applied) {
        // Review P001-I1: never show an unaudited result under the policy banner.
        dropSession("Your session ended. Sign in again to redact under your institute's policy.");
        setPage("signin");
        return;
      }
      setResult(r);
      setRan(key);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && me) {
        dropSession("Your session expired. Sign in again.");
        setPage("signin");
        return;
      }
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [text, system, mode, indexed, busy, me]);

  const onKey = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") void run();
  };

  const clearAll = () => {
    setText("");
    setResult(null);
    setRan(null);
    setError(null);
  };

  const copy = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.redacted_text);
      setCopyMsg("Copied");
    } catch {
      setCopyMsg("Copy failed — select the text and copy it manually");
    }
    setTimeout(() => setCopyMsg(null), 2500);
  };

  const highlighted = useMemo(
    () => (result && ran ? segments(ran.text, result.spans) : []),
    [result, ran],
  );
  const redactedSegs = useMemo(
    () =>
      result
        ? segments(
            result.redacted_text,
            result.replacements.map((r) => ({ start: r.new_start, end: r.new_end, label: r.label })),
          )
        : [],
    [result],
  );
  const stale =
    ran !== null &&
    (ran.text !== text || ran.system !== system || ran.mode !== mode || ran.indexed !== indexed);
  const codePoints = useMemo(() => [...text].length, [text]); // the server counts code points
  const maxChars = meta?.max_chars ?? 20000;
  const current = meta?.systems.find((s) => s.name === system);

  return (
    <div className="page">
      <header className="top">
        <div>
          <h1>PrivyMed</h1>
          <p className="tagline">Find and redact personal information in clinical-style text.</p>
        </div>
        <nav className="account" aria-label="Account">
          {me ? (
            <>
              <span className="muted">
                {me.user.username} · {me.institute.name} ({me.user.role})
              </span>
              <button className="link" type="button" onClick={() => setPage("redact")}>Redact</button>
              {me.user.role === "admin" ? (
                <>
                  <button className="link" type="button" onClick={() => setPage("policy")}>Policy</button>
                  <button className="link" type="button" onClick={() => setPage("users")}>Users</button>
                  <button className="link" type="button" onClick={() => setPage("audit")}>Audit</button>
                </>
              ) : (
                <button className="link" type="button" onClick={() => setPage("activity")}>My activity</button>
              )}
              <button className="ghost small" type="button" onClick={() => void signOut()}>Sign out</button>
            </>
          ) : (
            !IS_STATIC && page !== "signin" && (
              <button className="ghost small" type="button" onClick={() => setPage("signin")}>Institute sign in</button>
            )
          )}
          <a className="source" href="https://github.com/abdu11ah11-code/privymedAI" target="_blank" rel="noreferrer noopener">
            Source &amp; evaluation ↗
          </a>
        </nav>
      </header>

      <div className="disclaimer" role="note">
        <strong>Synthetic data only.</strong>{" "}
        {meta?.disclaimer ??
          "Research prototype. Do not enter real patient data. Not a certified de-identification tool."}{" "}
        {IS_STATIC
          ? "Everything runs in this browser tab: your text is never sent anywhere."
          : "Text is processed in memory for this request and not stored or logged."}
      </div>

      {notice && <div className="error" role="alert">{notice}</div>}
      {page === "signin" && <SignIn onSignedIn={(m) => void signedIn(m)} />}
      {page === "policy" && me && <PolicyPage onSaved={(policy) => setMe({ ...me, policy })} />}
      {page === "users" && me && <UsersPage me={me} />}
      {page === "audit" && me && <AuditPage mine={false} />}
      {page === "activity" && me && <AuditPage mine />}

      {page === "redact" && (
      <main className="grid">
        <section className="card">
          <div className="card-head">
            <h2>Input</h2>
            <div className="examples">
              {examples.map((ex) => (
                <button key={ex.id} className="chip" onClick={() => setText(ex.text)} type="button">
                  {ex.title}
                </button>
              ))}
            </div>
          </div>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
            maxLength={maxChars}
            placeholder="Paste a synthetic note, or load an example above…"
            spellCheck={false}
            autoComplete="off"
            aria-label="Input text"
          />
          <div className="counter">
            {codePoints.toLocaleString()} / {maxChars.toLocaleString()} characters
          </div>

          {me ? (
            <PolicySummary policy={me.policy} />
          ) : (
          <div className="controls">
            <label className="field">
              <span>System</span>
              <select value={system} onChange={(e) => setSystem(e.target.value)}>
                {meta?.systems.map((s) => (
                  <option key={s.name} value={s.name} disabled={!s.available}>
                    {s.label}
                    {s.available ? "" : " (model not installed)"}
                  </option>
                ))}
              </select>
              {current && <small>{current.description}</small>}
            </label>

            <div className="field">
              <span>Redaction</span>
              <div
                className="segmented"
                role="radiogroup"
                aria-label="Redaction mode"
                onKeyDown={arrowNav(meta?.modes ?? (["label", "mask", "surrogate"] as Mode[]), mode, setMode)}
              >
                {(meta?.modes ?? (["label", "mask", "surrogate"] as Mode[])).map((m) => (
                  <button
                    key={m}
                    type="button"
                    role="radio"
                    aria-checked={mode === m}
                    tabIndex={mode === m ? 0 : -1}
                    className={mode === m ? "on" : ""}
                    onClick={() => setMode(m)}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <small>{MODE_HELP[mode]}</small>
              {mode === "label" && (
                <label className="check">
                  <input type="checkbox" checked={indexed} onChange={(e) => setIndexed(e.target.checked)} />
                  Number repeated values ([PATIENT_1], [PATIENT_2]…)
                </label>
              )}
            </div>
          </div>
          )}

          <div className="actions">
            <button className="primary" onClick={() => void run()} disabled={busy || !text.trim()} type="button">
              {busy ? "Redacting…" : "Redact"}
            </button>
            <button className="ghost" onClick={clearAll} type="button">
              Clear
            </button>
            <span className="hint">Ctrl + Enter</span>
          </div>
          {error && <div className="error" role="alert">{error}</div>}
        </section>

        <section className="card">
          <div className="card-head">
            <h2>Result</h2>
            {result && (
              <div className="tabs" role="tablist" aria-label="Result view" onKeyDown={arrowNav(VIEWS, view, setView)}>
                {VIEWS.map((v) => (
                  <button
                    key={v}
                    id={`tab-${v}`}
                    role="tab"
                    aria-selected={view === v}
                    aria-controls="result-panel"
                    tabIndex={view === v ? 0 : -1}
                    className={view === v ? "on" : ""}
                    onClick={() => setView(v)}
                    type="button"
                  >
                    {v === "highlighted" ? "Detected" : "Redacted"}
                  </button>
                ))}
              </div>
            )}
          </div>

          {loadStatus && <p className="empty" role="status">{loadStatus}</p>}
          {!result && !loadStatus && (
            <p className="empty">
              {IS_STATIC
                ? "Results appear here. The first run downloads the model (~125 MB, once)."
                : "Results appear here. Nothing is sent until you press Redact."}
            </p>
          )}

          {result && (
            <>
              <div className="run-info">
                {meta?.systems.find((s) => s.name === result.system)?.label ?? result.system} ·{" "}
                {result.mode}
                {result.mode === "label" && result.indexed ? " (numbered)" : ""}
              </div>
              {stale && <div className="stale">Input or settings changed — press Redact to update.</div>}
              <p className="sr-only" role="status">
                {result.replacements.length} entities redacted.
              </p>
              <pre className="output" id="result-panel" role="tabpanel" aria-labelledby={`tab-${view}`} tabIndex={0}>
                {(view === "highlighted" ? highlighted : redactedSegs).map((s, i) =>
                  s.label ? (
                    <mark key={i} className={`ent ent-${s.label}`} title={s.label}>
                      <span className="sr-only">[{s.label}: </span>
                      {s.text}
                      <span className="sr-only">]</span>
                    </mark>
                  ) : (
                    <span key={i}>{s.text}</span>
                  ),
                )}
              </pre>
              <div className="result-foot">
                <div className="legend">
                  {LABELS.filter((l) => result.counts[l]).map((l) => (
                    <span key={l} className={`pill ent-${l}`}>
                      {l} <b>{result.counts[l]}</b>
                    </span>
                  ))}
                  {result.replacements.length === 0 && <span className="muted">No entities detected.</span>}
                </div>
                <div className="meta">
                  <span>
                    {result.replacements.length} entities · detect {result.timing_ms.detect.toFixed(0)} ms
                  </span>
                  {view === "redacted" && (
                    <button className="ghost small" onClick={() => void copy()} type="button">
                      {copyMsg ?? "Copy redacted text"}
                    </button>
                  )}
                </div>
              </div>
            </>
          )}
        </section>
      </main>
      )}

      <footer className="foot">
        PrivyMed compares regex rules, Microsoft Presidio, a fine-tuned RoBERTa, a local Qwen LLM and
        a hybrid on a synthetic benchmark. Every reported number is reproducible from the repository.
      </footer>
    </div>
  );
}
