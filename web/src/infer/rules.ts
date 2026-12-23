// The v2 regex rules in the browser: port of detectors.regex.RegexDetector with the rules of
// detectors/regex_v2.py. The patterns come from rules_v2.json, generated from the Python file
// by scripts/export_browser_rules.py. Offsets are UTF-16.
import { trimBoundaries } from "./boundaries.ts";
import data from "./rules_v2.json" with { type: "json" };

export interface RuleSpan {
  start: number;
  end: number;
  label: string;
}

const PRIORITY = data.priority as Record<string, number>;
const RULES = data.rules.map((r) => ({ label: r.label, group: r.group, re: new RegExp(r.pattern, "dgu") }));

/** Rule spans without overlaps: higher priority first, then longer, then earlier. */
export function regexDetect(text: string): RuleSpan[] {
  const found: RuleSpan[] = [];
  for (const { label, group, re } of RULES) {
    for (const m of text.matchAll(re)) {
      const [start, end] = trimBoundaries(text, ...m.indices![group]!);
      if (end > start) found.push({ start, end, label });
    }
  }
  found.sort((a, b) => PRIORITY[b.label] - PRIORITY[a.label] || b.end - b.start - (a.end - a.start) || a.start - b.start);
  const kept: RuleSpan[] = [];
  for (const c of found) if (!kept.some((k) => c.start < k.end && k.start < c.end)) kept.push(c);
  return kept.sort((a, b) => a.start - b.start || a.end - b.end);
}
