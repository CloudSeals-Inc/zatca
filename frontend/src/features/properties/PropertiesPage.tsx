import { ArrowRight, Building2, Download, TriangleAlert } from "lucide-react";
import { PropertyBars } from "../../components/charts/AssuranceCharts";
import { Badge, PageIntro, Panel } from "../../components/ui";
import { formatInteger, formatSar, sumMoney } from "../../lib/format";
import type { ReconciliationResponse } from "../../types/api";

export function PropertiesPage({ data, onViewExceptions }: { data: ReconciliationResponse; onViewExceptions: (property: string) => void }) {
  const totalValue = sumMoney(data.by_property.map((property) => property.net_sar));
  const totalVat = sumMoney(data.by_property.map((property) => property.vat_sar));
  const maxValue = Math.max(...data.by_property.map((property) => Number(property.net_sar)), 1);
  return (
    <>
      <PageIntro eyebrow="Across the group" title="Property portfolio" description="Value at issue is ranked across the returned property population. An invoice with several causes can appear more than once, so this is not a filing-exposure total." actions={<button type="button" className="secondary-button" onClick={() => exportProperties(data)}><Download size={15} /> Export property summary</button>} />
      <section className="property-card-grid" aria-label="Property risk cards">{data.by_property.map((property, index) => <button type="button" className="property-risk-card" key={property.property_code} onClick={() => onViewExceptions(property.property_code)}><div className="property-risk-card__top"><span>{property.property_code.slice(0, 2)}</span><small>Risk position {String(index + 1).padStart(2, "0")}</small></div><h2>{property.property_code}</h2><strong className="tabular">{formatSar(property.net_sar)}</strong><p>Displayed exception value</p><div className="property-risk-card__meter"><span style={{ width: `${(Number(property.net_sar) / maxValue) * 100}%` }} /></div><div className="property-risk-card__stats"><span><strong>{formatInteger(property.count)}</strong><small>Exceptions</small></span><span><strong>{formatInteger(property.critical)}</strong><small>Critical</small></span><span><strong>{formatInteger(property.overdue)}</strong><small>Overdue</small></span></div></button>)}</section>
      <Panel className="properties-hero"><div className="section-heading"><div><p className="eyebrow">Where the problem sits</p><h2>Ranked by displayed exception value</h2></div><Badge tone="warning"><TriangleAlert size={13} /> Overlapping values</Badge></div><PropertyBars data={data} onSelect={onViewExceptions} /></Panel>
      <Panel className="property-table-panel">
        <div className="data-grid__scroll"><table className="property-table"><caption className="sr-only">Property exception summary</caption><thead><tr><th>Property</th><th>Share of value</th><th>Net SAR</th><th>VAT SAR</th><th>Exceptions</th><th>Critical</th><th>Past deadline</th><th><span className="sr-only">Action</span></th></tr></thead><tbody>{data.by_property.map((property) => <tr key={property.property_code}><td><span className="property-code"><Building2 size={16} />{property.property_code}</span></td><td><strong>{Number(totalValue) ? ((Number(property.net_sar) / Number(totalValue)) * 100).toFixed(1) : "0.0"}%</strong></td><td className="tabular">{formatSar(property.net_sar)}</td><td className="tabular">{formatSar(property.vat_sar)}</td><td>{formatInteger(property.count)}</td><td><Badge tone={property.critical ? "critical" : "neutral"}>{property.critical}</Badge></td><td><Badge tone={property.overdue ? "warning" : "neutral"}>{property.overdue}</Badge></td><td><button type="button" className="row-action" onClick={() => onViewExceptions(property.property_code)}>View exceptions <ArrowRight size={14} /></button></td></tr>)}</tbody><tfoot><tr><td>All properties</td><td>100.0%</td><td>{formatSar(totalValue)}</td><td>{formatSar(totalVat)}</td><td>{data.exception_count}</td><td>{data.critical_count}</td><td>{data.overdue_count}</td><td /></tr></tfoot></table></div>
      </Panel>
    </>
  );
}

function exportProperties(data: ReconciliationResponse) {
  const rows = [["property", "exception_count", "net_sar", "vat_sar", "critical", "overdue"], ...data.by_property.map((property) => [property.property_code, property.count, property.net_sar, property.vat_sar, property.critical, property.overdue])];
  const csv = rows.map((row) => row.map((cell) => `"${cell}"`).join(",")).join("\n"); const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" })); const anchor = document.createElement("a"); anchor.href = url; anchor.download = "property-summary.csv"; anchor.click(); URL.revokeObjectURL(url);
}
