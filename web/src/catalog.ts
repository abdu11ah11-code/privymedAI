// Synthetic dataset catalog (plan 003, Part B). The data is web/src/static/catalog.json,
// written by `privymed-catalog build` from the frozen manifests: every number shown comes
// from that file. Sealed splits carry only their manifest totals and hash.
import raw from "./static/catalog.json";

export type Access = "open" | "sealed" | "in_review";

export interface Dataset {
  id: string;
  version: string;
  split: string;
  access: Access;
  documents: number | null;
  spans: number | null;
  families: number | null;
  sha256: string;
  // Open (train/dev) datasets only:
  spans_by_type?: Record<string, number>;
  bundles?: number;
  noise?: Record<string, number>;
  bytes?: number;
  seed?: number | null;
  generator?: { commit?: string; dirty?: boolean; python?: string; faker?: string };
  regenerate?: string | null;
}

export interface Family {
  id: string;
  dataset: string;
  split: string;
  doc_type: string | null;
  entity_free: boolean;
  documents: number;
  in_bundles: number;
  spans_by_type: Record<string, number>;
  example: { doc_id: string; text: string; spans: Array<[number, number, string]> } | null;
}

export interface Catalog {
  schema: number;
  datasets: Dataset[];
  families: Family[];
}

// The JSON's inferred literal type is narrower than Catalog (optional keys differ per entry).
// Its shape is guaranteed by the Python builder and checked in tests/test_catalog.py and catalog.test.ts.
export const CATALOG = raw as unknown as Catalog;
const SCHEMA = 1;
if (CATALOG.schema !== SCHEMA) throw new Error(`catalog.json schema ${CATALOG.schema} is not supported (expected ${SCHEMA}); rebuild the frontend`);

export const DOC_TYPE_LABEL: Record<string, string> = {
  admission_form: "Admission form",
  appointment: "Appointment",
  discharge_summary: "Discharge summary",
  lab_report: "Lab report",
  non_phi: "No personal data",
  opd_note: "Outpatient note",
  prescription: "Prescription",
  progress_note: "Progress note",
  radiology_report: "Radiology report",
  referral: "Referral",
};

export const SPLIT_INFO: Record<string, { title: string; purpose: string }> = {
  train: { title: "Training set", purpose: "Used to train the transformer models and to derive the regex rules." },
  dev: { title: "Development set", purpose: "Used to tune thresholds, prompts and the hybrid rules, so results on it are optimistic." },
  test_id: { title: "In-format test set", purpose: "Held out until Milestone 8. Same document formats as training, different template families." },
  ood_draft: { title: "Out-of-format test set", purpose: "LLM-written notes in styles not seen in training, under hand review before it is frozen." },
};

export const docTypeLabel = (t: string | null) => (t ? DOC_TYPE_LABEL[t] ?? t : "Only inside bundles");
export const datasetTitle = (d: Dataset) => `${SPLIT_INFO[d.split]?.title ?? d.split} (${d.version.replace("_draft", "")})`;

/** Share of a total, in percent. */
export const percent = (part: number, whole: number) => (whole > 0 ? (100 * part) / whole : 0);

export const HASH_PREVIEW = 12; // characters of a SHA-256 shown in tables (the full hash is on the detail page)

export function formatBytes(n: number): string {
  return n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)} MB` : `${Math.round(n / 1000)} kB`;
}

// ------------------------------------------------------------------ family filters (URL state)

export const QUERY_MAX = 80; // characters kept from the search box
export const SEARCH_DELAY_MS = 250; // the URL is updated after typing pauses

export const DOC_TYPES = [...new Set(CATALOG.families.map((f) => f.doc_type).filter((t): t is string => Boolean(t)))].sort();
export const ENTITY_TYPES = [...new Set(CATALOG.families.flatMap((f) => Object.keys(f.spans_by_type)))].sort();
const OPEN_SPLITS = ["train", "dev"];

export type SortKey = "name" | "documents";

export interface FamilyQuery {
  q: string;
  type: string; // doc_type or ""
  entity: string; // entity type, "none" (entity-free) or ""
  split: string; // "train" | "dev" | ""
  sort: SortKey;
}

export const EMPTY_QUERY: FamilyQuery = { q: "", type: "", entity: "", split: "", sort: "name" };

const oneOf = (value: string | null, allowed: string[]) => (value && allowed.includes(value) ? value : "");

export function parseQuery(params: URLSearchParams): FamilyQuery {
  const sort = params.get("sort") === "documents" ? "documents" : "name";
  return {
    q: (params.get("q") ?? "").slice(0, QUERY_MAX),
    // Only values the page can show; anything else (e.g. split=test_id) is ignored.
    type: oneOf(params.get("type"), DOC_TYPES),
    entity: oneOf(params.get("entity"), [...ENTITY_TYPES, "none"]),
    split: oneOf(params.get("split"), OPEN_SPLITS),
    sort,
  };
}

/** Only non-default values go into the URL, so a clean page has a clean address. */
export function toParams(query: FamilyQuery): URLSearchParams {
  const out = new URLSearchParams();
  if (query.q) out.set("q", query.q);
  if (query.type) out.set("type", query.type);
  if (query.entity) out.set("entity", query.entity);
  if (query.split) out.set("split", query.split);
  if (query.sort !== "name") out.set("sort", query.sort);
  return out;
}

export function filterFamilies(families: Family[], query: FamilyQuery): Family[] {
  const needle = query.q.trim().toLowerCase();
  const hits = families.filter((f) => {
    if (query.type && f.doc_type !== query.type) return false;
    if (query.split && f.split !== query.split) return false;
    if (query.entity === "none" && !f.entity_free) return false;
    if (query.entity && query.entity !== "none" && !f.spans_by_type[query.entity]) return false;
    if (!needle) return true;
    const haystack = [f.id, f.doc_type ?? "", docTypeLabel(f.doc_type), ...Object.keys(f.spans_by_type)].join(" ").toLowerCase();
    return needle.split(/\s+/).every((word) => haystack.includes(word));
  });
  return query.sort === "documents"
    ? [...hits].sort((a, b) => b.documents - a.documents || a.id.localeCompare(b.id))
    : [...hits].sort((a, b) => a.id.localeCompare(b.id));
}

export interface ActiveFilter {
  key: keyof FamilyQuery;
  label: string;
}

export function activeFilters(query: FamilyQuery): ActiveFilter[] {
  const out: ActiveFilter[] = [];
  if (query.q) out.push({ key: "q", label: `Search: “${query.q}”` });
  if (query.type) out.push({ key: "type", label: `Type: ${docTypeLabel(query.type)}` });
  if (query.entity) out.push({ key: "entity", label: query.entity === "none" ? "No personal data" : `Contains ${query.entity}` });
  if (query.split) out.push({ key: "split", label: `Split: ${query.split}` });
  return out;
}
