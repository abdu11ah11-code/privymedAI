// Plan 002: the wizard's per-step checks mirror the server's rules (the server stays authoritative).
import { describe, expect, it } from "vitest";
import type { ApplicationIn } from "./api";
import { stepProblems } from "./Apply";

const VALID: ApplicationIn = {
  institution: { name: "Ravi Research Institute", kind: "research", country: "Pakistan", city: "Lahore" },
  contact: { full_name: "Rehana Qazi", job_title: "Research lead", email: "rehana.qazi@example.org", phone: "+92 42 1234567" },
  use: { purpose: "evaluation", description: "Evaluate de-identification on synthetic notes.", expected_users: "1-5" },
  data: { data_kind: "synthetic", no_real_patient_data: true },
  account: { username: "rehana" },
  declarations: { information_accurate: true, research_prototype_understood: true },
};

describe("stepProblems", () => {
  it("accepts a complete application on every step", () => {
    for (let step = 0; step < 6; step++) expect(stepProblems(step, VALID)).toEqual([]);
  });
  it("flags each step's own fields only", () => {
    const bad: ApplicationIn = {
      ...VALID,
      contact: { ...VALID.contact, email: "rehana-at-example", phone: "call me" },
      data: { data_kind: "synthetic", no_real_patient_data: false },
      account: { username: "Not Valid!" },
    };
    expect(stepProblems(0, bad)).toEqual([]);
    expect(stepProblems(1, bad)).toHaveLength(2);
    expect(stepProblems(3, bad)).toHaveLength(1);
    expect(stepProblems(4, bad)).toHaveLength(1);
  });
  it("requires 20-1000 characters of description and both declarations", () => {
    expect(stepProblems(2, { ...VALID, use: { ...VALID.use, description: "too short" } })).toHaveLength(1);
    expect(stepProblems(5, { ...VALID, declarations: { information_accurate: true, research_prototype_understood: false } })).toHaveLength(1);
  });
});
