import { CloudOff, FileKey2, Fingerprint, KeyRound, Link2, ShieldCheck } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { Badge, CopyButton, PageIntro, Panel } from "../../components/ui";
import { formatDate, formatInteger, formatSar, truncateMiddle } from "../../lib/format";
import type { HealthResponse, ReconciliationResponse } from "../../types/api";

export function EvidencePage({ data, health }: { data: ReconciliationResponse; health: HealthResponse | null }) {
  const persisted = data.evidence !== null;
  const development = health?.signing !== "kms";
  const hash = data.evidence?.head_hash ?? "Not persisted";
  const key = data.evidence?.key_id ?? (development ? "local-ed25519-dev" : "Unavailable");
  const command = `# Retrieve the records written for this run\naws s3 cp --recursive \\\n  s3://<evidence-bucket>/evidence/tenant=${data.tenant}/.../run=${data.run_id}/ ./evidence/\n\n# Verify the chain with the repository verifier\npython tools/verify_evidence.py ./evidence \\\n  --public-key evidence-public-key.der \\\n  --expect-head ${data.evidence?.head_hash ?? "<head-hash-not-persisted>"}`;
  return (
    <>
      <PageIntro eyebrow="Independently verifiable" title="Evidence and verification" description="Understand the run's signing mode, hash linkage, persistence state, and independent verification path." />
      <section className="evidence-hero">
        <div className="evidence-hero__seal"><div><EvidenceSeal verified={persisted} /><p>{persisted ? "Signed evidence persisted" : "Development evidence state"}</p></div></div>
        <div className="evidence-hero__copy"><span className={persisted ? "evidence-state evidence-state--verified" : "evidence-state"}>{persisted ? "Production evidence" : "Development evidence state"}</span><h2>{persisted ? "The evidence record is persisted, hash-linked, and independently verifiable." : "The demonstration record can be signed, but it is not persisted as production evidence."}</h2><p>{persisted ? "The returned manifest identifies the durable record set and signer used for this run." : "The local signer validates the evidence-chain concept. Production assurance requires configured KMS signing and durable evidence storage."}</p><div className="evidence-hero__hash"><small>Evidence head hash</small><strong className="font-mono">{hash}</strong>{persisted && <CopyButton value={hash} label="Copy head hash" />}</div><div className="evidence-hero__meta"><div><small>Records</small><strong>{persisted ? formatInteger(data.evidence?.record_count ?? 0) : "-"}</strong></div><div><small>Signer</small><strong>{development ? "Local development" : "AWS KMS"}</strong></div><div><small>Persistence</small><strong>{persisted ? "Durable" : "Not persisted"}</strong></div></div></div>
      </section>
      <Panel className="verification-flow"><div className="section-heading"><div><h2>Independent verification flow</h2><p>Five transparent steps from the trusted public key to signature verification.</p></div><Badge tone="info">Five deterministic checks</Badge></div><ol><li><span><KeyRound size={18} /></span><div><strong>Retrieve public key</strong><p>Obtain it from KMS independently of this service.</p></div></li><li><span><FileKey2 size={18} /></span><div><strong>Retrieve records</strong><p>Pull the immutable objects for the tenant and run.</p></div></li><li><span><Fingerprint size={18} /></span><div><strong>Recompute hashes</strong><p>Canonicalise every payload and calculate its digest.</p></div></li><li><span><Link2 size={18} /></span><div><strong>Validate linkage</strong><p>Match every previous-hash pointer to its predecessor.</p></div></li><li><span><ShieldCheck size={18} /></span><div><strong>Verify signature</strong><p>Validate the signed chain head with the trusted key.</p></div></li></ol></Panel>
      <Panel className="verification-command"><div className="section-heading"><div><h2>Verification command</h2><p>Run independently using the repository verifier.</p></div><CopyButton value={command} label="Copy verification command" /></div><pre><code>{command}</code></pre><p>{persisted ? "Replace the date partition with the path returned by the evidence retrieval workflow." : "Placeholders remain because this development run returned no persisted manifest."}</p></Panel>
      <Panel className="run-metadata"><div className="section-heading"><div><h2>This run</h2><p>Factual metadata returned by the reconciliation API.</p></div></div><dl><div><dt>Tenant</dt><dd>{data.tenant}</dd></div><div><dt>Period</dt><dd>{formatDate(data.period.start)} to {formatDate(data.period.end)}</dd></div><div><dt>Properties read</dt><dd>{data.properties.join(", ") || "All returned properties"}</dd></div><div><dt>Invoices read</dt><dd>{formatInteger(data.populations.issued.count)}</dd></div><div><dt>Exceptions raised</dt><dd>{formatInteger(data.exception_count)}</dd></div><div><dt>Chain findings</dt><dd>{formatInteger(data.chain_findings.length)}</dd></div><div><dt>Filing exposure</dt><dd>{formatSar(data.exposure_sar)}</dd></div><div><dt>Signing key</dt><dd className="font-mono">{truncateMiddle(key, 14, 8)}</dd></div></dl></Panel>
    </>
  );
}

function EvidenceSeal({ verified }: { verified: boolean }) {
  const reduceMotion = useReducedMotion();
  return <div className={`evidence-seal ${verified ? "is-verified" : ""}`}><motion.span initial={reduceMotion ? false : { scale: 0.7, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", duration: reduceMotion ? 0 : 0.55 }}>{verified ? <ShieldCheck size={70} /> : <CloudOff size={62} />}</motion.span><i /><b /></div>;
}
