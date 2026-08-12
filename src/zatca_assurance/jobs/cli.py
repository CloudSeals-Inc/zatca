"""Entry point for the scheduled reconciliation.

EventBridge Scheduler starts a Fargate task that runs this module. It is also
the right way to run a backfill by hand:

    python -m zatca_assurance.jobs.cli --start 2026-07-01 --end 2026-07-31

Exit codes are meaningful, because a scheduler that cannot tell a clean run from
a failed one is not a control:

    0  the run completed and the reconciliation is clean
    1  the run completed and exceptions were found
    2  the run could not be completed — bad input, missing data, or a failure
       to persist evidence

Exit code 1 is not an error. It is the service doing its job.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Sequence

from ..config import Settings, load_settings
from ..engine.reconcile import exception_summary
from ..evidence.ledger import EvidenceLedger
from ..evidence.store import EvidenceWriteError, S3EvidenceStore
from ..ingestion.files import (
    FileGenerationSource, FileInvoiceSource, FileLedgerSource, FileSubmissionSource,
)
from .run_reconciliation import Sources, build_signer, run

log = logging.getLogger("zatca.cli")

EXIT_CLEAN = 0
EXIT_EXCEPTIONS = 1
EXIT_FAILED = 2


def resolve_period(period: str, today: Optional[date] = None) -> tuple[date, date]:
    """Named periods, evaluated against the local date the task starts on.

    The task runs in the Riyadh timezone by way of the schedule, but the
    container clock is UTC. At 03:00 Riyadh it is 00:00 UTC on the same day, so
    the two agree for every schedule this service uses. If the schedule ever
    moves before 03:00 Riyadh, this needs a timezone, not an assumption.
    """
    today = today or datetime.now(timezone.utc).date()

    yesterday = today - timedelta(days=1)

    if period == "yesterday":
        return yesterday, yesterday
    if period == "month-to-date":
        # Anchored on yesterday, not on today. Run on the first of a month, an
        # interval anchored on today would start after it ended and the daily
        # reconciliation would fail every month; anchored on yesterday it
        # covers the month that just closed, which is what is wanted anyway.
        return yesterday.replace(day=1), yesterday
    if period == "last-month":
        first_of_this_month = today.replace(day=1)
        end = first_of_this_month - timedelta(days=1)
        return end.replace(day=1), end
    if period == "last-7-days":
        return today - timedelta(days=7), today - timedelta(days=1)

    raise ValueError(f"unknown period {period!r}")


def build_sources(settings: Settings) -> Sources:
    s = settings.sources
    return Sources(
        invoices=FileInvoiceSource(s["opera"].location),
        generation=FileGenerationSource(s["egs"].location),
        submissions=FileSubmissionSource(s["zatca"].location),
        ledger=FileLedgerSource(s["ledger"].location),
    )


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="zatca-reconcile",
        description="Run a three-way reconciliation and write the evidence.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--period",
        choices=["yesterday", "month-to-date", "last-month", "last-7-days"],
        default="month-to-date",
        help="Named period. Default: month-to-date, ending yesterday.",
    )
    group.add_argument("--start", type=date.fromisoformat, help="Explicit period start, YYYY-MM-DD.")
    parser.add_argument("--end", type=date.fromisoformat, help="Explicit period end, YYYY-MM-DD.")
    parser.add_argument(
        "--properties",
        help="Comma-separated property codes. Default: every property in the extract.",
    )
    parser.add_argument(
        "--no-evidence",
        action="store_true",
        help="Do not persist evidence. Development only; a production run without evidence is not a run.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    args = parse_args(argv)

    if args.start and not args.end:
        log.error("--start requires --end")
        return EXIT_FAILED

    settings = load_settings()

    if args.start:
        period_start, period_end = args.start, args.end
    else:
        period_start, period_end = resolve_period(args.period)

    if period_end < period_start:
        log.error("period end %s precedes start %s", period_end, period_start)
        return EXIT_FAILED

    properties = (
        tuple(p.strip() for p in args.properties.split(",") if p.strip())
        if args.properties else None
    )

    persist = settings.persist_evidence and not args.no_evidence
    if settings.environment == "prod" and not persist:
        log.error(
            "EVIDENCE_BUCKET is not set. A production run that does not persist "
            "evidence produces a result nobody can rely on; refusing to start."
        )
        return EXIT_FAILED

    ledger = EvidenceLedger(settings.tenant_id, build_signer(settings))

    try:
        result = run(
            settings, build_sources(settings), period_start, period_end,
            properties=properties, evidence=ledger,
        )
    except ValueError as exc:
        # The quality gate refused the run. The refusal itself is evidence, so
        # it is persisted before the process exits.
        log.error("run stopped: %s", exc)
        if persist and ledger.records:
            try:
                _persist(settings, ledger, run_id="stopped")
            except EvidenceWriteError as write_exc:
                log.error("could not persist the stop record: %s", write_exc)
        return EXIT_FAILED
    except Exception:
        log.exception("run failed")
        return EXIT_FAILED

    if persist:
        try:
            manifest = _persist(settings, ledger, run_id=result.run_id)
            log.info("evidence head %s over %d records",
                     manifest["head_hash"][:12], manifest["record_count"])
        except EvidenceWriteError:
            log.exception(
                "evidence could not be persisted; the run is reported as failed "
                "even though the reconciliation itself completed"
            )
            return EXIT_FAILED

    summary = {
        "run_id": result.run_id,
        "period": {"start": str(result.period_start), "end": str(result.period_end)},
        "properties": list(result.property_codes),
        "differences": {
            "issued_not_accepted": len(result.issued_not_accepted),
            "accepted_not_issued": len(result.accepted_not_issued),
            "issued_not_posted": len(result.issued_not_posted),
            "posted_not_accepted": len(result.posted_not_accepted),
        },
        "chain_findings": len(result.chain_findings),
        "exceptions": len(result.exceptions),
        "exposure_sar": str(result.exposure_sar),
        "is_clean": result.is_clean,
        "summary": {k: {kk: str(vv) for kk, vv in v.items()}
                    for k, v in exception_summary(result).items()},
    }
    print(json.dumps(summary, ensure_ascii=False))

    return EXIT_CLEAN if result.is_clean else EXIT_EXCEPTIONS


def _persist(settings: Settings, ledger: EvidenceLedger, *, run_id: str) -> dict:
    store = S3EvidenceStore(settings.evidence_bucket, region_name=settings.aws_region)
    return store.persist(settings.tenant_id, run_id, ledger.records)


if __name__ == "__main__":
    sys.exit(main())
