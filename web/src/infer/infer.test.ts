import { describe, expect, it } from "vitest";
import { labelsToSpans, mergeWindows, nameFilter, trimBoundaries } from "./pipeline";
import { MASK_CHAR, mergeSpans, redactText } from "./redact";

describe("trimBoundaries (port of detectors.base.trim_boundaries)", () => {
  it("strips edge punctuation and unbalanced parentheses only", () => {
    const t = " (042) 35761234, Khan).";
    expect(trimBoundaries(t, 1, 16)).toEqual([1, 15]); // keeps balanced "(042)"
    const k = t.indexOf("Khan");
    expect(trimBoundaries(t, k, t.length)).toEqual([k, k + 4]); // drops ")" and "."
  });
});

describe("decoding", () => {
  const id2label = ["O", "B-PATIENT", "I-PATIENT", "B-STAFF", "I-STAFF"];
  it("keeps the most-centred window prediction and decodes leniently", () => {
    const text = "Pt Sara Ali here";
    const merged = mergeWindows([
      [{ start: 3, end: 7, label: 1, prob: 0.9, edge: 1 }, { start: 8, end: 11, label: 0, prob: 0.9, edge: 0 }],
      [{ start: 8, end: 11, label: 2, prob: 0.8, edge: 3 }],
    ]);
    expect(labelsToSpans(text, merged, id2label)).toEqual([
      { start: 3, end: 11, label: "PATIENT", score: (0.9 + 0.8) / 2 },
    ]);
    // I- with no open span starts one (lenient)
    expect(labelsToSpans(text, [{ start: 8, end: 11, label: 4, prob: 1, edge: 1 }], id2label)[0].label).toBe("STAFF");
  });

  it("rule A drops a standalone letter but keeps initials and in-word fragments", () => {
    const t = "Reply Y to confirm. Seen by B. Brown and K of Kiani.";
    const spans = [
      { start: 6, end: 7, label: "STAFF" },
      { start: t.indexOf("B."), end: t.indexOf("B.") + 1, label: "STAFF" },
      { start: t.indexOf("Brown"), end: t.indexOf("Brown") + 5, label: "STAFF" },
    ];
    expect(nameFilter(t, spans).map((s) => t.slice(s.start, s.end))).toEqual(["B", "Brown"]);
  });
});

describe("redaction (port of redaction.engine, mask/label)", () => {
  it("copies text outside spans unchanged and keeps line breaks in mask", () => {
    const text = "Pt Ali\nKhan seen";
    const r = redactText(text, [{ start: 3, end: 11, label: "PATIENT" }], "mask", false);
    expect(r.redacted_text).toBe(`Pt ${MASK_CHAR.repeat(3)}\n${MASK_CHAR.repeat(4)} seen`);
  });

  it("numbers repeated values consistently and works in code points", () => {
    const text = "\u{1F600} Ali Khan met ALI  KHAN and Sara";
    // code points: emoji is one
    const spans = [
      { start: 2, end: 10, label: "PATIENT" },
      { start: 15, end: 24, label: "PATIENT" },
      { start: 29, end: 33, label: "PATIENT" },
    ];
    const r = redactText(text, spans, "label", true);
    expect(r.redacted_text).toBe("\u{1F600} [PATIENT_1] met [PATIENT_1] and [PATIENT_2]");
    // "😀 " (2 code points) + "[PATIENT_1]" (11) + " met " (5) = 18
    expect(r.replacements[1]).toMatchObject({ start: 15, end: 24, new_start: 18, new_end: 29 });
  });

  it("merges overlapping spans with the longest member's label", () => {
    expect(mergeSpans([{ start: 5, end: 9, label: "ID" }, { start: 5, end: 17, label: "PHONE" }])).toEqual([
      { start: 5, end: 17, label: "PHONE" },
    ]);
  });
});
