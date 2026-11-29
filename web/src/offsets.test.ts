import { describe, expect, it } from "vitest";
import { codePointToUtf16, segments } from "./offsets";

describe("codePointToUtf16", () => {
  it("is the identity for BMP-only text", () => {
    const f = codePointToUtf16("Dr. Ali");
    expect([0, 3, 7].map(f)).toEqual([0, 3, 7]);
  });

  it("shifts offsets after astral characters", () => {
    // Python: "Hi 😀 Sara".index("Sara") == 5; in UTF-16 it is 6.
    const text = "Hi \u{1F600} Sara";
    const f = codePointToUtf16(text);
    expect(f(5)).toBe(6);
    expect(text.slice(f(5), f(9))).toBe("Sara");
  });

  it("rejects offsets outside the text", () => {
    const f = codePointToUtf16("abc");
    expect(() => f(4)).toThrow(RangeError);
    expect(() => f(-1)).toThrow(RangeError);
  });
});

describe("segments", () => {
  it("reassembles the original text exactly", () => {
    const text = "Pt \u{1F600} Ayesha Khan, call 0300-1234567.";
    const segs = segments(text, [
      { start: 5, end: 16, label: "PATIENT" },
      { start: 23, end: 35, label: "PHONE" },
    ]);
    expect(segs.map((s) => s.text).join("")).toBe(text);
    expect(segs.filter((s) => s.label).map((s) => s.text)).toEqual(["Ayesha Khan", "0300-1234567"]);
  });

  it("clips overlaps and keeps order", () => {
    const segs = segments("abcdefgh", [
      { start: 4, end: 8, label: "B" },
      { start: 0, end: 6, label: "A" },
    ]);
    expect(segs).toEqual([
      { text: "abcdef", label: "A" },
      { text: "gh", label: "B" },
    ]);
  });

  it("handles no ranges and empty text", () => {
    expect(segments("plain", [])).toEqual([{ text: "plain", label: null }]);
    expect(segments("", [])).toEqual([]);
  });
});
