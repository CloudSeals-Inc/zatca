"""HTTP surface.

Deployed to ECS Fargate behind an internal load balancer: the ALB has no
internet-facing scheme, the tasks have no public address, and the security group
admits only the ranges named in the deployment. There is no public ingress.
"""
from __future__ import annotations

import logging
import os
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..config import load_settings, Settings
from ..engine.reconcile import exception_summary
from ..evidence.ledger import EvidenceLedger
from ..evidence.store import EvidenceWriteError, S3EvidenceStore
from ..jobs.cli import build_sources
from ..jobs.run_reconciliation import build_signer, run

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("zatca.api")

app = FastAPI(
    title="ZATCA Submission Assurance",
    version="1.0.0",
    description="Independent verification that invoices issued reached the authority.",
)


def get_settings() -> Settings:
    return load_settings()


STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """The operator view.

    A single static file served from the same container, calling the same API
    any other consumer would. There is no server-side rendering and no second
    deployment: what the reader sees is what the endpoint returns.
    """
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


# Vite emits immutable, content-hashed bundles below ``assets``. They remain on
# the same origin as the API, so the deployed Lambda needs no Node runtime, CDN,
# or second public service.
app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="frontend-assets")


class HealthResponse(BaseModel):
    status: str
    tenant: str
    environment: str
    signing: str
    evidence: str


@app.get("/healthz", response_model=HealthResponse)
def healthz(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        tenant=settings.tenant_id,
        environment=settings.environment,
        signing="kms" if settings.use_kms else "local-dev",
        evidence=settings.evidence_bucket or "not-persisted",
    )


def _by_property(result) -> list[dict]:
    """Exceptions aggregated per property, worst first.

    A group operator's first question is which property is carrying the
    problem, and answering it from the truncated exception list would be wrong.
    Computed here, over the whole population, for that reason.
    """
    from collections import defaultdict
    from decimal import Decimal

    buckets: dict[str, dict] = defaultdict(
        lambda: {"count": 0, "net_sar": Decimal("0"), "vat_sar": Decimal("0"),
                 "overdue": 0, "critical": 0}
    )

    for exc in result.exceptions:
        code = exc.property_code or "unattributed"
        bucket = buckets[code]
        bucket["count"] += 1
        bucket["net_sar"] += exc.value_sar
        bucket["vat_sar"] += exc.vat_sar
        if exc.days_remaining is not None and exc.days_remaining < 0:
            bucket["overdue"] += 1
        if exc.priority.value == "critical":
            bucket["critical"] += 1

    rows = [
        {"property_code": code, "count": b["count"], "net_sar": str(b["net_sar"]),
         "vat_sar": str(b["vat_sar"]), "overdue": b["overdue"], "critical": b["critical"]}
        for code, b in buckets.items()
    ]
    rows.sort(key=lambda r: Decimal(r["net_sar"]), reverse=True)
    return rows


@app.post("/v1/reconciliations")
def create_reconciliation(
    period_start: date = Query(...),
    period_end: date = Query(...),
    properties: Optional[str] = Query(None, description="comma-separated property codes"),
    settings: Settings = Depends(get_settings),
):
    if period_end < period_start:
        raise HTTPException(400, "period_end must not precede period_start")
    props = tuple(p.strip() for p in properties.split(",")) if properties else None

    ledger = EvidenceLedger(settings.tenant_id, build_signer(settings))
    try:
        result = run(settings, build_sources(settings), period_start, period_end,
                     properties=props, evidence=ledger)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    # The result is not returned until its evidence is durable. A caller that
    # received a reconciliation with no corresponding evidence record would hold
    # a number nobody can later substantiate.
    manifest = None
    if settings.persist_evidence:
        try:
            store = S3EvidenceStore(settings.evidence_bucket, region_name=settings.aws_region)
            manifest = store.persist(settings.tenant_id, result.run_id, ledger.records)
        except EvidenceWriteError as exc:
            log.exception("evidence write failed for run %s", result.run_id)
            raise HTTPException(500, f"evidence could not be persisted: {exc}") from exc
    elif settings.environment == "prod":
        raise HTTPException(500, "EVIDENCE_BUCKET is not configured in a production deployment")

    return {
        "evidence": {
            "head_hash": manifest["head_hash"],
            "record_count": manifest["record_count"],
            "key_id": manifest["key_id"],
        } if manifest else None,
        # Totals are computed over every exception, not over the truncated list
        # below. A consumer that counted the list would silently under-report as
        # soon as a period produced more than the cap.
        "exception_count": len(result.exceptions),
        "exception_count_returned": min(len(result.exceptions), 200),
        "overdue_count": sum(
            1 for e in result.exceptions
            if e.days_remaining is not None and e.days_remaining < 0
        ),
        "critical_count": sum(
            1 for e in result.exceptions if e.priority.value == "critical"
        ),
        "closing_within_7_count": sum(
            1 for e in result.exceptions
            if e.days_remaining is not None and 0 <= e.days_remaining <= 7
        ),
        "by_property": _by_property(result),
        # Whose reconciliation this is. A report that does not name its subject is
        # a report someone can mistake for another tenant's.
        "tenant": settings.tenant_id,
        "run_id": result.run_id,
        "period": {"start": str(result.period_start), "end": str(result.period_end)},
        "properties": list(result.property_codes),
        "populations": {
            "issued": result.issued.model_dump(mode="json"),
            "accepted": result.accepted.model_dump(mode="json"),
            "posted": result.posted.model_dump(mode="json"),
        },
        # Count and value per difference. The counts were here before the values
        # were, and a count alone cannot tell a reader whether a difference is a
        # rounding artefact or a filing exposure.
        "differences": {
            key: {
                "count": totals.count,
                "net_sar": str(totals.net_total),
                "vat_sar": str(totals.vat_total),
                # Capped: a difference can contain the whole population, and the
                # full list belongs in the CSV rather than in a dashboard payload.
                "invoices": list(getattr(result, key))[:100],
                "invoice_count_returned": min(len(getattr(result, key)), 100),
            }
            for key, totals in result.difference_totals.items()
        },
        "chain_findings": [f.model_dump(mode="json") for f in result.chain_findings],
        "exception_summary": {k: {kk: str(vv) for kk, vv in v.items()}
                              for k, v in exception_summary(result).items()},
        "exposure_sar": str(result.exposure_sar),
        "is_clean": result.is_clean,
        "exceptions": [e.model_dump(mode="json") for e in result.exceptions[:200]],
    }
