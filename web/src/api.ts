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
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, cache: "no-store", credentials: "same-origin" });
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
    throw new Error(detail);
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
