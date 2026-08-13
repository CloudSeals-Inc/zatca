import { ArrowUpRight, Building2, CalendarDays, Clock3, FileWarning, Hash, Link2Off, ReceiptText, ShieldAlert, ShieldCheck } from "lucide-react";
import { CauseBars, PopulationFlow, PropertyBars } from "../../components/charts/AssuranceCharts";
import { ExceptionTable } from "../../components/data-table/ExceptionTable";
import { Badge, CountUp, MetricCard, PageIntro, Panel } from "../../components/ui";
import { formatInteger, formatSar, truncateMiddle } from "../../lib/format";
import type { HealthResponse, ReconciliationException, ReconciliationResponse } from "../../types/api";

export function OverviewPage({ data, health, onNavigate, onSelectException, onSelectProperty }: { data: ReconciliationResponse; health: HealthResponse | null; onNavigate: (page: "reconciliation" | "chain" | "exceptions" | "properties" | "evidence") => void; onSelectException: (row: ReconciliationException) => void; onSelectProperty: (property: string) => void }) {
  const issuedNotAccepted = data.differences.issued_not_accepted.count;
  const postedNotAccepted = data.differences.posted_not_accepted.count;
  const persisted = data.evidence !== null;
  return (
    <>
      <PageIntro eyebrow="Executive assurance view" title="Submission control room" description="Independent comparison of invoices issued, accepted by the authority, and posted to the ledger, with integrity findings and durable evidence context." actions={<><button type="button" className="secondary-button" onClick={() => onNavigate("exceptions")}><FileWarning size={15} /> Open exception book</button><button type="button" className="secondary-button" onClick={() => onNavigate("evidence")}><ShieldCheck size={15} /> View evidence</button></>} />

      <section className={data.is_clean ? "executive-hero executive-hero--clean" : "executive-hero"}>
        <div className="executive-hero__copy">
          <div className={data.is_clean ? "verdict-chip verdict-chip--clean" : "verdict-chip"}><span />{data.is_clean ? "Reconciled" : "Attention required"}</div>
          <h2>{data.is_clean ? "All returned populations reconcile without a filing exposure." : `${formatInteger(postedNotAccepted)} ledger-posted invoices have no accepted authority record.`}</h2>
          <p>{data.is_clean ? "The selected run returned no independent population differences or chain findings." : `The reconciliation identified direct filing exposure alongside ${formatInteger(data.chain_findings.length)} chain-integrity findings. Exceptions are ranked by priority and monetary value so the highest-risk items can be addressed first.`}</p>
          <div className="executive-hero__meta"><span><CalendarDays size={14} />{data.period.start} to {data.period.end}</span><span><Building2 size={14} />{formatInteger(data.properties.length || data.by_property.length)} properties</span><span><Hash size={14} />Run <span className="font-mono">{truncateMiddle(data.run_id, 8, 0)}</span></span></div>
        </div>
        <div className="executive-hero__exposure"><div><div className={Number(data.exposure_sar) > 0 ? "exposure-orbit" : "exposure-orbit exposure-orbit--clean"}><div><span>Filing exposure</span><strong className="tabular"><CountUp value={Number(data.exposure_sar)} formatter={(value) => formatSar(value, 0)} /></strong><small>{formatInteger(postedNotAccepted)} invoices</small></div></div><p>Posted to the ledger without an accepted authority record</p></div></div>
      </section>

      <section className="metric-grid metric-grid--four executive-kpis" aria-label="Key assurance indicators">
        <MetricCard label="Exceptions" value={<CountUp value={data.exception_count} formatter={(value) => formatInteger(Math.round(value))} />} detail="Ranked by priority, value and urgency" tone={data.exception_count ? "critical" : "success"} icon={<FileWarning size={18} />} onClick={() => onNavigate("exceptions")} />
        <MetricCard label="Past deadline" value={formatInteger(data.overdue_count)} detail="Configured correction window closed" tone={data.overdue_count ? "warning" : "success"} icon={<Clock3 size={18} />} onClick={() => onNavigate("exceptions")} />
        <MetricCard label="Issued, not accepted" value={formatInteger(issuedNotAccepted)} detail={`${formatSar(data.differences.issued_not_accepted.net_sar)} net`} tone={issuedNotAccepted ? "warning" : "success"} icon={<ReceiptText size={18} />} onClick={() => onNavigate("reconciliation")} />
        <MetricCard label="Chain findings" value={formatInteger(data.chain_findings.length)} detail="Counter, duplicate and hash-link controls" tone={data.chain_findings.length ? "critical" : "success"} icon={<Link2Off size={18} />} onClick={() => onNavigate("chain")} />
      </section>

      <section className="overview-grid executive-grid">
        <Panel className="population-panel">
          <div className="section-heading"><div><h2>Three-population reconciliation</h2><p>Each population is independently compared. Differences are never offset against one another.</p></div><button type="button" className="text-link" onClick={() => onNavigate("reconciliation")}>Open analysis <ArrowUpRight size={14} /></button></div>
          <PopulationFlow data={data} />
          <p className="flow-note">The visual communicates the control pipeline; the underlying assurance remains a set-based comparison of A, B and C.</p>
        </Panel>
        <Panel className="overview-grid__cause"><div className="section-heading"><div><h2>Exception value by cause</h2><p>Ranked by net value. One invoice may contribute to more than one cause.</p></div><button type="button" className="text-link" onClick={() => onNavigate("exceptions")}>Explore rows <ArrowUpRight size={14} /></button></div><CauseBars data={data} /></Panel>
        <Panel className="overview-grid__properties">
          <div className="section-heading"><div><h2>Property risk concentration</h2><p>Exception values across the returned property group.</p></div><button type="button" className="text-link" onClick={() => onNavigate("properties")}>View portfolio <ArrowUpRight size={14} /></button></div>
          <PropertyBars data={data} onSelect={onSelectProperty} />
        </Panel>
        <Panel className="trust-panel"><div className="section-heading"><div><h2>Evidence trust state</h2><p>Signing and persistence are presented separately.</p></div><button type="button" className="text-link" onClick={() => onNavigate("evidence")}>Verification details <ArrowUpRight size={14} /></button></div><div className="trust-panel__state"><div>{persisted ? <ShieldCheck size={30} /> : <ShieldAlert size={30} />}</div><span><strong>{persisted ? "Evidence persisted and signed" : "Development evidence not persisted"}</strong><small>{persisted ? `${formatInteger(data.evidence?.record_count ?? 0)} records are available for independent verification.` : "The local signer demonstrates the chain, but no production manifest was returned."}</small><span className="button-row"><Badge tone={health?.signing === "kms" ? "success" : "warning"}>{health?.signing === "kms" ? "KMS signer" : "Local signer"}</Badge><Badge tone={persisted ? "success" : "warning"}>{persisted ? "Persisted" : "Not persisted"}</Badge></span></span></div><div className="trust-panel__facts"><div><small>Head hash</small><strong className="font-mono">{persisted ? truncateMiddle(data.evidence?.head_hash ?? "", 12, 7) : "Not returned"}</strong></div><div><small>Evidence state</small><strong>{persisted ? "Durable" : "Development only"}</strong></div></div></Panel>
      </section>

      <Panel className="priority-panel">
        <div className="section-heading"><div><h2>Highest-priority exceptions</h2><p>Ranked by priority, then monetary value. Select a row to inspect the supporting detail.</p></div><button type="button" className="text-link" onClick={() => onNavigate("exceptions")}>Open all {formatInteger(data.exception_count)} <ArrowUpRight size={14} /></button></div>
        <ExceptionTable rows={data.exceptions.slice(0, 8)} onSelect={onSelectException} compact />
      </Panel>
    </>
  );
}
