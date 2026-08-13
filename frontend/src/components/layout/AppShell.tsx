import {
  AlertTriangle,
  Building2,
  CalendarDays,
  ChevronRight,
  CircleCheckBig,
  FileClock,
  FileSearch,
  Link2,
  Menu,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Printer,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { Badge, IconButton, StatusDot, cn } from "../ui";
import type { HealthResponse, ReconciliationResponse, RunRequest } from "../../types/api";
import { formatDate, truncateMiddle } from "../../lib/format";
import cloudSealsLogo from "../../assets/cloudseals-logo.svg";

export type PageId = "overview" | "reconciliation" | "chain" | "exceptions" | "properties" | "evidence";

type NavItem = { id: PageId; label: string; icon: typeof Network; number: number };

const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "Overview", icon: Network, number: 1 },
  { id: "reconciliation", label: "Reconciliation", icon: FileSearch, number: 2 },
  { id: "chain", label: "Chain integrity", icon: Link2, number: 3 },
  { id: "exceptions", label: "Exceptions", icon: AlertTriangle, number: 4 },
  { id: "properties", label: "Properties", icon: Building2, number: 5 },
  { id: "evidence", label: "Evidence", icon: ShieldCheck, number: 6 },
];

function navCount(page: PageId, data: ReconciliationResponse | null): number | null {
  if (!data) return null;
  if (page === "chain") return data.chain_findings.length;
  if (page === "exceptions") return data.exception_count;
  if (page === "properties") return data.by_property.length;
  return null;
}

