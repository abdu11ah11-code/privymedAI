// RoBERTa byte-level BPE tokenizer with character offsets (Milestone 11, in-browser demo).
//
// Reproduces what the Python side uses (`tokenizers` with the checkpoint's tokenizer.json:
// ByteLevel pre-tokenizer without prefix space, BPE, RobertaProcessing with trim_offsets)
// and the windowing of `WindowTokenizer` (max_length 512 incl. <s> </s>, stride 64).
// Parity with Python is checked on every dev document by scripts/browser_parity.py.
//
// Offsets here are UTF-16 code-unit indices into the JavaScript string.

export interface TokenizerJson {
  model: { vocab: Record<string, number>; merges: Array<[string, string] | string> };
  added_tokens: Array<{ id: number; content: string }>;
}

export interface Window {
  ids: number[];
  offsets: Array<[number, number]>; // [0, 0] for <s> and </s>
}

// GPT-2 / RoBERTa pre-tokenisation pattern (identical to `tokenizers` ByteLevel use_regex).
const PRETOKENIZE = /'s|'t|'re|'ve|'m|'ll|'d| ?\p{L}+| ?\p{N}+| ?[^\s\p{L}\p{N}]+|\s+(?!\S)|\s+/gu;

function bytesToUnicode(): string[] {
  const bs: number[] = [];
  for (let b = 33; b <= 126; b++) bs.push(b);
  for (let b = 161; b <= 172; b++) bs.push(b);
  for (let b = 174; b <= 255; b++) bs.push(b);
  const cs = [...bs];
  let n = 0;
  for (let b = 0; b < 256; b++) {
    if (!bs.includes(b)) {
      bs.push(b);
      cs.push(256 + n);
      n++;
    }
  }
  const table: string[] = new Array(256);
  bs.forEach((b, i) => (table[b] = String.fromCodePoint(cs[i])));
  return table;
}

export class RobertaTokenizer {
  private readonly vocab: Map<string, number>;
  private readonly ranks: Map<string, number>;
  private readonly byteChar = bytesToUnicode();
  private readonly cache = new Map<string, string[]>();
  private readonly encoder = new TextEncoder();
  readonly bos: number;
  readonly eos: number;

  constructor(json: TokenizerJson) {
    this.vocab = new Map(Object.entries(json.model.vocab));
    this.ranks = new Map();
    json.model.merges.forEach((m, i) => {
      const [a, b] = typeof m === "string" ? m.split(" ") : m;
      this.ranks.set(`${a} ${b}`, i);
    });
    const special = new Map(json.added_tokens.map((t) => [t.content, t.id]));
    this.bos = special.get("<s>") ?? 0;
    this.eos = special.get("</s>") ?? 2;
  }

  private bpe(word: string): string[] {
    const cached = this.cache.get(word);
    if (cached) return cached;
    let parts = [...word];
    while (parts.length > 1) {
      let best = -1;
      let bestRank = Infinity;
      for (let i = 0; i < parts.length - 1; i++) {
        const r = this.ranks.get(`${parts[i]} ${parts[i + 1]}`);
        if (r !== undefined && r < bestRank) {
          bestRank = r;
          best = i;
        }
      }
      if (best < 0) break;
      const a = parts[best];
      const b = parts[best + 1];
      const merged: string[] = [];
      for (let i = 0; i < parts.length; i++) {
        if (i < parts.length - 1 && parts[i] === a && parts[i + 1] === b) {
          merged.push(a + b);
          i++;
        } else merged.push(parts[i]);
      }
      parts = merged;
    }
    this.cache.set(word, parts);
    return parts;
  }

  /** Content tokens (no <s> </s>) with UTF-16 offsets, leading/trailing whitespace trimmed. */
  encode(text: string): { ids: number[]; offsets: Array<[number, number]> } {
    const ids: number[] = [];
    const offsets: Array<[number, number]> = [];
    for (const m of text.matchAll(PRETOKENIZE)) {
      const piece = m[0];
      const base = m.index ?? 0;
      // byte index -> UTF-16 start of the character that byte belongs to
      const byteStart: number[] = [];
      const bytes: number[] = [];
      let unit = 0;
      for (const ch of piece) {
        const enc = this.encoder.encode(ch);
        for (const b of enc) {
          bytes.push(b);
          byteStart.push(unit);
        }
        unit += ch.length;
      }
      const charEndOfByte = (bi: number): number => {
        // UTF-16 end of the character containing byte bi
        const s = byteStart[bi];
        let e = s + 1;
        while (e < piece.length && (piece.charCodeAt(e) & 0xfc00) === 0xdc00) e++;
        return e;
      };
      const mapped = bytes.map((b) => this.byteChar[b]).join("");
      let bi = 0;
      for (const tok of this.bpe(mapped)) {
        const n = [...tok].length; // one mapped char per byte
        const id = this.vocab.get(tok);
        if (id === undefined) throw new Error("token not in vocabulary");
        let s = base + byteStart[bi];
        let e = base + charEndOfByte(bi + n - 1);
        // trim_offsets: whitespace at either edge is not part of the token's span
        while (s < e && /\s/u.test(text[s])) s++;
        while (e > s && /\s/u.test(text[e - 1])) e--;
        ids.push(id);
        offsets.push(e > s ? [s, e] : [e, e]);
        bi += n;
      }
    }
    return { ids, offsets };
  }

  /** Windows of at most maxLength tokens incl. <s> </s>, overlapping by `stride` tokens. */
  windows(text: string, maxLength = 512, stride = 64): Window[] {
    const { ids, offsets } = this.encode(text);
    const size = maxLength - 2;
    const step = size - stride;
    const out: Window[] = [];
    let start = 0;
    while (true) {
      const end = Math.min(start + size, ids.length);
      out.push({
        ids: [this.bos, ...ids.slice(start, end), this.eos],
        offsets: [[0, 0], ...offsets.slice(start, end), [0, 0]],
      });
      if (end >= ids.length) break;
      start += step;
    }
    return out;
  }
}
