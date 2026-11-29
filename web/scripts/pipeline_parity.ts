// node web/scripts/pipeline_parity.ts <model.onnx> <tokenizer.json> <config.json> <texts.json> <out.json>
// Runs the in-browser pipeline (onnxruntime-web, WebAssembly) on each text and writes the
// predicted spans (code points). Used by scripts/browser_parity.py; prints counts only.
import { readFileSync, writeFileSync } from "node:fs";
import * as ort from "onnxruntime-web";
import { BrowserDetector } from "../src/infer/pipeline.ts";

const [modelPath, tokPath, cfgPath, textsPath, outPath] = process.argv.slice(2);
ort.env.wasm.numThreads = 1;
const det = await BrowserDetector.create(ort, {
  model: readFileSync(modelPath),
  tokenizer: JSON.parse(readFileSync(tokPath, "utf8")),
  config: JSON.parse(readFileSync(cfgPath, "utf8")),
});
const texts = JSON.parse(readFileSync(textsPath, "utf8")) as Array<{ doc_id: string; text: string }>;
const out: Record<string, unknown> = {};
const t0 = performance.now();
for (const { doc_id, text } of texts) out[doc_id] = await det.detect(text);
writeFileSync(outPath, JSON.stringify(out));
console.log(JSON.stringify({ docs: texts.length, seconds: Math.round((performance.now() - t0) / 1000) }));