export function AppShell({
  page,
  onPageChange,
  request,
  onRequestChange,
  onRun,
  isRunning,
  health,
  data,
  error,
  stale,
  children,
}: {
  page: PageId;
  onPageChange: (page: PageId) => void;
  request: RunRequest;
  onRequestChange: (request: RunRequest) => void;
  onRun: () => void;
  isRunning: boolean;
  health: HealthResponse | null;
  data: ReconciliationResponse | null;
  error: string | null;
  stale: boolean;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("cloudseals-theme") === "dark");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("cloudseals-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.matches("input, select, textarea, [contenteditable='true']")) return;
      const item = NAV_ITEMS.find((candidate) => String(candidate.number) === event.key);
      if (item) onPageChange(item.id);
    };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, [onPageChange]);

  const navigate = (next: PageId) => {
    onPageChange(next);
    setMobileOpen(false);
  };
  const currentLabel = NAV_ITEMS.find((item) => item.id === page)?.label ?? "Overview";
  const CurrentIcon = NAV_ITEMS.find((item) => item.id === page)?.icon ?? Network;

  const nav = (
    <>
      <div className="sidebar__brand">
        <img className={cn("cloudseals-logo", collapsed && "cloudseals-logo--compact")} src={cloudSealsLogo} alt="CloudSeals" />
        {!collapsed && <div><strong>CloudSeals</strong><span>TrustOps</span></div>}
        <button type="button" className="sidebar__mobile-close" onClick={() => setMobileOpen(false)} aria-label="Close navigation"><X size={20} /></button>
      </div>
      {!collapsed && (
        <div className="sidebar__product">
          <p>Assurance workspace</p><strong>ZATCA Submission Assurance</strong>
        </div>
      )}
      <nav className="sidebar__nav" aria-label="Assurance navigation">
        <p className="sidebar__section-label">{collapsed ? "" : "Control room"}</p>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const count = navCount(item.id, data);
          return (
            <button key={item.id} type="button" className={cn("sidebar__nav-item", page === item.id && "is-active")} aria-current={page === item.id ? "page" : undefined} onClick={() => navigate(item.id)} title={collapsed ? `${item.number}. ${item.label}` : undefined}>
              <Icon size={19} strokeWidth={1.8} />
              {!collapsed && <><span>{item.label}</span>{count !== null && count > 0 && <em>{count}</em>}<kbd>{item.number}</kbd></>}
            </button>
          );
        })}
      </nav>
      <div className="sidebar__footer">
        {!collapsed && (
          <div className="sidebar__trust-state">
            <div><StatusDot tone={health?.status === "ok" ? "success" : "critical"} /><span>{health?.status === "ok" ? "API connected" : "API unavailable"}</span></div>
            <div><StatusDot tone={health?.signing === "kms" ? "success" : "warning"} /><span>{health?.signing === "kms" ? "KMS signing" : "Development signer"}</span></div>
            <p>Independent checks available</p>
          </div>
        )}
        <button type="button" className="sidebar__collapse" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          {collapsed ? <PanelLeftOpen size={18} /> : <><PanelLeftClose size={18} /><span>Collapse</span></>}
        </button>
        {!collapsed && <p className="sidebar__legal">CloudSeals UK Ltd.<br />Independent assurance. Not tax advice.</p>}
      </div>
    </>
  );

  return (
    <div className={cn("app-shell", collapsed && "app-shell--collapsed") }>
      <aside className="sidebar">{nav}</aside>
      <AnimatePresence>{mobileOpen && <><motion.div className="mobile-overlay" onClick={() => setMobileOpen(false)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} /><motion.aside className="mobile-sidebar" initial={{ x: "-100%" }} animate={{ x: 0 }} exit={{ x: "-100%" }}>{nav}</motion.aside></>}</AnimatePresence>
      <div className="workspace">
        <a className="skip-link" href="#main-content">Skip to main content</a>
        <header className="topbar">
          <button type="button" className="topbar__menu" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={21} /></button>
          <div className="topbar__breadcrumb"><span className="topbar__crumb-mark"><CurrentIcon size={14} /></span><span>Assurance Control Room</span><ChevronRight size={14} /><strong>{currentLabel}</strong></div>
          <div className="topbar__actions">
            <span className="topbar__status"><StatusDot tone={health?.status === "ok" ? "success" : "critical"} />{health?.status === "ok" ? "API healthy" : "API unavailable"}</span>
            <span className="topbar__status topbar__status--dev">{health?.signing === "kms" ? "KMS signer" : "Local development signer"}</span>
            <IconButton label="Print executive report" onClick={() => window.print()}><Printer size={18} /></IconButton>
            <IconButton label={dark ? "Use light theme" : "Use dark theme"} onClick={() => setDark((value) => !value)}>{dark ? <Sun size={18} /> : <Moon size={18} />}</IconButton>
          </div>
        </header>
        <div className="page-wrap">
          <div className="control-bar">
            <div className="control-bar__fields">
              <label className="control-field"><CalendarDays size={15} /><span><small>Period start</small><input aria-label="Period start" type="date" value={request.periodStart} onChange={(event) => onRequestChange({ ...request, periodStart: event.target.value })} /></span></label>
              <label className="control-field"><CalendarDays size={15} /><span><small>Period end</small><input aria-label="Period end" type="date" value={request.periodEnd} onChange={(event) => onRequestChange({ ...request, periodEnd: event.target.value })} /></span></label>
              <label className="control-field control-field--property"><Building2 size={15} /><span><small>Properties</small><input aria-label="Properties" type="text" placeholder="All properties" value={request.properties} onChange={(event) => onRequestChange({ ...request, properties: event.target.value.toUpperCase() })} /></span></label>
            </div>
            <button className="primary-button" type="button" onClick={onRun} disabled={isRunning}><Play size={15} fill="currentColor" />{isRunning ? "Running checks..." : "Run reconciliation"}</button>
          </div>
          {(stale || (error && !stale) || data) && <div className="run-context" aria-label="Run context">
            {stale && <Badge tone="warning"><FileClock size={13} /> Previous successful run shown</Badge>}
            {error && !stale && <Badge tone="critical">Run failed</Badge>}
            {data && <Badge tone={data.is_clean ? "success" : "critical"}>{data.is_clean ? <CircleCheckBig size={13} /> : <AlertTriangle size={13} />}{data.is_clean ? "Reconciled" : "Attention required"}</Badge>}
            {data && <span className="run-context__id" title={data.run_id}>{formatDate(data.period.start)} - {formatDate(data.period.end)} · Run {truncateMiddle(data.run_id, 8, 6)}</span>}
          </div>}
          {children}
        </div>
        <AnimatePresence>{isRunning && <motion.div className="run-overlay" role="status" aria-live="polite" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}><motion.div className="run-card" initial={{ scale: .97, y: 8 }} animate={{ scale: 1, y: 0 }} exit={{ scale: .98, y: 5 }}><div className="run-mark"><FileSearch size={29} /></div><h2>Running independent checks</h2><p>Comparing source populations and validating integrity. Results will replace the current view only after the run completes.</p><div className="run-line"><span /></div></motion.div></motion.div>}</AnimatePresence>
        <footer className="app-footer">
          <p>Every invoice accounted for. Every exception explained. Every run independently verifiable.</p>
          <p>CloudSeals is not a tax adviser. Correction windows and generation-unit configuration must be confirmed before reliance.</p>
        </footer>
      </div>
    </div>
  );
}
