import { AlertCircle, Calendar, Copy, Hash, Landmark, ReceiptText, UserRound } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { AppShell, type PageId } from "./components/layout/AppShell";
import { Drawer, CopyButton, AnimatedPage, Badge, SkeletonPage } from "./components/ui";
import { ErrorState, NoRunState } from "./components/feedback/States";
import { getHealth, runReconciliation, ApiError } from "./lib/api";
import { CATEGORY_META } from "./lib/meta";
import { formatDate, formatDeadline, formatSar } from "./lib/format";
import type { HealthResponse, ReconciliationException, ReconciliationResponse, RunRequest } from "./types/api";

const OverviewPage = lazy(() => import("./features/overview/OverviewPage").then((module) => ({ default: module.OverviewPage })));
const ReconciliationPage = lazy(() => import("./features/reconciliation/ReconciliationPage").then((module) => ({ default: module.ReconciliationPage })));
const ChainIntegrityPage = lazy(() => import("./features/chain-integrity/ChainIntegrityPage").then((module) => ({ default: module.ChainIntegrityPage })));
const ExceptionsPage = lazy(() => import("./features/exceptions/ExceptionsPage").then((module) => ({ default: module.ExceptionsPage })));
const PropertiesPage = lazy(() => import("./features/properties/PropertiesPage").then((module) => ({ default: module.PropertiesPage })));
const EvidencePage = lazy(() => import("./features/evidence/EvidencePage").then((module) => ({ default: module.EvidencePage })));

const DEFAULT_REQUEST: RunRequest = {
  periodStart: "2026-07-01",
  periodEnd: "2026-07-31",
  properties: "",
};

function pageFromHash(): PageId {
  const value = window.location.hash.replace("#", "");
  const aliases: Record<string, PageId> = { recon: "reconciliation", chain: "chain", exceptions: "exceptions", properties: "properties", evidence: "evidence", overview: "overview" };
  return aliases[value] ?? "overview";
}

export default function App() {
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [request, setRequest] = useState<RunRequest>(DEFAULT_REQUEST);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [data, setData] = useState<ReconciliationResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [running, setRunning] = useState(false);
  const [selectedException, setSelectedException] = useState<ReconciliationException | null>(null);
  const [propertyFilter, setPropertyFilter] = useState("");
  const requestController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void getHealth(controller.signal).then(setHealth).catch(() => setHealth(null));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = useCallback((next: PageId) => {
    window.location.hash = next === "reconciliation" ? "recon" : next;
    setPage(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const run = useCallback(() => {
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setRunning(true);
    setError(null);
    void runReconciliation(request, controller.signal)
      .then((result) => { setData(result); setError(null); })
      .catch((caught: unknown) => { if (!controller.signal.aborted) setError(caught instanceof ApiError ? caught : new ApiError("Run failed", 0, "An unexpected error interrupted the reconciliation.")); })
      .finally(() => { if (!controller.signal.aborted) setRunning(false); });
  }, [request]);

  useEffect(() => () => requestController.current?.abort(), []);

  const openProperty = (property: string) => {
    setPropertyFilter(property);
    navigate("exceptions");
  };

  let content = null;
  if (data) {
    if (page === "overview") content = <OverviewPage data={data} health={health} onNavigate={navigate} onSelectException={setSelectedException} onSelectProperty={openProperty} />;
    if (page === "reconciliation") content = <ReconciliationPage data={data} />;
    if (page === "chain") content = <ChainIntegrityPage data={data} />;
    if (page === "exceptions") content = <ExceptionsPage data={data} onSelect={setSelectedException} propertyFilter={propertyFilter} />;
    if (page === "properties") content = <PropertiesPage data={data} onViewExceptions={openProperty} />;
    if (page === "evidence") content = <EvidencePage data={data} health={health} />;
  }

  return (
    <AppShell page={page} onPageChange={navigate} request={request} onRequestChange={setRequest} onRun={run} isRunning={running} health={health} data={data} error={error?.detail ?? null} stale={Boolean(data && error)}>
      {error && <ErrorState error={error} request={request} onRetry={run} hasStaleData={Boolean(data)} />}
      {!data && !error && <NoRunState onRun={run} />}
      {data && <AnimatedPage pageKey={page}><Suspense fallback={<SkeletonPage />}>{content}</Suspense></AnimatedPage>}
      <ExceptionDrawer exception={selectedException} runId={data?.run_id ?? ""} onClose={() => setSelectedException(null)} />
    </AppShell>
  );
}

function ExceptionDrawer({ exception, runId, onClose }: { exception: ReconciliationException | null; runId: string; onClose: () => void }) {
  if (!exception) return null;
  return (
    <Drawer open={Boolean(exception)} onOpenChange={(open) => { if (!open) onClose(); }} title={exception.invoice_number ?? "Unattributed exception"} description="Read-only exception detail">
      <div className="drawer__badges"><Badge tone={exception.priority === "critical" ? "critical" : exception.priority === "high" ? "warning" : "info"}>{exception.priority}</Badge><Badge tone="neutral">{CATEGORY_META[exception.category].label}</Badge></div>
      <div className="drawer__amount"><span>Net value at issue</span><strong className="tabular">{formatSar(exception.value_sar)}</strong><small>VAT {formatSar(exception.vat_sar)}</small></div>
      <dl className="drawer__facts"><div><dt><Landmark size={15} /> Property</dt><dd>{exception.property_code ?? "Unattributed"}</dd></div><div><dt><UserRound size={15} /> Owner</dt><dd>{exception.owner}</dd></div><div><dt><Calendar size={15} /> Deadline</dt><dd>{exception.deadline ? formatDate(exception.deadline) : "No configured deadline"}<span className={exception.days_remaining !== null && exception.days_remaining < 0 ? "text-critical" : ""}>{formatDeadline(exception.days_remaining)}</span></dd></div><div><dt><ReceiptText size={15} /> Category</dt><dd>{CATEGORY_META[exception.category].description}</dd></div></dl>
      <section className="drawer__detail"><h3><AlertCircle size={16} /> Finding detail</h3><p>{exception.detail}</p><CopyButton value={exception.detail} label="Copy finding detail" /></section>
      <section className="drawer__technical"><h3>Technical identifiers</h3><div><span><Hash size={14} /> Run ID</span><code>{runId}</code><CopyButton value={runId} label="Copy run ID" /></div>{exception.invoice_number && <div><span><Copy size={14} /> Invoice</span><code>{exception.invoice_number}</code><CopyButton value={exception.invoice_number} label="Copy invoice number" /></div>}</section>
      <p className="drawer__readonly">This assurance view is read-only. Assignment, correction and closure happen in the customer&apos;s existing operational workflow.</p>
    </Drawer>
  );
}
