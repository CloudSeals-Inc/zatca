import { AlertCircle, ArrowRight, CalendarClock, RefreshCw, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError } from "../../lib/api";
import { formatDate } from "../../lib/format";
import type { RunRequest } from "../../types/api";
import { Panel } from "../ui";

export function NoRunState({ onRun }: { onRun: () => void }) {
  return (
    <div className="initial-state">
      <Panel className="initial-state__hero">
        <div className="initial-state__seal"><ShieldCheck size={34} /></div>
        <p className="eyebrow">Independent assurance</p>
        <h1>Every invoice accounted for.</h1>
        <p>Choose a period and run the control to reconcile issued, authority-accepted and ledger-posted populations, then verify chain integrity and supporting evidence.</p>
        <button type="button" className="primary-button" onClick={onRun}>Run reconciliation <ArrowRight size={17} /></button>
      </Panel>
      <div className="initial-state__steps">
        <article><span>01</span><strong>Three populations</strong><p>Issued, accepted and posted are assembled independently.</p></article>
        <article><span>02</span><strong>Control differences</strong><p>Each difference is reported without offsetting.</p></article>
        <article><span>03</span><strong>Durable evidence</strong><p>The run is hash-chained and signed before it is reported.</p></article>
      </div>
    </div>
  );
}

export function ErrorState({ error, request, onRetry, hasStaleData }: { error: ApiError; request: RunRequest; onRetry: () => void; hasStaleData: boolean }) {
  if (hasStaleData) {
    return (
      <div className="stale-banner" role="alert">
        <AlertCircle size={19} />
        <div><strong>Refresh failed. Previous successful run remains visible.</strong><p>{error.detail}</p></div>
        <button type="button" onClick={onRetry}><RefreshCw size={15} /> Retry</button>
      </div>
    );
  }
  return (
    <div className="error-state" role="alert">
      <Panel className="error-state__main">
        <div className="error-state__icon"><AlertCircle size={26} /></div>
        <p className="eyebrow">Run stopped</p>
        <h1>{error.message}</h1>
        <p>{error.detail}</p>
        <button type="button" className="primary-button" onClick={onRetry}><RefreshCw size={16} /> Retry reconciliation</button>
      </Panel>
      <Panel className="error-state__context">
        <h2>Run selection</h2>
        <dl>
          <div><dt>Period</dt><dd>{formatDate(request.periodStart)} to {formatDate(request.periodEnd)}</dd></div>
          <div><dt>Properties</dt><dd>{request.properties || "All properties"}</dd></div>
          <div><dt>Status</dt><dd>Stopped before report output</dd></div>
        </dl>
        <div className="error-state__note"><CalendarClock size={18} /><p>No clean result is reported when the source population is absent.</p></div>
      </Panel>
    </div>
  );
}

export function EmptyBlock({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return <div className="empty-block"><div>{icon}</div><h3>{title}</h3><p>{children}</p></div>;
}
