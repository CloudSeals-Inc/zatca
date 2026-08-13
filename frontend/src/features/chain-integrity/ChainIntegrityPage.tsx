import { AlertTriangle, Copy, Download, Fingerprint, GitCommitHorizontal, Link2, Network, ScanLine } from "lucide-react";
import { useMemo, useState } from "react";
import { ChainGraphic } from "../../components/charts/AssuranceCharts";
import { Badge, CopyButton, MetricCard, PageIntro, Panel, SegmentedTabs } from "../../components/ui";
import { formatInteger, titleCase } from "../../lib/format";
import type { ChainFinding, ReconciliationResponse } from "../../types/api";

type Tab = "summary" | "units" | "findings";

const FINDING_ICON: Record<string, typeof Link2> = { gap: ScanLine, duplicate_icv: Copy, hash_mismatch: Fingerprint, out_of_order: GitCommitHorizontal };

export function ChainIntegrityPage({ data }: { data: ReconciliationResponse }) {
  const [tab, setTab] = useState<Tab>("summary");
  const units = useMemo(() => aggregateUnits(data.chain_findings), [data.chain_findings]);
  const kinds = useMemo(() => Object.entries(data.chain_findings.reduce<Record<string, number>>((result, finding) => { result[finding.finding_type] = (result[finding.finding_type] ?? 0) + 1; return result; }, {})).sort((a, b) => b[1] - a[1]), [data.chain_findings]);
  const mostCommon = kinds[0];
  const hashMismatches = kinds.find(([kind]) => kind === "hash_mismatch")?.[1] ?? 0;
  return (
    <>
      <PageIntro eyebrow="Per generation unit" title="Chain integrity" description="Counter sequence, previous-hash linkage, duplicate counters and ordering are checked across each returned generation unit. A successful submission status cannot establish these controls." />
      <SegmentedTabs value={tab} onChange={setTab} ariaLabel="Chain integrity views" tabs={[{ value: "summary", label: "Summary" }, { value: "units", label: "By generation unit", count: units.length }, { value: "findings", label: "Findings", count: data.chain_findings.length }]} />
      {tab === "summary" && <div className="tab-page"><section className="metric-grid metric-grid--four chain-kpis"><MetricCard label="Findings" value={formatInteger(data.chain_findings.length)} detail="Across the selected period" tone={data.chain_findings.length ? "critical" : "success"} icon={<AlertTriangle size={18} />} /><MetricCard label="Units affected" value={formatInteger(units.length)} detail="Units with at least one returned finding" tone={units.length ? "warning" : "success"} icon={<Network size={18} />} /><MetricCard label="Most common kind" value={mostCommon ? titleCase(mostCommon[0]) : "None"} detail={mostCommon ? `${mostCommon[1]} of ${data.chain_findings.length} findings` : "No returned chain findings"} tone={mostCommon ? "warning" : "success"} icon={<Link2 size={18} />} /><MetricCard label="Hash mismatches" value={formatInteger(hashMismatches)} detail="Previous-invoice linkage failures" tone={hashMismatches ? "critical" : "success"} icon={<Fingerprint size={18} />} /></section><Panel className="chain-summary"><ChainGraphic findings={data.chain_findings} /><div className="finding-kind-grid">{kinds.map(([kind, count]) => { const Icon = FINDING_ICON[kind] ?? AlertTriangle; return <article key={kind}><Icon size={18} /><strong>{titleCase(kind)}</strong><span>{count}</span></article>; })}</div></Panel><Panel className="scope-note"><strong>Scope boundary</strong><p>Only returned findings support data-driven claims. A unit with no finding is not labelled healthy because the API does not return full unit coverage or certificate-renewal context.</p></Panel></div>}
      {tab === "units" && <div className="tab-page"><Panel className="unit-table-panel"><div className="section-heading"><div><p className="eyebrow">Affected units only</p><h2>Findings by generation unit</h2></div><Badge tone="warning">No inferred healthy units</Badge></div><div className="unit-list">{units.map((unit) => <details key={unit.id}><summary><span className="font-mono">{unit.id}</span><div>{Object.entries(unit.kinds).map(([kind, count]) => <Badge key={kind} tone="warning">{titleCase(kind)} {count}</Badge>)}</div><strong>{unit.findings.length} findings</strong></summary><div className="unit-list__details">{unit.findings.map((finding, index) => <FindingRow key={`${finding.finding_type}-${index}`} finding={finding} />)}</div></details>)}</div></Panel></div>}
      {tab === "findings" && <div className="tab-page"><Panel><div className="section-heading"><div><p className="eyebrow">Returned population</p><h2>Every chain finding</h2></div><button type="button" className="secondary-button" onClick={() => exportFindings(data.chain_findings)}><Download size={15} /> Export loaded findings</button></div><div className="findings-list">{data.chain_findings.map((finding, index) => <FindingRow key={`${finding.egs_unit_id}-${finding.finding_type}-${index}`} finding={finding} />)}</div></Panel></div>}
    </>
  );
}

function FindingRow({ finding }: { finding: ChainFinding }) {
  const Icon = FINDING_ICON[finding.finding_type] ?? AlertTriangle;
  const range = finding.icv_from === null ? "No ICV supplied" : finding.icv_to === null || finding.icv_from === finding.icv_to ? `ICV ${finding.icv_from}` : `ICV ${finding.icv_from}-${finding.icv_to}`;
  return <article className="finding-row"><div className="finding-row__icon"><Icon size={18} /></div><div><div className="finding-row__title"><Badge tone="warning">{titleCase(finding.finding_type)}</Badge><span className="font-mono">{finding.egs_unit_id}</span><span>{range}</span></div><strong>{finding.invoice_number ?? "No invoice identifier"}</strong><p>{finding.detail}</p></div><CopyButton value={finding.detail} label="Copy finding detail" /></article>;
}

function aggregateUnits(findings: ChainFinding[]) {
  const map = new Map<string, { id: string; findings: ChainFinding[]; kinds: Record<string, number> }>();
  findings.forEach((finding) => { const unit = map.get(finding.egs_unit_id) ?? { id: finding.egs_unit_id, findings: [], kinds: {} }; unit.findings.push(finding); unit.kinds[finding.finding_type] = (unit.kinds[finding.finding_type] ?? 0) + 1; map.set(finding.egs_unit_id, unit); });
  return [...map.values()].sort((a, b) => b.findings.length - a.findings.length);
}

function exportFindings(findings: ChainFinding[]) {
  const headers = ["unit", "kind", "icv_from", "icv_to", "invoice", "detail"];
  const rows = findings.map((finding) => [finding.egs_unit_id, finding.finding_type, finding.icv_from ?? "", finding.icv_to ?? "", finding.invoice_number ?? "", finding.detail]);
  const csv = [headers, ...rows].map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\n"); const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" })); const anchor = document.createElement("a"); anchor.href = url; anchor.download = "loaded-chain-findings.csv"; anchor.click(); URL.revokeObjectURL(url);
}
