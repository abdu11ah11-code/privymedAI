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
  policy_applied?: boolean;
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
export const getExamples = () => request<Example[]>("/api/examples");
export const redact = (body: { text: string; system: string; mode: Mode; indexed: boolean }) =>
  request<RedactResponse>("/api/redact", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

// ------------------------------------------------------------------ accounts (plan 001)
export interface Policy {
  labels: string[];
  mode: Mode;
  system: string;
  indexed: boolean;
  locked_labels: string[];
}

export interface Me {
  user: { id: number; username: string; role: "admin" | "user" };
  institute: { id: number; name: string };
  policy: Policy;
  csrf: string;
}

export interface UserRow {
  id: number;
  username: string;
  role: "admin" | "user";
  created: string;
}

export interface AuditRow {
  at: string;
  username: string | null;
  system: string;
  mode: string;
  chars: number;
  counts: Record<string, number>;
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
export const addUser = (username: string, password: string, role: "admin" | "user") =>
  request<{ id: number }>("/api/institute/users", json("POST", { username, password, role }));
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
