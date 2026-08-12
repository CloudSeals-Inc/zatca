#!/usr/bin/env python3
"""Runnable demonstration.

Generates a synthetic month for a three-property group, runs the full pipeline,
and prints the reconciliation statement. This is what to screen-share.

    python demo.py
"""
from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "synthetic"))

from generate import generate
from zatca_assurance.engine.chain import chain_summary, verify_chain
from zatca_assurance.engine.reconcile import exception_summary, reconcile
from zatca_assurance.evidence.ledger import (
    EvidenceLedger, LocalEd25519Signer, verify_chain as verify_evidence,
)

SAR = lambda d: f"SAR {d:,.2f}"
BAR = "─" * 78


def main() -> None:
    invoices, generation, submissions, ledger_rows = generate(n_invoices=4200, seed=42)

    findings = verify_chain(generation)
    result = reconcile(
        issued=invoices, generated=generation, submissions=submissions,
        posted=ledger_rows, chain_findings=findings,
        period_start=date(2026, 7, 1), period_end=date(2026, 7, 31),
        as_of=date(2026, 8, 3),
    )

    signer = LocalEd25519Signer()
    ev = EvidenceLedger("elect-group", signer)
    ev.append(event_id=result.run_id, actor="agent:reconciler",
              action="three_way_reconciliation",
              subject=f"{result.period_start}..{result.period_end}",
              inputs={"issued": result.issued.count},
              outcome={"exceptions": len(result.exceptions),
                       "exposure_sar": str(result.exposure_sar)})

    print(f"\n{BAR}\nZATCA SUBMISSION ASSURANCE — reconciliation statement")
    print(f"Period {result.period_start} to {result.period_end}   "
          f"Properties: {', '.join(result.property_codes)}")
    print(f"Run {result.run_id}\n{BAR}")

    print("\nPOPULATIONS")
    for label, pop in (("A  Issued in Opera", result.issued),
                       ("B  Accepted by ZATCA", result.accepted),
                       ("C  Posted to ledger", result.posted)):
        print(f"  {label:<26}{pop.count:>7,} invoices   net {SAR(pop.net_total):>20}"
              f"   VAT {SAR(pop.vat_total):>18}")

    print("\nDIFFERENCES")
    for label, diff in (
        ("A \\ B  issued, never accepted", result.issued_not_accepted),
        ("B \\ A  accepted, not issued", result.accepted_not_issued),
        ("A \\ C  issued, not posted", result.issued_not_posted),
        ("C \\ B  posted, NOT ACCEPTED", result.posted_not_accepted),
    ):
        flag = "  <-- filing exposure" if "NOT ACCEPTED" in label and diff else ""
        print(f"  {label:<34}{len(diff):>6} invoices{flag}")

    print(f"\n  Filing exposure carried into the VAT return: {SAR(result.exposure_sar)}")

    print("\nCHAIN INTEGRITY")
    cs = chain_summary(findings)
    if not cs:
        print("  No findings. Counter sequence and hash linkage intact for every unit.")
    for k, v in sorted(cs.items()):
        print(f"  {k:<20}{v:>4}")
    for f in findings[:3]:
        print(f"    · {f.egs_unit_id}: {f.detail[:96]}")

    print("\nEXCEPTIONS BY CATEGORY")
    for cat, row in sorted(exception_summary(result).items(),
                           key=lambda kv: -Decimal(str(kv[1]["net_sar"]))):
        print(f"  {cat:<26}{row['count']:>5}   net {SAR(Decimal(str(row['net_sar']))):>20}")

    print(f"\nTOP EXCEPTIONS  (ranked by priority, then by value — never by date)")
    print(f"  {'PRIORITY':<10}{'CATEGORY':<24}{'INVOICE':<16}{'VALUE':>16}  {'DAYS LEFT':>9}  OWNER")
    for e in result.exceptions[:8]:
        days = "" if e.days_remaining is None else str(e.days_remaining)
        print(f"  {e.priority.value:<10}{e.category.value:<24}"
              f"{(e.invoice_number or '')[:15]:<16}{SAR(e.value_sar):>16}  {days:>9}  {e.owner}")

    problems = verify_evidence(ev.records, public_key_hex=signer.public_key_hex())
    print(f"\nEVIDENCE\n  Records written: {len(ev.records)}")
    print(f"  Chain verification (independent, no platform access): "
          f"{'INTACT' if not problems else 'FAILED: ' + str(problems)}")
    print(f"  Head hash: {ev.head_hash[:32]}…")
    print(f"{BAR}\n")


if __name__ == "__main__":
    main()
