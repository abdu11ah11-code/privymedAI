// DeBERTa-v3 tokenizer with character offsets, for model v2.0 in the browser.
//
// Reproduces what the Python side uses (`tokenizers` with the checkpoint's tokenizer.json:
// whitespace clean-up, NFC, Metaspace, Unigram) and the windowing of `WindowTokenizer`
// (max_length 512 incl. [CLS] [SEP], stride 64). Parity with Python is checked on every dev
// note by scripts/browser_parity.py.
//
// Offsets here are UTF-16 code-unit indices into the JavaScript string, without the
// whitespace around a token (training.alignment.clean_offsets).

export interface TokenizerJson {
  model: { type: string; unk_id: number; vocab: Array<[string, number]> };
  added_tokens: Array<{ id: number; content: string; normalized: boolean }>;
}

export interface Window {
  ids: number[];
  offsets: Array<[number, number]>; // [0, 0] for [CLS], [SEP] and whitespace-only tokens
}

const SPACE = "\u2581"; // "▁", how SentencePiece writes a space
const UNK_PENALTY = 10; // `tokenizers` Unigram: an unknown character costs min_score - 10

/** One piece of a word: vocabulary id and its UTF-16 range inside the word. */
type Piece = [id: number, start: number, end: number];

export class DebertaTokenizer {
  private readonly vocab = new Map<string, { id: number; score: number }>();
  private readonly maxLength: number;
  private readonly unkId: number;
  private readonly unkScore: number;
  private readonly added: Map<string, number>;
  private readonly addedRe: RegExp; // looked for in the text as written
  private readonly normalizedRe: RegExp; // looked for after normalisation
  private readonly cache = new Map<string, Piece[]>();
  private readonly cls: number;
  private readonly sep: number;

  constructor(json: TokenizerJson) {
    if (json.model.type !== "Unigram") throw new Error(`unsupported tokenizer: ${json.model.type}`);
    let maxLength = 0;
    let minScore = Infinity;
    json.model.vocab.forEach(([token, score], id) => {
      this.vocab.set(token, { id, score });
      maxLength = Math.max(maxLength, token.length);
      minScore = Math.min(minScore, score);
    });
    this.maxLength = maxLength;
    this.unkId = json.model.unk_id;
    this.unkScore = minScore - UNK_PENALTY;
    this.added = new Map(json.added_tokens.map((t) => [t.content, t.id]));
    const anyOf = (normalized: boolean) =>
      new RegExp(json.added_tokens.filter((t) => t.normalized === normalized).map((t) => t.content.replace(/[[\]]/g, "\\$&")).join("|") || "(?!)", "g");
    this.addedRe = anyOf(false);
    this.normalizedRe = anyOf(true);
    this.cls = this.added.get("[CLS]")!;
    this.sep = this.added.get("[SEP]")!;
  }

  /** Best segmentation of one word (Viterbi); neighbouring unknown characters become one token. */
  private segment(word: string): Piece[] {
    const cached = this.cache.get(word);
    if (cached) return cached;
    const best: Array<{ score: number; from: number; id: number } | undefined> = new Array(word.length + 1);
    best[0] = { score: 0, from: 0, id: -1 };
    for (let at = 0; at < word.length; ) {
      const char = word.codePointAt(at)! > 0xffff ? 2 : 1;
      const here = best[at]!.score;
      const offer = (end: number, id: number, score: number) => {
        const current = best[end];
        if (!current || score > current.score) best[end] = { score, from: at, id };
      };
      let single = false;
      for (let end = at + char; end <= Math.min(word.length, at + this.maxLength); end++) {
        const entry = this.vocab.get(word.slice(at, end));
        if (!entry) continue;
        offer(end, entry.id, here + entry.score);
        if (end === at + char) single = true;
      }
      if (!single) offer(at + char, this.unkId, here + this.unkScore);
      at += char;
    }
    const pieces: Piece[] = [];
    for (let end = word.length; end > 0; ) {
      const { from, id } = best[end]!;
      if (id === this.unkId && pieces[0]?.[0] === this.unkId) pieces[0][1] = from;
      else pieces.unshift([id, from, end]);
      end = from;
    }
    this.cache.set(word, pieces);
    return pieces;
  }

