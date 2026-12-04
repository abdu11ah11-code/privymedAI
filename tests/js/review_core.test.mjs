// node --test tests/js  (run from pytest by tests/test_ood.py)
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  MAX_SPAN_CHARS,
  acceptFlag,
  addRange,
  buildSegments,
  cpToU16,
  openFlags,
  selectionProblem,
  trimRange,
  u16ToCp,
} from "../../src/privymed/data_generation/review_core.mjs";

test("offsets round-trip with astral characters", () => {
  const t = "Hi \u{1F600} Sara";
  assert.equal(cpToU16(t, 5), 6);
  assert.equal(u16ToCp(t, 6), 5);
  assert.equal(t.slice(cpToU16(t, 5), cpToU16(t, 9)), "Sara");
});

test("trim keeps the full stop of an initial only", () => {
  const t = "Seen by Ayesha K. today. Then Imran Malik.";
  const a = t.indexOf("Ayesha");
  assert.deepEqual(trimRange(t, a, a + "Ayesha K. ".length), [a, a + "Ayesha K.".length]);
  const b = t.indexOf("Imran");
  assert.deepEqual(trimRange(t, b, t.length), [b, t.length - 1]);
  assert.deepEqual(trimRange(" A. ", 0, 4), [1, 3]);
});

test("segments show overlapping flags and never hide anything", () => {
  const spans = [{ start: 3, end: 8, label: "PATIENT" }];
  const flags = [{ id: "f1", start: 0, end: 5, label: "PATIENT" }, { id: "f2", start: 6, end: 12, label: "DATE" }];
  const segs = buildSegments(12, spans, flags);
  assert.deepEqual(segs.map((s) => [s.a, s.b]), [[0, 3], [3, 5], [5, 6], [6, 8], [8, 12]]);
  assert.deepEqual(segs[1], { a: 3, b: 5, span: 0, flags: ["f1"] });
  assert.deepEqual(segs[3].flags, ["f2"]);
  const covered = new Set(segs.flatMap((s) => s.flags));
  assert.deepEqual([...covered].sort(), ["f1", "f2"]);
});

test("accepting a boundary flag replaces the overlapped span", () => {
  const spans = [{ start: 3, end: 13, label: "DATE" }, { start: 20, end: 25, label: "PHONE" }];
  const out = acceptFlag(spans, { start: 0, end: 13 }, "DATE");
  assert.deepEqual(out, [{ start: 20, end: 25, label: "PHONE" }, { start: 0, end: 13, label: "DATE" }]);
});

test("labelling over an open flag resolves it instead of locking the note (review I4)", () => {
  const flags = [{ id: "a", start: 0, end: 5, label: "STAFF" }, { id: "b", start: 0, end: 11, label: "STAFF" }];
  const r = addRange([], flags, {}, 0, 11, "STAFF");
  assert.deepEqual(r.decisions, { a: "dismissed", b: "accepted" });
  assert.equal(openFlags(flags, r.decisions).length, 0);
  const refused = addRange(r.spans, [], {}, 5, 7, "DATE");
  assert.ok(refused.error);
});

test("selections over a whole passage or a line break are refused (triple-click bug)", () => {
  const t = "Name: Ayesha Khan\nDOB: 3rd of January, 2024 " + "x".repeat(120);
  assert.equal(selectionProblem(t, 6, 17), null);
  assert.match(selectionProblem(t, 6, 30), /line break/);
  assert.match(selectionProblem(t, 0, t.length), /too long/);
  assert.equal(selectionProblem("a".repeat(MAX_SPAN_CHARS), 0, MAX_SPAN_CHARS), null);
  assert.match(selectionProblem("a".repeat(MAX_SPAN_CHARS + 1), 0, MAX_SPAN_CHARS + 1), /too long/);
});
