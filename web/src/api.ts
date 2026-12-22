// Typed client for the PrivyMed API (src/privymed/api/app.py). Text is sent only to the
// app's own origin and is never stored in the browser (no localStorage / cookies).

export type Mode = "mask" | "label" | "surrogate";

export interface SystemInfo {
  name: string;
  label: string;
  description: string;
  available: boolean;
}

export interface SystemsResponse {
  release: string;
  model_version: string; // detection release (docs/RELEASES.md)
  default: string;
  systems: SystemInfo[];
  modes: Mode[];
  max_chars: number;
  disclaimer: string;
}

export interface Example {
  id: string;
  title: string;
  text: string;
}

export interface SpanOut {
  start: number;
  end: number;
  label: string;
  score: number;
}

export interface ReplacementOut {
  start: number;
  end: number;
  new_start: number;
  new_end: number;
  label: string;
  method: string;
}

export interface RedactResponse {
  system: string;
  mode: Mode;
  indexed: boolean;
  spans: SpanOut[];
  redacted_text: string;
  replacements: ReplacementOut[];
  counts: Record<string, number>;
  timing_ms: { detect: number; redact: number };
  reviewed?: boolean;
  policy_applied?: boolean;
  model_version?: string; // detection release that produced the result
}

// CSRF token of the current session: memory only (never localStorage), sent on every
// state-changing request (plan 001).
let csrfToken: string | null = null;
export const setCsrf = (t: string | null) => {
  csrfToken = t;
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers = new Headers(init?.headers);
  if (method !== "GET" && csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const res = await fetch(path, { ...init, headers, cache: "no-store", credentials: "same-origin" });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail))
        detail = body.detail.map((d: { msg?: string; loc?: unknown[] }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`).join("; ");
    } catch {
      /* keep the status line */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export const getSystems = () => request<SystemsResponse>("/api/systems");
// Plan 003 Part B: which open datasets this server can serve (none on deployments without data).
export const getAvailableDatasets = () => request<{ downloadable: string[] }>("/api/datasets/available");
export const datasetDownloadUrl = (id: string) => `/api/datasets/${encodeURIComponent(id)}/download`;
export const getExamples = () => request<Example[]>("/api/examples");
export interface ReviewedSpan {
  start: number; // code points
  end: number;
  label: string;
}

export interface RedactBody {
  text: string;
  system: string;
  mode: Mode;
  indexed: boolean;
  spans?: ReviewedSpan[]; // plan 004: reviewed spans; detection is skipped
}

export const redact = (body: RedactBody) =>
  request<RedactResponse>("/api/redact", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export interface ExtractResponse {
  text: string;
  pages: number;
  pages_without_text: number;
  images: number;
}
// Word and PDF files: the server returns their text and stores nothing. The file name stays here.
export const extractFile = (file: File, kind: "docx" | "pdf") =>
  request<ExtractResponse>("/api/extract", {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-File-Kind": kind },
    body: file,
  });

// ------------------------------------------------------------------ accounts (plan 001)
export interface Policy {
  labels: string[];
  mode: Mode;
  system: string;
  indexed: boolean;
  locked_labels: string[];
}

// Plan 002: five roles; the server sends the caller's permissions, the UI never derives them.
export type Role = "owner" | "admin" | "reviewer" | "researcher" | "viewer";
export type Permission =
  | "process" | "view_reports" | "view_audit" | "manage_users" | "manage_policy" | "manage_admins"
  | "manage_datasets" | "decide_requests" | "request_access"; // plan 005
export const ROLE_LABEL: Record<Role, string> = {
  owner: "Owner",
  admin: "Administrator",
  reviewer: "Reviewer",
  researcher: "Researcher",
  viewer: "Viewer",
};

export interface Me {
  user: {
    id: number;
    username: string;
    email: string | null;
    role: Role;
    must_change_password: boolean;
    permissions: Permission[];
  };
  institute: { id: number; name: string };
  policy: Policy;
  csrf: string;
  uploads: boolean; // false when the server runs with PRIVYMED_UPLOADS=0
}

export interface UserRow {
  id: number;
  username: string;
  email: string | null;
  role: Role;
  must_change_password: boolean;
  created: string;
}

export interface Summary {
  documents: number;
  chars: number;
  by_label: Record<string, number>;
}

export interface AuditRow {
  at: string;
  username: string | null;
  system: string;
  mode: string;
  chars: number;
  counts: Record<string, number>;
  reviewed?: boolean; // plan 004: the user supplied the spans; detection was skipped
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const getMe = () => request<Me>("/api/me");
export const login = (username: string, password: string) =>
  request<Me>("/api/auth/login", json("POST", { username, password }));
export const logout = () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
export const getPolicy = () => request<Policy>("/api/institute/policy");
export const putPolicy = (p: Omit<Policy, "locked_labels">) => request<Policy>("/api/institute/policy", json("PUT", p));
export const getUsers = () => request<UserRow[]>("/api/institute/users");
export const addUser = (username: string, password: string, role: Role, email: string | null) =>
  request<{ id: number }>("/api/institute/users", json("POST", { username, password, role, email }));
export const changePassword = (current: string, next: string) =>
  request<Me>("/api/auth/password", json("POST", { current, new: next }));
export const getSummary = () => request<Summary>("/api/institute/summary");
export const deleteUser = (id: number) => request<{ ok: boolean }>(`/api/institute/users/${id}`, { method: "DELETE" });
export const getAudit = () => request<AuditRow[]>("/api/institute/audit");
export const getActivity = () => request<AuditRow[]>("/api/me/activity");

export interface AdminEvent {
  at: string;
  action: string;
  target_id: number | null;
  actor: string | null;
}
export const getAdminEvents = () => request<AdminEvent[]>("/api/institute/admin-events");

// ------------------------------------------------------------------ applications (plan 002)
export interface ApplicationIn {
  institution: { name: string; kind: string; country: string; city: string };
  contact: { full_name: string; job_title: string; email: string; phone: string };
  use: { purpose: string; description: string; expected_users: string };
  data: { data_kind: string; no_real_patient_data: boolean };
  account: { username: string };
  declarations: { information_accurate: boolean; research_prototype_understood: boolean };
}
export const submitApplication = (a: ApplicationIn) =>
  request<{ reference: string; token: string; status: string }>("/api/applications", json("POST", a));
export const applicationStatus = (reference: string, token: string) =>
  request<{ status: "submitted" | "approved" | "rejected" }>("/api/applications/status", json("POST", { reference, token }));

// ------------------------------------------------------------------ institute datasets (plan 005)
export type AccessState = "own" | "open" | "approved" | "pending" | "rejected" | "none";
export interface LibDataset {
  id: number;
  title: string;
  summary: string;
  specialty: string;
  access: "open" | "request";
  status: "draft" | "published";
  institute: { id: number; name: string };
  files: number;
  bytes: number;
  kinds: string[];
  updated: string;
  published: string | null;
  saved: boolean;
  access_state: AccessState;
}
export interface LibFile {
  id: number;
  name: string;
  kind: string;
  size: number;
  sha256: string;
  uploaded: string;
}
export interface LibDetail extends LibDataset {
  file_list: LibFile[];
  can_download: boolean;
  manage: boolean;
  declared: { at: string | null; by: string | null };
}
export interface Paged<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}
export interface BrowseResult extends Paged<LibDataset> {
  facets: { specialties: string[]; institutes: Array<{ id: number; name: string }>; kinds: string[] };
}
export interface LibraryRow {
  id: number;
  name: string;
  kind: string;
  size: number;
  uploaded: string;
  dataset_id: number;
  dataset: string;
  status: "draft" | "published";
  uploaded_by: string | null;
}
export interface LibraryResult extends Paged<LibraryRow> {
  used_bytes: number;
  quota_bytes: number;
  datasets: Array<{ id: number; title: string; status: string }>;
}
export interface AccessRequest {
  id: number;
  reason: string;
  status: "pending" | "approved" | "rejected" | "withdrawn";
  created: string;
  decided: string | null;
  dataset_id: number;
  dataset: string;
  institute: string;
  requester: string;
  requester_institute: string;
}
export interface DatasetFields {
  title: string;
  summary: string;
  specialty: string;
  access: "open" | "request";
}

const qs = (params: Record<string, string | number | boolean | undefined>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "" && v !== false) p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};
const L = "/api/library";
export const browseDatasets = (q: Record<string, string | number | boolean | undefined>) => request<BrowseResult>(`${L}/browse${qs(q)}`);
export const getLibDataset = (id: number) => request<LibDetail>(`${L}/datasets/${id}`);
export const createLibDataset = (f: DatasetFields) => request<{ id: number }>(`${L}/datasets`, json("POST", f));
export const updateLibDataset = (id: number, f: Partial<DatasetFields>) => request<{ ok: boolean }>(`${L}/datasets/${id}`, json("PATCH", f));
export const publishLibDataset = (id: number) => request<{ ok: boolean }>(`${L}/datasets/${id}/publish`, json("POST", { synthetic: true }));
export const unpublishLibDataset = (id: number) => request<{ ok: boolean }>(`${L}/datasets/${id}/unpublish`, { method: "POST" });
export const deleteLibDataset = (id: number) => request<{ ok: boolean }>(`${L}/datasets/${id}`, { method: "DELETE" });
/** The file is sent as the raw body; its name goes percent-encoded in a header, never in a URL. */
export const uploadLibFile = (id: number, file: File) =>
  request<{ id: number }>(`${L}/datasets/${id}/files`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(file.name) },
    body: file,
  });
export const getLibrary = (q: Record<string, string | number | undefined>) => request<LibraryResult>(`${L}/files${qs(q)}`);
export const deleteLibFiles = (ids: number[]) => request<{ deleted: number }>(`${L}/files/delete`, json("POST", { ids }));
export const libFileUrl = (id: number) => `${L}/files/${id}/download`;
export const getSaved = () => request<LibDataset[]>(`${L}/saved`);
export const setSaved = (id: number, saved: boolean) => request<{ saved: boolean }>(`${L}/saved/${id}`, { method: saved ? "PUT" : "DELETE" });
export const requestAccess = (id: number, reason: string) => request<{ id: number }>(`${L}/datasets/${id}/requests`, json("POST", { reason }));
export const getMyRequests = () => request<AccessRequest[]>(`${L}/requests/mine`);
export const withdrawRequest = (id: number) => request<{ ok: boolean }>(`${L}/requests/${id}/withdraw`, { method: "POST" });
export const getIncoming = (status = "") => request<AccessRequest[]>(`${L}/requests/incoming${qs({ status })}`);
export const decideRequest = (id: number, approve: boolean) => request<{ ok: boolean }>(`${L}/requests/${id}/decide`, json("POST", { approve }));
