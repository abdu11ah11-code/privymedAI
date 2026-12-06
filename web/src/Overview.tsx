// Workspace overview (plan 003, Part A). Composed per role around the next action:
// owners/admins see what needs attention, processors get the main action, viewers get totals.
// Every value comes from the API (users, audit, summary, the caller's policy); nothing is invented.
import { ArrowRight, CheckCircle2, FileText, Inbox, KeyRound, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { SYSTEMS } from "./Account";
import { type AccessRequest, type AuditRow, type Me, type Permission, type UserRow, getActivity, getAudit, getIncoming, getUsers, ROLE_LABEL } from "./api";
import { useAuth } from "./auth";
import { useTotals } from "./totals";
import { Alert, Empty, EntityChips, ENTITY_ORDER, PageHead, Panel, Skeleton } from "./ui";

const RECENT = 5;

function useRecent(scope: "institute" | "mine" | null) {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!scope) return;
    let live = true;
    (scope === "institute" ? getAudit() : getActivity())
      .then((r) => live && setRows(r.slice(0, RECENT)))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [scope]);
  return { rows, error };
}

function usePendingUsers(enabled: boolean) {
  const [pending, setPending] = useState<UserRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    getUsers()
      .then((u) => live && setPending(u.filter((x) => x.must_change_password)))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [enabled]);
  return { pending, error };
}

// Plan 005: pending access requests for the institute's datasets.
function usePendingRequests(enabled: boolean) {
  const [rows, setRows] = useState<AccessRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    getIncoming("pending")
      .then((r) => live && setRows(r))
      .catch((e: Error) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [enabled]);
  return { rows, error };
}

function Attention({ me }: { me: Me }) {
  const canUsers = me.user.permissions.includes("manage_users");
  const canPolicy = me.user.permissions.includes("manage_policy");
  const canDecide = me.user.permissions.includes("decide_requests");
  const { pending, error: usersError } = usePendingUsers(canUsers);
  const requests = usePendingRequests(canDecide);
  const error = usersError ?? requests.error;
  const off = ENTITY_ORDER.filter((l) => !me.policy.labels.includes(l));
  if (((canUsers && pending === null) || (canDecide && requests.rows === null)) && !error) return <Panel title="Needs attention"><Skeleton rows={2} /></Panel>;

  const items = [];
  if (pending && pending.length > 0) {
    const names = pending.map((u) => `${u.username} (${ROLE_LABEL[u.role]})`).join(", ");
    items.push(
      <li key="pending">
        <span className="ic" aria-hidden><KeyRound size={16} /></span>
        <div className="body">
          <strong>{pending.length === 1 ? "1 account has" : `${pending.length} accounts have`} not set their own password yet</strong>
          <p>{names} must replace the temporary password before they can work.</p>
        </div>
        <Link className="go" to="/workspace/users">Users &amp; roles</Link>
      </li>,
    );
  }
  if (requests.rows && requests.rows.length > 0) {
    const n = requests.rows.length;
    items.push(
      <li key="requests">
        <span className="ic" aria-hidden><Inbox size={16} /></span>
        <div className="body">
          <strong>{n === 1 ? "1 access request is" : `${n} access requests are`} waiting for a decision</strong>
          <p>Researchers at other institutes asked to download {n === 1 ? "one of your datasets" : "your datasets"}.</p>
        </div>
        <Link className="go" to="/workspace/requests">Review requests</Link>
      </li>,
    );
  }
  if (canPolicy && off.length > 0) {
    items.push(
      <li key="policy">
        <span className="ic info" aria-hidden><ShieldAlert size={16} /></span>
        <div className="body">
          <strong>{off.length === 1 ? "1 entity type is" : `${off.length} entity types are`} left in the text</strong>
          <p>Your policy does not redact <EntityChips labels={off} /></p>
        </div>
        <Link className="go" to="/workspace/settings">Review policy</Link>
      </li>,
    );
  }
  return (
    <Panel title="Needs attention" flush>
      {error && <div className="panel-body"><Alert tone="danger">{error}</Alert></div>}
      {items.length > 0 && <ul className="todo">{items}</ul>}
      {items.length === 0 && !error && (
        <div className="calm"><CheckCircle2 size={18} aria-hidden /> Nothing needs your attention. Every account is active{canDecide ? ", no access request is waiting" : ""}{canPolicy ? " and the policy redacts every entity type" : ""}.</div>
      )}
    </Panel>
  );
}

