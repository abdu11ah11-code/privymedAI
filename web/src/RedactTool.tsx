// The detect -> redact tool, shared by the public demo (/demo) and the workspace
// (Process document). Signed-in users redact under their institute's policy.
import { Download, FileUp } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { PolicySummary } from "./Account";
import { ApiError, type Example, type Mode, type RedactResponse, type SystemsResponse } from "./api";
import { useAuth } from "./auth";
import { IS_STATIC, getExamples, getSystems, redact, subscribeStatus } from "./backend";
import { segments } from "./offsets";

export const LABELS = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];
const MODE_HELP: Record<Mode, string> = {
  label: "Replace each entity with its type, e.g. [PATIENT].",
  mask: "Replace every character with █ — keeps layout and length.",
  surrogate: "Replace with realistic fake values, consistent within the note.",
};
const MAX_UPLOAD_BYTES = 200_000;

type View = "highlighted" | "redacted";
const VIEWS: View[] = ["highlighted", "redacted"];

interface RunKey {
  text: string;
  system: string;
  mode: Mode;
  indexed: boolean;
}

function arrowNav<T>(items: T[], current: T, select: (v: T) => void) {
  return (e: React.KeyboardEvent) => {
    const i = items.indexOf(current);
    if (e.key === "ArrowRight" || e.key === "ArrowDown") select(items[(i + 1) % items.length]);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") select(items[(i - 1 + items.length) % items.length]);
    else return;
    e.preventDefault();
  };
}

