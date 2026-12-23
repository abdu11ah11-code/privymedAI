// Span edges, shared by the model decoder and the rules.
const EDGE_PUNCT = ".,;:=";
const isSpace = (c: string) => /\s/u.test(c);
const count = (s: string, ch: string) => s.split(ch).length - 1;

/** detectors.base.trim_boundaries: whitespace and . , ; : = at the edges; unbalanced parens. */
export function trimBoundaries(text: string, start: number, end: number): [number, number] {
  let changed = true;
  while (changed && end > start) {
    changed = false;
    const span = text.slice(start, end);
    const last = span[span.length - 1];
    const first = span[0];
    if (isSpace(last) || EDGE_PUNCT.includes(last) || (last === ")" && count(span, "(") < count(span, ")"))) {
      end--;
      changed = true;
    } else if (isSpace(first) || EDGE_PUNCT.includes(first) || (first === "(" && count(span, ")") < count(span, "("))) {
      start++;
      changed = true;
    }
  }
  return [start, end];
}
