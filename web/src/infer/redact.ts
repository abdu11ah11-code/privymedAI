// Browser-side redaction (Milestone 11): port of privymed.redaction.engine for the
// "mask" and "label" modes. Surrogate mode needs the Python entity factory (name pools,
// Faker) and is available in the full (server) app only.
//
// Same guarantees as the Python engine: text outside the (merged) spans is copied
// unchanged; mask keeps every line break and the length in code points; label numbering
// (indexed) is consistent per case- and whitespace-normalised value.
// Input and output offsets are Python code points, like the API.

export type BrowserMode = "mask" | "label";
export const MASK_CHAR = "█";
const LINE_BREAKS = new Set(["\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " "]);

interface InSpan {
  start: number;
  end: number;
  label: string;
}

export interface Replacement {
  start: number;
  end: number;
  new_start: number;
  new_end: number;
  label: string;
  method: string;
}

/** Union of overlapping spans; the longest member's label (ties: earlier start, then name). */
export function mergeSpans(spans: InSpan[]): InSpan[] {
  const ordered = [...spans].sort((a, b) => a.start - b.start || b.end - a.end || a.label.localeCompare(b.label));
  const groups: InSpan[][] = [];
  for (const s of ordered) {
    const g = groups[groups.length - 1];
    if (g && s.start < Math.max(...g.map((m) => m.end))) g.push(s);
    else groups.push([s]);
  }
  return groups.map((g) => {
    const longest = [...g].sort(
      (a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start || a.label.localeCompare(b.label),
    )[0];
    return { start: g[0].start, end: Math.max(...g.map((m) => m.end)), label: longest.label };
  });
}

export function redactText(text: string, spans: InSpan[], mode: BrowserMode, indexed: boolean) {
  const cps = [...text]; // work in code points, like Python
  const merged = mergeSpans(spans);
  const seen = new Map<string, Map<string, number>>();
  const pieces: string[] = [];
  const replacements: Replacement[] = [];
  const counts: Record<string, number> = {};
  let pos = 0;
  let outLen = 0;
  for (const s of merged) {
    const gap = cps.slice(pos, s.start);
    pieces.push(gap.join(""));
    outLen += gap.length;
    const original = cps.slice(s.start, s.end);
    let fresh: string[];
    if (mode === "mask") fresh = original.map((c) => (LINE_BREAKS.has(c) ? c : MASK_CHAR));
    else if (!indexed) fresh = [...`[${s.label}]`];
    else {
      const byLabel = seen.get(s.label) ?? new Map<string, number>();
      seen.set(s.label, byLabel);
      const key = original.join("").toLowerCase().split(/\s+/u).filter(Boolean).join(" ");
      if (!byLabel.has(key)) byLabel.set(key, byLabel.size + 1);
      fresh = [...`[${s.label}_${byLabel.get(key)}]`];
    }
    pieces.push(fresh.join(""));
    replacements.push({ start: s.start, end: s.end, new_start: outLen, new_end: outLen + fresh.length, label: s.label, method: mode });
    outLen += fresh.length;
    counts[s.label] = (counts[s.label] ?? 0) + 1;
    pos = s.end;
  }
  pieces.push(cps.slice(pos).join(""));
  return { redacted_text: pieces.join(""), replacements, counts };
}
