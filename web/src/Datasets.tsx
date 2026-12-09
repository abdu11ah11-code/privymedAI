// Synthetic dataset catalog pages (plan 003, Part B). Shown on the public site and in the
// workspace. Every number on these pages is read from catalog.json; none is typed here
// (tests/test_catalog.py checks this file for numeric literals).
import { ArrowLeft, Database, Download, Lock, Search } from "lucide-react";
import { type CSSProperties, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router";
import { datasetDownloadUrl, getAvailableDatasets } from "./api";
import { IS_STATIC } from "./backend";
import {
  activeFilters,
  CATALOG,
  type Dataset,
  datasetTitle,
  DOC_TYPE_LABEL,
  DOC_TYPES,
  ENTITY_TYPES,
  docTypeLabel,
  type Family,
  type FamilyQuery,
  filterFamilies,
  formatBytes,
  HASH_PREVIEW,
  parseQuery,
  QUERY_MAX,
  SEARCH_DELAY_MS,
  percent,
  SPLIT_INFO,
  toParams,
} from "./catalog";
import { REPO } from "./layouts";
import { segments } from "./offsets";
import { Empty, EntityChips, ENTITY_ORDER, PageHead, Panel } from "./ui";

const NOISE_ORDER = ["clean", "light", "heavy", "upper", "lower"];
const noiseRank = (k: string) => (NOISE_ORDER.includes(k) ? NOISE_ORDER.indexOf(k) : NOISE_ORDER.length);
const n = (v: number | null | undefined) => (v === null || v === undefined ? "—" : v.toLocaleString());

/** Links stay inside whichever shell the catalog was opened from (public site or workspace). */
function useBase(): string {
  return useLocation().pathname.startsWith("/workspace") ? "/workspace/datasets" : "/datasets";
}

/** Dataset ids this server can serve; empty on the static site and on deployments without data. */
function useAvailable(needed: boolean): { ids: string[] | null; failed: boolean } {
  const [ids, setIds] = useState<string[] | null>(IS_STATIC ? [] : null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (IS_STATIC || !needed) return;
    let live = true;
    getAvailableDatasets()
      .then((r) => live && setIds(r.downloadable))
      .catch(() => { if (live) { setIds([]); setFailed(true); } });
    return () => {
      live = false;
    };
  }, [needed]);
  return { ids, failed };
}

function AccessBadge({ access }: { access: Dataset["access"] }) {
  if (access === "open") return <span className="badge ok">Open</span>;
  if (access === "sealed") return <span className="badge"><Lock size={12} aria-hidden /> Sealed until Milestone 8</span>;
  return <span className="badge planned">In review</span>;
}

// ------------------------------------------------------------------ list

