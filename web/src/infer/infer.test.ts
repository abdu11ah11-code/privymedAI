import { describe, expect, it } from "vitest";
import { CLINICAL_CODE, codeFilter, labelsToSpans, mergeWindows, nameFilter, punctMerge, resolveOverlaps, snapToWords } from "./pipeline";
import { trimBoundaries } from "./boundaries";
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

describe("model v1.1 rules (owner's note, launch plan 1.4)", () => {
  const text = 'treated at Mayo Hospital Lahore in 2019. leads V4-V6. "Rubina ji ko subah" (ICD-10 E11.9) ref LAB/24/00917';
  const at = (s: string, label: string, from = 0) => {
    const start = text.indexOf(s, from);
    return { start, end: start + s.length, label, score: 1 };
  };
  const show = (spans: { start: number; end: number; label: string }[]) => spans.map((s) => [text.slice(s.start, s.end), s.label]);
  const run = (spans: ReturnType<typeof at>[]) =>
    codeFilter(text, punctMerge(text, resolveOverlaps(nameFilter(text, spans.map((s) => snapToWords(text, s))))));

  it("snaps a span ending inside a word to the whole word", () => {
    expect(show(run([at("Rubina j", "PATIENT")]))).toEqual([["Rubina ji", "PATIENT"]]);
  });
  it("merges a word split between two labels into the longer span", () => {
    const lah = text.indexOf("Mayo Hospital Lah");
    expect(show(run([at("Mayo Hospital Lah", "HOSPITAL"), at("ore", "ADDRESS", lah)]))).toEqual([["Mayo Hospital Lahore", "HOSPITAL"]]);
  });
  it("drops ECG leads and ICD-10 codes tagged as ID, keeps real IDs", () => {
    expect(show(run([at("V4", "ID"), at("V", "ID", text.indexOf("V4-") + 3), at("ICD-10 E11.9", "ID"), at("LAB/24/00917", "ID")]))).toEqual([
      ["LAB/24/00917", "ID"],
    ]);
  });
  it("matches the Python shapes", () => {
    for (const v of ["E11.9", "ICD10: E11.9", "V4R", "V1 - V3"]) expect(CLINICAL_CODE.test(v)).toBe(true);
    for (const v of ["SCH-2024-118392", "MR-123456", "AB1234567"]) expect(CLINICAL_CODE.test(v)).toBe(false);
  });
});

describe("model v1.2 rule F (same cases as tests/test_model_v12.py)", () => {
  const span = (text: string, part: string, label: string, from = 0) => {
    const start = text.indexOf(part, from);
    return { start, end: start + part.length, label, score: 0.9 };
  };
  const show = (text: string, spans: { start: number; end: number; label: string }[]) => spans.map((s) => [text.slice(s.start, s.end), s.label]);

  it("joins the owner's email split at the last dot", () => {
    const text = "Email: rubina.qureshi68@example.com\n";
    const pieces = [span(text, "rubina.qureshi68@example", "EMAIL"), span(text, "com", "EMAIL", 20)];
    expect(show(text, punctMerge(text, pieces))).toEqual([["rubina.qureshi68@example.com", "EMAIL"]]);
    expect(redactText(text, punctMerge(text, pieces), "label", true).redacted_text).toBe("Email: [EMAIL_1]\n");
  });
  it("joins across each separator", () => {
    const cases: [string, string, string, string, string][] = [
      ["Ref LAB/24/00917 sent", "LAB", "24/00917", "ID", "LAB/24/00917"],
      ["MRN SCH-2024-118392 noted", "SCH-2024", "118392", "ID", "SCH-2024-118392"],
      ["Mail a.b@site.org now", "a.b", "site.org", "EMAIL", "a.b@site.org"],
      ["Seen on 5/11/2024 by", "5/11", "2024", "DATE", "5/11/2024"],
      ["Patient Ali Qureshi-Khan seen", "Ali Qureshi", "Khan", "PATIENT", "Ali Qureshi-Khan"],
    ];
    for (const [text, a, b, label, joined] of cases) {
      const first = span(text, a, label);
      expect(show(text, punctMerge(text, [first, span(text, b, label, first.end)]))).toEqual([[joined, label]]);
    }
  });
  it("does not join across whitespace, other punctuation, different types or no gap", () => {
    const cases: [string, string, string, string, string][] = [
      ["Dr. K. Siddiqui", "K.", "Siddiqui", "STAFF", "STAFF"],
      ["Ali, Sara", "Ali", "Sara", "PATIENT", "PATIENT"],
      ["0300-1234567/ali@x.com", "0300-1234567", "ali@x.com", "PHONE", "EMAIL"],
      ["Kiani", "K", "iani", "STAFF", "STAFF"],
    ];
    for (const [text, a, b, la, lb] of cases) {
      const first = span(text, a, la);
      const pair = [first, span(text, b, lb, first.end)];
      expect(punctMerge(text, pair)).toEqual(pair);
    }
  });
});

describe("rule D never pulls punctuation into a span (same cases as tests/test_model_v11.py)", () => {
  const cases: [string, string, string][] = [
    ["Mrs. Qureshi, aged 56", "Qures", "Qureshi"],
    ["call (0300 5561239) today", "(0300 5561239)", "(0300 5561239)"],
    ["call (0300 5561239) today", "0300 55612", "0300 5561239"],
    ["Seen by Ayesha K. today", "Ayesha K.", "Ayesha K."],
    ["Seen by Ayesha K. today", "Ayesha K", "Ayesha K"],
    ["Her lab ref is LAB/24/00917.", "LAB/24/009", "LAB/24/00917"],
    ["Email rubina.qureshi68@example.com.", "rubina.qureshi68@example.co", "rubina.qureshi68@example.com"],
  ];
  it.each(cases)("%s: %s -> %s", (text, given, expected) => {
    const start = text.indexOf(given);
    const s = snapToWords(text, { start, end: start + given.length, label: "ID" });
    expect(text.slice(s.start, s.end)).toBe(expected);
  });
});
