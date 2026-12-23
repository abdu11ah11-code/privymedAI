// In-browser detection pipeline: JavaScript port of the Python path
//   WindowTokenizer -> ONNX model -> softmax -> window merge -> labels_to_spans
//   (+ trim_boundaries) -> hybrid.fusion.fuse(v2=True) with the regex_v2 rules.
// The browser system is model v2.0 with all its rules; only the stored weights differ from
// the server (model.web.onnx, see privymed.onnx.web). Compared with Python on every dev note
// by scripts/browser_parity.py.
//
// Internally offsets are UTF-16; `detect` returns Python code-point offsets, the API's
// convention, so the UI code is shared with the server version.

import type * as Ort from "onnxruntime-web";
import { trimBoundaries } from "./boundaries.ts";
import { regexDetect, type RuleSpan } from "./rules.ts";
import { DebertaTokenizer, type TokenizerJson } from "./tokenizer.ts";

export interface DetectedSpan {
  start: number; // code points
  end: number;
  label: string;
  score: number;
}

const NAMES = new Set(["PATIENT", "STAFF"]);
const MIN_NAME_LETTERS = 2;
const NEIGHBOUR_GAP = 2;
const isLetter = (c: string | undefined) => c !== undefined && /\p{L}/u.test(c);

interface TokenPrediction {
  start: number;
  end: number;
  label: number;
  prob: number;
  edge: number;
}

/** training.inference.merge_windows: per offset keep the most-centred prediction. */
export function mergeWindows(windows: TokenPrediction[][]): TokenPrediction[] {
  const best = new Map<string, TokenPrediction>();
  for (const w of windows) {
    for (const tp of w) {
      const key = `${tp.start}:${tp.end}`;
      const cur = best.get(key);
      if (!cur || tp.edge > cur.edge) best.set(key, tp);
    }
  }
  return [...best.values()].sort((a, b) => a.start - b.start || a.end - b.end);
}

/** training.alignment.labels_to_spans (lenient BIO decoding, mean score, trimmed edges). */
export function labelsToSpans(text: string, tokens: TokenPrediction[], id2label: string[]) {
  const spans: Array<{ start: number; end: number; label: string; score: number }> = [];
  let cur: string | null = null;
  let curStart = 0;
  let curEnd = 0;
  let scores: number[] = [];
  const close = () => {
    if (cur === null) return;
    const score = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : 1;
    const [s, e] = trimBoundaries(text, curStart, curEnd);
    if (e > s) spans.push({ start: s, end: e, label: cur, score: Math.min(1, Math.max(0, score)) });
  };
  for (const t of tokens) {
    const tag = id2label[t.label];
    const [prefix, label] = tag === "O" ? ["O", ""] : [tag.slice(0, 1), tag.slice(2)];
    if (tag === "O") {
      close();
      cur = null;
      scores = [];
    } else if (prefix === "B" || label !== cur) {
      close();
      cur = label;
      curStart = t.start;
      curEnd = t.end;
      scores = [t.prob];
    } else {
      curEnd = t.end;
      scores.push(t.prob);
    }
  }
  close();
  return spans;
}

/** hybrid rule A: drop a PATIENT/STAFF span of < 2 letters that stands alone. */
export function nameFilter<T extends { start: number; end: number; label: string }>(text: string, spans: T[]): T[] {
  return spans.filter((sp) => {
    if (!NAMES.has(sp.label)) return true;
    const letters = [...text.slice(sp.start, sp.end)].filter((c) => isLetter(c)).length;
    if (letters >= MIN_NAME_LETTERS) return true;
    if (isLetter(text[sp.start - 1]) || isLetter(text[sp.end])) return true;
    return spans.some(
      (o) => o !== sp && NAMES.has(o.label) &&
        ((o.start - sp.end >= 0 && o.start - sp.end <= NEIGHBOUR_GAP) || (sp.start - o.end >= 0 && sp.start - o.end <= NEIGHBOUR_GAP)),
    );
  });
}

