"""Three-way reconciliation: issued, accepted, posted.

Three records should describe the same population of invoices for a period:

    A  what the property management system issued
    B  what the authority accepted
    C  what was posted to the general ledger and carried into the return

This module computes each of the four differences separately. A net-nil position
across two differences is not treated as a reconciliation, because two errors that
happen to offset each other are still two errors.
"""
from __future__ import annotations

import uuid as _uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable, Sequence

from ..models import (
    ChainFinding,
    ExceptionCategory,
    GenerationRecord,
    InvoiceType,
    LedgerEntry,
    OperaInvoice,
    PopulationTotals,
    Priority,
    ReconciliationException,
    ReconciliationResult,
    SubmissionRecord,
    SubmissionStatus,
)

ACCEPTED_STATUSES = {
    SubmissionStatus.CLEARED,
    SubmissionStatus.REPORTED,
    SubmissionStatus.ACCEPTED_WITH_WARNING,
}

# Owner routing by exception category. Configurable per tenant in production;
# these are the defaults proposed in the workflow document.
DEFAULT_OWNERS: dict[ExceptionCategory, str] = {
    ExceptionCategory.NEVER_SUBMITTED: "Finance systems",
    ExceptionCategory.NO_RESPONSE: "Integration owner",
    ExceptionCategory.REJECTED: "Property finance",
    ExceptionCategory.ACCEPTED_WITH_WARNING: "Tax lead",
    ExceptionCategory.CHAIN_BREAK: "Integration owner",
    ExceptionCategory.VALUE_MISMATCH: "Finance",
    ExceptionCategory.NOT_POSTED: "Finance",
    ExceptionCategory.POSTED_NOT_ACCEPTED: "Tax lead",
}

DEFAULT_PRIORITIES: dict[ExceptionCategory, Priority] = {
    ExceptionCategory.POSTED_NOT_ACCEPTED: Priority.CRITICAL,
    ExceptionCategory.NEVER_SUBMITTED: Priority.CRITICAL,
    ExceptionCategory.CHAIN_BREAK: Priority.HIGH,
    ExceptionCategory.NO_RESPONSE: Priority.HIGH,
    ExceptionCategory.REJECTED: Priority.HIGH,
    ExceptionCategory.VALUE_MISMATCH: Priority.MEDIUM,
    ExceptionCategory.ACCEPTED_WITH_WARNING: Priority.MEDIUM,
    ExceptionCategory.NOT_POSTED: Priority.MEDIUM,
}

# Correction windows in days, by invoice type. These are configuration, not
# constants of nature: confirm against the current specification per deployment.
DEFAULT_CORRECTION_WINDOW_DAYS: dict[InvoiceType, int] = {
    InvoiceType.SIMPLIFIED: 30,
    InvoiceType.STANDARD: 14,
}

_ZERO = Decimal("0")


def _difference_totals(
    numbers: Sequence[str],
    issued_by_no: dict[str, OperaInvoice],
    posted_by_no: dict[str, LedgerEntry],
) -> PopulationTotals:
    """Count and value for one difference.

    The property system is the preferred source of value, because it is the
    system that raised the invoice. Where a difference contains invoice numbers
    the property system has never heard of -- B \\ A, accepted by the authority
    but not issued in Opera -- the ledger is used instead. Where neither holds the
    number, the count still increments and the value contributes nothing: an
    invoice number the authority accepted that neither the property system nor
    the ledger can account for is the most serious finding in the reconciliation,
    and silently dropping it from the count to keep the value tidy would be the
    wrong trade.
    """
    items: list[tuple[Decimal, Decimal]] = []
    for no in numbers:
        inv = issued_by_no.get(no)
        if inv is not None:
            items.append((inv.net_amount, inv.vat_amount))
            continue
        entry = posted_by_no.get(no)
        if entry is not None:
            items.append((entry.net_amount, entry.vat_amount))
            continue
        items.append((_ZERO, _ZERO))
    return _totals(items)


def _totals(items: Sequence[tuple[Decimal, Decimal]]) -> PopulationTotals:
    return PopulationTotals(
        count=len(items),
        net_total=sum((n for n, _ in items), _ZERO),
        vat_total=sum((v for _, v in items), _ZERO),
    )


