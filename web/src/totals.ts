// Institute or personal totals, computed only from recorded audit events (counts, never text).
import { useEffect, useState } from "react";
import { type AuditRow, getActivity, getSummary, type Summary } from "./api";

export interface Totals {
  docs: number;
  entities: number;
  chars: number;
  byLabel: Record<string, number>;
}

export function totals(rows: AuditRow[]): Totals {
  const byLabel: Record<string, number> = {};
  for (const r of rows) for (const [k, v] of Object.entries(r.counts)) byLabel[k] = (byLabel[k] ?? 0) + v;
  return { docs: rows.length, entities: Object.values(byLabel).reduce((a, b) => a + b, 0), chars: rows.reduce((a, r) => a + r.chars, 0), byLabel };
}

export function fromSummary(s: Summary): Totals {
  return { docs: s.documents, chars: s.chars, byLabel: s.by_label, entities: Object.values(s.by_label).reduce((a, b) => a + b, 0) };
}

/** Institute totals for roles with view_reports, the user's own activity otherwise. */
export function useTotals(institute: boolean): { t: Totals | null; error: string | null } {
  const [t, setT] = useState<Totals | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true; // ignore a late answer after unmount
    (institute ? getSummary().then(fromSummary) : getActivity().then(totals))
      .then((v) => live && setT(v))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [institute]);
  return { t, error };
}
