"""Synthetic data generator.

Produces a realistic Opera/EGS/ZATCA/ledger dataset with a controllable number of
injected defects, so the engine can be demonstrated before any customer data is
available. Every defect type the engine detects can be switched on individually.
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from zatca_assurance.models import (
    GenerationRecord, InvoiceType, LedgerEntry, OperaInvoice,
    SubmissionRecord, SubmissionStatus,
)

VAT_RATE = Decimal("0.15")


def _hash(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def generate(
    *,
    n_invoices: int = 2000,
    properties: tuple[str, ...] = ("RUH01", "JED01", "DMM01"),
    start: datetime | None = None,
    seed: int = 7,
    n_never_submitted: int = 6,
    n_no_response: int = 4,
    n_rejected: int = 9,
    n_warned: int = 12,
    n_chain_gaps: int = 2,
    n_duplicate_icv: int = 1,
    n_value_mismatch: int = 3,
    n_posted_not_accepted: int = 5,
    n_not_posted: int = 2,
):
    rng = random.Random(seed)
    start = start or datetime(2026, 7, 1, tzinfo=timezone.utc)

    invoices: list[OperaInvoice] = []
    for i in range(n_invoices):
        prop = properties[i % len(properties)]
        is_standard = rng.random() < 0.12          # corporate / city ledger
        net = Decimal(rng.randrange(20000, 900000)) / Decimal(100)
        vat = (net * VAT_RATE).quantize(Decimal("0.01"))
        invoices.append(
            OperaInvoice(
                invoice_number=f"{prop}-{100000 + i}",
                property_code=prop,
                issue_datetime=start + timedelta(minutes=rng.randrange(0, 43200)),
                invoice_type=InvoiceType.STANDARD if is_standard else InvoiceType.SIMPLIFIED,
                net_amount=net,
                vat_amount=vat,
                total_amount=net + vat,
                customer_vat_number="3001234567890" if is_standard else None,
            )
        )

    idx = list(range(n_invoices))
    rng.shuffle(idx)
    pool = iter(idx)

    def pick(n: int) -> list[int]:
        """Draw n distinct invoice indices, so defect sets never overlap."""
        return [next(pool) for _ in range(n)]

    never = set(pick(n_never_submitted))
    noresp = set(pick(n_no_response))
    rejected = set(pick(n_rejected))
    warned = set(pick(n_warned))
    vmismatch = set(pick(n_value_mismatch))
    pna = set(pick(n_posted_not_accepted))
    notposted = set(pick(n_not_posted))

    # --- generation records, grouped by property (one EGS unit per property) ------
    generation: list[GenerationRecord] = []
    counters = {p: 0 for p in properties}
    prev_hash = {p: "GENESIS" for p in properties}
    gap_targets = set(pick(n_chain_gaps))
    dup_targets = set(pick(n_duplicate_icv))

    # Counters increment in the order invoices are actually generated, which is
    # chronological per unit. Assigning them in list order would manufacture
    # out-of-order findings that no real generation solution would produce.
    chrono = sorted(range(len(invoices)), key=lambda j: invoices[j].issue_datetime)
    for i in chrono:
        inv = invoices[i]
        if i in never:
            continue                                  # never generated at all
        p = inv.property_code
        counters[p] += 1
        if i in gap_targets:
            counters[p] += 1                          # skip a counter value -> gap
        icv = counters[p]
        if i in dup_targets:
            icv = counters[p] - 1                     # reuse a counter -> duplicate
        h = _hash(f"{inv.invoice_number}|{icv}")
        generation.append(
            GenerationRecord(
                invoice_number=inv.invoice_number,
                egs_unit_id=f"EGS-{p}",
                icv=icv,
                invoice_hash=h,
                pih=prev_hash[p],
                generated_at=inv.issue_datetime + timedelta(seconds=3),
            )
        )
        prev_hash[p] = h

    # --- submissions ---------------------------------------------------------------
    submissions: list[SubmissionRecord] = []
    for i, inv in enumerate(invoices):
        if i in never:
            continue
        if i in noresp:
            st, code, warns, errs = SubmissionStatus.NO_RESPONSE, None, (), ()
        elif i in rejected:
            st, code, warns, errs = (
                SubmissionStatus.REJECTED, "BR-KSA-16",
                (), ("Invalid buyer VAT registration number",))
        elif i in warned:
            st, code, warns, errs = (
                SubmissionStatus.ACCEPTED_WITH_WARNING, "BR-KSA-33-W",
                ("Rounding difference on line total",), ())
        elif i in pna:
            st, code, warns, errs = SubmissionStatus.REJECTED, "BR-KSA-05", (), ("Invalid invoice hash",)
        else:
            st = (SubmissionStatus.CLEARED
                  if inv.invoice_type is InvoiceType.STANDARD
                  else SubmissionStatus.REPORTED)
            code, warns, errs = "200", (), ()
        submissions.append(
            SubmissionRecord(
                invoice_number=inv.invoice_number,
                submitted_at=inv.issue_datetime + timedelta(seconds=8),
                responded_at=(None if st is SubmissionStatus.NO_RESPONSE
                              else inv.issue_datetime + timedelta(seconds=11)),
                status=st, response_code=code, warnings=warns, errors=errs,
                authority_reference=None if st is SubmissionStatus.NO_RESPONSE
                else f"ZR{700000 + i}",
            )
        )

    # --- ledger ---------------------------------------------------------------------
    ledger: list[LedgerEntry] = []
    for i, inv in enumerate(invoices):
        if i in notposted:
            continue
        net, vat = inv.net_amount, inv.vat_amount
        if i in vmismatch:
            net = net + Decimal("13.50")              # posting differs from register
        ledger.append(
            LedgerEntry(
                invoice_number=inv.invoice_number,
                property_code=inv.property_code,
                posting_date=inv.issue_datetime.date(),
                net_amount=net,
                vat_amount=vat,
            )
        )

    return invoices, generation, submissions, ledger
