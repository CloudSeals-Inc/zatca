import { ArrowRight, Check, CircleDollarSign, Download, Search, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { PopulationFlow } from "../../components/charts/AssuranceCharts";
import { Badge, CopyButton, PageIntro, Panel, SegmentedTabs, cn } from "../../components/ui";
import { DIFFERENCE_META } from "../../lib/meta";
import { formatInteger, formatSar } from "../../lib/format";
import type { DifferenceKey, ReconciliationResponse } from "../../types/api";

type Tab = "summary" | "differences" | "invoices";

export function ReconciliationPage({ data }: { data: ReconciliationResponse }) {
  const [tab, setTab] = useState<Tab>("summary");
  const [selected, setSelected] = useState<DifferenceKey>("posted_not_accepted");
  const [search, setSearch] = useState("");
  const current = data.differences[selected];
  const invoiceRows = useMemo(() => current.invoices.filter((invoice) => invoice.toLowerCase().includes(search.toLowerCase())), [current.invoices, search]);
  const exportLoaded = () => downloadCsv(`${selected}-loaded-invoices.csv`, ["invoice_number", ...current.invoices]);
  return (
    <>
      <PageIntro eyebrow="Three-way control" title="Reconciliation" description="The property-system, authority and ledger populations are assembled independently. Each difference is reported in count and value; nothing is offset." actions={<button type="button" className="secondary-button" onClick={() => setTab("differences")}>Review four differences <ArrowRight size={16} /></button>} />
      <SegmentedTabs value={tab} onChange={setTab} ariaLabel="Reconciliation views" tabs={[{ value: "summary", label: "Summary" }, { value: "differences", label: "Four differences", count: 4 }, { value: "invoices", label: "Invoice drill-down" }]} />
      {tab === "summary" && (
        <div className="tab-page">
          <Panel className="recon-population"><div className="section-heading"><div><p className="eyebrow">A, B and C</p><h2>Three independent populations</h2></div><Badge tone={data.is_clean ? "success" : "critical"}>{data.is_clean ? "Aligned" : "Differences found"}</Badge></div><PopulationFlow data={data} /></Panel>
          <div className="definition-grid">
            <Panel><span>A</span><h3>Issued</h3><p>Every invoice raised in the property management system during the selected period.</p></Panel>
            <Panel><span>B</span><h3>Accepted</h3><p>Every invoice for which the authority retained an accepted acknowledgement.</p></Panel>
            <Panel><span>C</span><h3>Posted</h3><p>Every invoice recognised in the general ledger and carried toward the return.</p></Panel>
          </div>
        </div>
      )}
      {tab === "differences" && (
        <div className="tab-page">
          <div className="difference-grid">
            {(Object.keys(DIFFERENCE_META) as DifferenceKey[]).map((key) => {
              const meta = DIFFERENCE_META[key]; const difference = data.differences[key];
              return <button type="button" key={key} className={cn("difference-card", meta.exposure && "difference-card--exposure", selected === key && "is-selected")} onClick={() => setSelected(key)}><div className="difference-card__top"><span>{meta.notation}</span>{meta.exposure ? <Badge tone="critical"><CircleDollarSign size={13} /> Filing exposure</Badge> : <Badge tone={difference.count ? "warning" : "success"}>{difference.count ? "Control difference" : <><Check size={13} /> None</>}</Badge>}</div><h2>{meta.label}</h2><p>{meta.description}</p><div className="difference-card__metrics"><div><span>Invoices</span><strong>{formatInteger(difference.count)}</strong></div><div><span>Net SAR</span><strong>{formatSar(difference.net_sar)}</strong></div><div><span>VAT SAR</span><strong>{formatSar(difference.vat_sar)}</strong></div></div></button>;
            })}
          </div>
          <Panel className="difference-note"><TriangleAlert size={20} /><div><strong>No netting across differences</strong><p>A net-nil position across two errors is not a reconciliation. Each set difference above remains a separate control outcome.</p></div></Panel>
        </div>
      )}
      {tab === "invoices" && (
        <div className="tab-page invoice-drill">
          <Panel>
            <div className="section-heading"><div><p className="eyebrow">Selected difference</p><h2>{DIFFERENCE_META[selected].label}</h2></div><div className="button-row"><button className="secondary-button" type="button" onClick={exportLoaded}><Download size={15} /> Export loaded invoices</button></div></div>
            <div className="difference-switcher" role="radiogroup" aria-label="Difference selection">{(Object.keys(DIFFERENCE_META) as DifferenceKey[]).map((key) => <button key={key} type="button" role="radio" aria-checked={selected === key} className={selected === key ? "is-active" : ""} onClick={() => setSelected(key)}>{DIFFERENCE_META[key].notation}<span>{data.differences[key].count}</span></button>)}</div>
            <div className="returned-disclosure"><strong>Showing {formatInteger(current.invoice_count_returned)} of {formatInteger(current.count)} invoice numbers returned by this run.</strong><span>The list is capped at 100. This export contains loaded identifiers only.</span></div>
            <label className="search-field invoice-search"><Search size={16} /><span className="sr-only">Search invoice identifiers</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search loaded invoice numbers" /></label>
            <div className="invoice-list">{invoiceRows.length ? invoiceRows.map((invoice) => <div key={invoice}><span className="font-mono">{invoice}</span><CopyButton value={invoice} label={`Copy ${invoice}`} /></div>) : <div className="invoice-list__empty">No loaded invoice identifiers match this search.</div>}</div>
          </Panel>
        </div>
      )}
    </>
  );
}

function downloadCsv(filename: string, rows: string[]) {
  const blob = new Blob([rows.map((value) => `"${value.replaceAll('"', '""')}"`).join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob); const anchor = document.createElement("a"); anchor.href = url; anchor.download = filename; anchor.click(); URL.revokeObjectURL(url);
}
