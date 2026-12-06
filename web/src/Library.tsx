// Institute datasets (plan 005, server app only): explore, dataset detail, saved items,
// access requests, the upload wizard and the institute's file library. Synthetic data only:
// publishing needs an explicit declaration, and every upload screen says so.
import { ArrowLeft, Bookmark, BookmarkCheck, Check, Database, Download, FileText, Inbox, Search, Trash2, Upload } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  type AccessRequest,
  type BrowseResult,
  type DatasetFields,
  type LibDataset,
  type LibDetail,
  type LibraryResult,
  createLibDataset,
  decideRequest,
  deleteLibDataset,
  deleteLibFiles,
  getIncoming,
  getLibDataset,
  getLibrary,
  getMyRequests,
  getSaved,
  browseDatasets,
  libFileUrl,
  publishLibDataset,
  requestAccess,
  setSaved,
  unpublishLibDataset,
  updateLibDataset,
  uploadLibFile,
  withdrawRequest,
} from "./api";
import { useAuth } from "./auth";
import { formatBytes as catalogBytes } from "./catalog";
import { Alert, Empty, Field, PageHead, Panel, Skeleton, When } from "./ui";

const SPECIALTIES = [
  "Cardiology", "Emergency medicine", "Endocrinology", "General medicine", "Neurology", "Obstetrics",
  "Oncology", "Paediatrics", "Psychiatry", "Radiology", "Respiratory", "Surgery", "Other",
];
const KINDS = ["txt", "csv", "jsonl", "json"];
const MAX_FILE = 2_000_000; // library.MAX_FILE_BYTES
const SEARCH_DELAY_MS = 300;
const EXPLORE = "/workspace/explore";
/** Small files (a README) would round to "0 kB". */
const formatBytes = (n: number) => (n < 1000 ? `${n} B` : catalogBytes(n));
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

function useCan() {
  const { me } = useAuth();
  return (p: string) => Boolean(me?.user.permissions.includes(p as never));
}

/** False when the server runs with PRIVYMED_UPLOADS=0 (launch plan 1.5). */
function useUploads() {
  const { me } = useAuth();
  return me?.uploads !== false;
}

// ------------------------------------------------------------------ small pieces

export function AccessBadge({ d }: { d: Pick<LibDataset, "access" | "access_state" | "status"> }) {
  if (d.status === "draft") return <span className="badge planned">Draft</span>;
  switch (d.access_state) {
    case "own": return <span className="badge info">Your institute</span>;
    case "open": return <span className="badge ok">Open access</span>;
    case "approved": return <span className="badge ok">Access approved</span>;
    case "pending": return <span className="badge planned">Request pending</span>;
    case "rejected": return <span className="badge danger">Request declined</span>;
    default: return <span className="badge">On request</span>;
  }
}

function Kinds({ kinds }: { kinds: string[] }) {
  if (!kinds.length) return <span className="muted">No files</span>;
  return <span className="kinds">{kinds.map((k) => <span key={k} className="kind">{k.toUpperCase()}</span>)}</span>;
}

