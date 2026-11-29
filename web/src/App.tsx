import { useCallback, useEffect, useMemo, useState } from "react";
import {
  type Example,
  type Mode,
  type RedactResponse,
  type SystemsResponse,
  getExamples,
  getSystems,
  redact,
} from "./api";
import { segments } from "./offsets";

const LABELS = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];
const MODE_HELP: Record<Mode, string> = {
  label: "Replace each entity with its type, e.g. [PATIENT].",
  mask: "Replace every character with █ — keeps layout and length.",
  surrogate: "Replace with realistic fake values, consistent within the note.",
};

type View = "highlighted" | "redacted";

export default function App() {
  const [meta, setMeta] = useState<SystemsResponse | null>(null);
  const [examples, setExamples] = useState<Example[]>([]);
  const [text, setText] = useState("");
  const [system, setSystem] = useState("hybrid");
  const [mode, setMode] = useState<Mode>("label");
  const [indexed, setIndexed] = useState(true);
  const [result, setResult] = useState<RedactResponse | null>(null);
  const [resultText, setResultText] = useState(""); // the text the result belongs to
  const [view, setView] = useState<View>("highlighted");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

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
      const r = await redact({ text, system, mode, indexed });
      setResult(r);
      setResultText(text);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [text, system, mode, indexed, busy]);

  const onKey = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") void run();
  };

  const clearAll = () => {
    setText("");
    setResult(null);
    setResultText("");
    setError(null);
  };

  const copy = async () => {
    if (!result) return;
    await navigator.clipboard.writeText(result.redacted_text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const highlighted = useMemo(
    () => (result ? segments(resultText, result.spans) : []),
    [result, resultText],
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
  const stale = result !== null && resultText !== text;
  const maxChars = meta?.max_chars ?? 20000;
  const current = meta?.systems.find((s) => s.name === system);

  return (
    <div className="page">
      <header className="top">
        <div>
          <h1>PrivyMed</h1>
          <p className="tagline">Find and redact personal information in clinical-style text.</p>
        </div>
        <a className="source" href="https://github.com/abdu11ah11-code/privymedAI" target="_blank" rel="noreferrer">
          Source &amp; evaluation ↗
        </a>
      </header>

      <div className="disclaimer" role="note">
        <strong>Synthetic data only.</strong>{" "}
        {meta?.disclaimer ??
          "Research prototype. Do not enter real patient data. Not a certified de-identification tool."}{" "}
        Text is processed in memory for this request and not stored or logged.
      </div>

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
            {text.length.toLocaleString()} / {maxChars.toLocaleString()} characters
          </div>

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
              <div className="segmented" role="radiogroup" aria-label="Redaction mode">
                {(meta?.modes ?? (["label", "mask", "surrogate"] as Mode[])).map((m) => (
                  <button
                    key={m}
                    type="button"
                    role="radio"
                    aria-checked={mode === m}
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
              <div className="tabs" role="tablist">
                {(["highlighted", "redacted"] as View[]).map((v) => (
                  <button
                    key={v}
                    role="tab"
                    aria-selected={view === v}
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

          {!result && <p className="empty">Results appear here. Nothing is sent until you press Redact.</p>}

          {result && (
            <>
              {stale && <div className="stale">The input changed — press Redact to update.</div>}
              <pre className="output" aria-live="polite">
                {(view === "highlighted" ? highlighted : redactedSegs).map((s, i) =>
                  s.label ? (
                    <mark key={i} className={`ent ent-${s.label}`} title={s.label}>
                      {s.text}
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
                  {result.spans.length === 0 && <span className="muted">No entities detected.</span>}
                </div>
                <div className="meta">
                  <span>
                    {result.spans.length} entities · detect {result.timing_ms.detect.toFixed(0)} ms
                  </span>
                  {view === "redacted" && (
                    <button className="ghost small" onClick={() => void copy()} type="button">
                      {copied ? "Copied" : "Copy redacted text"}
                    </button>
                  )}
                </div>
              </div>
            </>
          )}
        </section>
      </main>

      <footer className="foot">
        PrivyMed compares regex rules, Microsoft Presidio, a fine-tuned RoBERTa, a local Qwen LLM and
        a hybrid on a synthetic benchmark. Every reported number is reproducible from the repository.
      </footer>
    </div>
  );
}
