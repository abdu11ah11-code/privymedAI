import { describe, expect, it } from "vitest";
import { chipSplit } from "./chips";

const ORDER = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];

describe("chipSplit (idea R17)", () => {
  it("orders by count, ties in schema order, and drops zero counts", () => {
    const counts = { PATIENT: 1, STAFF: 1, DATE: 3, PHONE: 0, HOSPITAL: 2 };
    expect(chipSplit(counts, ORDER)).toEqual({ shown: ["DATE", "HOSPITAL", "PATIENT", "STAFF"], hidden: [] });
  });

  it("hides the types after max", () => {
    const counts = { PATIENT: 1, STAFF: 1, DATE: 3, PHONE: 1, CNIC: 1, ID: 1, HOSPITAL: 1 };
    expect(chipSplit(counts, ORDER, 4)).toEqual({
      shown: ["DATE", "PATIENT", "STAFF", "PHONE"],
      hidden: ["CNIC", "ID", "HOSPITAL"],
    });
  });

  it("never hides a single type behind '+1 more'", () => {
    const counts = { PATIENT: 1, STAFF: 1, DATE: 1, PHONE: 1, EMAIL: 1 };
    expect(chipSplit(counts, ORDER, 4)).toEqual({ shown: ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL"], hidden: [] });
  });

  it("shows every type when max is not given", () => {
    const counts = Object.fromEntries(ORDER.map((l) => [l, 2]));
    expect(chipSplit(counts, ORDER).shown).toEqual(ORDER);
  });
});
