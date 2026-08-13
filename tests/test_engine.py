"""Tests for the assurance engine.

These verify the behaviour the customer is being asked to rely on: that a break in
the invoice chain is detected even when every invoice submitted successfully, that
each of the four population differences is computed independently, and that the
evidence chain fails verification if a record is altered.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "synthetic"))

from zatca_assurance.engine.chain import verify_chain  # noqa: E402
from zatca_assurance.engine.reconcile import reconcile, exception_summary  # noqa: E402
from zatca_assurance.evidence.ledger import (  # noqa: E402
    EvidenceLedger, LocalEd25519Signer, canonical_json, digest,
    verify_chain as verify_evidence,
)
from zatca_assurance.models import (  # noqa: E402
    ExceptionCategory, GenerationRecord, InvoiceType, LedgerEntry,
    OperaInvoice, Priority, SubmissionRecord, SubmissionStatus,
)
from generate import generate  # noqa: E402

UTC = timezone.utc


# ------------------------------------------------------------------ helpers

def _gen(unit: str, icv: int, inv_hash: str, pih: str, no: str = None, at: datetime = None):
    return GenerationRecord(
        invoice_number=no or f"INV-{icv}",
        egs_unit_id=unit,
        icv=icv,
        invoice_hash=inv_hash,
        pih=pih,
        generated_at=at or datetime(2026, 7, 1, 10, icv % 60, tzinfo=UTC),
    )


def _inv(no: str, net="100.00", vat="15.00", prop="RUH01",
         itype=InvoiceType.SIMPLIFIED, day=1):
    return OperaInvoice(
        invoice_number=no, property_code=prop,
        issue_datetime=datetime(2026, 7, day, 12, 0, tzinfo=UTC),
        invoice_type=itype,
        net_amount=Decimal(net), vat_amount=Decimal(vat),
        total_amount=Decimal(net) + Decimal(vat),
    )


def _sub(no: str, status=SubmissionStatus.REPORTED, **kw):
    return SubmissionRecord(invoice_number=no, status=status, **kw)


def _led(no: str, net="100.00", vat="15.00", prop="RUH01"):
    return LedgerEntry(invoice_number=no, property_code=prop,
                       posting_date=date(2026, 7, 1),
                       net_amount=Decimal(net), vat_amount=Decimal(vat))


# ------------------------------------------------------------------ chain

class TestChainIntegrity:
    def test_intact_chain_produces_no_findings(self):
        records = [
            _gen("EGS-1", 1, "h1", "GENESIS"),
            _gen("EGS-1", 2, "h2", "h1"),
            _gen("EGS-1", 3, "h3", "h2"),
        ]
        assert verify_chain(records) == []

    def test_detects_counter_gap(self):
        records = [
            _gen("EGS-1", 1, "h1", "GENESIS"),
            _gen("EGS-1", 2, "h2", "h1"),
            _gen("EGS-1", 4, "h4", "h2"),   # 3 is missing
        ]
        findings = verify_chain(records)
        gaps = [f for f in findings if f.finding_type == "gap"]
        assert len(gaps) == 1
        assert gaps[0].icv_from == 2 and gaps[0].icv_to == 4
        assert "1 invoice(s)" in gaps[0].detail

    def test_detects_hash_mismatch_even_when_sequence_is_perfect(self):
        """The failure a submission log cannot show: sequence fine, linkage broken."""
        records = [
            _gen("EGS-1", 1, "h1", "GENESIS"),
            _gen("EGS-1", 2, "h2", "WRONG"),   # should carry h1
            _gen("EGS-1", 3, "h3", "h2"),
        ]
        findings = verify_chain(records)
        mismatches = [f for f in findings if f.finding_type == "hash_mismatch"]
        assert len(mismatches) == 1
        assert mismatches[0].icv_to == 2

    def test_detects_duplicate_counter(self):
        records = [
            _gen("EGS-1", 1, "h1", "GENESIS", no="A"),
            _gen("EGS-1", 2, "h2", "h1", no="B"),
            _gen("EGS-1", 2, "h2b", "h1", no="C"),
        ]
        findings = verify_chain(records)
        dups = [f for f in findings if f.finding_type == "duplicate_icv"]
        assert len(dups) == 1
        assert "B" in dups[0].detail and "C" in dups[0].detail

    def test_units_are_verified_independently(self):
        """A gap in one property must not be reported against another."""
        records = [
            _gen("EGS-A", 1, "a1", "GENESIS"), _gen("EGS-A", 2, "a2", "a1"),
            _gen("EGS-B", 1, "b1", "GENESIS"), _gen("EGS-B", 3, "b3", "b1"),
        ]
        findings = verify_chain(records)
        assert {f.egs_unit_id for f in findings} == {"EGS-B"}

    def test_detects_out_of_order_generation(self):
        records = [
            _gen("EGS-1", 1, "h1", "GENESIS", at=datetime(2026, 7, 1, 12, 0, tzinfo=UTC)),
            _gen("EGS-1", 2, "h2", "h1", at=datetime(2026, 7, 1, 11, 0, tzinfo=UTC)),
        ]
        findings = verify_chain(records)
        assert any(f.finding_type == "out_of_order" for f in findings)

    def test_expected_start_detects_invoices_before_the_window(self):
        records = [_gen("EGS-1", 5, "h5", "h4")]
        findings = verify_chain(records, expect_start_at=1)
        assert findings and findings[0].finding_type == "gap"
        assert "4 invoice(s) are unaccounted for" in findings[0].detail


# ------------------------------------------------------------------ reconciliation

class TestThreeWayReconciliation:
    def test_clean_period_has_no_exceptions(self):
        inv = [_inv("A"), _inv("B")]
        gen = [_gen("EGS-1", 1, "h1", "GENESIS", no="A"),
               _gen("EGS-1", 2, "h2", "h1", no="B")]
        sub = [_sub("A"), _sub("B")]
        led = [_led("A"), _led("B")]
        r = reconcile(issued=inv, generated=gen, submissions=sub, posted=led,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        assert r.is_clean
        assert r.issued.count == r.accepted.count == r.posted.count == 2

    def test_never_submitted_is_critical(self):
        inv = [_inv("A"), _inv("B")]
        r = reconcile(issued=inv, generated=[], submissions=[_sub("A")],
                      posted=[_led("A")],
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        never = [e for e in r.exceptions if e.category is ExceptionCategory.NEVER_SUBMITTED]
        assert len(never) == 1 and never[0].invoice_number == "B"
        assert never[0].priority is Priority.CRITICAL

    def test_posted_not_accepted_is_the_filing_exposure(self):
        """Ledger carries an invoice the authority rejected: the C\\B difference."""
        inv = [_inv("A", net="500.00", vat="75.00")]
        sub = [_sub("A", status=SubmissionStatus.REJECTED,
                    errors=("Invalid invoice hash",))]
        led = [_led("A", net="500.00", vat="75.00")]
        r = reconcile(issued=inv, generated=[], submissions=sub, posted=led,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        assert r.posted_not_accepted == ("A",)
        assert r.exposure_sar == Decimal("500.00")
        top = r.exceptions[0]
        assert top.category is ExceptionCategory.POSTED_NOT_ACCEPTED
        assert top.priority is Priority.CRITICAL

    def test_all_four_differences_reported_separately(self):
        """Two errors that offset each other are still two errors."""
        inv = [_inv("A"), _inv("B")]                        # A issued
        sub = [_sub("A"), _sub("GHOST")]                    # GHOST accepted, not issued
        led = [_led("A"), _led("GHOST")]
        r = reconcile(issued=inv, generated=[], submissions=sub, posted=led,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        assert "B" in r.issued_not_accepted
        assert "GHOST" in r.accepted_not_issued
        assert "B" in r.issued_not_posted
        assert r.posted_not_accepted == ()

    def test_value_mismatch_between_register_and_ledger(self):
        inv = [_inv("A", net="100.00", vat="15.00")]
        sub = [_sub("A")]
        led = [_led("A", net="113.50", vat="15.00")]
        r = reconcile(issued=inv, generated=[], submissions=sub, posted=led,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        vm = [e for e in r.exceptions if e.category is ExceptionCategory.VALUE_MISMATCH]
        assert len(vm) == 1 and vm[0].value_sar == Decimal("13.50")

    def test_accepted_with_warning_is_surfaced_not_ignored(self):
        inv = [_inv("A")]
        sub = [_sub("A", status=SubmissionStatus.ACCEPTED_WITH_WARNING,
                    warnings=("Rounding difference",))]
        r = reconcile(issued=inv, generated=[], submissions=sub, posted=[_led("A")],
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        assert any(e.category is ExceptionCategory.ACCEPTED_WITH_WARNING
                   for e in r.exceptions)

    def test_exceptions_ranked_by_priority_then_value(self):
        inv = [_inv("SMALL", net="10.00", vat="1.50"),
               _inv("BIG", net="9000.00", vat="1350.00")]
        sub = [_sub("SMALL", status=SubmissionStatus.REJECTED),
               _sub("BIG", status=SubmissionStatus.REJECTED)]
        led = [_led("SMALL", net="10.00", vat="1.50"),
               _led("BIG", net="9000.00", vat="1350.00")]
        r = reconcile(issued=inv, generated=[], submissions=sub, posted=led,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 15))
        assert r.exceptions[0].invoice_number == "BIG"

    def test_deadline_differs_by_invoice_type(self):
        simple = _inv("S", itype=InvoiceType.SIMPLIFIED, day=1)
        standard = _inv("T", itype=InvoiceType.STANDARD, day=1)
        r = reconcile(issued=[simple, standard], generated=[], submissions=[],
                      posted=[], period_start=date(2026, 7, 1),
                      period_end=date(2026, 7, 31), as_of=date(2026, 7, 1))
        by_no = {e.invoice_number: e for e in r.exceptions
                 if e.category is ExceptionCategory.NEVER_SUBMITTED}
        assert by_no["S"].days_remaining == 30
        assert by_no["T"].days_remaining == 14


# ------------------------------------------------------------------ evidence

class TestEvidenceFabric:
    def test_canonical_json_is_order_independent(self):
        a = {"b": 1, "a": {"z": 2, "y": 3}}
        b = {"a": {"y": 3, "z": 2}, "b": 1}
        assert canonical_json(a) == canonical_json(b)
        assert digest(a) == digest(b)

    def test_chain_verifies_when_intact(self):
        signer = LocalEd25519Signer()
        ledger = EvidenceLedger("elect-group", signer)
        for i in range(5):
            ledger.append(event_id=f"e{i}", actor="agent:reconciler",
                          action="reconcile", subject=f"INV-{i}",
                          inputs={"n": i}, outcome={"result": "matched"})
        assert verify_evidence(ledger.records,
                               public_key_hex=signer.public_key_hex()) == []

    def test_altering_a_record_breaks_verification(self):
        signer = LocalEd25519Signer()
        ledger = EvidenceLedger("elect-group", signer)
        for i in range(4):
            ledger.append(event_id=f"e{i}", actor="agent:reconciler",
                          action="reconcile", subject=f"INV-{i}",
                          inputs={"n": i}, outcome={"result": "matched"})
        records = list(ledger.records)
        tampered = records[1].__class__(
            **{**records[1].__dict__, "outcome": {"result": "TAMPERED"}}
        )
        records[1] = tampered
        problems = verify_evidence(records, public_key_hex=signer.public_key_hex())
        assert problems, "altering a record must break the chain"

    def test_signature_verifies_against_public_key(self):
        signer = LocalEd25519Signer()
        ledger = EvidenceLedger("t", signer)
        rec = ledger.append(event_id="e", actor="a", action="x", subject="s",
                            inputs={}, outcome={})
        assert rec.signature and rec.prev_record_hash == "0" * 64
        assert verify_evidence([rec], public_key_hex=signer.public_key_hex()) == []


# ------------------------------------------------------------------ end to end

class TestEndToEnd:
    def test_synthetic_dataset_finds_every_injected_defect(self):
        inv, gen, sub, led = generate(n_invoices=1200, seed=11)
        findings = verify_chain(gen)
        r = reconcile(issued=inv, generated=gen, submissions=sub, posted=led,
                      chain_findings=findings,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 20))
        cats = {e.category for e in r.exceptions}
        for expected in (
            ExceptionCategory.NEVER_SUBMITTED,
            ExceptionCategory.NO_RESPONSE,
            ExceptionCategory.REJECTED,
            ExceptionCategory.ACCEPTED_WITH_WARNING,
            ExceptionCategory.CHAIN_BREAK,
            ExceptionCategory.VALUE_MISMATCH,
        ):
            assert expected in cats, f"{expected} not detected"
        assert r.exposure_sar > 0
        assert not r.is_clean

        summary = exception_summary(r)
        assert sum(int(v["count"]) for v in summary.values()) == len(r.exceptions)

    def test_reconciliation_is_written_to_evidence(self):
        inv, gen, sub, led = generate(n_invoices=300, seed=3)
        findings = verify_chain(gen)
        r = reconcile(issued=inv, generated=gen, submissions=sub, posted=led,
                      chain_findings=findings,
                      period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
                      as_of=date(2026, 7, 20))
        signer = LocalEd25519Signer()
        ledger = EvidenceLedger("elect-group", signer)
        ledger.append(
            event_id=r.run_id, actor="agent:reconciler", action="three_way_reconciliation",
            subject=f"{r.period_start}..{r.period_end}",
            inputs={"issued": r.issued.count, "posted": r.posted.count},
            outcome={"exceptions": len(r.exceptions),
                     "exposure_sar": str(r.exposure_sar)},
        )
        assert verify_evidence(ledger.records,
                               public_key_hex=signer.public_key_hex()) == []

def test_difference_totals_carry_count_and_value():
    """A count alone cannot tell a reader whether a difference matters.

    Four invoices can be a rounding artefact or a filing exposure, and only the
    value distinguishes them. This pins the totals to the populations they are
    drawn from so the dashboard and the CSV can never disagree with each other.
    """
    invoices, generation, submissions, ledger = generate(n_invoices=600, seed=13)
    result = reconcile(
        issued=invoices,
        generated=generation,
        submissions=submissions,
        posted=ledger,
        period_start=date(2026, 7, 1),
        period_end=date(2026, 12, 31),
        as_of=date(2026, 8, 12),
    )

    keys = (
        "issued_not_accepted",
        "accepted_not_issued",
        "issued_not_posted",
        "posted_not_accepted",
    )
    assert set(result.difference_totals) == set(keys)

    issued_by_no = {i.invoice_number: i for i in invoices}
    posted_by_no = {p.invoice_number: p for p in ledger}

    for key in keys:
        numbers = getattr(result, key)
        totals = result.difference_totals[key]

        # The count is the length of the difference itself, never a filtered
        # subset: an invoice number neither side can account for still counts.
        assert totals.count == len(numbers)

        expected_net = sum(
            (
                (issued_by_no.get(no) or posted_by_no.get(no)).net_amount
                if (no in issued_by_no or no in posted_by_no)
                else Decimal("0")
            )
            for no in numbers
        ) or Decimal("0")
        assert totals.net_total == expected_net

    # An empty difference reports zero value, not a missing entry -- the
    # dashboard renders every difference whether or not it is populated.
    for key in keys:
        if not getattr(result, key):
            assert result.difference_totals[key].count == 0
            assert result.difference_totals[key].net_total == Decimal("0")
