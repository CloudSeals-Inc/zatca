import { motion, useReducedMotion } from "motion/react";
import { AlertTriangle, ArrowRight, CheckCircle2, Info } from "lucide-react";
import { CATEGORY_META } from "../../lib/meta";
import { formatInteger, formatSar, sumMoney } from "../../lib/format";
import type { PopulationTotals, ReconciliationResponse } from "../../types/api";
import { Badge, cn } from "../ui";

export function PopulationFlow({ data }: { data: ReconciliationResponse }) {
  const populations: Array<{ key: "issued" | "accepted" | "posted"; name: string; code: string; source: string; value: PopulationTotals }> = [
    { key: "issued", name: "Issued", code: "A", source: "Property system", value: data.populations.issued },
    { key: "accepted", name: "Accepted", code: "B", source: "Authority records", value: data.populations.accepted },
    { key: "posted", name: "Posted", code: "C", source: "General ledger", value: data.populations.posted },
  ];
  const reduceMotion = useReducedMotion();
  const connectorLabels = [
    `${formatInteger(data.differences.issued_not_accepted.count)} not accepted`,
    `${formatInteger(data.differences.issued_not_posted.count)} not posted`,
  ];
  return (
    <div className="population-flow" role="img" aria-label={`Three populations: ${data.populations.issued.count} issued, ${data.populations.accepted.count} accepted, ${data.populations.posted.count} posted`}>
      {populations.map((population, index) => {
        return (
          <div className="population-flow__stage-wrap" key={population.key}>
            {index > 0 && <div className="population-flow__connector"><motion.span initial={reduceMotion ? false : { scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: reduceMotion ? 0 : 0.55, delay: index * 0.08 }} /><i aria-hidden="true" /><ArrowRight size={17} /><em>{connectorLabels[index - 1]}</em></div>}
            <motion.article className="population-flow__stage" initial={reduceMotion ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduceMotion ? 0 : 0.35, delay: index * 0.07 }}>
              <div className="population-flow__top"><span>{population.code}</span><p className={index === 0 ? "is-ok" : "is-warning"}>{index === 0 ? "Loaded" : "Variance"}</p></div>
              <h3>{population.name}</h3>
              <strong className="tabular">{formatInteger(population.value.count)}</strong>
              <dl><div><dt>{population.source}</dt><dd /></div><div><dt>Net</dt><dd>{formatSar(population.value.net_total)}</dd></div><div><dt>VAT</dt><dd>{formatSar(population.value.vat_total)}</dd></div></dl>
            </motion.article>
          </div>
        );
      })}
    </div>
  );
}

export function CauseBars({ data }: { data: ReconciliationResponse }) {
  const entries = Object.entries(data.exception_summary)
    .map(([key, value]) => ({ key, count: Number(value.count), net: Number(value.net_sar) }))
    .sort((a, b) => b.net - a.net);
  const max = Math.max(...entries.map((entry) => entry.net), 1);
  const reduceMotion = useReducedMotion();
  if (!entries.length) return <div className="chart-empty"><CheckCircle2 size={26} /><strong>No exception causes</strong><span>The returned population is clean.</span></div>;
  return (
    <div className="cause-bars bars">
      {entries.map((entry, index) => (
        <div className="cause-bar bar-row" key={entry.key} title={`${CATEGORY_META[entry.key as keyof typeof CATEGORY_META]?.label ?? entry.key}: ${formatSar(entry.net)}, ${entry.count} exceptions`}>
          <div className="cause-bar__label bar-label"><strong className="bar-name">{CATEGORY_META[entry.key as keyof typeof CATEGORY_META]?.label ?? entry.key}</strong><span className="bar-count">{formatInteger(entry.count)} exceptions</span></div>
          <div className="cause-bar__track bar-track"><motion.span className={index < 2 ? "bar-fill bar-fill--risk" : "bar-fill"} initial={reduceMotion ? false : { scaleX: 0 }} animate={{ scaleX: entry.net / max }} transition={{ duration: reduceMotion ? 0 : 0.58, delay: index * 0.035, ease: [0.22, 1, 0.36, 1] }} /></div>
          <strong className="bar-value">{formatSar(entry.net)}</strong>
        </div>
      ))}
      <div className="cause-bars__note"><Info size={15} /><p>One invoice can fail in more than one way. Category values overlap and do not sum to filing exposure.</p></div>
    </div>
  );
}