const WORD_CHAR = /[\p{L}\p{N}]/u;
const isWordChar = (c: string | undefined) => c !== undefined && WORD_CHAR.test(c);

/** Model v1.1 rule D (port of hybrid.fusion.snap_to_words): an edge inside a word moves to the word's edge. */
export function snapToWords<T extends { start: number; end: number }>(text: string, sp: T): T {
  let { start, end } = sp;
  while (start > 0 && isWordChar(text[start - 1]) && isWordChar(text[start])) start--;
  while (end < text.length && isWordChar(text[end - 1]) && isWordChar(text[end])) end++;
  return start === sp.start && end === sp.end ? sp : { ...sp, start, end };
}

/** Same rule as hybrid.fusion: overlapping spans keep the longer one (then the earlier). */
export function resolveOverlaps<T extends { start: number; end: number }>(spans: T[]): T[] {
  const kept: T[] = [];
  for (const s of [...spans].sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start)) {
    if (!kept.some((k) => s.start < k.end && k.start < s.end)) kept.push(s);
  }
  return kept.sort((a, b) => a.start - b.start);
}

/** Model v1.1 rule E (port of hybrid.fusion.CLINICAL_CODE): ICD-10 codes and ECG leads are not IDs. */
export const CLINICAL_CODE = /^(?:(?:ICD-?10:?\s*)?[A-Z][0-9]{2}(?:\.[0-9]{1,4})?|V[1-9]R?(?:\s*-\s*V[1-9]R?)?)$/;

export function codeFilter<T extends { start: number; end: number; label: string }>(text: string, spans: T[]): T[] {
  return spans.filter((s) => !(s.label === "ID" && CLINICAL_CODE.test(text.slice(s.start, s.end))));
}

/** Model v1.2 rule F (port of hybrid.fusion.merge_punct_split): join same-type neighbours
 * separated only by ". - / @" (no whitespace), e.g. an email split at its last ".". */
export const MERGE_PUNCT = /^[.\-/@]+$/;

export function punctMerge<T extends { start: number; end: number; label: string; score: number }>(
  text: string,
  spans: T[],
): T[] {
  const out: T[] = [];
  for (const s of [...spans].sort((a, b) => a.start - b.start)) {
    const prev = out[out.length - 1];
    if (prev && prev.label === s.label && MERGE_PUNCT.test(text.slice(prev.end, s.start))) {
      out[out.length - 1] = { ...prev, end: s.end, score: Math.min(prev.score, s.score) };
    } else {
      out.push(s);
    }
  }
  return out;
}

// Types whose rules win over the model's edges (rule B) or label (rule G), and are added when
// the model found nothing there (rule C): hybrid.fusion.STRUCTURED_V2.
const STRUCTURED = new Set(["EMAIL", "PHONE", "CNIC", "ID", "DATE", "GOV_ID", "FINANCIAL", "VEHICLE", "WEB", "DEVICE_ID", "AGE"]);
const OFF_BY_DEFAULT = new Set(["AGE", "OCCUPATION", "EMPLOYER"]);
const RELABEL_COVER = 0.8;

type Scored = { start: number; end: number; label: string; score: number };

/** Rule G (port of hybrid.fusion._relabel). */
function relabel(m: Scored, regex: RuleSpan[]): Scored {
  for (const r of regex) {
    if (!STRUCTURED.has(r.label) || r.label === m.label) continue;
    if (Math.min(r.end, m.end) - Math.max(r.start, m.start) < RELABEL_COVER * (m.end - m.start)) continue;
    if (OFF_BY_DEFAULT.has(r.label) && !OFF_BY_DEFAULT.has(m.label)) continue;
    return { ...r, score: m.score };
  }
  return m;
}

/** Rule H (port of hybrid.fusion._split_group): "Christian / Shia" is two GROUP values. */
function splitGroup(text: string, m: Scored): Scored[] {
  if (m.label !== "GROUP") return [m];
  const parts: Scored[] = [];
  let pos = m.start;
  for (const sep of text.slice(m.start, m.end).matchAll(/[ \t]*\/[ \t]*/g)) {
    const at = m.start + sep.index;
    if (at > pos) parts.push({ ...m, start: pos, end: at });
    pos = at + sep[0].length;
  }
  if (pos < m.end) parts.push({ ...m, start: pos });
  return parts.length ? parts : [m];
}

