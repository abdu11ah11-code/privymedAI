// In-session review and correction (plan 004). Pure functions, so they are unit-tested.
// Offsets are code points (like the API); the DOM gives UTF-16 units, converted here.
import { mergeSpans } from "./infer/redact";
import { codePointToUtf16 } from "./offsets";

export const MAX_ADD_CHARS = 200;

export interface Item {
  start: number; // code points
  end: number;
  label: string;
  added: boolean; // added by the reviewer (false: detected by the system)
  removed: boolean; // detected but rejected by the reviewer
}

export interface ReviewSegment {
  text: string;
  start: number; // code point offset of this segment in the original text
  item: number | null; // index into items, null for plain text
}

/** UTF-16 index -> code point index, for offsets read from a DOM selection. */
export function utf16ToCodePoint(text: string, units: number): number {
  return [...text.slice(0, units)].length;
}

/** Detected spans, merged like the redactor merges them, so no highlight can hide another. */
export function fromDetected(spans: { start: number; end: number; label: string }[]): Item[] {
  return mergeSpans(spans).map((s) => ({ start: s.start, end: s.end, label: s.label, added: false, removed: false }));
}

/** Spans to send for redaction: everything not rejected. */
export function kept(items: Item[]): { start: number; end: number; label: string }[] {
  return items.filter((i) => !i.removed).map(({ start, end, label }) => ({ start, end, label }));
}

export function isEdited(items: Item[]): boolean {
  return items.some((i) => i.added || i.removed);
}

/** Split `text` for display; overlapping items are clipped so no character shows twice. */
export function reviewSegments(text: string, items: Item[]): ReviewSegment[] {
  const toUnits = codePointToUtf16(text);
  const order = items.map((_, i) => i).sort((a, b) => items[a].start - items[b].start || items[b].end - items[a].end);
  const out: ReviewSegment[] = [];
  let pos = 0; // code points
  const push = (s: number, e: number, item: number | null) => {
    if (e > s) out.push({ text: text.slice(toUnits(s), toUnits(e)), start: s, item });
  };
  for (const i of order) {
    const s = Math.max(items[i].start, pos);
    if (items[i].end <= s) continue;
    push(pos, s, null);
    push(s, items[i].end, i);
    pos = items[i].end;
  }
  push(pos, [...text].length, null);
  return out;
}

/** Toggle a detected item's rejection; delete an added one. Returns a message if refused. */
export function toggle(items: Item[], index: number): Item[] | string {
  const it = items[index];
  if (it.added) return items.filter((_, i) => i !== index);
  if (it.removed && items.some((x, i) => i !== index && !x.removed && x.start < it.end && it.start < x.end)) {
    return "An added highlight covers this text; delete it first.";
  }
  return items.map((x, i) => (i === index ? { ...x, removed: !x.removed } : x));
}

const WORD = /[\p{L}\p{N}]/u;

/** Keyboard path: add every whole-word occurrence of `value` (exact match, so "Ali" never
 * tags "Alison") that overlaps no kept highlight. */
export function addText(text: string, items: Item[], value: string, label: string): { items: Item[]; added: number } | string {
  const needle = value.trim();
  if (!needle) return "Type the text to add.";
  let next = items;
  let added = 0;
  let found = 0;
  for (let at = text.indexOf(needle); at !== -1; ) {
    const before = text.slice(0, at).match(/.$/su)?.[0] ?? "";
    const after = text.slice(at + needle.length).match(/^./su)?.[0] ?? "";
    const whole = !(WORD.test(before) && WORD.test(needle[0])) && !(WORD.test(after) && WORD.test(needle.at(-1) ?? ""));
    let step = 1; // after a refusal, a later overlapping occurrence may still be free
    if (whole) {
      found++;
      const s = utf16ToCodePoint(text, at);
      const r = addItem(text, next, s, s + [...needle].length, label);
      if (typeof r !== "string") {
        next = r;
        added++;
        step = needle.length;
      }
    }
    at = text.indexOf(needle, at + step);
  }
  if (!found) return "That text does not occur in the note as a whole word (the match is exact, including case).";
  if (!added) return "Every occurrence already overlaps a highlight, or the text is too long or spans lines.";
  return { items: next, added };
}

/** Add a reviewer span over code points [start, end), trimmed. Returns an error message or the new items. */
export function addItem(text: string, items: Item[], start: number, end: number, label: string): Item[] | string {
  const cps = [...text];
  let s = Math.min(start, end);
  let e = Math.max(start, end);
  while (s < e && /\s/.test(cps[s])) s++;
  while (e > s && /\s/.test(cps[e - 1])) e--;
  if (e <= s) return "Select some text first.";
  if (cps.slice(s, e).some((c) => c === "\n" || c === "\r")) return "Select one value at a time (no line breaks).";
  if (e - s > MAX_ADD_CHARS) return `Select at most ${MAX_ADD_CHARS} characters.`;
  if (items.some((i) => !i.removed && i.start < e && s < i.end)) return "That text overlaps an existing highlight; remove it first.";
  // A removed detection under the new span is replaced by it (otherwise it would be hidden).
  const rest = items.filter((i) => !(i.removed && i.start < e && s < i.end));
  return [...rest, { start: s, end: e, label, added: true, removed: false }];
}
