// Account screens for the server app (plans 001 and 002): sign-in, password change,
// institute policy, users and roles, audit. Layout refined in plan 003 (Part A); behaviour unchanged.
import { Trash2, UserPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  type AdminEvent,
  type AuditRow,
  type Me,
  type Mode,
  type Policy,
  type Role,
  type UserRow,
  ROLE_LABEL,
  addUser,
  changePassword,
  deleteUser,
  getActivity,
  getAdminEvents,
  getAudit,
  getPolicy,
  getUsers,
  login,
  putPolicy,
} from "./api";
import { Alert, Empty, EntityChips, ENTITY_ORDER, PageHead, Panel, Skeleton, When } from "./ui";

const LABELS = ENTITY_ORDER;
export const SYSTEMS: Record<string, string> = { hybrid: "Hybrid v2.0 (OpenMed PII + rules, 19 types)", hybrid_v1: "Hybrid v1.2 (RoBERTa + rules, 9 types)", onnx: "RoBERTa only", regex: "Regex rules" };
const SYSTEM_SHORT: Record<string, string> = { hybrid: "Hybrid v2.0", hybrid_v1: "Hybrid v1.2", onnx: "RoBERTa", regex: "Regex" };
// Figures from docs/EXPERIMENTS.md: v2.0 from E-020 (held-out synthetic eval-v2, 19 types);
// the others from the v1 dev split (E-007, E-009, E-001), the same ones the reports page shows.
const SYSTEM_HELP: Record<string, string> = {
  hybrid: "Recommended. 19 types. On a held-out synthetic set, before its last rule: strict F1 0.976, 74 of 260,883 identifier characters missed.",
  hybrid_v1: "The previous model, 9 types: strict F1 0.996 and 7 of 105,050 characters missed on the v1 development set.",
  onnx: "The fine-tuned model without the rule layer: strict F1 0.984, 13 characters missed.",
  regex: "Fast pattern rules only: strict F1 0.980, but 2,414 characters missed.",
};
export const MODE_HELP: Record<Mode, string> = {
  label: "Replace each entity with its type, e.g. [PATIENT].",
  mask: "Replace every character with █ — keeps layout and length.",
  surrogate: "Replace with realistic fake values, consistent within the note.",
};
const MODES: Mode[] = ["label", "mask", "surrogate"];
const ROLE_HELP: Array<[Role, string]> = [
  ["owner", "Everything an administrator can do, plus managing administrators."],
  ["admin", "Manages users, the redaction policy and the audit log."],
  ["reviewer", "Processes documents and reads the audit log and reports."],
  ["researcher", "Processes documents under the policy."],
  ["viewer", "Reads institute totals only."],
];

export function SignIn({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await login(username.trim(), password));
    } catch (err) {
      setError((err as Error).message);
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="form" aria-label="Sign in">
      <label className="field">
        <span>Username or email</span>
        <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
      </label>
      <label className="field">
        <span>Password</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
      </label>
      {error && <div className="error" role="alert" style={{ marginTop: 0 }}>{error}</div>}
      <button className="btn btn-primary btn-lg" type="submit" disabled={busy || !username || !password}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}

/** One-line statement of the policy, shown above the editor for signed-in users. */
export function PolicyBar({ policy, canEdit }: { policy: Policy; canEdit: boolean }) {
  const off = LABELS.filter((l) => !policy.labels.includes(l));
  return (
    <div className="policy-bar" role="note" aria-label="Institute policy">
      <span>
        Redacting under your institute's policy: <strong>{SYSTEMS[policy.system] ?? policy.system}</strong>,{" "}
        <strong>{policy.mode}{policy.mode === "label" && policy.indexed ? " (numbered)" : ""}</strong>,{" "}
        <strong>{LABELS.length - off.length} of {LABELS.length}</strong> entity types.
      </span>
      {off.length > 0 && <span>Left in the text: <EntityChips labels={off} off={off} /></span>}
      {canEdit && <Link to="/workspace/settings">Change policy</Link>}
    </div>
  );
}