export function PropertyBars({ data, onSelect }: { data: ReconciliationResponse; onSelect?: (property: string) => void }) {
  const max = Math.max(...data.by_property.map((item) => Number(item.net_sar)), 1);
  const total = Number(sumMoney(data.by_property.map((item) => item.net_sar)));
  return (
    <div className="property-bars">
      {data.by_property.map((property, index) => (
        <button type="button" className="property-bar" key={property.property_code} onClick={() => onSelect?.(property.property_code)}>
          <span className="property-bar__rank">{String(index + 1).padStart(2, "0")}</span>
          <div className="property-bar__main"><div><strong>{property.property_code}</strong><span>{property.count} exceptions</span></div><div className="property-bar__track"><span style={{ width: `${(Number(property.net_sar) / max) * 100}%` }} /></div></div>
          <div className="property-bar__value"><strong>{formatSar(property.net_sar)}</strong><span>{total ? ((Number(property.net_sar) / total) * 100).toFixed(1) : "0.0"}% of displayed value</span></div>
          <div className="property-bar__signals"><Badge tone={property.critical ? "critical" : "neutral"}>{property.critical} critical</Badge><Badge tone={property.overdue ? "warning" : "neutral"}>{property.overdue} overdue</Badge></div>
        </button>
      ))}
    </div>
  );
}

export function ChainGraphic({ findings }: { findings: ReconciliationResponse["chain_findings"] }) {
  const hasFindings = findings.length > 0;
  const reduceMotion = useReducedMotion();
  const nodes = hasFindings ? findings.slice(0, 6).map((finding) => ({
    label: finding.icv_from === null ? "No ICV" : finding.icv_to !== null && finding.icv_to !== finding.icv_from ? `${finding.icv_from}-${finding.icv_to}` : `${finding.icv_from}`,
    state: finding.finding_type === "gap" ? "missing" : "bad",
    caption: titleForFinding(finding.finding_type),
  })) : Array.from({ length: 6 }, (_, index) => ({ label: `#${index + 1}`, state: "ok", caption: "linked" }));
  return (
    <div className={cn("chain-graphic chain-stage", hasFindings && "chain-graphic--broken")} aria-label={hasFindings ? `${findings.length} chain findings returned` : "No chain findings returned"}>
      <div className="chain-stage__head"><div><strong>{hasFindings ? "Returned integrity findings" : "No returned integrity findings"}</strong><p>Counter sequence and previous-hash linkage are evaluated independently of submission status.</p></div><Badge tone={hasFindings ? "critical" : "success"}>{hasFindings ? `${findings.length} findings` : "Linked"}</Badge></div>
      <div className="chain-graphic__canvas"><div className="chain-graphic__line"><motion.span initial={reduceMotion ? false : { scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: reduceMotion ? 0 : 0.65 }} /></div>
      {nodes.map((node, index) => <div key={`${node.label}-${index}`} className={cn("chain-graphic__node", `is-${node.state}`)}><div>{node.state === "bad" ? <AlertTriangle size={17} /> : node.state === "ok" && index === nodes.length - 1 ? <CheckCircle2 size={18} /> : <span className="font-mono">{node.label}</span>}</div><small>{node.caption}</small></div>)}</div>
      <div className="chain-graphic__legend"><span><i className="is-ok" /> Linked record</span><span><i className="is-missing" /> Counter gap</span><span><i className="is-bad" /> Integrity finding</span></div>
    </div>
  );
}

function titleForFinding(kind: string): string {
  return kind.replaceAll("_", " ");
}
