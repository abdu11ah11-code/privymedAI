// Public site and workspace layouts.
import {
  Activity,
  BarChart3,
  Bookmark,
  Database,
  FileText,
  FolderOpen,
  HelpCircle,
  Inbox,
  LayoutDashboard,
  LogOut,
  Menu,
  Search,
  Settings,
  ShieldCheck,
  Upload,
  Users,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { type Permission, ROLE_LABEL } from "./api";
import { ChangePassword } from "./Account";
import { useAuth } from "./auth";
import { IS_STATIC } from "./backend";
import { Alert, Logo } from "./ui";
import { MODEL_VERSION, RELEASE, STATIC_MODEL_VERSION } from "./version";

export const REPO = "https://github.com/abdu11ah11-code/privymedAI";

export function PublicLayout() {
  const [open, setOpen] = useState(false);
  const { me } = useAuth();
  // The public site is always light (owner's brief: white or warm-white pages); the workspace follows the system.
  useEffect(() => {
    document.documentElement.classList.add("theme-light");
    return () => document.documentElement.classList.remove("theme-light");
  }, []);
  const links: Array<[string, string]> = [
    ["/?s=product", "Product"],
    ["/?s=how", "How it works"],
    ["/?s=technology", "Technology"],
    ["/docs", "Documentation"],
    ["/demo", "Demo"],
  ];
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <div className="notice-bar">
        Research prototype · synthetic clinical-style text only · no regulatory compliance claimed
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
            <Link className="btn btn-primary" to="/apply">Request access</Link>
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
              Detects and redacts personal information in clinical-style text. An open-source research prototype; every
              reported number is reproducible from the public repository.
            </p>
          </div>
          <div>
            <h4>Product</h4>
            <ul>
              <li><Link to="/?s=how">How it works</Link></li>
              <li><Link to="/?s=technology">Technology</Link></li>
              <li><Link to="/demo">Demo</Link></li>
              <li><Link to="/datasets">Synthetic datasets</Link></li>
              <li><Link to="/apply">Institutional access</Link></li>
            </ul>
          </div>
          <div>
            <h4>Resources</h4>
            <ul>
              <li><Link to="/docs">Documentation</Link></li>
              <li><Link to="/security">Security &amp; privacy</Link></li>
              <li><a href={`${REPO}/blob/main/docs/REPORT.md`} target="_blank" rel="noreferrer noopener">Results report</a></li>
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
        <p>
          PrivyMed {RELEASE} · detection model v{IS_STATIC ? `${STATIC_MODEL_VERSION} (in-browser int8 variant)` : MODEL_VERSION} ·{" "}
          <a href={`${REPO}/blob/main/docs/RELEASES.md`}>Release notes</a>
        </p>
        <p>© 2026 PrivyMed · MIT licence · A research prototype for synthetic data: not a medical device, and no certification or compliance is claimed.</p>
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
    group: "Datasets",
    items: [
      { to: "/workspace/explore", label: "Explore datasets", icon: <Search size={16} />, perm: undefined },
      { to: "/workspace/saved", label: "Saved", icon: <Bookmark size={16} />, perm: undefined },
      { to: "/workspace/requests", label: "Access requests", icon: <Inbox size={16} />, perm: "request_access" },
      { to: "/workspace/upload", label: "Upload dataset", icon: <Upload size={16} />, perm: "manage_datasets" },
      { to: "/workspace/files", label: "File library", icon: <FolderOpen size={16} />, perm: "manage_datasets" },
      { to: "/workspace/datasets", label: "Benchmark datasets", icon: <Database size={16} />, perm: undefined },
    ],
  },
  {
    group: "Institution",
    items: [
      { to: "/workspace/reports", label: "Privacy reports", icon: <BarChart3 size={16} />, perm: "view_reports" },
      { to: "/workspace/audit", label: "Audit log", icon: <ShieldCheck size={16} />, perm: "view_audit" },
      { to: "/workspace/users", label: "Users & roles", icon: <Users size={16} />, perm: "manage_users" },
      { to: "/workspace/settings", label: "Settings & policy", icon: <Settings size={16} />, perm: undefined },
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
  const menuButton = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);

  // Mobile drawer: focus moves in on open, Escape closes from anywhere, focus returns on close.
  useEffect(() => {
    if (open) {
      wasOpen.current = true;
      closeButton.current?.focus();
      const onKey = (e: KeyboardEvent) => {
        if (e.key === "Escape") setOpen(false);
      };
      document.addEventListener("keydown", onKey);
      return () => document.removeEventListener("keydown", onKey);
    }
    if (wasOpen.current) {
      wasOpen.current = false;
      menuButton.current?.focus();
    }
    return undefined;
  }, [open]);

  if (IS_STATIC) return <Navigate to="/signin" replace />;
  if (loading) return <p className="empty">Loading…</p>;
  if (!me) return <Navigate to="/signin" replace state={{ from: location.pathname }} />;

  const handleSignOut = async () => {
    const failure = await signOut();
    if (failure) setErr(failure);
    else navigate("/signin");
  };

  return (
    <div className="ws">
      <a className="skip" href="#ws-main">Skip to content</a>
      {open && <div className="ws-scrim" aria-hidden onClick={() => setOpen(false)} />}
      <aside id="ws-nav" className={`ws-side${open ? " open" : ""}`} aria-label="Workspace sidebar">
        <div className="ws-brand-row">
          <Link to="/" onClick={() => setOpen(false)}><Logo /></Link>
          <button ref={closeButton} className="ws-close" type="button" aria-label="Close navigation" onClick={() => setOpen(false)}>
            <X size={20} aria-hidden />
          </button>
        </div>
        <div className="ws-org">
          <div className="name">{me.institute.name}</div>
          <div className="role">{ROLE_LABEL[me.user.role]} workspace</div>
        </div>
        <nav aria-label="Workspace">
          {NAV.map((g) => {
            // While a password change is pending every page shows the same gate, so no links.
            const items = me.user.must_change_password ? [] : g.items.filter((i) => (!i.perm || me.user.permissions.includes(i.perm)) && (i.to !== "/workspace/upload" || me.uploads));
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
        </nav>
        <div className="ws-account">
          <div className="who">
            <strong>{me.user.username}</strong>
            <span>{ROLE_LABEL[me.user.role]}</span>
          </div>
          <button type="button" onClick={() => void handleSignOut()}>
            <LogOut size={14} aria-hidden /> Sign out
          </button>
        </div>
        <p className="ws-version">PrivyMed {RELEASE} · detection model v{MODEL_VERSION}</p>
      </aside>
      <div className="ws-main">
        <header className="ws-top">
          <button ref={menuButton} className="btn btn-quiet ws-menu" type="button" aria-label="Open navigation" aria-expanded={open} aria-controls="ws-nav" onClick={() => setOpen(true)}>
            <Menu size={20} aria-hidden />
          </button>
          <Logo />
          <span className="org">{me.institute.name}</span>
        </header>
        <main className="ws-body" id="ws-main" tabIndex={-1}>
          {err && <Alert tone="danger">{err}</Alert>}
          {me.user.must_change_password ? (
            <div className="narrow card" style={{ margin: "0 auto" }}>
              <ChangePassword forced onChanged={setMe} />
            </div>
          ) : (
            <Outlet />
          )}
        </main>
      </div>
    </div>
  );
}
