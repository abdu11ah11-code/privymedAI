// The API reports offsets as Python str indices (Unicode code points). JavaScript strings
// are indexed in UTF-16 code units, where characters outside the Basic Multilingual Plane
// (e.g. emoji) take two units. Every offset is converted before slicing (CLAUDE.md:
// "The frontend converts to UTF-16").

export interface Range {
  start: number; // code points (API)
  end: number;
  label: string;
}

/** Returns f(codePointIndex) -> UTF-16 index for `text` (valid for 0..length in code points). */
export function codePointToUtf16(text: string): (cp: number) => number {
  const table: number[] = [0];
  let units = 0;
  for (const ch of text) {
    units += ch.length; // 1 or 2 UTF-16 units per code point
    table.push(units);
  }
  return (cp: number) => {
    if (!Number.isInteger(cp) || cp < 0 || cp >= table.length) {
      throw new RangeError(`code point offset ${cp} outside text`);
    }
    return table[cp];
  };
}

export interface Segment {
  text: string;
  label: string | null; // null = plain text
}

/**
 * Split `text` into plain and labelled segments. Ranges are code-point offsets; they are
 * sorted, and any overlap with an earlier range is clipped so no character is shown twice.
 */
export function segments(text: string, ranges: Range[]): Segment[] {
  const toUnits = codePointToUtf16(text);
  const sorted = [...ranges].sort((a, b) => a.start - b.start || b.end - a.end);
  const out: Segment[] = [];
  let pos = 0; // UTF-16
  for (const r of sorted) {
    const start = Math.max(toUnits(r.start), pos);
    const end = toUnits(r.end);
    if (end <= start) continue;
    if (start > pos) out.push({ text: text.slice(pos, start), label: null });
    out.push({ text: text.slice(start, end), label: r.label });
    pos = end;
  }
  if (pos < text.length) out.push({ text: text.slice(pos), label: null });
  return out;
}
