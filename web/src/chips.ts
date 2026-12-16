// Release 1.2.5 (idea R17): which entity-type chips a table row shows before "+N more".

/** Types that occurred, most frequent first; ties keep `order` (the schema order).
 * With `max`, the first `max` are shown and the rest hidden, unless only one would be hidden:
 * a "+1 more" button would take the same room as the chip itself. */
export function chipSplit(counts: Record<string, number>, order: readonly string[], max?: number): { shown: string[]; hidden: string[] } {
  const present = order.filter((l) => (counts[l] ?? 0) > 0);
  const sorted = present
    .map((l, i) => ({ l, i }))
    .sort((a, b) => counts[b.l] - counts[a.l] || a.i - b.i)
    .map((x) => x.l);
  if (max === undefined || sorted.length <= max + 1) return { shown: sorted, hidden: [] };
  return { shown: sorted.slice(0, max), hidden: sorted.slice(max) };
}
