// The detect -> redact tool, shared by the public demo (/demo) and the workspace
// (Process document). Signed-in users redact under their institute's policy.
import { Download, FileUp, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { MODE_HELP, PolicyBar } from "./Account";
import { ApiError, extractFile, type Example, type Mode, type RedactResponse, type SystemsResponse } from "./api";
import { useAuth } from "./auth";
import { IS_STATIC, getExamples, getSystems, redact, subscribeStatus } from "./backend";
import { copyText } from "./clipboard";
import { segments } from "./offsets";
import { addItem, addText, fromDetected, isEdited, kept, reviewSegments, toggle, utf16ToCodePoint, type Item } from "./review";
import { EntityChips, ENTITY_ORDER } from "./ui";

export const LABELS = ENTITY_ORDER;
const MAX_UPLOAD_BYTES = 200_000;
const MAX_DOCUMENT_BYTES = 2_000_000; // the server's upload limit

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
  const [items, setItems] = useState<Item[]>([]); // plan 004: the reviewer's working spans
  const [applied, setApplied] = useState(""); // kept spans behind the current redacted text
  const [pick, setPick] = useState<{ start: number; end: number } | null>(null);
  const [reviewMsg, setReviewMsgRaw] = useState<{ text: string; ok: boolean; n: number } | null>(null);
  // n changes on every message, so a repeated message is announced again.
  const setReviewMsg = (text: string | null, ok = false) => setReviewMsgRaw((m) => (text ? { text, ok, n: (m?.n ?? 0) + 1 } : null));
  const [addValue, setAddValue] = useState(""); // keyboard path: type the missed text
  const [addLabel, setAddLabel] = useState("PATIENT");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fileNote, setFileNote] = useState<string | null>(null); // what an uploaded file held that was not read
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const [manualCopy, setManualCopy] = useState(false); // both copy methods blocked: show the text
  const manualRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => setManualCopy(false), [result]);
  useEffect(() => {
    if (manualCopy) {
      manualRef.current?.focus();
      manualRef.current?.select();
    }
  }, [manualCopy]);
  const [loadStatus, setLoadStatus] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const detectedRef = useRef<HTMLPreElement>(null);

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
      const detected = fromDetected(r.spans);
      setItems(detected);
      setApplied(JSON.stringify(kept(detected)));
      setPick(null);
      setReviewMsg(null);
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

  const applyCorrections = useCallback(async () => {
    if (!ran || busy) return;
    setBusy(true);
    setError(null);
    try {
      const spans = kept(items);
      const r = await redact({ ...ran, spans });
      if (me && !r.policy_applied) {
        expire("Your session ended. Sign in again to redact under your institute's policy.");
        navigate("/signin");
        return;
      }
      setResult(r);
      const order = (xs: { start: number; end: number; label: string }[]) =>
        JSON.stringify(xs.map(({ start, end, label }) => ({ start, end, label })).sort((x, y) => x.start - y.start || x.end - y.end));
      const back = r.spans.map(({ start, end, label }) => ({ start, end, label }));
      if (order(back) !== order(spans)) {
        // The server merged or dropped spans (e.g. a type the institute policy excludes).
        setItems(fromDetected(back));
        setApplied(JSON.stringify(kept(fromDetected(back))));
        setReviewMsg("Some corrections were changed by the server (merged, or a type your institute's policy excludes).");
      } else setApplied(JSON.stringify(spans));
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
  }, [ran, busy, items, me, expire, navigate]);

  // Text selected in the Detected panel -> code-point range (segments carry data-cp).
  // selectionchange (not mouseup) so touch selection works too. A collapsed selection never
  // clears the pick: pressing a type button collapses it before the click lands.
  const onSelect = useCallback(() => {
    const sel = window.getSelection();
    const pre = detectedRef.current;
    if (!ran || !sel || sel.isCollapsed || sel.rangeCount === 0 || !pre) return;
    if (!pre.contains(sel.anchorNode) || !pre.contains(sel.focusNode)) return;
    // A boundary in screen-reader text inside a highlight snaps to that highlight's edge;
    // one on an element (e.g. the whole panel after a triple-click) snaps to the text's ends.
    const at = (node: Node, off: number, isEnd: boolean): number | null => {
      const host = node instanceof Element ? node : node.parentElement;
      const el = host?.closest<HTMLElement>("[data-cp]");
      if (el && node.nodeType === Node.TEXT_NODE) return Number(el.dataset.cp) + utf16ToCodePoint(node.textContent ?? "", off);
      const inner = host?.closest("mark")?.querySelector<HTMLElement>("[data-cp]");
      if (inner) return Number(inner.dataset.cp) + (isEnd ? [...(inner.textContent ?? "")].length : 0);
      if (host === pre) return isEnd ? [...ran.text].length : 0;
      return null;
    };
    const range = sel.getRangeAt(0);
    const a = at(range.startContainer, range.startOffset, false);
    const b = at(range.endContainer, range.endOffset, true);
    if (a === null || b === null) return;
    setReviewMsg(null);
    setPick({ start: Math.min(a, b), end: Math.max(a, b) });
  }, [ran]);

  useEffect(() => {
    if (!result || stale) return;
    document.addEventListener("selectionchange", onSelect);
    return () => document.removeEventListener("selectionchange", onSelect);
  });

  const addPicked = (label: string) => {
    if (!ran || !pick) return;
    const next = addItem(ran.text, items, pick.start, pick.end, label);
    if (typeof next === "string") setReviewMsg(next);
    else setItems(next);
    setPick(null);
    window.getSelection()?.removeAllRanges();
  };

  const addTyped = (e: React.FormEvent) => {
    e.preventDefault();
    if (!ran) return;
    const label = pickLabels.includes(addLabel) ? addLabel : pickLabels[0];
    const r = addText(ran.text, items, addValue, label);
    if (typeof r === "string") return setReviewMsg(r);
    setItems(r.items);
    setAddValue("");
    setReviewMsg(`Added ${r.added} occurrence${r.added === 1 ? "" : "s"} as ${label}.`, true);
  };

  const undoCorrections = () => setItems((cur) => cur.filter((i) => !i.added).map((i) => ({ ...i, removed: false })));

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    setFileNote(null);
    const kind = /\.(docx|pdf)$/i.exec(file.name)?.[1].toLowerCase() as "docx" | "pdf" | undefined;
    if (kind && me) {
      if (file.size > MAX_DOCUMENT_BYTES) return setError("File too large (limit 2 MB).");
      setBusy(true);
      try {
        const doc = await extractFile(file, kind);
        setText(doc.text);
        const left = [
          doc.pages_without_text ? `${doc.pages_without_text} of ${doc.pages} pages have no text (scans?)` : "",
          doc.images ? `${doc.images} image${doc.images === 1 ? "" : "s"}` : "",
        ].filter(Boolean);
        setFileNote(left.length ? `Not read from this file: ${left.join(", ")}. Check that nothing you need is missing.` : "Text taken from the file. Layout is not kept.");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          expire("Your session expired. Sign in again.");
          navigate("/signin");
          return;
        }
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
      return;
    }
    if (!/\.txt$/i.test(file.name) && file.type !== "text/plain")
      return setError(me ? "Only .txt, .docx and .pdf files are supported." : "Only plain-text (.txt) files are supported.");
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
    if (await copyText(result.redacted_text)) {
      setCopyMsg("Copied");
      setTimeout(() => setCopyMsg(null), 2500);
    } else {
      setManualCopy(true);
    }
  };

  const reviewSegs = useMemo(() => (ran ? reviewSegments(ran.text, items) : []), [ran, items]);
  const redactedSegs = useMemo(
    () => (result ? segments(result.redacted_text, result.replacements.map((r) => ({ start: r.new_start, end: r.new_end, label: r.label }))) : []),
    [result],
  );
  const stale = ran !== null && (ran.text !== text || ran.system !== system || ran.mode !== mode || ran.indexed !== indexed);
  const codePoints = useMemo(() => [...text].length, [text]);
  const maxChars = meta?.max_chars ?? 10000;
  const current = meta?.systems.find((s) => s.name === system);
  const modes = meta?.modes ?? (["label", "mask", "surrogate"] as Mode[]);
  const pending = result !== null && JSON.stringify(kept(items)) !== applied;
  const pickLabels = me ? LABELS.filter((l) => me.policy.labels.includes(l)) : LABELS;
  const removedN = items.filter((i) => i.removed).length;
  const addedN = items.filter((i) => i.added).length;

  return (
    <>
    {me && <PolicyBar policy={me.policy} canEdit={me.user.permissions.includes("manage_policy")} />}
    <div className={result ? "grid has-result" : "grid"}>
      <section className="card" aria-labelledby="input-h">
        <div className="card-head">
          <h2 id="input-h">Input</h2>
        </div>
        {examples.length > 0 && (
          <div className="examples">
            <span className="hint">Load an example:</span>
            {examples.map((ex) => (
              <button key={ex.id} className="chip" onClick={() => setText(ex.text)} type="button">
                {ex.title}
              </button>
            ))}
          </div>
        )}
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
          <button className="btn btn-quiet btn-sm" type="button" disabled={busy} onClick={() => fileRef.current?.click()}>
            <FileUp size={15} aria-hidden /> {me ? "Upload .txt, .docx or .pdf" : "Upload .txt"}
          </button>
          <input ref={fileRef} type="file" accept={me ? ".txt,.docx,.pdf" : ".txt,text/plain"} hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; void upload(f); }} />
          <span className="counter">
            {codePoints.toLocaleString()} / {maxChars.toLocaleString()} characters
          </span>
        </div>

        {fileNote && <p className="hint" role="status">{fileNote}</p>}

        {!me && (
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
          <button className="btn btn-secondary" onClick={() => { setText(""); setFileNote(null); setResult(null); setRan(null); setError(null); setItems([]); setPick(null); }} type="button">
            Clear
          </button>
          <span className="hint"><kbd>Ctrl</kbd> + <kbd>Enter</kbd></span>
        </div>
        {error && <div className="error" role="alert">{error}</div>}
      </section>

      <section className="card" aria-labelledby="result-h">
        <div className="card-head">
          <h2 id="result-h">Result</h2>
        </div>
        {loadStatus && <p className="empty" role="status">{loadStatus}</p>}
        {!result && !loadStatus && (
          <div className="result-empty">
            <ol>
              <li>Paste a synthetic note, load an example or upload a {me ? ".txt, .docx or .pdf" : ".txt"} file.</li>
              <li>Press <strong>Redact</strong>. {IS_STATIC ? "The first run downloads the model (~125 MB, once); text never leaves your browser." : "Nothing is sent until you do."}</li>
              <li>Review what was detected, then copy or download the redacted text.</li>
            </ol>
          </div>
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
            <div className="panes">
              <div className="pane" onKeyDown={(e) => { if (e.key === "Escape") setPick(null); }}>
                <div className="pane-head">
                  <h3 id="detected-h">Detected</h3>
                  <span className="hint">{stale ? "Redact again to review" : "Click a highlight to remove it · select text to add one"}</span>
                </div>
                <div className={reviewMsg?.ok ? "hint" : "stale"} role="status" aria-live="polite">{reviewMsg && <span key={reviewMsg.n}>{reviewMsg.text}</span>}</div>
                <pre className="output" aria-labelledby="detected-h" tabIndex={0} ref={detectedRef}>
                  {reviewSegs.map((s, i) => {
                    if (s.item === null) return <span key={i} data-cp={s.start}>{s.text}</span>;
                    const it = items[s.item];
                    const idx = s.item;
                    const state = it.removed ? "removed" : it.added ? "added" : "detected";
                    const act = () => {
                      if (stale) return;
                      const next = toggle(items, idx);
                      if (typeof next === "string") setReviewMsg(next);
                      else { setItems(next); setReviewMsg(null); }
                    };
                    return (
                      <mark
                        key={i}
                        className={`ent ent-${it.label} rv-${state}`}
                        title={`${it.label} (${state}) — ${it.added ? "click to delete" : it.removed ? "click to restore" : "click to remove"}`}
                        role="button"
                        tabIndex={stale ? -1 : 0}
                        aria-pressed={it.removed}
                        onClick={act}
                        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); act(); } }}
                      >
                        <span className="sr-label">[{it.label}, {state}: </span>
                        <span data-cp={s.start}>{s.text}</span>
                        <span className="sr-label">]</span>
                      </mark>
                    );
                  })}
                </pre>
                {pick && !stale && (
                  <div className="pick" role="group" aria-label="Add the selected text as">
                    <span className="hint">Add as</span>
                    {pickLabels.map((l) => (
                      <button key={l} type="button" className="chip" onClick={() => addPicked(l)}>{l}</button>
                    ))}
                    <button type="button" className="btn btn-quiet btn-sm" onClick={() => setPick(null)}>Cancel</button>
                  </div>
                )}
                <form className="add-text" onSubmit={addTyped}>
                  <label htmlFor="add-text-input" className="hint">Or type missed text</label>
                  <input id="add-text-input" value={addValue} onChange={(e) => setAddValue(e.target.value)} disabled={stale} autoComplete="off" spellCheck={false} />
                  <select aria-label="Type for the typed text" value={addLabel} onChange={(e) => setAddLabel(e.target.value)} disabled={stale}>
                    {pickLabels.map((l) => <option key={l} value={l}>{l}</option>)}
                  </select>
                  <button className="btn btn-secondary btn-sm" type="submit" disabled={stale || !addValue.trim()}>Add</button>
                </form>
                <div className="review-bar">
                  <span className="hint">
                    {removedN || addedN ? `${removedN} removed · ${addedN} added` : "No corrections"}
                    {result.reviewed ? " · redacted with your corrections" : ""}
                  </span>
                  <span className="row" style={{ gap: 8 }}>
                    {isEdited(items) && (
                      <button className="btn btn-quiet btn-sm" type="button" disabled={busy || stale} onClick={undoCorrections}>
                        <RotateCcw size={14} aria-hidden /> Undo corrections
                      </button>
                    )}
                    <button className="btn btn-primary btn-sm" type="button" disabled={!pending || busy || stale} onClick={() => void applyCorrections()}>
                      Apply corrections
                    </button>
                  </span>
                </div>
              </div>
              <div className="pane">
                <div className="pane-head">
                  <h3 id="redacted-h">Redacted</h3>
                  {pending && <span className="stale">Out of date — apply corrections</span>}
                </div>
                <pre className={pending ? "output is-pending" : "output"} aria-labelledby="redacted-h" tabIndex={0}>
                  {redactedSegs.map((s, i) =>
                    s.label ? (
                      <mark key={i} className={`ent ent-${s.label}`} title={s.label}>
                        <span className="sr-label">[{s.label}: </span>
                        {s.text}
                        <span className="sr-label">]</span>
                      </mark>
                    ) : (
                      <span key={i}>{s.text}</span>
                    ),
                  )}
                </pre>
              </div>
            </div>
            <div className="result-foot">
              <div className="legend">
                <EntityChips counts={result.counts} />
                {result.replacements.length === 0 && <span className="muted">No entities detected.</span>}
              </div>
              <div className="meta">
                <span>
                  {result.replacements.length} entities{result.reviewed ? " · reviewed" : ` · ${result.timing_ms.detect.toFixed(0)} ms`}
                </span>
                <button className="btn btn-secondary btn-sm" onClick={() => void copy()} type="button" disabled={pending}>
                  {copyMsg ?? "Copy"}
                </button>
                <button className="btn btn-secondary btn-sm" onClick={download} type="button" disabled={pending}>
                  <Download size={14} aria-hidden /> .txt
                </button>
              </div>
            </div>
            {manualCopy && (
              <div className="copy-fallback">
                <label htmlFor="copy-fallback-text">
                  This page cannot use the clipboard. The redacted text is selected below: press Ctrl+C (⌘C on a Mac) to copy it.
                </label>
                <textarea id="copy-fallback-text" ref={manualRef} readOnly value={result.redacted_text} rows={8} spellCheck={false} />
                <button className="btn btn-quiet btn-sm" type="button" onClick={() => setManualCopy(false)}>Close</button>
              </div>
            )}
          </>
        )}
      </section>
    </div>
    </>
  );
}