/** Read-only policy for roles that cannot change it. */
export function PolicyView({ policy }: { policy: Policy }) {
  const off = LABELS.filter((l) => !policy.labels.includes(l));
  return (
    <Panel title="Institute redaction policy" sub="Set by your institute's administrators. It applies to every document you process.">
      <div className="setting">
        <div><h3>What is redacted</h3></div>
        <div><EntityChips labels={LABELS} off={off} /></div>
      </div>
      <div className="setting">
        <div><h3>How values are replaced</h3></div>
        <div><strong style={{ textTransform: "capitalize" }}>{policy.mode}</strong><p className="muted">{MODE_HELP[policy.mode]}</p></div>
      </div>
      <div className="setting">
        <div><h3>Detection system</h3></div>
        <div><strong>{SYSTEMS[policy.system] ?? policy.system}</strong><p className="muted">{SYSTEM_HELP[policy.system]}</p></div>
      </div>
    </Panel>
  );
}

const samePolicy = (a: Policy, b: Policy) =>
  a.mode === b.mode && a.system === b.system && a.indexed === b.indexed && [...a.labels].sort().join() === [...b.labels].sort().join();

export function PolicyPage({ onSaved }: { onSaved: (p: Policy) => void }) {
  const [saved, setSaved] = useState<Policy | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    getPolicy()
      .then((p) => { if (live) { setSaved(p); setPolicy(p); } })
      .catch((e: Error) => live && setMsg({ ok: false, text: e.message }));
    return () => {
      live = false;
    };
  }, []);
  if (!policy || !saved) {
    return (
      <Panel title="Institute redaction policy">
        {msg ? <Alert tone="danger">{msg.text}</Alert> : <Skeleton rows={5} label="Loading the policy" />}
      </Panel>
    );
  }

  const dirty = !samePolicy(policy, saved);
  const toggle = (l: string) =>
    setPolicy({ ...policy, labels: policy.labels.includes(l) ? policy.labels.filter((x) => x !== l) : [...policy.labels, l] });
  const save = async () => {
    setBusy(true);
    try {
      const next = await putPolicy({ labels: policy.labels, mode: policy.mode, system: policy.system, indexed: policy.indexed });
      setSaved(next);
      setPolicy(next);
      onSaved(next);
      setMsg({ ok: true, text: "Saved. Every user of your institute now redacts with this policy." });
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Institute redaction policy" sub="Applies to every redaction by your institute's users. Unticked entity types are left in the text.">
      <div className="setting">
        <div>
          <h3>What is redacted</h3>
          <p>Patient and staff names are always redacted.</p>
        </div>
        <fieldset className="choice-list cols-3">
          <legend className="sr-only">Entity types redacted</legend>
          {LABELS.map((l) => {
            const locked = policy.locked_labels.includes(l);
            return (
              <label key={l} className="choice tile">
                <input type="checkbox" checked={policy.labels.includes(l)} disabled={locked} onChange={() => toggle(l)} />
                <span className="t">{l}{locked && <span className="d" style={{ display: "inline", marginLeft: 6 }}>always</span>}</span>
              </label>
            );
          })}
        </fieldset>
      </div>
      <div className="setting">
        <div>
          <h3>How values are replaced</h3>
          <p>What a reader of the redacted text sees in place of each entity.</p>
        </div>
        <div className="stack">
          <fieldset className="choice-list">
            <legend className="sr-only">Replacement mode</legend>
            {MODES.map((m) => (
              <label key={m} className="choice">
                <input type="radio" name="mode" checked={policy.mode === m} onChange={() => setPolicy({ ...policy, mode: m })} />
                <span><span className="t" style={{ textTransform: "capitalize" }}>{m}</span><span className="d">{MODE_HELP[m]}</span></span>
              </label>
            ))}
          </fieldset>
          {policy.mode === "label" && (
            <label className="check">
              <input type="checkbox" checked={policy.indexed} onChange={(e) => setPolicy({ ...policy, indexed: e.target.checked })} />
              Number repeated values ([PATIENT_1], [PATIENT_2]…)
            </label>
          )}
        </div>
      </div>
      <div className="setting">
        <div>
          <h3>Detection system</h3>
          <p>Figures are from the synthetic development benchmark, not from your documents.</p>
        </div>
        <fieldset className="choice-list">
          <legend className="sr-only">Detection system</legend>
          {Object.entries(SYSTEMS).map(([k, v]) => (
            <label key={k} className="choice">
              <input type="radio" name="system" checked={policy.system === k} onChange={() => setPolicy({ ...policy, system: k })} />
              <span><span className="t">{v}</span><span className="d">{SYSTEM_HELP[k]}</span></span>
            </label>
          ))}
        </fieldset>
      </div>
      {(dirty || msg) && (
        <div className="savebar">
          <div className="stack" style={{ gap: 4 }}>
            {dirty && <span>You have unsaved changes to the policy.</span>}
            {msg && !msg.ok && <span className="err" role="alert" style={{ color: "var(--danger)" }}>Not saved: {msg.text}</span>}
            {msg?.ok && !dirty && <span role="status">{msg.text}</span>}
          </div>
          {dirty && (
            <div className="row">
              <button className="btn btn-quiet" type="button" onClick={() => { setPolicy(saved); setMsg(null); }} disabled={busy}>Discard</button>
              <button className="btn btn-primary" type="button" onClick={() => void save()} disabled={busy}>{busy ? "Saving…" : "Save policy"}</button>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}

/** Roles this account may assign: never owner; admin only with manage_admins (server-enforced). */
function assignable(me: Me): Role[] {
  const roles: Role[] = ["reviewer", "researcher", "viewer"];
  return me.user.permissions.includes("manage_admins") ? ["admin", ...roles] : roles;
}

function AddUserForm({ roles, onDone, onCancel }: { roles: Role[]; onDone: (msg: string) => Promise<void>; onCancel: () => void }) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("researcher");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addUser(username.trim().toLowerCase(), password, role, email.trim().toLowerCase() || null);
      await onDone("Account created. Give the temporary password to the person directly (not by email); they must change it at first sign-in.");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Add a user" sub="The person signs in with this username and must replace the temporary password first." actions={<button className="btn btn-quiet btn-sm" type="button" onClick={onCancel} aria-label="Close the add-user form"><X size={16} aria-hidden /></button>}>
      <form onSubmit={add} className="form-grid">
        <label className="field">
          <span>Username</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" required autoFocus />
        </label>
        <label className="field">
          <span>Email <span className="muted">(optional)</span></span>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
          <small>Lets the person sign in with their email too.</small>
        </label>
        <label className="field">
          <span>Temporary password</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" minLength={10} required />
          <small>At least 10 characters. Share it in person, not by email.</small>
        </label>
        <label className="field">
          <span>Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
          <small>{ROLE_HELP.find(([r]) => r === role)?.[1]}</small>
        </label>
        {error && <div className="span-2"><Alert tone="danger">{error}</Alert></div>}
        <div className="span-2 row">
          <button className="btn btn-primary" type="submit" disabled={busy || !username.trim() || password.length < 10}>{busy ? "Creating…" : "Create account"}</button>
          <button className="btn btn-quiet" type="button" onClick={onCancel}>Cancel</button>
        </div>
      </form>
    </Panel>
  );
}

export function UsersPage({ me }: { me: Me }) {
  const [users, setUsers] = useState<UserRow[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const wasAdding = useRef(false);
  const reload = () => getUsers().then(setUsers).catch((e: Error) => setMsg({ ok: false, text: e.message }));
  useEffect(() => {
    void reload();
  }, []);
  // When the add-user form closes, return focus to the button that opened it.
  useEffect(() => {
    if (wasAdding.current && !adding) addButton.current?.focus();
    wasAdding.current = adding;
  }, [adding]);
  const roles = assignable(me);
  const removable = (u: UserRow) =>
    u.id !== me.user.id && u.role !== "owner" && (u.role !== "admin" || roles.includes("admin"));

  const remove = async (u: UserRow) => {
    if (!confirm(`Delete ${u.username}? They will be signed out and cannot sign in again.`)) return;
    try {
      await deleteUser(u.id);
      setMsg({ ok: true, text: `${u.username} was deleted.` });
      await reload();
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    }
  };
  const pending = users?.filter((u) => u.must_change_password).length ?? 0;

  return (
    <>
      <PageHead
        title="Users & roles"
        sub="Who can work in this institute and what each person may do. Permissions are enforced by the server."
        actions={<button ref={addButton} className="btn btn-primary" type="button" disabled={adding} onClick={() => { setAdding(true); setMsg(null); }}><UserPlus size={16} aria-hidden /> Add user</button>}
      />
      <div className="stack-lg">
        {adding && (
          <AddUserForm
            roles={roles}
            onCancel={() => setAdding(false)}
            onDone={async (text) => { setAdding(false); setMsg({ ok: true, text }); await reload(); }}
          />
        )}
        {msg && <Alert tone={msg.ok ? "success" : "danger"}>{msg.text}</Alert>}
        <Panel
          title={users ? `${users.length} ${users.length === 1 ? "account" : "accounts"}` : "Accounts"}
          sub={pending > 0 ? `${pending} awaiting first sign-in.` : undefined}
          flush
        >
          {!users && !msg && <Skeleton rows={4} label="Loading users" />}
          {users && (
            <div className="table-wrap">
              <table className="table stackable">
                <thead>
                  <tr><th>User</th><th>Role</th><th>Status</th><th>Created</th><th><span className="sr-only">Actions</span></th></tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="wide who">{u.username}{u.id === me.user.id && <span className="muted"> (you)</span>}<span className="sub">{u.email ?? "No email"}</span></td>
                      <td data-label="Role">{ROLE_LABEL[u.role]}</td>
                      <td data-label="Status">{u.must_change_password ? <span className="badge planned">Awaiting first sign-in</span> : <span className="badge ok">Active</span>}</td>
                      <td className="num" data-label="Created" style={{ textAlign: "left" }}>{u.created.slice(0, 10)}</td>
                      <td className="actions-cell">{removable(u) && <button className="btn btn-quiet btn-sm row-delete" type="button" onClick={() => void remove(u)} aria-label={`Delete ${u.username}`}><Trash2 size={15} aria-hidden /> Delete</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
        <Panel title="What each role can do" sub={roles.includes("admin") ? "You can assign any role except owner." : "Only the institute owner can add or remove administrators."} flush>
          <dl className="facts def">
            {ROLE_HELP.map(([r, text]) => (
              <div key={r}><dt>{ROLE_LABEL[r]}</dt><dd>{text}</dd></div>
            ))}
          </dl>
        </Panel>
      </div>
    </>
  );
}

/** Change the password. Forced at first sign-in for accounts whose password someone else
 * chose; the server ends every session and issues a fresh one (plan 002). */
export function ChangePassword({ forced, onChanged }: { forced: boolean; onChanged: (me: Me) => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const mismatch = repeat.length > 0 && next !== repeat;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setMsg(null);
    try {
      const me = await changePassword(current, next);
      setCurrent("");
      setNext("");
      setRepeat("");
      setMsg({ ok: true, text: "Password changed. Other sessions of this account were signed out." });
      onChanged(me);
    } catch (err) {
      setMsg({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      {forced && (
        <>
          <h1 style={{ fontSize: 24 }}>Choose your own password</h1>
          <p className="muted">
            Your account was created with a temporary password. Choose a new one (at least 10 characters) to continue.
          </p>
        </>
      )}
      <form onSubmit={submit} className="form" aria-label={forced ? "Choose your own password" : "Change password"}>
        <label className="field">
          <span>{forced ? "Temporary password" : "Current password"}</span>
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
        </label>
        <label className="field">
          <span>New password</span>
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" minLength={10} maxLength={256} required />
          <small>At least 10 characters. Changing it signs out your other sessions.</small>
        </label>
        <label className="field">
          <span>Repeat the new password</span>
          <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" aria-invalid={mismatch} aria-describedby={mismatch ? "pw-mismatch" : undefined} required />
          {mismatch && <span className="err" id="pw-mismatch" role="alert">The passwords do not match.</span>}
        </label>
        <div className="row">
          <button className="btn btn-primary" type="submit" disabled={busy || mismatch || !current || next.length < 10}>
            {busy ? "Saving…" : "Change password"}
          </button>
        </div>
        {msg && <Alert tone={msg.ok ? "success" : "danger"}>{msg.text}</Alert>}
      </form>
    </div>
  );
}

function RedactionTable({ rows, mine }: { rows: AuditRow[]; mine: boolean }) {
  return (
    <div className="table-wrap">
      <table className="table stackable">
        <thead>
          <tr><th>When (UTC)</th>{!mine && <th>User</th>}<th className="hide-sm">System · mode</th><th className="num">Characters</th><th className="num">Entities</th><th>Types found</th></tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={`${r.at}-${i}`}>
              <td className="when" data-label="When (UTC)"><When iso={r.at} /></td>
              {!mine && <td className="who" data-label="User">{r.username ?? "(deleted)"}</td>}
              <td className="hide-sm" data-label="System · mode">{SYSTEM_SHORT[r.system] ?? r.system} · {r.mode}</td>
              <td className="num" data-label="Characters">{r.chars.toLocaleString()}</td>
              <td className="num" data-label="Entities">{Object.values(r.counts).reduce((a, b) => a + b, 0)}{r.reviewed && <span className="muted" title="Spans reviewed and corrected by the user; detection was skipped"> · reviewed</span>}</td>
              <td className="wide" data-label="Types found">{Object.keys(r.counts).length ? <EntityChips counts={r.counts} max={4} /> : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** "policy_updated" -> "Policy updated" */
const sentence = (action: string) => { const t = action.replaceAll("_", " "); return t[0].toUpperCase() + t.slice(1); };

function AdminTable({ events }: { events: AdminEvent[] }) {
  return (
    <div className="table-wrap">
      <table className="table stackable">
        <thead>
          <tr><th>When (UTC)</th><th>By</th><th>Action</th><th className="num">Target user id</th></tr>
        </thead>
        <tbody>
          {events.map((ev, i) => (
            <tr key={`${ev.at}-${i}`}>
              <td className="when" data-label="When (UTC)"><When iso={ev.at} /></td>
              <td className="who" data-label="By">{ev.actor ?? "(deleted)"}</td>
              <td data-label="Action">{sentence(ev.action)}</td>
              <td className="num" data-label="Target user id">{ev.target_id ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AuditPage({ mine }: { mine: boolean }) {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [events, setEvents] = useState<AdminEvent[] | null>(mine ? [] : null);
  const [tab, setTab] = useState<"redactions" | "admin">("redactions");
  const [msg, setMsg] = useState<string | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);
  useEffect(() => {
    let live = true; // ignore late answers after unmount or a change of scope
    (mine ? getActivity() : getAudit()).then((r) => live && setRows(r)).catch((e: Error) => live && setMsg(e.message));
    if (!mine) getAdminEvents().then((e) => live && setEvents(e)).catch((e: Error) => live && setEventsError(e.message));
    return () => {
      live = false;
    };
  }, [mine]);

  const showAdmin = !mine && tab === "admin";
  // A view switch, not an ARIA tab widget: plain toggle buttons with aria-pressed.
  const tabs = !mine && (
    <div className="seg-tabs" role="group" aria-label="Show">
      <button type="button" aria-pressed={tab === "redactions"} className={tab === "redactions" ? "on" : ""} onClick={() => setTab("redactions")}>
        Redactions{rows && <span className="c">{rows.length}</span>}
      </button>
      <button type="button" aria-pressed={tab === "admin"} className={tab === "admin" ? "on" : ""} onClick={() => setTab("admin")}>
        Admin actions{events && <span className="c">{events.length}</span>}
      </button>
    </div>
  );

  return (
    <>
      <PageHead
        title={mine ? "My activity" : "Audit log"}
        sub={mine
          ? "Every document you redacted, as counts. The text itself is never stored."
          : "Every redaction and administrative action in your institute. Counts only: document text is never stored."}
        actions={tabs || undefined}
      />
      {msg && <Alert tone="danger">{msg}</Alert>}
      <Panel
        title={showAdmin ? "Admin actions" : "Redactions"}
        sub={showAdmin ? "Account and policy changes, newest first (up to 200)." : `Newest first (up to ${mine ? 50 : 200}).`}
        flush
      >
        {!showAdmin && !rows && !msg && <Skeleton rows={5} label="Loading activity" />}
        {!showAdmin && rows && rows.length === 0 && (
          <Empty title="No redactions yet">{mine ? <>Documents you process appear here. <Link to="/workspace/process">Process a document</Link></> : "Redactions by anyone in your institute appear here."}</Empty>
        )}
        {!showAdmin && rows && rows.length > 0 && <RedactionTable rows={rows} mine={mine} />}
        {showAdmin && eventsError && <div className="panel-body"><Alert tone="danger">Could not load admin actions: {eventsError}</Alert></div>}
        {showAdmin && !events && !eventsError && <Skeleton rows={3} />}
        {showAdmin && events && events.length === 0 && <Empty title="No admin actions yet">Creating or deleting users, changing the policy and operator password resets are recorded here.</Empty>}
        {showAdmin && events && events.length > 0 && <AdminTable events={events} />}
      </Panel>
    </>
  );
}