function Recent({ scope }: { scope: "institute" | "mine" }) {
  const { rows, error } = useRecent(scope);
  const href = scope === "institute" ? "/workspace/audit" : "/workspace/activity";
  return (
    <Panel
      title={scope === "institute" ? "Recent activity in your institute" : "Your recent activity"}
      sub="Counts only: document text is never stored."
      actions={rows && rows.length > 0 ? <Link to={href}>View all <ArrowRight size={14} aria-hidden style={{ verticalAlign: -2 }} /></Link> : undefined}
      flush
    >
      {error && <div className="panel-body"><Alert tone="danger">{error}</Alert></div>}
      {!rows && !error && <Skeleton rows={3} />}
      {rows && rows.length === 0 && <Empty title="No documents processed yet">Activity appears here after the first redaction.</Empty>}
      {rows && rows.length > 0 && (
        <ul className="feed">
          {rows.map((r, i) => (
            <li key={`${r.at}-${i}`}>
              <span className="what">{scope === "institute" ? (r.username ?? "(deleted user)") : "You"} redacted a document</span>
              <span className="when">{r.at.replace("T", " ").slice(0, 16)} UTC</span>
              <span className="detail">
                {Object.values(r.counts).reduce((a, b) => a + b, 0)} entities in {r.chars.toLocaleString()} characters · {Object.keys(r.counts).length} types
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function PolicyCard({ me }: { me: Me }) {
  const { policy } = me;
  const redacted = ENTITY_ORDER.filter((l) => policy.labels.includes(l)).length;
  const canEdit = me.user.permissions.includes("manage_policy");
  return (
    <Panel title="Policy in effect" actions={canEdit ? <Link to="/workspace/settings">Edit</Link> : undefined} flush>
      <dl className="facts">
        <div><dt>Detection</dt><dd>{SYSTEMS[policy.system] ?? policy.system}</dd></div>
        <div><dt>Replacement</dt><dd>{policy.mode[0].toUpperCase() + policy.mode.slice(1)}{policy.mode === "label" && policy.indexed ? " (numbered)" : ""}</dd></div>
        <div><dt>Entity types redacted</dt><dd>{redacted} of {ENTITY_ORDER.length}</dd></div>
      </dl>
    </Panel>
  );
}

function TotalsCard({ institute }: { institute: boolean }) {
  const { t, error } = useTotals(institute);
  return (
    <Panel title={institute ? "Institute totals" : "Your totals"} sub={institute ? "All recorded redactions, counts only." : "Your latest 50 redactions, counts only."} flush>
      {error && <div className="panel-body"><Alert tone="danger">{error}</Alert></div>}
      {!t && !error && <Skeleton rows={3} />}
      {t && (
        <dl className="facts">
          <div><dt>Documents processed</dt><dd>{t.docs.toLocaleString()}</dd></div>
          <div><dt>Entities redacted</dt><dd>{t.entities.toLocaleString()}</dd></div>
          <div><dt>Characters processed</dt><dd>{t.chars.toLocaleString()}</dd></div>
        </dl>
      )}
    </Panel>
  );
}

export function Overview() {
  const { me } = useAuth();
  if (!me) return null;
  const has = (p: Permission) => me.user.permissions.includes(p);
  const canProcess = has("process");
  const manages = has("manage_users") || has("manage_policy");
  const institute = has("view_reports");
  const recentScope = has("view_audit") ? "institute" : canProcess ? "mine" : null;

  return (
    <>
      <PageHead title={manages ? "Overview" : `Welcome, ${me.user.username}`} />
      <div className="ov">
        <div className="ov-main">
          {canProcess && (
            <div className="lead-action">
              <div>
                <h2>Process a document</h2>
                <p>Paste or upload synthetic text. It is redacted in memory under your institute's policy and never stored.</p>
              </div>
              <Link className="btn btn-primary btn-lg" to="/workspace/process"><FileText size={16} aria-hidden /> Open the editor</Link>
            </div>
          )}
          {manages && <Attention me={me} />}
          {recentScope && <Recent scope={recentScope} />}
          {!recentScope && <ViewerSummary />}
        </div>
        <div className="ov-side">
          <PolicyCard me={me} />
          <TotalsCard institute={institute} />
        </div>
      </div>
    </>
  );
}

/** Viewers have no activity feed; they see what was redacted, by type, with a path to the full report. */
function ViewerSummary() {
  const { t, error } = useTotals(true);
  return (
    <Panel title="What your institute has redacted" actions={<Link to="/workspace/reports">Full report</Link>}>
      {error && <Alert tone="danger">{error}</Alert>}
      {!t && !error && <Skeleton rows={2} />}
      {t && t.entities > 0 && <EntityChips counts={t.byLabel} />}
      {t && t.entities === 0 && <Empty title="No redactions recorded yet">Totals appear once your institute processes documents.</Empty>}
    </Panel>
  );
}
