// Public site and workspace layouts.
import {
  Activity,
  BarChart3,
  FileText,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { type Permission, ROLE_LABEL } from "./api";
import { ChangePassword } from "./Account";
import { useAuth } from "./auth";
import { IS_STATIC } from "./backend";
import { Alert, Logo } from "./ui";

export const REPO = "https://github.com/abdu11ah11-code/privymedAI";

export function PublicLayout() {
  const [open, setOpen] = useState(false);
  const { me } = useAuth();
  const links: Array<[string, string]> = [
    ["/?s=product", "Product"],
    ["/?s=how", "How it works"],
    ["/?s=technology", "Technology"],
    ["/security", "Security & Privacy"],
    ["/docs", "Documentation"],
    ["/demo", "Demo"],
  ];
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <div className="notice-bar">
        Research prototype for <strong>synthetic</strong> clinical-style text. Do not enter real patient data. No regulatory compliance is claimed.
      </div>
      <header className="pub-header">
        <nav className={`pub-nav${open ? " open" : ""}`} aria-label="Main">
          <Link to="/" onClick={() => setOpen(false)}><Logo /></Link>
          <button className="btn btn-quiet menu-btn" type="button" aria-expanded={open} aria-label="Menu" onClick={() => setOpen((o) => !o)}>
            {open ? <X size={18} aria-hidden /> : <Menu size={18} aria-hidden />}
          </button>
          <div className="pub-links">
            {links.map(([to, label]) =>
              to.includes("?s=") ? (
                <Link key={to} to={to} onClick={() => setOpen(false)}>{label}</Link>
              ) : (
                <NavLink key={to} to={to} onClick={() => setOpen(false)}>{label}</NavLink>
              ),
            )}
          </div>
          <div className="pub-cta">
            {me ? (
              <Link className="btn btn-secondary" to="/workspace">Open workspace</Link>
            ) : (
              <Link className="btn btn-quiet" to="/signin">Sign in</Link>
            )}
            <Link className="btn btn-primary" to="/apply">Request institutional access</Link>
          </div>
        </nav>
      </header>
      <main id="main">
        <Outlet />
      </main>
      <Footer />
    </>
  );
}

function Footer() {
  return (
    <footer className="pub-footer">
      <div className="container">
        <div className="footer-grid">
          <div>
            <Logo />
            <p style={{ marginTop: 12, maxWidth: 340 }}>
              A research prototype that detects and redacts personal information in synthetic clinical-style text.
              Every reported number is reproducible from the public repository.
            </p>
          </div>
          <div>
            <h4>Product</h4>
            <ul>
              <li><Link to="/?s=product">Capabilities</Link></li>
              <li><Link to="/?s=how">How it works</Link></li>
              <li><Link to="/demo">Demo</Link></li>
              <li><Link to="/apply">Institutional access</Link></li>
            </ul>
          </div>
          <div>
            <h4>Resources</h4>
            <ul>
              <li><Link to="/docs">Documentation</Link></li>
              <li><Link to="/security">Security &amp; Privacy</Link></li>
              <li><a href={REPO} target="_blank" rel="noreferrer noopener">Source code</a></li>
              <li><a href={`${REPO}/issues`} target="_blank" rel="noreferrer noopener">Contact / report a problem</a></li>
            </ul>
          </div>
          <div>
            <h4>Legal (drafts)</h4>
            <ul>
              <li><Link to="/legal/privacy">Privacy policy</Link></li>
              <li><Link to="/legal/terms">Terms of service</Link></li>
              <li><Link to="/legal/data-handling">Data handling</Link></li>
            </ul>
          </div>
        </div>
        <p>© 2026 PrivyMed research prototype · MIT licence · Not a medical device · No certification or compliance is claimed.</p>
      </div>
    </footer>
  );
}

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  perm?: Permission; // shown only with this permission; none = every signed-in role
}

const NAV: Array<{ group: string; items: NavItem[] }> = [
  {
    group: "Work",
    items: [
      { to: "/workspace", label: "Overview", icon: <LayoutDashboard size={16} />, perm: undefined },
      { to: "/workspace/process", label: "Process document", icon: <FileText size={16} />, perm: "process" },
      { to: "/workspace/activity", label: "My activity", icon: <Activity size={16} />, perm: "process" },
    ],
  },
  {
    group: "Institution",
    items: [
      { to: "/workspace/reports", label: "Privacy reports", icon: <BarChart3 size={16} />, perm: "view_reports" },
      { to: "/workspace/audit", label: "Audit log", icon: <ShieldCheck size={16} />, perm: "view_audit" },
      { to: "/workspace/users", label: "Users & roles", icon: <Users size={16} />, perm: "manage_users" },
      { to: "/workspace/settings", label: "Settings", icon: <Settings size={16} />, perm: undefined },
    ],
  },
  {
    group: "Support",
    items: [{ to: "/workspace/help", label: "Help", icon: <HelpCircle size={16} />, perm: undefined }],
  },
];

/** Workspace shell. Navigation hides what a role cannot use; the backend enforces it. */
export function WorkspaceLayout() {
  const { me, loading, signOut, setMe } = useAuth();
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const navigate = useNavigate();
  const location = useLocation();

  if (IS_STATIC) return <Navigate to="/signin" replace />;
  if (loading) return <p className="empty">Loading…</p>;
  if (!me) return <Navigate to="/signin" replace state={{ from: location.pathname }} />;

  return (
    <div className="ws">
      <a className="skip" href="#ws-main">Skip to content</a>
      <aside className={`ws-side${open ? " open" : ""}`} aria-label="Workspace navigation">
        <Link to="/" onClick={() => setOpen(false)}><Logo /></Link>
        {NAV.map((g) => {
          // While a password change is pending every page shows the same gate, so no links.
          const items = me.user.must_change_password ? [] : g.items.filter((i) => !i.perm || me.user.permissions.includes(i.perm));
          if (!items.length) return null;
          return (
            <div key={g.group}>
              <div className="group">{g.group}</div>
              {items.map((i) => (
                <NavLink key={i.to} to={i.to} end={i.to === "/workspace"} onClick={() => setOpen(false)}>
                  <span aria-hidden>{i.icon}</span>
                  {i.label}
                </NavLink>
              ))}
            </div>
          );
        })}
      </aside>
      <div className="ws-main">
        <header className="ws-top">
          <div className="row">
            <button className="btn btn-quiet ws-menu" type="button" aria-label="Open navigation" onClick={() => setOpen(true)}>
              <Menu size={18} aria-hidden />
            </button>
            <strong>{me.institute.name}</strong>
          </div>
          <div className="row">
            <span className="muted">
              {me.user.username} · <span className="badge">{ROLE_LABEL[me.user.role]}</span>
            </span>
            <button
              className="btn btn-secondary btn-sm"
              type="button"
              onClick={async () => {
                const failure = await signOut();
                if (failure) setErr(failure);
                else navigate("/signin");
              }}
            >
              <LogOut size={14} aria-hidden /> Sign out
            </button>
          </div>
        </header>
        <div className="ws-body" id="ws-main">
          {err && <Alert tone="danger">{err}</Alert>}
          {me.user.must_change_password ? (
            <div className="narrow" style={{ margin: "0 auto" }}>
              <ChangePassword forced onChanged={setMe} />
            </div>
          ) : (
            <Outlet />
          )}
        </div>
      </div>
    </div>
  );
}
