// Account screens for the server app (plan 001): sign-in, institute policy, users, audit.
import { useEffect, useState } from "react";
import {
  type AdminEvent,
  type AuditRow,
  type Me,
  type Mode,
  type Policy,
  type UserRow,
  addUser,
  deleteUser,
  getActivity,
  getAdminEvents,
  getAudit,
  getPolicy,
  getUsers,
  login,
  putPolicy,
} from "./api";

const LABELS = ["PATIENT", "STAFF", "DATE", "PHONE", "EMAIL", "CNIC", "ID", "ADDRESS", "HOSPITAL"];
const SYSTEMS: Record<string, string> = { hybrid: "Hybrid (RoBERTa + rules)", onnx: "RoBERTa only", regex: "Regex rules" };
const MODES: Mode[] = ["label", "mask", "surrogate"];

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
    <section className="card narrow">
      <h2>Sign in</h2>
      <p className="muted">
        Institute accounts redact under their institute's policy. Accounts are created by an administrator
        (<code>privymed-admin</code>) — there is no public sign-up.
      </p>
      <form onSubmit={submit} className="form">
        <label className="field">
          <span>Username</span>
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label className="field">
          <span>Password</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        </label>
        <button className="primary" type="submit" disabled={busy || !username || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        {error && <div className="error" role="alert">{error}</div>}
      </form>
    </section>
  );
}

export function PolicySummary({ policy }: { policy: Policy }) {
  return (
    <div className="policy-summary">
      <strong>Your institute's policy</strong>
      <div className="muted">
        {SYSTEMS[policy.system] ?? policy.system} · {policy.mode}
        {policy.mode === "label" && policy.indexed ? " (numbered)" : ""}
      </div>
      <div className="legend">
        {LABELS.map((l) => (
          <span key={l} className={`pill ${policy.labels.includes(l) ? `ent-${l}` : "off"}`} title={policy.labels.includes(l) ? "redacted" : "not redacted"}>
            {l}
          </span>
        ))}
      </div>
    </div>
  );
}

export function PolicyPage({ onSaved }: { onSaved: (p: Policy) => void }) {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    getPolicy().then(setPolicy).catch((e: Error) => setMsg(e.message));
  }, []);
  if (!policy) return <section className="card">{msg ?? "Loading…"}</section>;

  const toggle = (l: string) =>
    setPolicy({ ...policy, labels: policy.labels.includes(l) ? policy.labels.filter((x) => x !== l) : [...policy.labels, l] });
  const save = async () => {
    try {
      const saved = await putPolicy({ labels: policy.labels, mode: policy.mode, system: policy.system, indexed: policy.indexed });
      setPolicy(saved);
      onSaved(saved);
      setMsg("Saved. Every user of your institute now redacts with this policy.");
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <section className="card">
      <h2>Redaction policy</h2>
      <p className="muted">Applies to every redaction by your institute's users. Unticked types are left in the text.</p>
      <fieldset className="checks">
        <legend>Entity types redacted</legend>
        {LABELS.map((l) => {
          const locked = policy.locked_labels.includes(l);
          return (
            <label key={l} className="check">
              <input type="checkbox" checked={policy.labels.includes(l)} disabled={locked} onChange={() => toggle(l)} />
              {l}
              {locked && <span className="muted"> (always redacted)</span>}
            </label>
          );
        })}
      </fieldset>
      <div className="controls">
        <label className="field">
          <span>Mode</span>
          <select value={policy.mode} onChange={(e) => setPolicy({ ...policy, mode: e.target.value as Mode })}>
            {MODES.map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>System</span>
          <select value={policy.system} onChange={(e) => setPolicy({ ...policy, system: e.target.value })}>
            {Object.entries(SYSTEMS).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="check">
        <input type="checkbox" checked={policy.indexed} onChange={(e) => setPolicy({ ...policy, indexed: e.target.checked })} />
        Number repeated values in label mode
      </label>
      <div className="actions">
        <button className="primary" type="button" onClick={() => void save()}>Save policy</button>
      </div>
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

export function UsersPage({ me }: { me: Me }) {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"admin" | "user">("user");
  const [msg, setMsg] = useState<string | null>(null);
  const reload = () => getUsers().then(setUsers).catch((e: Error) => setMsg(e.message));
  useEffect(() => {
    void reload();
  }, []);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await addUser(username.trim().toLowerCase(), password, role);
      setUsername("");
      setPassword("");
      setMsg("Account created. Share the password with the person directly, not by email.");
      await reload();
    } catch (err) {
      setMsg((err as Error).message);
    }
  };
  const remove = async (u: UserRow) => {
    if (!confirm(`Delete ${u.username}?`)) return;
    try {
      await deleteUser(u.id);
      await reload();
    } catch (err) {
      setMsg((err as Error).message);
    }
  };

  return (
    <section className="card">
      <h2>Users of {me.institute.name}</h2>
      <table className="table">
        <thead>
          <tr><th>Username</th><th>Role</th><th>Created</th><th /></tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td>
              <td>{u.role}</td>
              <td>{u.created.slice(0, 10)}</td>
              <td>{u.id !== me.user.id && <button className="ghost small" type="button" onClick={() => void remove(u)}>Delete</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <form onSubmit={add} className="form inline">
        <input placeholder="username" value={username} onChange={(e) => setUsername(e.target.value)} aria-label="New username" required />
        <input placeholder="password (10+ characters)" type="password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="New password" autoComplete="new-password" required />
        <select value={role} onChange={(e) => setRole(e.target.value as "admin" | "user")} aria-label="Role">
          <option value="user">user</option>
          <option value="admin">admin</option>
        </select>
        <button className="primary" type="submit">Add user</button>
      </form>
      {msg && <p className="muted" role="status">{msg}</p>}
    </section>
  );
}

export function AuditPage({ mine }: { mine: boolean }) {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [events, setEvents] = useState<AdminEvent[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    (mine ? getActivity() : getAudit()).then(setRows).catch((e: Error) => setMsg(e.message));
    if (!mine) getAdminEvents().then(setEvents).catch(() => undefined);
  }, [mine]);
  return (
    <section className="card">
      <h2>{mine ? "My activity" : "Audit log"}</h2>
      <p className="muted">Counts only: the text of documents is never stored.</p>
      {msg && <p className="error">{msg}</p>}
      {rows && rows.length === 0 && <p className="muted">No redactions yet.</p>}
      {rows && rows.length > 0 && (
        <table className="table">
          <thead>
            <tr><th>When (UTC)</th>{!mine && <th>User</th>}<th>System</th><th>Mode</th><th>Characters</th><th>Entities</th></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td>{r.at.replace("T", " ").slice(0, 19)}</td>
                {!mine && <td>{r.username ?? "(deleted)"}</td>}
                <td>{r.system}</td>
                <td>{r.mode}</td>
                <td>{r.chars.toLocaleString()}</td>
                <td>{Object.entries(r.counts).map(([k, v]) => `${k} ${v}`).join(", ") || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!mine && events.length > 0 && (
        <>
          <h3>Admin actions</h3>
          <table className="table">
            <thead>
              <tr><th>When (UTC)</th><th>By</th><th>Action</th><th>Target user id</th></tr>
            </thead>
            <tbody>
              {events.map((ev, i) => (
                <tr key={i}>
                  <td>{ev.at.replace("T", " ").slice(0, 19)}</td>
                  <td>{ev.actor ?? "(deleted)"}</td>
                  <td>{ev.action.replace("_", " ")}</td>
                  <td>{ev.target_id ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
