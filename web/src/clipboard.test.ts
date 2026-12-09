import { describe, expect, it } from "vitest";
import { copyText } from "./clipboard";

// Minimal stand-ins for the browser objects copyText touches (the tests run in Node).
function fakeDoc(execResult: boolean | "throw") {
  const calls: { command: string; value: string; attached: boolean }[] = [];
  const attached = new Set<object>();
  let selected = "";
  let focused = 0;
  const doc = {
    activeElement: { focus: () => { focused++; } },
    body: { appendChild: (el: object) => { attached.add(el); return el; } },
    createElement: () => {
      const el = {
        value: "",
        style: {} as Record<string, string>,
        setAttribute: () => {},
        select: () => { selected = el.value; },
        remove: () => { attached.delete(el); },
      };
      return el;
    },
    execCommand: (command: string) => {
      calls.push({ command, value: selected, attached: attached.size === 1 });
      if (execResult === "throw") throw new Error("not allowed");
      return execResult;
    },
  };
  return { doc: doc as unknown as Document, calls, attached, focused: () => focused };
}

const TEXT = "Patient: Mrs. [PATIENT_1]\nEmail: [EMAIL_1]\n";

describe("copyText (release 1.2.1: copy inside the Hugging Face iframe)", () => {
  it("uses the Clipboard API when it works", async () => {
    const written: string[] = [];
    const f = fakeDoc(true);
    const ok = await copyText(TEXT, f.doc, { clipboard: { writeText: async (t: string) => { written.push(t); } } });
    expect(ok).toBe(true);
    expect(written).toEqual([TEXT]);
    expect(f.calls).toEqual([]);
  });

  it("falls back to a hidden textarea when the Clipboard API is blocked", async () => {
    const f = fakeDoc(true);
    const blocked = { clipboard: { writeText: () => Promise.reject(new DOMException("blocked", "NotAllowedError")) } };
    expect(await copyText(TEXT, f.doc, blocked)).toBe(true);
    expect(f.calls).toEqual([{ command: "copy", value: TEXT, attached: true }]);
    expect(f.attached.size).toBe(0); // the textarea is removed again
    expect(f.focused()).toBe(1); // focus goes back to the Copy button
  });

  it("falls back when there is no Clipboard API at all", async () => {
    const f = fakeDoc(true);
    expect(await copyText(TEXT, f.doc, {})).toBe(true);
    expect(f.calls.map((c) => c.value)).toEqual([TEXT]);
  });

  it("reports failure when both methods fail, so the text can be shown instead", async () => {
    for (const result of [false, "throw"] as const) {
      const f = fakeDoc(result);
      expect(await copyText(TEXT, f.doc, {})).toBe(false);
      expect(f.attached.size).toBe(0);
    }
  });
});
