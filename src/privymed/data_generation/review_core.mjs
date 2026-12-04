// Pure logic of the test-OOD review UI (Milestone 2b). No DOM: tested with `node --test`
// (tests/js/review_core.test.mjs). Offsets inside the UI are UTF-16 code units; the server
// uses Python code points, converted at the edges.

export const LABELS = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];

export function cpToU16(text, cp) {
  let u = 0;
  let c = 0;
  for (const ch of text) {
    if (c === cp) return u;
    u += ch.length;
    c++;
  }
  return u;
}

export function u16ToCp(text, u) {
  return [...text.slice(0, u)].length;
}

/** Trim whitespace and trailing , ; : and full stops — but keep the full stop of an initial
 *  ("Ayesha K."), the annotation-guide rule. Mirrors ood_review._trim. */
export function trimRange(text, a, b) {
  while (a < b && /\s/.test(text[a])) a++;
  while (b > a) {
    const c = text[b - 1];
    if (/\s/.test(c) || ",;:".includes(c)) b--;
    else if (c === "." && !(b - a >= 2 && /[A-Z]/.test(text[b - 2]) && (b - a === 2 || !/[A-Za-z]/.test(text[b - 3])))) b--;
    else break;
  }
  return [a, b];
}

// Mirrors ood_review.MAX_SPAN_CHARS / span_problem (a test keeps them equal). A triple-click
// selects the whole note; such a selection must be refused, not labelled.
export const MAX_SPAN_CHARS = 100;

export function selectionProblem(text, a, b) {
  if (b - a > MAX_SPAN_CHARS) return `Selection too long (${b - a} characters; one value is at most ${MAX_SPAN_CHARS}). Drag or double-click over a single value — don't triple-click.`;
  if (text.slice(a, b).includes("\n")) return "Selection crosses a line break — select one value at a time.";
  return null;
}

const overlaps = (a, b) => a.start < b.end && b.start < a.end;

/**
 * Split [0, length) at every span / open-flag boundary. Each segment lists the span covering
 * it (spans never overlap each other) and every open flag covering it (flags may overlap
 * spans and each other), so nothing is ever hidden.
 */
export function buildSegments(length, spans, openFlags) {
  const cuts = new Set([0, length]);
  for (const x of [...spans, ...openFlags]) {
    cuts.add(x.start);
    cuts.add(x.end);
  }
  const points = [...cuts].filter((p) => p >= 0 && p <= length).sort((p, q) => p - q);
  const out = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i];
    const b = points[i + 1];
    if (b <= a) continue;
    const span = spans.findIndex((s) => s.start <= a && b <= s.end);
    const flags = openFlags.filter((f) => f.start <= a && b <= f.end).map((f) => f.id);
    out.push({ a, b, span: span >= 0 ? span : null, flags });
  }
  return out;
}

/** Accepting a flag: it replaces every span it overlaps (a boundary correction or a fresh
 *  addition). Returns the new span list. */
export function acceptFlag(spans, flag, label) {
  return [...spans.filter((s) => !overlaps(s, flag)), { start: flag.start, end: flag.end, label }];
}

/**
 * The reviewer labels a selected range. Refused if it overlaps an existing span. Open flags
 * overlapping the new span are resolved: "accepted" if identical (range and label),
 * otherwise "dismissed" (the reviewer's own span supersedes them).
 */
export function addRange(spans, openFlags, decisions, start, end, label) {
  const span = { start, end, label };
  if (spans.some((s) => overlaps(s, span))) return { error: "Overlaps an existing span — remove or relabel that one first." };
  const newDecisions = { ...decisions };
  for (const f of openFlags) {
    if (overlaps(f, span)) newDecisions[f.id] = f.start === start && f.end === end && f.label === label ? "accepted" : "dismissed";
  }
  return { spans: [...spans, span], decisions: newDecisions };
}

export const openFlags = (flags, decisions) => flags.filter((f) => !decisions[f.id]);