function DatasetTable({ base }: { base: string }) {
  return (
    <div className="table-wrap">
      <table className="table stackable">
        <thead>
          <tr><th>Dataset</th><th className="num">Documents</th><th className="num">Annotated spans</th><th className="num">Families</th><th className="hide-sm">SHA-256</th><th>Access</th></tr>
        </thead>
        <tbody>
          {CATALOG.datasets.map((d) => (
            <tr key={d.id}>
              <td className="wide who"><Link to={`${base}/${d.id}`}>{datasetTitle(d)}</Link><span className="sub">{SPLIT_INFO[d.split]?.purpose}</span></td>
              <td className="num" data-label="Documents">{n(d.documents)}</td>
              <td className="num" data-label="Annotated spans">{n(d.spans)}</td>
              <td className="num" data-label="Families">{n(d.families)}</td>
              {/* A draft's file still changes, so its hash is not shown as if it were frozen. */}
              <td className="hide-sm">{d.access === "in_review" ? "—" : <code>{d.sha256.slice(0, HASH_PREVIEW)}…</code>}</td>
              <td data-label="Access"><AccessBadge access={d.access} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const ENTITIES = ENTITY_ORDER.filter((l) => ENTITY_TYPES.includes(l));

interface FilterBarProps {
  query: FamilyQuery;
  text: string;
  onText: (text: string) => void;
  onChange: (q: FamilyQuery) => void;
  searchRef: React.RefObject<HTMLInputElement | null>;
}

function FilterBar({ query, text, onText, onChange, searchRef }: FilterBarProps) {
  const set = (patch: Partial<FamilyQuery>) => onChange({ ...query, ...patch });
  return (
    <div className="filterbar" role="search" aria-label="Filter families">
      <label className="search">
        <Search size={16} aria-hidden />
        <span className="sr-only">Search families</span>
        <input ref={searchRef} type="search" value={text} maxLength={QUERY_MAX} placeholder="Search, e.g. referral or phone" onChange={(e) => onText(e.target.value)} />
      </label>
      <label className="sr-only" htmlFor="f-type">Document type</label>
      <select id="f-type" value={query.type} onChange={(e) => set({ type: e.target.value })}>
        <option value="">All document types</option>
        {DOC_TYPES.map((t) => <option key={t} value={t}>{DOC_TYPE_LABEL[t] ?? t}</option>)}
      </select>
      <label className="sr-only" htmlFor="f-entity">Contains entity type</label>
      <select id="f-entity" value={query.entity} onChange={(e) => set({ entity: e.target.value })}>
        <option value="">Any entity type</option>
        {ENTITIES.map((l) => <option key={l} value={l}>Contains {l}</option>)}
        <option value="none">No personal data</option>
      </select>
      <label className="sr-only" htmlFor="f-split">Split</label>
      <select id="f-split" value={query.split} onChange={(e) => set({ split: e.target.value })}>
        <option value="">Train and dev</option>
        <option value="train">Train only</option>
        <option value="dev">Dev only</option>
      </select>
      <label className="sr-only" htmlFor="f-sort">Sort</label>
      <select id="f-sort" value={query.sort} onChange={(e) => set({ sort: e.target.value === "documents" ? "documents" : "name" })}>
        <option value="name">Sort: name</option>
        <option value="documents">Sort: most documents</option>
      </select>
    </div>
  );
}

function FamilyTable({ families, base }: { families: Family[]; base: string }) {
  return (
    <div className="table-wrap">
      <table className="table stackable">
        <thead>
          <tr><th>Family</th><th>Split</th><th className="num">Documents</th><th className="num">Also in bundles</th><th>Entity types</th></tr>
        </thead>
        <tbody>
          {families.map((f) => (
            <tr key={f.id}>
              <td className="wide who"><Link to={`${base}/families/${f.id}`}><code>{f.id}</code></Link><span className="sub">{docTypeLabel(f.doc_type)}</span></td>
              <td data-label="Split">{f.split}</td>
              <td className="num" data-label="Documents">{n(f.documents)}</td>
              <td className="num" data-label="Also in bundles">{n(f.in_bundles)}</td>
              <td className="wide" data-label="Entity types">
                {f.entity_free ? <span className="muted">None (hard negatives)</span> : <EntityChips labels={ENTITY_ORDER.filter((l) => f.spans_by_type[l])} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DatasetsPage() {
  const base = useBase();
  const [params, setParams] = useSearchParams();
  const query = parseQuery(params);
  // The search box keeps its own text so typing is instant; the URL follows after a pause
  // (writing history on every keystroke is throttled by some browsers).
  const [text, setText] = useState(query.q);
  const searchRef = useRef<HTMLInputElement>(null);
  const update = (q: FamilyQuery) => setParams(toParams(q), { replace: true });

  useEffect(() => setText(query.q), [query.q]); // back/forward or a cleared filter
  useEffect(() => {
    if (text === query.q) return undefined;
    const id = setTimeout(() => setParams(toParams({ ...parseQuery(params), q: text }), { replace: true }), SEARCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [text, params, query.q, setParams]);

  const live = { ...query, q: text };
  const shown = filterFamilies(CATALOG.families, live);
  const chips = activeFilters(live);
  const total = CATALOG.families.length;
  // Removing a chip unmounts the focused button; keep keyboard users in the filter bar.
  const remove = (q: FamilyQuery) => {
    setText(q.q);
    update(q);
    searchRef.current?.focus();
  };

  return (
    <div className={base === "/datasets" ? "container catalog-page" : undefined}>
      <PageHead
        title="Synthetic datasets"
        sub="The corpora PrivyMed generates to train and evaluate its detectors. Every document is synthetic: no real patient data. Every number here comes from the frozen dataset manifests."
      />
      <div className="stack-lg">
        <Panel title="Datasets" sub="One entry per split. Test sets are sealed so the final evaluation stays blind." flush>
          <DatasetTable base={base} />
        </Panel>
        <Panel title="Document families" sub="Each family is one way of writing a clinical document. Splits are by family, so test formats never appear in training. Test families are not listed." flush>
          <div className="panel-body filters-body">
            <FilterBar query={query} text={text} onText={setText} onChange={update} searchRef={searchRef} />
            <div className="filter-status">
              <span role="status" aria-live="polite" aria-atomic="true">
                {shown.length === total ? `${total} families` : `${shown.length} of ${total} families`}
              </span>
              {chips.map((c) => (
                <button key={c.key} type="button" className="filter-chip" onClick={() => remove({ ...live, [c.key]: "" })} aria-label={`Remove filter ${c.label}`}>
                  {c.label} <span aria-hidden>×</span>
                </button>
              ))}
              {chips.length > 0 && <button type="button" className="link" onClick={() => remove({ ...live, q: "", type: "", entity: "", split: "" })}>Clear all</button>}
            </div>
          </div>
          {shown.length > 0 ? (
            <FamilyTable families={shown} base={base} />
          ) : (
            <Empty title="No families match these filters" icon={<Database size={18} />}>Remove a filter or clear all to see every family.</Empty>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ dataset detail

function Distribution({ counts }: { counts: Record<string, number> }) {
  const shown = ENTITY_ORDER.filter((l) => counts[l]);
  const total = shown.reduce((a, l) => a + counts[l], 0); // shares of what is listed
  return (
    <ul className="dist" role="list" aria-label="Annotated spans by entity type">
      {shown.map((l) => {
        const share = percent(counts[l], total);
        return (
          <li key={l} className="dist-row" style={{ "--c": `var(--${l}-b)` } as CSSProperties}>
            <span className="lbl">{l}</span>
            <span className="bar" aria-hidden><span style={{ width: `${share}%` }} /></span>
            <span className="n"><span className="sr-only">: </span>{counts[l].toLocaleString()}</span>
            <span className="p"><span className="sr-only">, </span>{share.toFixed(1)}%</span>
          </li>
        );
      })}
    </ul>
  );
}

function Access({ d, available }: { d: Dataset; available: { ids: string[] | null; failed: boolean } }) {
  if (d.access !== "open") {
    return (
      <p>
        {d.access === "sealed"
          ? "Sealed until Milestone 8. Only its totals and hash are published, so nobody developing rules or prompts sees test documents before the one final evaluation."
          : "Still being reviewed by hand; it is frozen, and its totals published, only after the review."}
      </p>
    );
  }
  const canDownload = available.ids?.includes(d.id) ?? false;
  return (
    <div className="stack">
      {canDownload ? (
        <div className="row">
          <a className="btn btn-primary" href={datasetDownloadUrl(d.id)} download>
            <Download size={16} aria-hidden /> Download JSONL{d.bytes !== undefined ? ` (${formatBytes(d.bytes)})` : ""}
          </a>
          <span className="muted">One document per line, with character-offset spans.</span>
        </div>
      ) : (
        <p className="muted">
          {available.ids === null ? "Checking whether this server has the file…" : IS_STATIC
            ? "This public demo has no server to download from. Regenerate the file instead:"
            : available.failed ? "Could not check for the file on this server. Regenerate it instead:" : "This server does not hold the generated data. Regenerate the file instead:"}
        </p>
      )}
      {d.regenerate && <pre className="output cmd" tabIndex={0} aria-label="Regeneration command">{d.regenerate}</pre>}
      <p className="hint">One command regenerates every v1 split. With the Faker and Python versions under Provenance the file should be byte-identical; compare its SHA-256. A different hash means a different environment.</p>
    </div>
  );
}

export function DatasetDetail() {
  const base = useBase();
  const { id } = useParams();
  const d = CATALOG.datasets.find((x) => x.id === id);
  const available = useAvailable(d?.access === "open");
  if (!d) return <NotInCatalog base={base} what="dataset" />;
  const families = CATALOG.families.filter((f) => f.dataset === d.id);
  const commit = d.generator?.commit;
  const hasMain = Boolean(d.spans_by_type) || families.length > 0;

  return (
    <div className={base === "/datasets" ? "container catalog-page" : undefined}>
      <Link className="back" to={base}><ArrowLeft size={14} aria-hidden /> All datasets</Link>
      <PageHead title={datasetTitle(d)} sub={SPLIT_INFO[d.split]?.purpose} actions={<AccessBadge access={d.access} />} />
      {/* Sealed sets publish only totals and a hash, so they get a single narrow column. */}
      <div className={hasMain ? "detail" : "detail single"}>
        {hasMain && (
          <div className="stack-lg">
            {d.spans_by_type && (
              <Panel title="Annotated spans by type" sub={`${n(d.spans)} spans in ${n(d.documents)} documents.`}>
                <Distribution counts={d.spans_by_type} />
              </Panel>
            )}
            {families.length > 0 && (
              <Panel title="Families in this set" flush>
                <FamilyTable families={families} base={base} />
              </Panel>
            )}
          </div>
        )}
        <div className="stack-lg">
          <Panel title="Files and access"><Access d={d} available={available} /></Panel>
          <Panel title="At a glance" flush>
            <dl className="facts">
              <div><dt>Documents</dt><dd>{n(d.documents)}</dd></div>
              <div><dt>Annotated spans</dt><dd>{n(d.spans)}</dd></div>
              <div><dt>Template families</dt><dd>{n(d.families)}</dd></div>
              {d.bundles !== undefined && <div><dt>Multi-document bundles</dt><dd>{n(d.bundles)}</dd></div>}
              {d.bytes !== undefined && <div><dt>File size</dt><dd>{formatBytes(d.bytes)}</dd></div>}
            </dl>
          </Panel>
          {d.noise && (
            <Panel title="Documents by noise profile" sub="Light and heavy add OCR-style character errors; upper and lower change the casing; clean is unchanged." flush>
              <dl className="facts">
                {Object.entries(d.noise).sort(([a], [b]) => noiseRank(a) - noiseRank(b)).map(([k, v]) => <div key={k}><dt style={{ textTransform: "capitalize" }}>{k}</dt><dd>{n(v)}</dd></div>)}
              </dl>
            </Panel>
          )}
          <Panel title="Provenance" flush>
            <dl className="facts stacked">
              <div><dt>{d.access === "in_review" ? "Draft file SHA-256 (changes until frozen)" : "SHA-256"}</dt><dd><code className="hash">{d.sha256}</code></dd></div>
              {commit && <div><dt>Generator commit</dt><dd><a href={`${REPO}/commit/${commit}`} target="_blank" rel="noreferrer noopener"><code>{commit.slice(0, HASH_PREVIEW)}</code></a>{d.generator?.dirty ? " (uncommitted changes)" : ""}</dd></div>}
              {d.generator?.faker && <div><dt>Faker / Python</dt><dd>{d.generator.faker} / {d.generator.python}</dd></div>}
              {d.seed !== undefined && d.seed !== null && <div><dt>Seed</dt><dd>{d.seed}</dd></div>}
            </dl>
          </Panel>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ family detail

export function FamilyDetail() {
  const base = useBase();
  const { family } = useParams();
  const f = CATALOG.families.find((x) => x.id === family);
  const example = f?.example;
  const segs = useMemo(() => {
    if (!example) return [];
    try {
      return segments(example.text, example.spans.map(([start, end, label]) => ({ start, end, label })));
    } catch {
      return [{ text: example.text, label: null }]; // bad offsets: show the text unhighlighted rather than fail
    }
  }, [example]);
  if (!f) return <NotInCatalog base={base} what="family" />;
  const d = CATALOG.datasets.find((x) => x.id === f.dataset);

  return (
    <div className={base === "/datasets" ? "container catalog-page" : undefined}>
      <Link className="back" to={d ? `${base}/${d.id}` : base}><ArrowLeft size={14} aria-hidden /> {d ? datasetTitle(d) : "All datasets"}</Link>
      <PageHead title={f.id} sub={`${docTypeLabel(f.doc_type)} · ${f.split} split`} />
      <div className="detail">
        <div className="stack-lg">
          <Panel title="Example document" sub={example ? `One generated document (${example.doc_id}). Every name, number and place in it is invented.` : undefined}>
            {example ? (
              <>
                <pre className="output" tabIndex={0} aria-label="Example document">
                  {segs.map((s, i) => s.label ? (
                    <mark key={i} className={`ent ent-${s.label}`}><span className="sr-label">[{s.label}: </span>{s.text}<span className="sr-label">]</span></mark>
                  ) : <span key={i}>{s.text}</span>)}
                </pre>
                {example.spans.length > 0 && <div className="example-chips"><EntityChips counts={Object.fromEntries(ENTITY_ORDER.map((l) => [l, example.spans.filter((s) => s[2] === l).length]).filter(([, c]) => c))} /></div>}
              </>
            ) : (
              <Empty title="No single-family example">This family only appears inside multi-document bundles.</Empty>
            )}
          </Panel>
          <Panel title="Entity types" sub="Across its single-family documents.">
            {f.entity_free ? <p className="muted">None. This family is a hard negative: clinical-sounding text with no personal data.</p> : <Distribution counts={f.spans_by_type} />}
          </Panel>
        </div>
        <div className="stack-lg">
          <Panel title="At a glance" flush>
            <dl className="facts">
              <div><dt>Document type</dt><dd>{docTypeLabel(f.doc_type)}</dd></div>
              <div><dt>Split</dt><dd>{d ? <Link to={`${base}/${d.id}`}>{f.split}</Link> : f.split}</dd></div>
              <div><dt>Single-family documents</dt><dd>{n(f.documents)}</dd></div>
              <div><dt>Also inside bundles</dt><dd>{n(f.in_bundles)}</dd></div>
            </dl>
          </Panel>
        </div>
      </div>
    </div>
  );
}

function NotInCatalog({ base, what }: { base: string; what: string }) {
  return (
    <div className={base === "/datasets" ? "container catalog-page" : undefined}>
      <Empty title={`No such ${what} in the catalog`} icon={<Database size={18} />}>
        Test families are deliberately not listed. <Link to={base}>Back to all datasets</Link>
      </Empty>
    </div>
  );
}
