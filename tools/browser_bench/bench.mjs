// Milestone 9 browser-feasibility probe: run an ONNX token classifier on the
// onnxruntime-web WebAssembly backend (the engine browsers use) under Node.
//
// Usage (called by scripts/browser_feasibility.py):
//   node bench.mjs <model.onnx> <inputs.json> <out.json> <threads>
//
// inputs.json: {"warmup": n, "docs": [{"windows": [[ids...], ...]}, ...]}
// Each window runs as a batch of one (no padding), like a single-document web request.
// Writes load time, per-document latency, memory and per-token argmax for parity checks.
// Token ids only: no text is read or written by this script.

import { readFileSync, writeFileSync } from "node:fs";
import * as ort from "onnxruntime-web";

const [, , modelPath, inputsPath, outPath, threadsArg] = process.argv;
const threads = Number(threadsArg ?? "1");
ort.env.wasm.numThreads = threads;

const modelBytes = readFileSync(modelPath);
const t0 = performance.now();
const session = await ort.InferenceSession.create(modelBytes, {
  executionProviders: ["wasm"],
  graphOptimizationLevel: "all",
});
const loadMs = performance.now() - t0;
const rssAfterLoad = process.memoryUsage().rss;

const inputs = JSON.parse(readFileSync(inputsPath, "utf8"));

async function runDoc(doc) {
  const argmax = [];
  for (const ids of doc.windows) {
    const n = ids.length;
    const feeds = {
      input_ids: new ort.Tensor("int64", BigInt64Array.from(ids.map(BigInt)), [1, n]),
      attention_mask: new ort.Tensor("int64", new BigInt64Array(n).fill(1n), [1, n]),
    };
    const { logits } = await session.run(feeds);
    const labels = logits.dims[2];
    const data = logits.data;
    const best = [];
    for (let t = 0; t < n; t++) {
      let k = 0;
      for (let j = 1; j < labels; j++) {
        if (data[t * labels + j] > data[t * labels + k]) k = j;
      }
      best.push(k);
    }
    argmax.push(best);
  }
  return argmax;
}

const docs = inputs.docs;
for (const doc of docs.slice(0, inputs.warmup)) await runDoc(doc);
const times = [];
const argmax = [];
for (const doc of docs.slice(inputs.warmup)) {
  const t = performance.now();
  argmax.push(await runDoc(doc));
  times.push(performance.now() - t);
}
const sorted = [...times].sort((a, b) => a - b);
// Linear interpolation between closest ranks: the same method as numpy.percentile.
const pct = (p) => {
  const x = p * (sorted.length - 1);
  const lo = Math.floor(x);
  const hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (x - lo);
};

writeFileSync(
  outPath,
  JSON.stringify({
    threads,
    load_ms: loadMs,
    latency_ms: { p50: pct(0.5), p95: pct(0.95), mean: times.reduce((a, b) => a + b, 0) / times.length },
    memory_mb: {
      rss_after_load: rssAfterLoad / 1e6,
      rss_after_run: process.memoryUsage().rss / 1e6,
    },
    node: process.versions.node,
    argmax,
  }),
);
