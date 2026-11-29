// node web/scripts/tokenizer_parity.ts <tokenizer.json> <expected.json>
// expected.json: [{text, windows: [{ids, offsets}]}] from Python (code-point offsets).
// Prints counts only. Used by scripts/browser_parity.py.
import { readFileSync } from "node:fs";
import { RobertaTokenizer, type TokenizerJson } from "../src/infer/tokenizer.ts";

const [tokPath, expPath] = process.argv.slice(2);
const tok = new RobertaTokenizer(JSON.parse(readFileSync(tokPath, "utf8")) as TokenizerJson);
const docs = JSON.parse(readFileSync(expPath, "utf8")) as Array<{
  text: string;
  windows: Array<{ ids: number[]; offsets: Array<[number, number]> }>;
}>;

const toCp = (text: string, u: number) => [...text.slice(0, u)].length;
const clean = (text: string, [s, e]: [number, number]): [number, number] => {
  if (s === e) return [0, 0];
  while (s < e && /\s/u.test(text[s])) s++;
  while (e > s && /\s/u.test(text[e - 1])) e--;
  return e > s ? [s, e] : [0, 0];
};

let windows = 0, idMismatch = 0, offsetMismatch = 0, windowCountMismatch = 0, tokens = 0;
for (const d of docs) {
  const got = tok.windows(d.text);
  if (got.length !== d.windows.length) windowCountMismatch++;
  for (let w = 0; w < Math.min(got.length, d.windows.length); w++) {
    windows++;
    const g = got[w], e = d.windows[w];
    tokens += e.ids.length;
    if (g.ids.join(",") !== e.ids.join(",")) { idMismatch++; continue; }
    for (let i = 0; i < e.ids.length; i++) {
      const gu = clean(d.text, g.offsets[i]);
      const gc = gu[0] === gu[1] ? [0, 0] : [toCp(d.text, gu[0]), toCp(d.text, gu[1])];
      const ec = e.offsets[i];
      if (gc[0] !== ec[0] || gc[1] !== ec[1]) { offsetMismatch++; break; }
    }
  }
}
console.log(JSON.stringify({ docs: docs.length, windows, tokens, windowCountMismatch, idMismatch, offsetMismatch }));