def reconcile(
    *,
    issued: Iterable[OperaInvoice],
    generated: Iterable[GenerationRecord],
    submissions: Iterable[SubmissionRecord],
    posted: Iterable[LedgerEntry],
    period_start: date,
    period_end: date,
    chain_findings: Sequence[ChainFinding] = (),
    as_of: date | None = None,
    value_tolerance: Decimal = Decimal("0.01"),
    owners: dict[ExceptionCategory, str] | None = None,
    correction_windows: dict[InvoiceType, int] | None = None,
    run_id: str | None = None,
) -> ReconciliationResult:
    """Run the full three-way reconciliation for a period.

    Every difference is computed independently and reported separately.
    """
    as_of = as_of or date.today()
    owners = {**DEFAULT_OWNERS, **(owners or {})}
    windows = {**DEFAULT_CORRECTION_WINDOW_DAYS, **(correction_windows or {})}

    issued_by_no: dict[str, OperaInvoice] = {i.invoice_number: i for i in issued}
    gen_by_no: dict[str, GenerationRecord] = {g.invoice_number: g for g in generated}
    sub_by_no: dict[str, SubmissionRecord] = {s.invoice_number: s for s in submissions}
    posted_by_no: dict[str, LedgerEntry] = {p.invoice_number: p for p in posted}

    accepted_nos = {
        no for no, s in sub_by_no.items() if s.status in ACCEPTED_STATUSES
    }

    a_keys = set(issued_by_no)
    b_keys = accepted_nos
    c_keys = set(posted_by_no)

    a_not_b = sorted(a_keys - b_keys)
    b_not_a = sorted(b_keys - a_keys)
    a_not_c = sorted(a_keys - c_keys)
    c_not_b = sorted(c_keys - b_keys)

    exceptions: list[ReconciliationException] = []

    # --- A \ B : issued but never accepted ---------------------------------------
    for no in a_not_b:
        inv = issued_by_no[no]
        sub = sub_by_no.get(no)
        if sub is None or sub.status is SubmissionStatus.NOT_SUBMITTED:
            category = ExceptionCategory.NEVER_SUBMITTED
            detail = (
                "Raised in the property system with no generation or submission record. "
                "Invisible to every other control in the pipeline."
            )
        elif sub.status is SubmissionStatus.NO_RESPONSE:
            category = ExceptionCategory.NO_RESPONSE
            detail = (
                "Submitted but no terminal response was received. Status is genuinely "
                "unknown; it must not be assumed successful."
            )
        else:  # rejected
            category = ExceptionCategory.REJECTED
            codes = ", ".join(sub.errors) if sub.errors else (sub.response_code or "no code")
            detail = f"Rejected by the authority ({codes}). Correct and resubmit inside the window."
        exceptions.append(
            _make_exception(inv, category, detail, owners, windows, as_of)
        )

    # --- B \ A : accepted but not in the register --------------------------------
    for no in b_not_a:
        sub = sub_by_no[no]
        exceptions.append(
            ReconciliationException(
                invoice_number=no,
                property_code=None,
                category=ExceptionCategory.VALUE_MISMATCH,
                priority=Priority.HIGH,
                owner=owners[ExceptionCategory.VALUE_MISMATCH],
                value_sar=_ZERO,
                vat_sar=_ZERO,
                detail=(
                    "Accepted by the authority but absent from the invoice register. "
                    "Indicates a duplicate submission, or test data submitted against "
                    "the live taxpayer identity."
                ),
                deadline=None,
                days_remaining=None,
            )
        )

    # --- A \ C : issued but not posted -------------------------------------------
    for no in a_not_c:
        inv = issued_by_no[no]
        exceptions.append(
            _make_exception(
                inv,
                ExceptionCategory.NOT_POSTED,
                "Issued in the property system but not posted to the ledger. Revenue "
                "billed and not recognised, or a posting failure between systems.",
                owners,
                windows,
                as_of,
            )
        )

    # --- C \ B : posted but not accepted (the filing exposure) --------------------
    for no in c_not_b:
        entry = posted_by_no[no]
        inv = issued_by_no.get(no)
        exceptions.append(
            ReconciliationException(
                invoice_number=no,
                property_code=entry.property_code,
                category=ExceptionCategory.POSTED_NOT_ACCEPTED,
                priority=Priority.CRITICAL,
                owner=owners[ExceptionCategory.POSTED_NOT_ACCEPTED],
                value_sar=entry.net_amount,
                vat_sar=entry.vat_amount,
                detail=(
                    "Carried in the ledger and into the VAT return, with no record of "
                    "acceptance by the authority. This is a filing exposure."
                ),
                deadline=_deadline(inv, windows) if inv else None,
                days_remaining=_days_remaining(inv, windows, as_of) if inv else None,
            )
        )

    # --- accepted with warnings ---------------------------------------------------
    for no, sub in sub_by_no.items():
        if sub.status is SubmissionStatus.ACCEPTED_WITH_WARNING and no in issued_by_no:
            inv = issued_by_no[no]
            warn = "; ".join(sub.warnings) if sub.warnings else "unspecified warning"
            exceptions.append(
                _make_exception(
                    inv,
                    ExceptionCategory.ACCEPTED_WITH_WARNING,
                    f"Accepted with warning ({warn}). Technically passed, so routinely "
                    f"ignored; a recurring pattern indicates a systemic defect upstream.",
                    owners,
                    windows,
                    as_of,
                )
            )

    # --- value mismatches on invoices present in all three ------------------------
    for no in sorted(a_keys & b_keys & c_keys):
        inv = issued_by_no[no]
        entry = posted_by_no[no]
        net_diff = (inv.net_amount - entry.net_amount).copy_abs()
        vat_diff = (inv.vat_amount - entry.vat_amount).copy_abs()
        if net_diff > value_tolerance or vat_diff > value_tolerance:
            exceptions.append(
                ReconciliationException(
                    invoice_number=no,
                    property_code=inv.property_code,
                    category=ExceptionCategory.VALUE_MISMATCH,
                    priority=Priority.MEDIUM,
                    owner=owners[ExceptionCategory.VALUE_MISMATCH],
                    value_sar=net_diff,
                    vat_sar=vat_diff,
                    detail=(
                        f"Register shows net {inv.net_amount} / VAT {inv.vat_amount}; "
                        f"ledger shows net {entry.net_amount} / VAT {entry.vat_amount}."
                    ),
                    deadline=_deadline(inv, windows),
                    days_remaining=_days_remaining(inv, windows, as_of),
                )
            )

    # --- chain findings promoted to exceptions ------------------------------------
    for f in chain_findings:
        inv = issued_by_no.get(f.invoice_number or "")
        exceptions.append(
            ReconciliationException(
                invoice_number=f.invoice_number,
                property_code=inv.property_code if inv else None,
                category=ExceptionCategory.CHAIN_BREAK,
                priority=DEFAULT_PRIORITIES[ExceptionCategory.CHAIN_BREAK],
                owner=owners[ExceptionCategory.CHAIN_BREAK],
                value_sar=inv.net_amount if inv else _ZERO,
                vat_sar=inv.vat_amount if inv else _ZERO,
                detail=f"[{f.finding_type}] unit {f.egs_unit_id}: {f.detail}",
                deadline=None,
                days_remaining=None,
            )
        )

    exceptions.sort(key=_exception_sort_key)

    properties = tuple(sorted({i.property_code for i in issued_by_no.values()}))

    return ReconciliationResult(
        run_id=run_id or str(_uuid.uuid4()),
        period_start=period_start,
        period_end=period_end,
        property_codes=properties,
        issued=_totals([(i.net_amount, i.vat_amount) for i in issued_by_no.values()]),
        accepted=_totals(
            [
                (issued_by_no[n].net_amount, issued_by_no[n].vat_amount)
                for n in accepted_nos
                if n in issued_by_no
            ]
        ),
        posted=_totals([(p.net_amount, p.vat_amount) for p in posted_by_no.values()]),
        issued_not_accepted=tuple(a_not_b),
        accepted_not_issued=tuple(b_not_a),
        issued_not_posted=tuple(a_not_c),
        posted_not_accepted=tuple(c_not_b),
        difference_totals={
            "issued_not_accepted": _difference_totals(a_not_b, issued_by_no, posted_by_no),
            "accepted_not_issued": _difference_totals(b_not_a, issued_by_no, posted_by_no),
            "issued_not_posted": _difference_totals(a_not_c, issued_by_no, posted_by_no),
            "posted_not_accepted": _difference_totals(c_not_b, issued_by_no, posted_by_no),
        },
        chain_findings=tuple(chain_findings),
        exceptions=tuple(exceptions),
    )


