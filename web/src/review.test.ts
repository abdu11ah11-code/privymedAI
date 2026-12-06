import { describe, expect, it } from "vitest";
import { addItem, addText, fromDetected, isEdited, kept, reviewSegments, toggle, utf16ToCodePoint } from "./review";

const TEXT = "Pt 😀 Ali Khan seen 01/02/2024\nby Dr. Sana.";
const ali = TEXT.indexOf("Ali"); // UTF-16
const aliCp = utf16ToCodePoint(TEXT, ali);

describe("review", () => {
  it("converts UTF-16 to code points past an emoji", () => {
    expect(ali).toBe(6);
    expect(aliCp).toBe(5);
  });

  it("segments keep code point starts and clip overlaps", () => {
    const items = fromDetected([
      { start: aliCp, end: aliCp + 8, label: "PATIENT" },
      { start: aliCp + 4, end: aliCp + 8, label: "STAFF" },
    ]);
    const segs = reviewSegments(TEXT, items);
    expect(segs.map((s) => s.text).join("")).toBe(TEXT);
    expect(segs.find((s) => s.item === 0)).toMatchObject({ text: "Ali Khan", start: aliCp });
    expect(segs.some((s) => s.item === 1)).toBe(false);
  });

  it("removes and restores a detected item; deletes an added one", () => {
    let items = fromDetected([{ start: aliCp, end: aliCp + 8, label: "PATIENT" }]);
    items = toggle(items, 0) as typeof items;
    expect(kept(items)).toEqual([]);
    expect(isEdited(items)).toBe(true);
    items = toggle(items, 0) as typeof items;
    expect(isEdited(items)).toBe(false);
    const added = addItem(TEXT, items, 0, 2, "ID");
    expect(Array.isArray(added) && toggle(added, 1)).toEqual(items);
  });

  it("merges overlapping detections and replaces a removed one under an addition", () => {
    const merged = fromDetected([
      { start: aliCp, end: aliCp + 8, label: "PATIENT" },
      { start: aliCp + 4, end: aliCp + 8, label: "STAFF" },
    ]);
    expect(merged).toHaveLength(1);
    const removed = toggle(merged, 0) as typeof merged;
    const re = addItem(TEXT, removed, aliCp, aliCp + 8, "STAFF");
    expect(Array.isArray(re) && kept(re)).toEqual([{ start: aliCp, end: aliCp + 8, label: "STAFF" }]);
    const part = addItem(TEXT, removed, aliCp, aliCp + 3, "STAFF") as typeof merged;
    expect(part).toHaveLength(1);
  });

  it("adds every free occurrence of typed text (keyboard path)", () => {
    const text = "Dr. Sana saw Sana at Sana Clinic.";
    const items = addItem(text, [], 21, 32, "HOSPITAL") as ReturnType<typeof fromDetected>;
    const r = addText(text, items, " Sana ", "STAFF");
    expect(typeof r !== "string" && r.added).toBe(2);
    expect(addText(text, items, "Bilal", "STAFF")).toMatch(/does not occur/);
    expect(addText(text, items, "Sana Clinic", "STAFF")).toMatch(/already overlaps/);
    expect(addText("Alison met Ali.", [], "Ali", "PATIENT")).toMatchObject({ added: 1 });
    expect(addText("Alison", [], "Ali", "PATIENT")).toMatch(/whole word/);
  });

  it("trims additions and refuses bad selections", () => {
    const items = fromDetected([{ start: aliCp, end: aliCp + 8, label: "PATIENT" }]);
    const d = utf16ToCodePoint(TEXT, TEXT.indexOf("01/02"));
    const ok = addItem(TEXT, items, d - 1, d + 11, "DATE");
    expect(Array.isArray(ok) && kept(ok)[1]).toEqual({ start: d, end: d + 10, label: "DATE" });
    expect(addItem(TEXT, items, aliCp + 1, aliCp + 3, "STAFF")).toMatch(/overlaps/);
    expect(addItem(TEXT, items, d, utf16ToCodePoint(TEXT, TEXT.indexOf("Dr.")), "DATE")).toMatch(/line breaks/);
    expect(addItem(TEXT, items, 2, 3, "ID")).toMatch(/Select some text/);
    expect(addItem("x".repeat(300), [], 0, 250, "ID")).toMatch(/at most 200/);
  });
});