/** Port of hybrid.fusion.fuse(v2=True): rules D, G, H, A, B, C, overlaps, F, E in that order. */
export function fuse(text: string, model: Scored[], regex: RuleSpan[]): Scored[] {
  const spans = model.map((m) => relabel(snapToWords(text, m), regex)).flatMap((m) => splitGroup(text, m));
  const out = nameFilter(text, spans).map((m) => {
    if (!STRUCTURED.has(m.label)) return m;
    const around = regex.filter((r) => r.label === m.label && r.start <= m.start && r.end >= m.end);
    return around.length ? { ...around[0], score: m.score } : m; // rule spans never overlap: at most one
  });
  const added = regex.filter((r) => STRUCTURED.has(r.label) && !out.some((o) => r.start < o.end && o.start < r.end));
  return codeFilter(text, punctMerge(text, resolveOverlaps([...out, ...added.map((r) => ({ ...r, score: 1 }))])));
}

export interface ModelFiles {
  model: ArrayBuffer | Uint8Array;
  tokenizer: TokenizerJson;
  config: { id2label: Record<string, string> };
}

export class BrowserDetector {
  private readonly tokenizer: DebertaTokenizer;
  private readonly id2label: string[];
  private readonly ort: typeof Ort;
  private readonly session: Ort.InferenceSession;

  // Plain fields (no parameter properties): Node runs these files with type stripping only.
  private constructor(ort: typeof Ort, session: Ort.InferenceSession, files: ModelFiles) {
    this.ort = ort;
    this.session = session;
    this.tokenizer = new DebertaTokenizer(files.tokenizer);
    const n = Object.keys(files.config.id2label).length;
    this.id2label = Array.from({ length: n }, (_, i) => files.config.id2label[String(i)]);
  }

  static async create(ort: typeof Ort, files: ModelFiles): Promise<BrowserDetector> {
    const bytes = files.model instanceof Uint8Array ? files.model : new Uint8Array(files.model);
    const session = await ort.InferenceSession.create(bytes, { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
    return new BrowserDetector(ort, session, files);
  }

  /** Spans with Python code-point offsets. */
  async detect(text: string): Promise<DetectedSpan[]> {
    const perWindow: TokenPrediction[][] = [];
    for (const w of this.tokenizer.windows(text)) {
      const n = w.ids.length;
      const feeds = {
        input_ids: new this.ort.Tensor("int64", BigInt64Array.from(w.ids.map(BigInt)), [1, n]),
        attention_mask: new this.ort.Tensor("int64", new BigInt64Array(n).fill(1n), [1, n]),
      };
      const out = await this.session.run(feeds);
      const logits = out.logits.data as Float32Array;
      const labels = out.logits.dims[2];
      const preds: TokenPrediction[] = [];
      for (let t = 0; t < n; t++) {
        const [s, e] = w.offsets[t];
        if (s === e) continue;
        let k = 0;
        let max = -Infinity;
        for (let j = 0; j < labels; j++) {
          const v = logits[t * labels + j];
          if (v > max) {
            max = v;
            k = j;
          }
        }
        let sum = 0;
        for (let j = 0; j < labels; j++) sum += Math.exp(logits[t * labels + j] - max);
        preds.push({ start: s, end: e, label: k, prob: 1 / sum, edge: Math.min(t, n - 1 - t) });
      }
      perWindow.push(preds);
    }
    const spans = fuse(text, labelsToSpans(text, mergeWindows(perWindow), this.id2label), regexDetect(text));
    const toCp = (u: number) => [...text.slice(0, u)].length;
    return spans.map((s) => ({ start: toCp(s.start), end: toCp(s.end), label: s.label, score: s.score }));
  }
}
