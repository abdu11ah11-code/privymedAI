// Static (in-browser) backend for the Hugging Face static Space (Milestone 11).
// Implements the same functions as ../api.ts, but everything runs in the visitor's browser:
// the model (v2.0 with int8 stored weights, ~144 MB) is downloaded once from the public model repo and kept in
// the browser's Cache Storage; text never leaves the device.

import type { Example, RedactBody, RedactResponse, SystemsResponse } from "../api";
import { BrowserDetector, type ModelFiles } from "../infer/pipeline";
import { redactText } from "../infer/redact";
import { MODEL_VERSION, RELEASE } from "../version";
import examplesJson from "./examples.json";

const MODEL_BASE =
  import.meta.env.VITE_MODEL_BASE ??
  "https://huggingface.co/faceabdu11aahh/privymed-openmed-v2-onnx/resolve/main";
const MODEL_FILE = "model.web.onnx";
const CACHE = "privymed-model-v2.0";
const OLD_CACHES = ["privymed-model-v1"]; // model v1.2, ~125 MB
const MAX_CHARS = 10_000;

export const DISCLAIMER =
  "Research prototype for SYNTHETIC clinical-style text. Do not enter real patient data. " +
  "Not a certified de-identification tool; no regulatory compliance is claimed.";

type Listener = (status: string | null) => void;
const listeners = new Set<Listener>();
export function subscribeStatus(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
const status = (s: string | null) => listeners.forEach((fn) => fn(s));

async function fetchCached(name: string, onProgress?: (done: number, total: number) => void): Promise<ArrayBuffer> {
  const url = `${MODEL_BASE}/${name}`;
  const cache = "caches" in globalThis ? await caches.open(CACHE) : null;
  const hit = cache ? await cache.match(url) : undefined;
  if (hit) return hit.arrayBuffer();
  const res = await fetch(url);
  if (!res.ok || !res.body) throw new Error(`could not download ${name} (${res.status})`);
  const total = Number(res.headers.get("content-length") ?? 0);
  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let done = 0;
  for (;;) {
    const { value, done: end } = await reader.read();
    if (end) break;
    chunks.push(value);
    done += value.length;
    onProgress?.(done, total);
  }
  const buf = new Uint8Array(done);
  let off = 0;
  for (const c of chunks) {
    buf.set(c, off);
    off += c.length;
  }
  if (cache) await cache.put(url, new Response(buf.slice()));
  return buf.buffer;
}

let detector: Promise<BrowserDetector> | null = null;

function loadDetector(): Promise<BrowserDetector> {
  detector ??= (async () => {
    const ort = await import("onnxruntime-web/wasm");
    // The WebAssembly runtime is bundled by Vite next to the page (self-hosted, no CDN).
    ort.env.wasm.numThreads = 1; // static hosting is not cross-origin isolated
    ort.env.wasm.proxy = false;
    status("Loading tokenizer…");
    const dec = new TextDecoder();
    const tokenizer = JSON.parse(dec.decode(await fetchCached("tokenizer.json")));
    const config = JSON.parse(dec.decode(await fetchCached("config.json")));
    if ("caches" in globalThis) await Promise.all(OLD_CACHES.map((name) => caches.delete(name)));
    const model = await fetchCached(MODEL_FILE, (d, t) =>
      status(t ? `Downloading model ${Math.round((100 * d) / t)}% (${(t / 1e6).toFixed(0)} MB, once)` : `Downloading model ${(d / 1e6).toFixed(0)} MB…`),
    );
    status("Starting the model…");
    const files: ModelFiles = { model, tokenizer, config };
    const det = await BrowserDetector.create(ort, files);
    status(null);
    return det;
  })().catch((e) => {
    detector = null;
    status(null);
    throw e;
  });
  return detector;
}

export async function getSystems(): Promise<SystemsResponse> {
  return {
    release: RELEASE,
    model_version: MODEL_VERSION,
    default: "browser",
    systems: [
      {
        name: "browser",
        label: "Hybrid v2.0 (OpenMed PII + rules, 19 types, in your browser)",
        description:
          "Runs entirely in this browser tab: nothing is sent anywhere. Model v2.0 with compressed " +
          "weights, synthetic development notes only (E-024): strict F1 0.974; 468 of 163,495 " +
          "identifier characters missed, against 439 for the server version.",
        available: true,
      },
    ],
    modes: ["label", "mask"],
    max_chars: MAX_CHARS,
    disclaimer: DISCLAIMER,
  };
}

export async function getExamples(): Promise<Example[]> {
  return examplesJson as Example[];
}

export async function redact(body: RedactBody): Promise<RedactResponse> {
  if ([...body.text].length > MAX_CHARS) throw new Error(`text longer than ${MAX_CHARS} characters`);
  if (body.mode === "surrogate") throw new Error("Surrogate mode is available in the full app only.");
  const t0 = performance.now();
  // Plan 004: reviewed spans skip the model (no download needed to apply corrections).
  const spans = body.spans ? body.spans.map((s) => ({ ...s, score: 1 })) : await (await loadDetector()).detect(body.text);
  const t1 = performance.now();
  const r = redactText(body.text, spans, body.mode, body.indexed);
  const t2 = performance.now();
  return {
    system: "browser",
    mode: body.mode,
    indexed: body.indexed,
    spans: spans.map((s) => ({ ...s, score: Math.round(s.score * 1e4) / 1e4 })),
    redacted_text: r.redacted_text,
    replacements: r.replacements,
    counts: r.counts,
    timing_ms: { detect: Math.round(t1 - t0), redact: Math.round(t2 - t1) },
    reviewed: body.spans !== undefined,
    model_version: MODEL_VERSION,
  };
}