  /** Content tokens (no [CLS] [SEP]). */
  encode(text: string): { ids: number[]; offsets: Array<[number, number]> } {
    const ids: number[] = [];
    const offsets: Array<[number, number]> = [];
    const push = (id: number, start: number, end: number) => {
      while (start < end && /\s/u.test(text[start])) start++;
      while (end > start && /\s/u.test(text[end - 1])) end--;
      ids.push(id);
      offsets.push(end > start ? [start, end] : [0, 0]);
    };
    let pos = 0;
    for (const m of text.matchAll(this.addedRe)) {
      this.encodePart(text, pos, m.index, push);
      push(this.added.get(m[0])!, m.index, m.index + m[0].length);
      pos = m.index + m[0].length;
    }
    this.encodePart(text, pos, text.length, push);
    return { ids, offsets };
  }

  private encodePart(text: string, from: number, to: number, push: (id: number, start: number, end: number) => void) {
    // Normalise, keeping for every output unit the range of the original it stands for.
    let out = "";
    const starts: number[] = [];
    const ends: number[] = [];
    const add = (s: string, start: number, end: number) => {
      for (let i = 0; i < s.length; i++) {
        starts.push(start);
        ends.push(end);
      }
      out += s;
    };
    const part = text.slice(from, to);
    for (const m of part.matchAll(/(\p{White_Space}{2,}|[\n\r\t])|\P{M}\p{M}*|\p{M}+/gu)) {
      const start = from + m.index;
      if (m[1] !== undefined) add(" ", start, start + m[0].length);
      else {
        const nfc = m[0].normalize("NFC");
        if (nfc === m[0]) {
          let at = start;
          for (const ch of m[0]) {
            add(ch, at, at + ch.length);
            at += ch.length;
          }
        } else add(nfc, start, start + (m[0].codePointAt(0)! > 0xffff ? 2 : 1)); // a composed letter maps to its base letter, as in Python
      }
    }
    out = out.replace(/\p{White_Space}+$/u, "").replaceAll(" ", SPACE);
    let pos = 0;
    const words = (end: number) => {
      const piece = out.slice(pos, end);
      if (!piece) return;
      const shift = piece.startsWith(SPACE) ? 0 : 1; // Metaspace puts a space before the first word
      for (const w of ((shift ? SPACE : "") + piece).matchAll(/\u2581[^\u2581]*/gu)) {
        for (const [id, a, b] of this.segment(w[0])) {
          const last = pos + w.index + b - shift - 1;
          if (last < pos) push(id, 0, 0);
          else push(id, starts[Math.max(pos, pos + w.index + a - shift)], ends[last]);
        }
      }
    };
    for (const m of out.matchAll(this.normalizedRe)) {
      words(m.index);
      pos = m.index + m[0].length;
      push(this.added.get(m[0])!, starts[m.index], ends[pos - 1]);
    }
    words(out.length);
  }

  /** Windows of at most maxLength tokens incl. [CLS] [SEP], overlapping by `stride` tokens. */
  windows(text: string, maxLength = 512, stride = 64): Window[] {
    const { ids, offsets } = this.encode(text);
    const size = maxLength - 2;
    const step = size - stride;
    const out: Window[] = [];
    let start = 0;
    while (true) {
      const end = Math.min(start + size, ids.length);
      out.push({
        ids: [this.cls, ...ids.slice(start, end), this.sep],
        offsets: [[0, 0], ...offsets.slice(start, end), [0, 0]],
      });
      if (end >= ids.length) break;
      start += step;
    }
    return out;
  }
}