# --------------------------------------------------------------------------- helpers


_PRIORITY_ORDER = {
    Priority.CRITICAL: 0,
    Priority.HIGH: 1,
    Priority.MEDIUM: 2,
    Priority.LOW: 3,
}


def _exception_sort_key(e: ReconciliationException):
    """Rank by priority, then by money, then by urgency. Never by date alone."""
    return (
        _PRIORITY_ORDER[e.priority],
        -(e.value_sar + e.vat_sar),
        e.days_remaining if e.days_remaining is not None else 9999,
    )


def _deadline(inv: OperaInvoice, windows: dict[InvoiceType, int]) -> date:
    return inv.business_date + timedelta(days=windows[inv.invoice_type])


def _days_remaining(
    inv: OperaInvoice, windows: dict[InvoiceType, int], as_of: date
) -> int:
    return (_deadline(inv, windows) - as_of).days


def _make_exception(
    inv: OperaInvoice,
    category: ExceptionCategory,
    detail: str,
    owners: dict[ExceptionCategory, str],
    windows: dict[InvoiceType, int],
    as_of: date,
) -> ReconciliationException:
    return ReconciliationException(
        invoice_number=inv.invoice_number,
        property_code=inv.property_code,
        category=category,
        priority=DEFAULT_PRIORITIES[category],
        owner=owners[category],
        value_sar=inv.net_amount,
        vat_sar=inv.vat_amount,
        detail=detail,
        deadline=_deadline(inv, windows),
        days_remaining=_days_remaining(inv, windows, as_of),
    )


def exception_summary(result: ReconciliationResult) -> dict[str, dict[str, object]]:
    """Counts and values by category, for the daily statement."""
    agg: dict[str, dict[str, object]] = defaultdict(
        lambda: {"count": 0, "net_sar": _ZERO, "vat_sar": _ZERO}
    )
    for e in result.exceptions:
        row = agg[e.category.value]
        row["count"] = int(row["count"]) + 1
        row["net_sar"] = Decimal(str(row["net_sar"])) + e.value_sar
        row["vat_sar"] = Decimal(str(row["vat_sar"])) + e.vat_sar
    return dict(agg)