export default function RedactTool() {
  const { me, expire } = useAuth();
  const navigate = useNavigate();
  const [meta, setMeta] = useState<SystemsResponse | null>(null);
  const [examples, setExamples] = useState<Example[]>([]);
  const [text, setText] = useState("");
  const [system, setSystem] = useState("hybrid");
  const [mode, setMode] = useState<Mode>("label");
  const [indexed, setIndexed] = useState(true);
  const [result, setResult] = useState<RedactResponse | null>(null);
  const [ran, setRan] = useState<RunKey | null>(null);
  const [view, setView] = useState<View>("highlighted");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const [loadStatus, setLoadStatus] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => subscribeStatus(setLoadStatus), []);
  useEffect(() => {
    Promise.all([getSystems(), getExamples()])
      .then(([m, ex]) => {
        setMeta(m);
        setExamples(ex);
        const preferred = m.systems.find((s) => s.name === m.default && s.available);
        setSystem((preferred ?? m.systems.find((s) => s.available) ?? m.systems[0]).name);
      })
      .catch((e: Error) => setError(`Could not reach the service: ${e.message}`));
  }, []);

  const run = useCallback(async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const key = { text, system, mode, indexed };
      const r = await redact(key);
      if (me && !r.policy_applied) {
        expire("Your session ended. Sign in again to redact under your institute's policy.");
        navigate("/signin");
        return;
      }
      setResult(r);
      setRan(key);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && me) {
        expire("Your session expired. Sign in again.");
        navigate("/signin");
        return;
      }
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [text, system, mode, indexed, busy, me, expire, navigate]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    if (!/\.txt$/i.test(file.name) && file.type !== "text/plain") return setError("Only plain-text (.txt) files are supported.");
    if (file.size > MAX_UPLOAD_BYTES) return setError("File too large (limit 200 KB of text).");
    const content = await file.text();
    const limit = meta?.max_chars ?? 10000;
    if ([...content].length > limit) return setError(`The file has more than ${limit.toLocaleString()} characters.`);
    setText(content);
  };

  const download = () => {
    if (!result) return;
    const blob = new Blob([result.redacted_text], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "redacted.txt";
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const copy = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.redacted_text);
      setCopyMsg("Copied");
    } catch {
      setCopyMsg("Copy failed — select and copy manually");
    }
    setTimeout(() => setCopyMsg(null), 2500);
  };

  const highlighted = useMemo(() => (result && ran ? segments(ran.text, result.spans) : []), [result, ran]);
  const redactedSegs = useMemo(
    () => (result ? segments(result.redacted_text, result.replacements.map((r) => ({ start: r.new_start, end: r.new_end, label: r.label }))) : []),
    [result],
  );
  const stale = ran !== null && (ran.text !== text || ran.system !== system || ran.mode !== mode || ran.indexed !== indexed);
  const codePoints = useMemo(() => [...text].length, [text]);
  const maxChars = meta?.max_chars ?? 10000;
  const current = meta?.systems.find((s) => s.name === system);
  const modes = meta?.modes ?? (["label", "mask", "surrogate"] as Mode[]);

  return (
    <div className="grid">
      <section className="card" aria-labelledby="input-h">
        <div className="card-head">
          <h2 id="input-h">Input</h2>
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
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") void run();
          }}
          maxLength={maxChars}
          placeholder="Paste a synthetic note, load an example, or upload a .txt file…"
          spellCheck={false}
          autoComplete="off"
          aria-label="Input text"
        />
        <div className="row" style={{ justifyContent: "space-between", marginTop: 4 }}>
          <button className="btn btn-quiet btn-sm" type="button" onClick={() => fileRef.current?.click()}>
            <FileUp size={15} aria-hidden /> Upload .txt
          </button>
          <input ref={fileRef} type="file" accept=".txt,text/plain" hidden onChange={(e) => void upload(e.target.files?.[0])} />
          <span className="counter">
            {codePoints.toLocaleString()} / {maxChars.toLocaleString()} characters
          </span>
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
              <div className="segmented" role="radiogroup" aria-label="Redaction mode" onKeyDown={arrowNav(modes, mode, setMode)}>
                {modes.map((m) => (
                  <button key={m} type="button" role="radio" aria-checked={mode === m} tabIndex={mode === m ? 0 : -1} className={mode === m ? "on" : ""} onClick={() => setMode(m)}>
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
          <button className="btn btn-primary" onClick={() => void run()} disabled={busy || !text.trim()} type="button">
            {busy ? "Redacting…" : "Redact"}
          </button>
          <button className="btn btn-secondary" onClick={() => { setText(""); setResult(null); setRan(null); setError(null); }} type="button">
            Clear
          </button>
          <span className="hint">Ctrl + Enter</span>
        </div>
        {error && <div className="error" role="alert">{error}</div>}
      </section>

      <section className="card" aria-labelledby="result-h">
        <div className="card-head">
          <h2 id="result-h">Result</h2>
          {result && (
            <div className="tabs" role="tablist" aria-label="Result view" onKeyDown={arrowNav(VIEWS, view, setView)}>
              {VIEWS.map((v) => (
                <button key={v} id={`tab-${v}`} role="tab" aria-selected={view === v} aria-controls="result-panel" tabIndex={view === v ? 0 : -1} className={view === v ? "on" : ""} onClick={() => setView(v)} type="button">
                  {v === "highlighted" ? "Detected" : "Redacted"}
                </button>
              ))}
            </div>
          )}
        </div>
        {loadStatus && <p className="empty" role="status">{loadStatus}</p>}
        {!result && !loadStatus && (
          <p className="empty">
            {IS_STATIC ? "Results appear here. The first run downloads the model (~125 MB, once)." : "Results appear here. Nothing is sent until you press Redact."}
          </p>
        )}
        {result && (
          <>
            <div className="run-info">
              {meta?.systems.find((s) => s.name === result.system)?.label ?? result.system} · {result.mode}
              {result.mode === "label" && result.indexed ? " (numbered)" : ""}
              {result.policy_applied ? " · institute policy applied" : ""}
            </div>
            {stale && <div className="stale">Input or settings changed — press Redact to update.</div>}
            <p className="sr-only" role="status">{result.replacements.length} entities redacted.</p>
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
                  {result.replacements.length} entities · {result.timing_ms.detect.toFixed(0)} ms
                </span>
                {view === "redacted" && (
                  <>
                    <button className="btn btn-secondary btn-sm" onClick={() => void copy()} type="button">
                      {copyMsg ?? "Copy"}
                    </button>
                    <button className="btn btn-secondary btn-sm" onClick={download} type="button">
                      <Download size={14} aria-hidden /> .txt
                    </button>
                  </>
                )}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
