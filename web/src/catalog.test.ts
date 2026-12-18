// Plan 003 Part B: catalog filters and the invariants of the committed catalog.json.
import { describe, expect, it } from "vitest";
import { activeFilters, CATALOG, EMPTY_QUERY, type Family, filterFamilies, parseQuery, toParams } from "./catalog";

const fam = (id: string, split: string, doc_type: string | null, spans: Record<string, number>, documents = 10): Family => ({
  id, dataset: `v1-${split}`, split, doc_type, entity_free: doc_type === "non_phi", documents, in_bundles: 0, spans_by_type: spans, example: null,
});
const FAMS = [
  fam("ref_letter", "train", "referral", { PATIENT: 2, PHONE: 1 }, 30),
  fam("appt_sms", "dev", "appointment", { DATE: 1, PHONE: 1 }, 50),
  fam("edu_leaflet", "train", "non_phi", {}, 5),
  fam("lab_sms", "train", "lab_report", { ID: 3 }, 40),
];
const ids = (q: Partial<typeof EMPTY_QUERY>) => filterFamilies(FAMS, { ...EMPTY_QUERY, ...q }).map((f) => f.id);

describe("filterFamilies", () => {
  it("returns every family sorted by name without filters", () => {
    expect(ids({})).toEqual(["appt_sms", "edu_leaflet", "lab_sms", "ref_letter"]);
  });
  it("searches id, document type and entity types, every word must match", () => {
    expect(ids({ q: "referral" })).toEqual(["ref_letter"]);
    expect(ids({ q: "sms" })).toEqual(["appt_sms", "lab_sms"]);
    expect(ids({ q: "sms phone" })).toEqual(["appt_sms"]);
    expect(ids({ q: "  REFERRAL  " })).toEqual(["ref_letter"]);
  });
  it("filters by document type, entity type, entity-free and split", () => {
    expect(ids({ type: "lab_report" })).toEqual(["lab_sms"]);
    expect(ids({ entity: "PHONE" })).toEqual(["appt_sms", "ref_letter"]);
    expect(ids({ entity: "none" })).toEqual(["edu_leaflet"]);
    expect(ids({ split: "dev" })).toEqual(["appt_sms"]);
  });
  it("combines filters", () => {
    expect(ids({ entity: "PHONE", split: "train" })).toEqual(["ref_letter"]);
    expect(ids({ entity: "PHONE", type: "lab_report" })).toEqual([]);
  });
  it("sorts by document count, ties by name", () => {
    expect(ids({ sort: "documents" })).toEqual(["appt_sms", "lab_sms", "ref_letter", "edu_leaflet"]);
  });
});

describe("URL state", () => {
  it("round-trips a query and keeps defaults out of the URL", () => {
    const query = { q: "sms", type: "", entity: "PHONE", split: "dev", sort: "documents" as const };
    expect(parseQuery(toParams(query))).toEqual(query);
    expect(toParams(EMPTY_QUERY).toString()).toBe("");
  });
  it("ignores filter values the page cannot show (e.g. a sealed split)", () => {
    expect(parseQuery(new URLSearchParams("split=test_id&type=zzz&entity=x"))).toEqual(EMPTY_QUERY);
    expect(parseQuery(new URLSearchParams("entity=none&split=dev"))).toMatchObject({ entity: "none", split: "dev" });
  });
  it("ignores an unknown sort value", () => {
    expect(parseQuery(new URLSearchParams("sort=evil")).sort).toBe("name");
  });
  it("lists active filters for the chips", () => {
    expect(activeFilters({ ...EMPTY_QUERY, entity: "none", split: "train" }).map((f) => f.key)).toEqual(["entity", "split"]);
    expect(activeFilters(EMPTY_QUERY)).toEqual([]);
  });
});

describe("committed catalog.json", () => {
  const open = CATALOG.datasets.filter((d) => d.access === "open");
  const sealed = CATALOG.datasets.filter((d) => d.access !== "open");

  it("has open train and dev sets and sealed test sets", () => {
    // v1 and v2 (PKLI upgrade): each has an open train and dev set; every test set is sealed
    expect([...new Set(open.map((d) => d.split))].sort()).toEqual(["dev", "train"]);
    expect(open.every((d) => d.split === "train" || d.split === "dev")).toBe(true);
    expect(sealed.length).toBeGreaterThan(0);
  });
  it("lists families only from open sets", () => {
    const openIds = new Set(open.map((d) => d.id));
    for (const f of CATALOG.families) expect(openIds.has(f.dataset)).toBe(true);
  });
  it("gives sealed sets no per-type counts, size or regeneration details", () => {
    for (const d of sealed) {
      expect(d.spans_by_type).toBeUndefined();
      expect(d.bytes).toBeUndefined();
      expect(d.regenerate).toBeUndefined();
    }
  });
  it("has examples whose spans lie inside their text", () => {
    for (const f of CATALOG.families) {
      if (!f.example) continue;
      const length = [...f.example.text].length; // code points, as the spans are
      for (const [start, end] of f.example.spans) expect(0 <= start && start < end && end <= length).toBe(true);
    }
  });
});
