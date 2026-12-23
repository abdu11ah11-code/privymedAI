// node web/scripts/fuse_parity.ts <cases.json> <out.json>
// cases: [{text, model: [{start, end, label, score}]}] with UTF-16 offsets. Runs the rules and
// the fusion without the model. Used by tests/test_browser_rules.py.
import { readFileSync, writeFileSync } from "node:fs";
import { fuse } from "../src/infer/pipeline.ts";
import { regexDetect } from "../src/infer/rules.ts";

const [inPath, outPath] = process.argv.slice(2);
const cases = JSON.parse(readFileSync(inPath, "utf8")) as Array<{ text: string; model: Parameters<typeof fuse>[1] }>;
writeFileSync(outPath, JSON.stringify(cases.map((c) => {
  const regex = regexDetect(c.text);
  return { regex, fused: fuse(c.text, c.model, regex) };
})));
