import { AlertOctagon, Clock3, Download, FileWarning, TimerReset } from "lucide-react";
import { ExceptionTable } from "../../components/data-table/ExceptionTable";
import { Badge, MetricCard, PageIntro, Panel } from "../../components/ui";
import { formatInteger } from "../../lib/format";
import type { ReconciliationException, ReconciliationResponse } from "../../types/api";

export function ExceptionsPage({ data, onSelect, propertyFilter }: { data: ReconciliationResponse; onSelect: (row: ReconciliationException) => void; propertyFilter: string }) {
  const exportRows = () => {
    const headers = ["priority", "invoice", "property", "category", "net_sar", "vat_sar", "owner", "deadline", "days_remaining", "detail"];
    const body = data.exceptions.map((row) => [row.priority, row.invoice_number ?? "", row.property_code ?? "", row.category, row.value_sar, row.vat_sar, row.owner, row.deadline ?? "", row.days_remaining ?? "", row.detail]);
    const csv = [headers, ...body].map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\n"); const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" })); const anchor = document.createElement("a"); anchor.href = url; anchor.download = "loaded-exceptions.csv"; anchor.click(); URL.revokeObjectURL(url);
  };
  return (
    <>
      <PageIntro eyebrow="Owned and dated" title="Exception book" description="Every returned difference carries a cause, value, owner and configured deadline. The default order preserves priority, monetary value and urgency." actions={<button type="button" className="secondary-button" onClick={exportRows}><Download size={15} /> Export {data.exception_count_returned === data.exception_count ? "all returned" : "loaded"} rows</button>} />
      <section className="metric-grid metric-grid--four"><MetricCard label="Total exceptions" value={formatInteger(data.exception_count)} detail="Full-population total for this run" tone={data.exception_count ? "critical" : "success"} icon={<FileWarning size={18} />} /><MetricCard label="Critical" value={formatInteger(data.critical_count)} detail="Never submitted or posted without acceptance" tone={data.critical_count ? "critical" : "success"} icon={<AlertOctagon size={18} />} /><MetricCard label="Past deadline" value={formatInteger(data.overdue_count)} detail="Correction window already closed" tone={data.overdue_count ? "warning" : "success"} icon={<Clock3 size={18} />} /><MetricCard label="Closing within 7 days" value={formatInteger(data.closing_within_7_count)} detail="Still correctable, but not for long" tone={data.closing_within_7_count ? "warning" : "success"} icon={<TimerReset size={18} />} /></section>
      <Panel className="exceptions-panel"><div className="section-heading"><div><p className="eyebrow">Read-only work book</p><h2>Exceptions ranked by materiality</h2></div><Badge tone={data.exception_count_returned < data.exception_count ? "warning" : "neutral"}>Showing {data.exception_count_returned} of {data.exception_count} returned</Badge></div><p className="panel-description">Assignment, correction and closure happen in the customer&apos;s existing workflow. This view does not write back to source systems.</p><ExceptionTable rows={data.exceptions} onSelect={onSelect} initialProperty={propertyFilter} /></Panel>
    </>
  );
}
