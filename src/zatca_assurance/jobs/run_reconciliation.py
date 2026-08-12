"""The daily reconciliation job.

Invoked by EventBridge Scheduler as a one-off Fargate task (see
:mod:`zatca_assurance.jobs.cli`), by the API, or directly for a backfill. The
sequence is deliberate: every stage writes evidence before the next begins, so a
partial failure leaves a record of exactly how far the run got.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Sequence

from ..config import Settings
from ..engine.chain import verify_chain
from ..engine.reconcile import exception_summary, reconcile
from ..evidence.ledger import EvidenceLedger, KmsSigner, LocalEd25519Signer, Signer
from ..models import InvoiceType, ReconciliationResult

log = logging.getLogger("zatca.job")


@dataclass
class Sources:
    invoices: object
    generation: object
    submissions: object
    ledger: object


def build_signer(settings: Settings) -> Signer:
    if settings.use_kms:
        return KmsSigner(settings.kms_key_arn, region_name=settings.aws_region)  # type: ignore[arg-type]
    if settings.environment == "prod":
        raise RuntimeError(
            "KMS_KEY_NAME must be set in production. The local signer is for "
            "development only and produces evidence that cannot be independently trusted."
        )
    log.warning("using local development signer — not valid for production evidence")
    return LocalEd25519Signer()


def run(
    settings: Settings,
    sources: Sources,
    period_start: date,
    period_end: date,
    *,
    properties: Optional[Sequence[str]] = None,
    evidence: Optional[EvidenceLedger] = None,
    as_of: Optional[date] = None,
) -> ReconciliationResult:
    run_id = str(uuid.uuid4())
    ledger = evidence or EvidenceLedger(settings.tenant_id, build_signer(settings))

    log.info("run %s: %s..%s", run_id, period_start, period_end)

    # 1 — ingest -------------------------------------------------------------
    invoices = sources.invoices.fetch_invoices(period_start, period_end, properties)
    generation = sources.generation.fetch_generation(period_start, period_end)
    submissions = sources.submissions.fetch_submissions(period_start, period_end)
    postings = sources.ledger.fetch_ledger(period_start, period_end)

    ledger.append(
        event_id=f"{run_id}:ingest", actor="agent:collector", action="ingest",
        subject=f"{period_start}..{period_end}",
        inputs={"properties": list(properties or [])},
        outcome={"invoices": len(invoices), "generation": len(generation),
                 "submissions": len(submissions), "ledger": len(postings)},
    )

    # 2 — data quality gate --------------------------------------------------
    if not invoices:
        ledger.append(
            event_id=f"{run_id}:gate", actor="agent:collector", action="quality_gate",
            subject=f"{period_start}..{period_end}", inputs={},
            outcome={"result": "stopped", "reason": "no invoices in period"},
        )
        raise ValueError(
            "No invoices found for the period. The run is stopped rather than "
            "reporting a clean reconciliation on absent data."
        )

    # 3 — chain integrity ----------------------------------------------------
    findings = verify_chain(generation, genesis_pih=settings.genesis_pih)
    ledger.append(
        event_id=f"{run_id}:chain", actor="agent:chain_verifier", action="verify_chain",
        subject=f"{period_start}..{period_end}",
        inputs={"records": len(generation)},
        outcome={"findings": len(findings),
                 "types": sorted({f.finding_type for f in findings})},
    )

    # 4 — three-way reconciliation -------------------------------------------
    result = reconcile(
        issued=invoices, generated=generation, submissions=submissions,
        posted=postings, period_start=period_start, period_end=period_end,
        chain_findings=findings, as_of=as_of,
        value_tolerance=Decimal(settings.value_tolerance),
        correction_windows={
            InvoiceType.SIMPLIFIED: settings.simplified_window_days,
            InvoiceType.STANDARD: settings.standard_window_days,
        },
        run_id=run_id,
    )

    ledger.append(
        event_id=f"{run_id}:reconcile", actor="agent:reconciler",
        action="three_way_reconciliation", subject=f"{period_start}..{period_end}",
        inputs={"issued": result.issued.count, "posted": result.posted.count},
        outcome={
            "issued_not_accepted": len(result.issued_not_accepted),
            "accepted_not_issued": len(result.accepted_not_issued),
            "issued_not_posted": len(result.issued_not_posted),
            "posted_not_accepted": len(result.posted_not_accepted),
            "exceptions": len(result.exceptions),
            "exposure_sar": str(result.exposure_sar),
            "summary": {k: {kk: str(vv) for kk, vv in v.items()}
                        for k, v in exception_summary(result).items()},
        },
    )
    log.info("run %s complete: %d exceptions, exposure SAR %s",
             run_id, len(result.exceptions), result.exposure_sar)
    return result