function SaveButton({ d, onChange }: { d: LibDataset; onChange: (saved: boolean) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const toggle = async () => {
    setBusy(true);
    setErr(null);
    try {
      await setSaved(d.id, !d.saved);
      onChange(!d.saved);
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" className="btn btn-secondary btn-sm" aria-pressed={d.saved} disabled={busy} onClick={() => void toggle()}>
        {d.saved ? <BookmarkCheck size={14} aria-hidden /> : <Bookmark size={14} aria-hidden />}
        {d.saved ? "Saved" : "Save"}
        <span className="sr-only"> {d.title}</span>
      </button>
      {err && <span className="err" role="alert">{err}</span>}
    </>
  );
}

function Pager({ page, total, size, onPage }: { page: number; total: number; size: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages <= 1) return null;
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="btn btn-secondary btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button type="button" className="btn btn-secondary btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </nav>
  );
}

function SyntheticNote() {
  return (
    <Alert tone="warning">
      Synthetic data only. Do not upload real patient data or real people's details. PrivyMed cannot check that a file is synthetic; the person who publishes it declares it.
    </Alert>
  );
}

// ------------------------------------------------------------------ explore

const FILTERS = ["q", "specialty", "institute", "kind", "access"] as const;

function DatasetRow({ d, onSaved }: { d: LibDataset; onSaved: (saved: boolean) => void }) {
  return (
    <li className="ds-row">
      <div className="ds-main">
        <div className="ds-title">
          <Link to={`${EXPLORE}/${d.id}`}>{d.title}</Link>
          <AccessBadge d={d} />
        </div>
        <div className="ds-meta">{d.institute.name} · {d.specialty} · {d.files} {d.files === 1 ? "file" : "files"}, {formatBytes(d.bytes)}</div>
        <p className="ds-sum">{d.summary}</p>
      </div>
      <div className="ds-side">
        <Kinds kinds={d.kinds} />
        <SaveButton d={d} onChange={onSaved} />
      </div>
    </li>
  );
}

export function ExploreDatasets() {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => params.get(k) ?? "";
  const [text, setText] = useState(get("q"));
  const [data, setData] = useState<BrowseResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const key = params.toString();

  const set = useCallback((patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k);
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  }, [params, setParams]);

  useEffect(() => setText(params.get("q") ?? ""), [params]);
  useEffect(() => {
    if (text === (params.get("q") ?? "")) return undefined;
    const id = setTimeout(() => set({ q: text }), SEARCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [text, params, set]);
  useEffect(() => {
    let live = true;
    setErr(null);
    browseDatasets(Object.fromEntries(new URLSearchParams(key)))
      .then((r) => live && setData(r))
      .catch((e) => live && setErr(msg(e)));
    return () => {
      live = false;
    };
  }, [key]);

  const instituteName = (id: string) => data?.facets.institutes.find((i) => String(i.id) === id)?.name ?? "Institute";
  const chips = FILTERS.filter((k) => get(k)).map((k) => ({
    key: k,
    label: k === "q" ? `“${get(k)}”` : k === "institute" ? instituteName(get(k)) : k === "kind" ? get(k).toUpperCase() : k === "access" ? (get(k) === "open" ? "Open access" : "On request") : get(k),
  }));
  const clear = (keys: readonly string[]) => {
    set(Object.fromEntries(keys.map((k) => [k, ""])));
    if (keys.includes("q")) setText("");
    searchRef.current?.focus();
  };
  const patchItem = (id: number, saved: boolean) =>
    setData((d) => d && { ...d, items: d.items.map((x) => (x.id === id ? { ...x, saved } : x)) });

  return (
    <div>
      <PageHead title="Explore datasets" sub="Synthetic clinical-style datasets published by institutes on this PrivyMed server. Open datasets can be downloaded at once; others need an approved access request." />
      <Panel title="Datasets" flush>
        <div className="panel-body filters-body">
          <div className="filterbar" role="search" aria-label="Filter datasets">
            <label className="search">
              <Search size={16} aria-hidden />
              <span className="sr-only">Search datasets</span>
              <input ref={searchRef} type="search" value={text} maxLength={100} placeholder="Search by title, topic or institute" onChange={(e) => setText(e.target.value)} />
            </label>
            <label className="sr-only" htmlFor="x-spec">Specialty</label>
            <select id="x-spec" value={get("specialty")} onChange={(e) => set({ specialty: e.target.value })}>
              <option value="">All specialties</option>
              {(data?.facets.specialties ?? SPECIALTIES).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <label className="sr-only" htmlFor="x-inst">Institute</label>
            <select id="x-inst" value={get("institute")} onChange={(e) => set({ institute: e.target.value })}>
              <option value="">All institutes</option>
              {data?.facets.institutes.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </select>
            <label className="sr-only" htmlFor="x-kind">File type</label>
            <select id="x-kind" value={get("kind")} onChange={(e) => set({ kind: e.target.value })}>
              <option value="">Any file type</option>
              {KINDS.map((k) => <option key={k} value={k}>{k.toUpperCase()}</option>)}
            </select>
            <label className="sr-only" htmlFor="x-access">Access</label>
            <select id="x-access" value={get("access")} onChange={(e) => set({ access: e.target.value })}>
              <option value="">Any access</option>
              <option value="open">Open access</option>
              <option value="request">On request</option>
            </select>
          </div>
          <div className="filter-status">
            <span role="status" aria-live="polite" aria-atomic="true">
              {data ? `${data.total} ${data.total === 1 ? "dataset" : "datasets"}` : ""}
            </span>
            {chips.map((c) => (
              <button key={c.key} type="button" className="filter-chip" onClick={() => clear([c.key])} aria-label={`Remove filter ${c.label}`}>
                {c.label} <span aria-hidden>×</span>
              </button>
            ))}
            {chips.length > 0 && <button type="button" className="link" onClick={() => clear(FILTERS)}>Clear all</button>}
            <label className="sr-only" htmlFor="x-sort">Sort</label>
            <select id="x-sort" className="sort-inline" value={get("sort") || "recent"} onChange={(e) => set({ sort: e.target.value === "recent" ? "" : e.target.value })}>
              <option value="recent">Recently updated</option>
              <option value="title">Title A–Z</option>
              <option value="size">Largest first</option>
            </select>
          </div>
        </div>
        {err && <div className="panel-body"><Alert tone="danger">{err}</Alert></div>}
        {!data && !err && <div className="panel-body"><Skeleton label="Loading datasets" /></div>}
        {data && data.items.length === 0 && (
          <Empty title={chips.length ? "No datasets match these filters" : "No datasets published yet"} icon={<Database size={18} />}>
            {chips.length ? "Remove a filter or clear all." : "When an institute publishes a synthetic dataset, it appears here."}
          </Empty>
        )}
        {data && data.items.length > 0 && (
          <>
            <ul className="ds-list">{data.items.map((d) => <DatasetRow key={d.id} d={d} onSaved={(s) => patchItem(d.id, s)} />)}</ul>
            <div className="panel-foot"><Pager page={data.page} total={data.total} size={data.page_size} onPage={(p) => set({ page: String(p) })} /></div>
          </>
        )}
      </Panel>
    </div>
  );
}

// ------------------------------------------------------------------ dataset detail

type Tab = "overview" | "files" | "access" | "institute";
const TABS: Array<[Tab, string]> = [["overview", "Overview"], ["files", "Files"], ["access", "Access"], ["institute", "Institute"]];

function Tabs({ tab, onTab, files, label }: { tab: Tab; onTab: (t: Tab) => void; files: number; label: string }) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const move = (i: number) => {
    const next = (i + TABS.length) % TABS.length;
    onTab(TABS[next][0]);
    refs.current[next]?.focus();
  };
  return (
    <div className="ds-tabs" role="tablist" aria-label={label}>
      {TABS.map(([t, name], i) => (
        <button
          key={t}
          ref={(el) => { refs.current[i] = el; }}
          type="button"
          role="tab"
          id={`tab-${t}`}
          aria-controls={`panel-${t}`}
          aria-selected={tab === t}
          tabIndex={tab === t ? 0 : -1}
          onClick={() => onTab(t)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") move(i + 1);
            if (e.key === "ArrowLeft") move(i - 1);
            if (e.key === "Home") move(0);
            if (e.key === "End") move(TABS.length - 1);
          }}
        >
          {name}{t === "files" && <span className="c">{files}</span>}
        </button>
      ))}
    </div>
  );
}

function RequestForm({ d, onDone }: { d: LibDetail; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await requestAccess(d.id, reason);
      onDone();
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="stack" onSubmit={(e) => void submit(e)}>
      <Field label="Why do you need this dataset?" hint={`${d.institute.name} sees your username, institute and this reason. 10–500 characters.`} error={err} required>
        {(f) => <textarea {...f} rows={4} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} />}
      </Field>
      <div><button className="btn btn-primary" type="submit" disabled={busy || reason.trim().length < 10}>{busy ? "Sending…" : "Send request"}</button></div>
    </form>
  );
}

function AccessPanel({ d, reload }: { d: LibDetail; reload: () => void }) {
  const can = useCan();
  if (d.access_state === "own") return <p>Your institute owns this dataset, so every member can download its files.</p>;
  if (d.access_state === "open") return <p>Open access: any signed-in user of this server can download its files.</p>;
  if (d.access_state === "approved") return <p>Your request was approved. You can download every file.</p>;
  if (d.access_state === "pending") return <p>Your request is waiting for {d.institute.name}. You can withdraw it on the <Link to="/workspace/requests">Requests</Link> page.</p>;
  if (!can("request_access")) return <p>Access is on request, and your role cannot request access. Ask an owner, administrator or researcher at your institute.</p>;
  return (
    <div className="stack">
      {d.access_state === "rejected" && <Alert tone="warning">Your previous request was declined. You can send a new one with more detail.</Alert>}
      <p>Access is on request: {d.institute.name}'s administrators decide.</p>
      <RequestForm d={d} onDone={reload} />
    </div>
  );
}

function ManagePanel({ d, reload }: { d: LibDetail; reload: () => void }) {
  const uploads = useUploads();
  const navigate = useNavigate();
  const [declared, setDeclared] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, after: () => void) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      after();
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Manage" sub="Only owners and administrators of your institute see this.">
      <div className="stack">
        {err && <Alert tone="danger">{err}</Alert>}
        <div className="row">
          {uploads && <Link className="btn btn-secondary btn-sm" to={`/workspace/upload?dataset=${d.id}`}><Upload size={14} aria-hidden /> Add files</Link>}
          {d.status === "published" && (
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void run(() => unpublishLibDataset(d.id), reload)}>Unpublish</button>
          )}
        </div>
        {d.status === "draft" && (
          <div className="stack">
            <label className="check">
              <input type="checkbox" checked={declared} onChange={(e) => setDeclared(e.target.checked)} />
              <span>Every file in this dataset is synthetic and contains no real patient data or real people's details.</span>
            </label>
            <div><button type="button" className="btn btn-primary btn-sm" disabled={!declared || busy || d.files === 0} onClick={() => void run(() => publishLibDataset(d.id), reload)}>Publish</button></div>
            {d.files === 0 && <p className="muted">Add at least one file before publishing.</p>}
          </div>
        )}
        {!confirm ? (
          <div><button type="button" className="btn btn-text-danger btn-sm" onClick={() => setConfirm(true)}><Trash2 size={14} aria-hidden /> Delete dataset</button></div>
        ) : (
          <div className="confirm" role="group" aria-label="Confirm deletion">
            <p>Delete “{d.title}” and its {d.files} {d.files === 1 ? "file" : "files"}? Approved requests stop working. This cannot be undone.</p>
            <div className="row">
              <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void run(() => deleteLibDataset(d.id), () => navigate("/workspace/files?tab=datasets"))}>Delete</button>
              <button type="button" className="btn btn-quiet btn-sm" onClick={() => setConfirm(false)}>Cancel</button>
            </div>
          </div>
        )}
      </div>
    </Panel>
  );
}

