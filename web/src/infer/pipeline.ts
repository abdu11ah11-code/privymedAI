// In-browser detection pipeline (Milestone 11): JavaScript port of the Python path
//   WindowTokenizer -> ONNX model -> softmax -> window merge -> labels_to_spans
//   (+ trim_boundaries) -> hybrid rule A (standalone single-letter names).
// Regex rules B and C are not ported (they need the whole regex detector); the browser
// system is therefore "RoBERTa int8 + rule A", evaluated on dev in Python as
// hybrid(backend=onnx-int8, regex_snap=0, regex_add=0) and compared with this port by
// scripts/browser_parity.py.
//
// The model runs one window per call (int8 dynamic quantisation is batch-dependent).
// Internally offsets are UTF-16; `detect` returns Python code-point offsets, the API's
// convention, so the UI code is shared with the server version.

import type * as Ort from "onnxruntime-web";
import { RobertaTokenizer, type TokenizerJson } from "./tokenizer.ts";

export interface DetectedSpan {
  start: number; // code points
  end: number;
  label: string;
  score: number;
}

const NAMES = new Set(["PATIENT", "STAFF"]);
const MIN_NAME_LETTERS = 2;
const NEIGHBOUR_GAP = 2;
const EDGE_PUNCT = ".,;:=";
const isLetter = (c: string | undefined) => c !== undefined && /\p{L}/u.test(c);
const isSpace = (c: string) => /\s/u.test(c);
const count = (s: string, ch: string) => s.split(ch).length - 1;

/** detectors.base.trim_boundaries: whitespace and . , ; : = at the edges; unbalanced parens. */
export function trimBoundaries(text: string, start: number, end: number): [number, number] {
  let changed = true;
  while (changed && end > start) {
    changed = false;
    const span = text.slice(start, end);
    const last = span[span.length - 1];
    const first = span[0];
    if (isSpace(last) || EDGE_PUNCT.includes(last) || (last === ")" && count(span, "(") < count(span, ")"))) {
      end--;
      changed = true;
    } else if (isSpace(first) || EDGE_PUNCT.includes(first) || (first === "(" && count(span, ")") < count(span, "("))) {
      start++;
      changed = true;
    }
  }
  return [start, end];
}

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

export interface ModelFiles {
  model: ArrayBuffer | Uint8Array;
  tokenizer: TokenizerJson;
  config: { id2label: Record<string, string> };
}

export class BrowserDetector {
  private readonly tokenizer: RobertaTokenizer;
  private readonly id2label: string[];
  private readonly ort: typeof Ort;
  private readonly session: Ort.InferenceSession;

  // Plain fields (no parameter properties): Node runs these files with type stripping only.
  private constructor(ort: typeof Ort, session: Ort.InferenceSession, files: ModelFiles) {
    this.ort = ort;
    this.session = session;
    this.tokenizer = new RobertaTokenizer(files.tokenizer);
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
    // Rule D, rule A, overlap resolution, rule F (v1.2), rule E (same order as hybrid.fusion.fuse).
    const decoded = labelsToSpans(text, mergeWindows(perWindow), this.id2label).map((s) => snapToWords(text, s));
    const spans = codeFilter(text, punctMerge(text, resolveOverlaps(nameFilter(text, decoded))));
    const toCp = (u: number) => [...text.slice(0, u)].length;
    return spans.map((s) => ({ start: toCp(s.start), end: toCp(s.end), label: s.label, score: s.score }));
  }
}