export function LibDatasetPage() {
  const { id } = useParams();
  const [d, setD] = useState<LibDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const load = useCallback(() => {
    getLibDataset(Number(id)).then(setD).catch((e) => setErr(msg(e)));
  }, [id]);
  useEffect(load, [load]);

  if (err) return <div><Link className="back" to={EXPLORE}><ArrowLeft size={14} aria-hidden /> All datasets</Link><Alert tone="danger">{err === "not found" ? "This dataset does not exist, or you cannot see it." : err}</Alert></div>;
  if (!d) return <Skeleton label="Loading dataset" />;

  const primary = d.can_download && d.file_list.length > 0
    ? <button type="button" className="btn btn-primary" onClick={() => setTab("files")}><Download size={16} aria-hidden /> Download files</button>
    : d.access_state === "none" || d.access_state === "rejected"
      ? <button type="button" className="btn btn-primary" onClick={() => setTab("access")}>Request access</button>
      : null;

  return (
    <div>
      <Link className="back" to={EXPLORE}><ArrowLeft size={14} aria-hidden /> All datasets</Link>
      <PageHead
        eyebrow={`${d.institute.name} · ${d.specialty}`}
        title={d.title}
        actions={<><AccessBadge d={d} /><SaveButton d={d} onChange={(saved) => setD({ ...d, saved })} />{primary}</>}
      />
      <div className="detail">
        <div className="stack-lg">
          <Tabs tab={tab} onTab={setTab} files={d.files} label="Dataset sections" />
          <section className="panel" role="tabpanel" id="panel-overview" aria-labelledby="tab-overview" tabIndex={0} hidden={tab !== "overview"}>
            {(
              <div className="panel-body stack">
                <p className="prose">{d.summary}</p>
                <dl className="facts def">
                  <div><dt>Specialty</dt><dd>{d.specialty}</dd></div>
                  <div><dt>File types</dt><dd><Kinds kinds={d.kinds} /></dd></div>
                  <div><dt>Size</dt><dd>{d.files} {d.files === 1 ? "file" : "files"}, {formatBytes(d.bytes)}</dd></div>
                  <div><dt>Data</dt><dd>Synthetic{d.declared.by ? `, declared by ${d.declared.by}` : ""}{d.declared.at ? ` on ${d.declared.at.slice(0, 10)}` : ""}</dd></div>
                </dl>
              </div>
            )}
          </section>
          <section className="panel" role="tabpanel" id="panel-files" aria-labelledby="tab-files" tabIndex={0} hidden={tab !== "files"}>
            {(
              d.file_list.length === 0 ? <Empty title="No files yet" icon={<FileText size={18} />} /> : (
                <div className="table-wrap">
                  <table className="table stackable">
                    <thead><tr><th>File</th><th>Type</th><th className="num">Size</th><th className="hide-sm">SHA-256</th><th><span className="sr-only">Download</span></th></tr></thead>
                    <tbody>
                      {d.file_list.map((f) => (
                        <tr key={f.id}>
                          <td className="wide who">{f.name}<span className="sub">Uploaded <When iso={f.uploaded} /></span></td>
                          <td data-label="Type"><span className="kind">{f.kind.toUpperCase()}</span></td>
                          <td className="num" data-label="Size">{formatBytes(f.size)}</td>
                          <td className="hide-sm"><code title={f.sha256}>{f.sha256.slice(0, 12)}…</code></td>
                          <td className="actions-cell">
                            {d.can_download ? <a className="btn btn-secondary btn-sm" href={libFileUrl(f.id)} download><Download size={14} aria-hidden /> Download<span className="sr-only"> {f.name}</span></a> : <span className="muted">Needs access</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </section>
          <section className="panel" role="tabpanel" id="panel-access" aria-labelledby="tab-access" tabIndex={0} hidden={tab !== "access"}>
            <div className="panel-body"><AccessPanel d={d} reload={load} /></div>
          </section>
          <section className="panel" role="tabpanel" id="panel-institute" aria-labelledby="tab-institute" tabIndex={0} hidden={tab !== "institute"}>
            {(
              <div className="panel-body stack">
                <dl className="facts def">
                  <div><dt>Institute</dt><dd>{d.institute.name}</dd></div>
                  <div><dt>Published</dt><dd>{d.published ? d.published.slice(0, 10) : "Not published"}</dd></div>
                  <div><dt>Last updated</dt><dd>{d.updated.slice(0, 10)}</dd></div>
                </dl>
                <p className="muted">Institutes join PrivyMed through an institutional application approved by the server's operator.</p>
              </div>
            )}
          </section>
        </div>
        <div className="stack-lg">
          {d.manage && <ManagePanel d={d} reload={load} />}
          <Panel title="About this data">
            <p className="muted">Published for de-identification research on synthetic text. PrivyMed does not verify that files are synthetic; report a dataset that looks real to its institute and the server's operator.</p>
          </Panel>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ saved

export function SavedPage() {
  const [items, setItems] = useState<LibDataset[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    getSaved().then(setItems).catch((e) => setErr(msg(e)));
  }, []);
  return (
    <div>
      <PageHead title="Saved datasets" sub="Datasets you bookmarked. Only you see this list." />
      <Panel title="Saved" flush>
        {err && <div className="panel-body"><Alert tone="danger">{err}</Alert></div>}
        {!items && !err && <div className="panel-body"><Skeleton label="Loading saved datasets" /></div>}
        {items && items.length === 0 && (
          <Empty title="Nothing saved yet" icon={<Bookmark size={18} />}>Use <strong>Save</strong> on any dataset in <Link to={EXPLORE}>Explore datasets</Link> to keep it here.</Empty>
        )}
        {items && items.length > 0 && (
          <ul className="ds-list">
            {items.map((d) => <DatasetRow key={d.id} d={d} onSaved={(s) => !s && setItems(items.filter((x) => x.id !== d.id))} />)}
          </ul>
        )}
      </Panel>
    </div>
  );
}

// ------------------------------------------------------------------ requests

function StatusBadge({ s }: { s: AccessRequest["status"] }) {
  const map = { pending: "planned", approved: "ok", rejected: "danger", withdrawn: "" } as const;
  const text = { pending: "Pending", approved: "Approved", rejected: "Declined", withdrawn: "Withdrawn" }[s];
  return <span className={`badge ${map[s]}`}>{text}</span>;
}

function RequestTable({ rows, incoming, busy, onAction }: { rows: AccessRequest[]; incoming: boolean; busy: number | null; onAction: (r: AccessRequest, a: "approve" | "reject" | "withdraw") => void }) {
  return (
    <div className="table-wrap">
      <table className="table stackable req-table">
        <thead>
          <tr><th>Dataset</th>{incoming ? <th>Requested by</th> : <th>Institute</th>}<th>Reason</th><th>Sent</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="who"><Link to={`${EXPLORE}/${r.dataset_id}`}>{r.dataset}</Link></td>
              {incoming ? <td data-label="Requested by">{r.requester}<span className="sub">{r.requester_institute}</span></td> : <td data-label="Institute">{r.institute}</td>}
              <td className="wide reason" data-label="Reason">{r.reason}</td>
              <td className="when" data-label="Sent"><When iso={r.created} /></td>
              <td data-label="Status"><StatusBadge s={r.status} /></td>
              <td className="actions-cell">
                {r.status === "pending" && (incoming ? (
                  <div className="row">
                    <button type="button" className="btn btn-primary btn-sm" disabled={busy === r.id} onClick={() => onAction(r, "approve")}><Check size={14} aria-hidden /> Approve<span className="sr-only"> {r.requester}</span></button>
                    <button type="button" className="btn btn-secondary btn-sm" disabled={busy === r.id} onClick={() => onAction(r, "reject")}>Decline<span className="sr-only"> {r.requester}</span></button>
                  </div>
                ) : (
                  <button type="button" className="btn btn-quiet btn-sm" disabled={busy === r.id} onClick={() => onAction(r, "withdraw")}>Withdraw<span className="sr-only"> request for {r.dataset}</span></button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function RequestsPage() {
  const can = useCan();
  const decides = can("decide_requests");
  const [mine, setMine] = useState<AccessRequest[] | null>(null);
  const [incoming, setIncoming] = useState<AccessRequest[] | null>(null);
  const [show, setShow] = useState<"pending" | "">("pending");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const load = useCallback(() => {
    getMyRequests().then(setMine).catch((e) => setErr(msg(e)));
    if (decides) getIncoming(show).then(setIncoming).catch((e) => setErr(msg(e)));
  }, [decides, show]);
  useEffect(load, [load]);
  const act = async (r: AccessRequest, a: "approve" | "reject" | "withdraw") => {
    if (busy !== null) return;
    setErr(null);
    setBusy(r.id);
    try {
      if (a === "withdraw") await withdrawRequest(r.id);
      else await decideRequest(r.id, a === "approve");
      setNote(a === "withdraw" ? `Request for ${r.dataset} withdrawn.` : `${r.requester}'s request ${a === "approve" ? "approved" : "declined"}.`);
      load();
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <div>
      <PageHead title="Access requests" sub={decides ? "Requests from other institutes for your datasets, and the requests you sent." : "Requests you sent for datasets that need approval."} />
      <p className="sr-only" role="status" aria-live="polite">{note}</p>
      {err && <Alert tone="danger">{err}</Alert>}
      <div className="stack-lg">
        {decides && (
          <Panel
            title="Requests for your datasets"
            sub="Approving lets that person download every file of the dataset."
            actions={
              <div className="seg-tabs" role="group" aria-label="Show">
                <button type="button" className={show === "pending" ? "on" : ""} aria-pressed={show === "pending"} onClick={() => setShow("pending")}>Pending</button>
                <button type="button" className={show === "" ? "on" : ""} aria-pressed={show === ""} onClick={() => setShow("")}>All</button>
              </div>
            }
            flush
          >
            {!incoming ? <div className="panel-body"><Skeleton /></div> : incoming.length === 0 ? (
              <Empty title={show ? "No pending requests" : "No requests yet"} icon={<Inbox size={18} />}>When someone asks for one of your on-request datasets, it appears here.</Empty>
            ) : <RequestTable rows={incoming} incoming busy={busy} onAction={(r, a) => void act(r, a)} />}
          </Panel>
        )}
        <Panel title="Your requests" flush>
          {!mine ? <div className="panel-body"><Skeleton /></div> : mine.length === 0 ? (
            <Empty title="You have not requested any dataset" icon={<Inbox size={18} />}>Datasets marked “On request” in <Link to={EXPLORE}>Explore datasets</Link> have a Request access button.</Empty>
          ) : <RequestTable rows={mine} incoming={false} busy={busy} onAction={(r, a) => void act(r, a)} />}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ upload wizard

const STEPS = ["Details", "Files", "Access", "Review"] as const;

interface Queued {
  key: string;
  file: File;
  state: "waiting" | "uploading" | "done" | "failed";
  error?: string;
}

const NAME = /^[A-Za-z0-9][A-Za-z0-9 ._()-]*$/; // library.NAME on the server

function localCheck(f: File): string | null {
  if (f.name.length > 100 || !NAME.test(f.name) || f.name.includes("..")) return "Rename it: letters, digits, spaces and . _ ( ) - only";
  const ext = f.name.includes(".") ? f.name.split(".").pop()!.toLowerCase() : "";
  if (!KINDS.includes(ext)) return "Only .txt, .csv, .jsonl and .json files";
  if (f.size === 0) return "The file is empty";
  if (f.size > MAX_FILE) return "Larger than 2 MB";
  return null;
}

function Stepper({ step }: { step: number }) {
  return (
    <ol className="stepper" aria-label="Steps">
      {STEPS.map((s, i) => (
        <li key={s} className={i < step ? "done" : i === step ? "on" : ""} aria-current={i === step ? "step" : undefined}>
          <span className="n" aria-hidden>{i < step ? <Check size={14} /> : i + 1}</span>
          <span>{s}</span>
        </li>
      ))}
    </ol>
  );
}

export function UploadWizard() {
  if (!useUploads()) {
    return (
      <>
        <PageHead title="Upload dataset" />
        <Alert tone="info">Dataset uploads are turned off on this server. Existing datasets and files can still be browsed, downloaded and deleted.</Alert>
      </>
    );
  }
  return <Wizard />;
}

function Wizard() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const existing = Number(params.get("dataset")) || null;
  const [step, setStep] = useState(existing ? 1 : 0);
  const [datasetId, setDatasetId] = useState<number | null>(existing);
  const [fields, setFields] = useState<DatasetFields>({ title: "", summary: "", specialty: "", access: "request" });
  const [queue, setQueue] = useState<Queued[]>([]);
  const [declared, setDeclared] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (!existing) return;
    getLibDataset(existing)
      .then((d) => setFields({ title: d.title, summary: d.summary, specialty: d.specialty, access: d.access }))
      .catch((e) => setErr(msg(e)));
  }, [existing]);
  useEffect(() => headingRef.current?.focus(), [step]);

  const go = (n: number) => {
    setErr(null);
    setStep(n);
  };
  const saveDetails = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      if (datasetId) await updateLibDataset(datasetId, { title: fields.title, summary: fields.summary, specialty: fields.specialty });
      else setDatasetId((await createLibDataset(fields)).id);
      go(1);
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
    }
  };
  const add = (files: FileList | null) => {
    if (!files) return;
    const next = [...files].map((file, i): Queued => {
      const problem = localCheck(file);
      return { key: `${Date.now()}-${i}-${file.name}`, file, state: problem ? "failed" : "waiting", error: problem ?? undefined };
    });
    setQueue((q) => [...q, ...next]);
  };
  const uploadAll = async () => {
    if (!datasetId) return;
    setBusy(true);
    for (const item of queue.filter((q) => q.state === "waiting")) {
      setQueue((q) => q.map((x) => (x.key === item.key ? { ...x, state: "uploading" } : x)));
      try {
        await uploadLibFile(datasetId, item.file);
        setQueue((q) => q.map((x) => (x.key === item.key ? { ...x, state: "done" } : x)));
      } catch (e) {
        setQueue((q) => q.map((x) => (x.key === item.key ? { ...x, state: "failed", error: msg(e) } : x)));
      }
    }
    setBusy(false);
  };
  const saveAccess = async () => {
    if (!datasetId) return;
    setBusy(true);
    try {
      await updateLibDataset(datasetId, { access: fields.access });
      go(3);
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
    }
  };
  const finish = async (publish: boolean) => {
    if (!datasetId) return;
    setBusy(true);
    setErr(null);
    try {
      if (publish) await publishLibDataset(datasetId);
      navigate(`${EXPLORE}/${datasetId}`);
    } catch (e) {
      setErr(msg(e));
      setBusy(false);
    }
  };

  const done = queue.filter((q) => q.state === "done");
  const waiting = queue.filter((q) => q.state === "waiting").length;
  const missing = Boolean(existing) && err !== null && !fields.title;
  const heading = (t: string) => <h2 ref={headingRef} tabIndex={-1} className="step-h">{t}</h2>;

  return (
    <div>
      <PageHead title={existing ? "Add files" : "Upload a dataset"} sub="Publish a synthetic dataset for researchers at other institutes on this server." />
      <div className="wizard">
        <div className="stack-lg">
          <Stepper step={step} />
          <section className="panel">
            <div className="panel-body stack">
              {err && <Alert tone="danger">{missing ? "This dataset does not exist, or you cannot manage it." : err}</Alert>}
              {missing ? null : <>
              {existing && step === 1 && <Alert tone="info">Adding files returns a published dataset to draft. Publish it again from the Review step after declaring the new files synthetic.</Alert>}
              {step === 0 && (
                <form className="stack" onSubmit={(e) => void saveDetails(e)}>
                  {heading("Dataset details")}
                  <Field label="Title" hint="3–120 characters, e.g. “Synthetic cardiology discharge notes”." required>
                    {(f) => <input {...f} value={fields.title} maxLength={120} onChange={(e) => setFields({ ...fields, title: e.target.value })} />}
                  </Field>
                  <Field label="Summary" hint="What the documents are, how they were generated, and what they are useful for. 10–1,000 characters." required>
                    {(f) => <textarea {...f} rows={4} value={fields.summary} maxLength={1000} onChange={(e) => setFields({ ...fields, summary: e.target.value })} />}
                  </Field>
                  <Field label="Specialty" required>
                    {(f) => (
                      <select {...f} value={fields.specialty} onChange={(e) => setFields({ ...fields, specialty: e.target.value })}>
                        <option value="" disabled>Choose a specialty</option>
                        {SPECIALTIES.map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    )}
                  </Field>
                  <div className="row"><button className="btn btn-primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save and continue"}</button></div>
                  <p className="muted">This saves a draft that only your institute's owners and administrators can see.</p>
                </form>
              )}
              {step === 1 && (
                <div className="stack">
                  {heading("Add files")}
                  <SyntheticNote />
                  <div
                    className={`dropzone${dragging ? " over" : ""}`}
                    onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                    onDragLeave={() => setDragging(false)}
                    onDrop={(e) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files); }}
                  >
                    <Upload size={22} aria-hidden />
                    <p><strong>Drag files here</strong> or</p>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => inputRef.current?.click()}>Choose files</button>
                    <input ref={inputRef} className="sr-only" type="file" multiple accept=".txt,.csv,.jsonl,.json" tabIndex={-1} aria-hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
                    <small>.txt, .csv, .jsonl or .json · UTF-8 · up to 2 MB each · 50 per dataset · names use letters, digits, spaces and . _ ( ) -</small>
                  </div>
                  {queue.length > 0 && (
                    <ul className="queue" aria-label="Upload queue">
                      {queue.map((q) => (
                        <li key={q.key} className={q.state}>
                          <FileText size={16} aria-hidden />
                          <span className="name">{q.file.name}</span>
                          <span className="size">{formatBytes(q.file.size)}</span>
                          <span className="state">
                            {q.state === "waiting" && "Ready"}
                            {q.state === "uploading" && "Uploading…"}
                            {q.state === "done" && <><Check size={14} aria-hidden /> Uploaded</>}
                            {q.state === "failed" && <span className="err">{q.error}</span>}
                          </span>
                          {(q.state === "waiting" || q.state === "failed") && (
                            <button type="button" className="btn btn-quiet btn-sm" onClick={() => setQueue((all) => all.filter((x) => x.key !== q.key))}>Remove<span className="sr-only"> {q.file.name}</span></button>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="sr-only" role="status" aria-live="polite">{busy ? "Uploading files" : done.length ? `${done.length} uploaded` : ""}</p>
                  <div className="row">
                    {!existing && <button type="button" className="btn btn-quiet" onClick={() => go(0)}>Back</button>}
                    {(waiting > 0 || busy) && (
                      <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => void uploadAll()}>
                        {busy ? "Uploading…" : `Upload ${waiting} ${waiting === 1 ? "file" : "files"}`}
                      </button>
                    )}
                    <button type="button" className="btn btn-primary" disabled={busy || done.length === 0 || waiting > 0} onClick={() => go(existing ? 3 : 2)}>Continue</button>
                  </div>
                </div>
              )}
              {step === 2 && (
                <div className="stack">
                  {heading("Who can download")}
                  <fieldset className="choice-list">
                    <legend className="sr-only">Access</legend>
                    {(["request", "open"] as const).map((a) => (
                      <label key={a} className="choice">
                        <input type="radio" name="access" value={a} checked={fields.access === a} onChange={() => setFields({ ...fields, access: a })} />
                        <span>
                          <span className="t">{a === "request" ? "On request" : "Open access"}</span>
                          <span className="d">{a === "request" ? "Anyone can find it; downloading needs a request your administrators approve." : "Any signed-in user of this server can download it."}</span>
                        </span>
                      </label>
                    ))}
                  </fieldset>
                  <div className="row">
                    <button type="button" className="btn btn-quiet" onClick={() => go(1)}>Back</button>
                    <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void saveAccess()}>Continue</button>
                  </div>
                </div>
              )}
              {step === 3 && (
                <div className="stack">
                  {heading("Review and publish")}
                  <dl className="facts def">
                    <div><dt>Title</dt><dd>{fields.title}</dd></div>
                    <div><dt>Specialty</dt><dd>{fields.specialty}</dd></div>
                    <div><dt>Access</dt><dd>{fields.access === "open" ? "Open access" : "On request"}</dd></div>
                    <div><dt>Uploaded now</dt><dd>{done.length} {done.length === 1 ? "file" : "files"}, {formatBytes(done.reduce((a, q) => a + q.file.size, 0))}</dd></div>
                  </dl>
                  <label className="check">
                    <input type="checkbox" checked={declared} onChange={(e) => setDeclared(e.target.checked)} />
                    <span>Every file in this dataset is synthetic and contains no real patient data or real people's details. My username and the time are recorded with this declaration.</span>
                  </label>
                  <div className="row">
                    <button type="button" className="btn btn-quiet" onClick={() => go(existing ? 1 : 2)}>Back</button>
                    <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => void finish(false)}>Keep as draft</button>
                    <button type="button" className="btn btn-primary" disabled={busy || !declared} onClick={() => void finish(true)}>Publish dataset</button>
                  </div>
                </div>
              )}
              </>}
            </div>
          </section>
        </div>
        <aside className="panel wizard-aside" aria-label="What is accepted">
          <div className="panel-head"><h2>Accepted files</h2></div>
          <ul className="plain">
            <li><strong>Text</strong> .txt, one or more documents</li>
            <li><strong>Tables</strong> .csv, parsed on upload</li>
            <li><strong>JSON</strong> .json or .jsonl (one object per line), parsed on upload</li>
            <li>UTF-8, up to 2 MB per file, 50 files per dataset, 200 MB per institute</li>
            <li>No archives, images, PDFs or Office files</li>
          </ul>
        </aside>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ file library

function LibraryFiles() {
  const uploads = useUploads();
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState<LibraryResult | null>(null);
  const [text, setText] = useState(params.get("q") ?? "");
  const [selected, setSelected] = useState<number[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const key = params.toString();
  const get = (k: string) => params.get(k) ?? "";
  const set = useCallback((patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k);
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  }, [params, setParams]);
  const load = useCallback(() => {
    const p = Object.fromEntries(new URLSearchParams(key));
    delete p.tab;
    getLibrary(p).then((r) => { setData(r); setSelected([]); }).catch((e) => setErr(msg(e)));
  }, [key]);
  useEffect(load, [load]);
  useEffect(() => {
    if (text === get("q")) return undefined;
    const id = setTimeout(() => set({ q: text }), SEARCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [text, params, set]);

  const all = data?.items.map((f) => f.id) ?? [];
  const allOn = all.length > 0 && all.every((id) => selected.includes(id));
  const [deleting, setDeleting] = useState(false);
  const remove = async () => {
    setDeleting(true);
    try {
      const r = await deleteLibFiles(selected);
      setNote(`${r.deleted} ${r.deleted === 1 ? "file" : "files"} deleted.`);
      setConfirm(false);
      load();
    } catch (e) {
      setErr(msg(e));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <Panel
      title="Files"
      sub={data ? `${formatBytes(data.used_bytes)} of ${formatBytes(data.quota_bytes)} used by your institute.` : undefined}
      actions={uploads && <Link className="btn btn-primary btn-sm" to="/workspace/upload"><Upload size={14} aria-hidden /> Upload dataset</Link>}
      flush
    >
      <div className="panel-body filters-body">
        <div className="filterbar" role="search" aria-label="Filter files">
          <label className="search">
            <Search size={16} aria-hidden />
            <span className="sr-only">Search files</span>
            <input type="search" value={text} maxLength={100} placeholder="Search by file or dataset name" onChange={(e) => setText(e.target.value)} />
          </label>
          <label className="sr-only" htmlFor="l-kind">File type</label>
          <select id="l-kind" value={get("kind")} onChange={(e) => set({ kind: e.target.value })}>
            <option value="">All types</option>
            {KINDS.map((k) => <option key={k} value={k}>{k.toUpperCase()}</option>)}
          </select>
          <label className="sr-only" htmlFor="l-ds">Dataset</label>
          <select id="l-ds" value={get("dataset")} onChange={(e) => set({ dataset: e.target.value })}>
            <option value="">All datasets</option>
            {data?.datasets.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
          </select>
        </div>
        <div className="filter-status">
          <span role="status" aria-live="polite" aria-atomic="true">{data ? `${data.total} ${data.total === 1 ? "file" : "files"}` : ""}{note ? ` · ${note}` : ""}</span>
        </div>
        {selected.length > 0 && (
          <div className="bulkbar" role="group" aria-label="Selected files">
            <span>{selected.length} selected</span>
            {!confirm ? (
              <button type="button" className="btn btn-danger btn-sm" onClick={() => setConfirm(true)}><Trash2 size={14} aria-hidden /> Delete</button>
            ) : (
              <>
                <span className="confirm-q">Delete {selected.length} {selected.length === 1 ? "file" : "files"} for good? A published dataset left with no files returns to draft.</span>
                <button type="button" className="btn btn-danger btn-sm" disabled={deleting} onClick={() => void remove()}>{deleting ? "Deleting…" : "Delete"}</button>
                <button type="button" className="btn btn-quiet btn-sm" onClick={() => setConfirm(false)}>Cancel</button>
              </>
            )}
          </div>
        )}
      </div>
      {err && <div className="panel-body"><Alert tone="danger">{err}</Alert></div>}
      {!data && !err && <div className="panel-body"><Skeleton label="Loading files" /></div>}
      {data && data.items.length === 0 && (
        <Empty title={key.replace(/(^|&)tab=[^&]*/, "") ? "No files match" : "No files yet"} icon={<FileText size={18} />}>
          Upload a synthetic dataset to start your library.
        </Empty>
      )}
      {data && data.items.length > 0 && (
        <>
          <div className="table-wrap">
            <table className="table stackable files-table">
              <thead>
                <tr>
                  <th className="sel"><input type="checkbox" aria-label="Select all files on this page" checked={allOn} onChange={() => setSelected(allOn ? [] : all)} /></th>
                  <th>Name</th><th>Dataset</th><th className="hide-sm">Type</th><th className="num">Size</th><th>Uploaded</th><th><span className="sr-only">Download</span></th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((f) => (
                  <tr key={f.id} className={selected.includes(f.id) ? "selected" : undefined}>
                    <td className="sel"><input type="checkbox" aria-label={`Select ${f.name}`} checked={selected.includes(f.id)} onChange={() => setSelected(selected.includes(f.id) ? selected.filter((x) => x !== f.id) : [...selected, f.id])} /></td>
                    <td className="who wide">{f.name}</td>
                    <td className="f-ds" data-label="Dataset"><Link to={`${EXPLORE}/${f.dataset_id}`}>{f.dataset}</Link>{f.status === "draft" && <span className="sub">Draft</span>}</td>
                    <td className="hide-sm"><span className="kind">{f.kind.toUpperCase()}</span></td>
                    <td className="num f-size" data-label="Size">{formatBytes(f.size)}</td>
                    <td className="when f-when" data-label="Uploaded"><When iso={f.uploaded} />{f.uploaded_by && <span className="sub">by {f.uploaded_by}</span>}</td>
                    <td className="actions-cell"><a className="btn btn-quiet btn-sm" href={libFileUrl(f.id)} download><Download size={14} aria-hidden /><span className="sr-only">Download {f.name}</span></a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="panel-foot"><Pager page={data.page} total={data.total} size={data.page_size} onPage={(p) => set({ page: String(p) })} /></div>
        </>
      )}
    </Panel>
  );
}

function LibraryDatasets() {
  const uploads = useUploads();
  const [data, setData] = useState<BrowseResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    browseDatasets({ mine: true }).then(setData).catch((e) => setErr(msg(e)));
  }, []);
  return (
    <Panel title="Your institute's datasets" actions={uploads && <Link className="btn btn-primary btn-sm" to="/workspace/upload"><Upload size={14} aria-hidden /> Upload dataset</Link>} flush>
      {err && <div className="panel-body"><Alert tone="danger">{err}</Alert></div>}
      {!data && !err && <div className="panel-body"><Skeleton /></div>}
      {data && data.items.length === 0 && <Empty title="No datasets yet" icon={<Database size={18} />}>Upload a synthetic dataset to publish it for other institutes.</Empty>}
      {data && data.items.length > 0 && (
        <div className="table-wrap">
          <table className="table stackable">
            <thead><tr><th>Dataset</th><th>Status</th><th>Access</th><th className="num">Files</th><th className="num">Size</th><th>Updated</th></tr></thead>
            <tbody>
              {data.items.map((d) => (
                <tr key={d.id}>
                  <td className="who wide"><Link to={`${EXPLORE}/${d.id}`}>{d.title}</Link><span className="sub">{d.specialty}</span></td>
                  <td data-label="Status">{d.status === "published" ? <span className="badge ok">Published</span> : <span className="badge planned">Draft</span>}</td>
                  <td data-label="Access">{d.access === "open" ? "Open" : "On request"}</td>
                  <td className="num" data-label="Files">{d.files}</td>
                  <td className="num" data-label="Size">{formatBytes(d.bytes)}</td>
                  <td className="when" data-label="Updated"><When iso={d.updated} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

export function FileLibrary() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "datasets" ? "datasets" : "files";
  const show = (t: string): ReactNode => (
    <button type="button" className={tab === t ? "on" : ""} aria-pressed={tab === t} onClick={() => setParams(t === "files" ? {} : { tab: t }, { replace: true })}>
      {t === "files" ? "Files" : "Datasets"}
    </button>
  );
  return (
    <div>
      <PageHead title="File library" sub="Every file your institute has uploaded, and the datasets they belong to." actions={<div className="seg-tabs" role="group" aria-label="Show">{show("files")}{show("datasets")}</div>} />
      {tab === "files" ? <LibraryFiles /> : <LibraryDatasets />}
    </div>
  );
}
