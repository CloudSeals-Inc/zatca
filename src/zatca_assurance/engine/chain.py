"""Invoice chain integrity verification.

Under the ZATCA integration phase each generated e-invoice carries a sequential
invoice counter value (ICV) and the hash of the invoice that preceded it (PIH),
forming an unbroken chain per generation unit.

A per-invoice submission log cannot detect a break in that chain, because every
individual invoice in a broken chain can report a successful submission. This
module verifies the chain across the whole population.

NOTE ON SPECIFICATION
    The genesis PIH value and the exact hashing scheme are defined by the
    authority's technical specification and by the behaviour of the customer's
    generation solution. ``genesis_pih`` is therefore configurable and must be
    confirmed against the customer's own implementation before the output of
    this module is relied upon. See ``docs/assumptions.md``.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Sequence

from ..models import ChainFinding, GenerationRecord

# Placeholder used by many implementations for the first invoice in a chain.
# MUST be confirmed per deployment.
DEFAULT_GENESIS_PIH = "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ=="


def _group_by_unit(
    records: Iterable[GenerationRecord],
) -> dict[str, list[GenerationRecord]]:
    grouped: dict[str, list[GenerationRecord]] = defaultdict(list)
    for r in records:
        grouped[r.egs_unit_id].append(r)
    return grouped


def verify_chain(
    records: Iterable[GenerationRecord],
    *,
    genesis_pih: str | None = None,
    expect_start_at: int | None = None,
    check_genesis: bool = False,
) -> list[ChainFinding]:
    """Verify counter continuity and hash linkage for every generation unit.

    Args:
        records: generation records, in any order.
        genesis_pih: expected previous-invoice-hash for the first invoice of a chain.
        expect_start_at: if the chain is expected to begin at a known counter value
            (for example 1 for a newly onboarded unit), supply it. When the
            reconciliation covers a mid-life period this should be left ``None``,
            because the first record in the window is not the first in the chain.
        check_genesis: only meaningful when the window genuinely contains the
            first invoice ever issued by the unit.

    Returns:
        A list of findings. An empty list means the chain is intact for every unit
        represented in ``records``.
    """
    findings: list[ChainFinding] = []
    genesis = genesis_pih or DEFAULT_GENESIS_PIH

    for unit_id, unit_records in _group_by_unit(records).items():
        ordered = sorted(unit_records, key=lambda r: r.icv)
        findings.extend(_verify_unit(unit_id, ordered, genesis, expect_start_at, check_genesis))

    return findings


def _verify_unit(
    unit_id: str,
    ordered: Sequence[GenerationRecord],
    genesis: str,
    expect_start_at: int | None,
    check_genesis: bool,
) -> list[ChainFinding]:
    findings: list[ChainFinding] = []
    if not ordered:
        return findings

    # --- duplicate counter values -------------------------------------------------
    seen: dict[int, list[str]] = defaultdict(list)
    for r in ordered:
        seen[r.icv].append(r.invoice_number)
    for icv, invoice_numbers in sorted(seen.items()):
        if len(invoice_numbers) > 1:
            findings.append(
                ChainFinding(
                    egs_unit_id=unit_id,
                    finding_type="duplicate_icv",
                    icv_from=icv,
                    icv_to=icv,
                    invoice_number=invoice_numbers[0],
                    detail=(
                        f"Counter value {icv} was issued to {len(invoice_numbers)} invoices: "
                        + ", ".join(sorted(invoice_numbers))
                    ),
                )
            )

    # --- expected chain start -----------------------------------------------------
    first = ordered[0]
    if expect_start_at is not None and first.icv != expect_start_at:
        findings.append(
            ChainFinding(
                egs_unit_id=unit_id,
                finding_type="gap",
                icv_from=expect_start_at,
                icv_to=first.icv,
                invoice_number=first.invoice_number,
                detail=(
                    f"Chain was expected to begin at counter {expect_start_at} but the "
                    f"first record found is {first.icv}. "
                    f"{first.icv - expect_start_at} invoice(s) are unaccounted for."
                ),
            )
        )

    if check_genesis and first.pih != genesis:
        findings.append(
            ChainFinding(
                egs_unit_id=unit_id,
                finding_type="hash_mismatch",
                icv_from=first.icv,
                icv_to=first.icv,
                invoice_number=first.invoice_number,
                detail=(
                    "First invoice in the chain does not carry the expected genesis "
                    "previous-invoice hash."
                ),
            )
        )

    # --- sequence gaps and hash linkage ------------------------------------------
    # Deduplicate on ICV for linkage checking; duplicates are already reported above.
    unique: list[GenerationRecord] = []
    last_icv: int | None = None
    for r in ordered:
        if r.icv != last_icv:
            unique.append(r)
            last_icv = r.icv

    for prev, curr in zip(unique, unique[1:]):
        expected = prev.icv + 1
        if curr.icv != expected:
            missing = curr.icv - expected
            findings.append(
                ChainFinding(
                    egs_unit_id=unit_id,
                    finding_type="gap",
                    icv_from=prev.icv,
                    icv_to=curr.icv,
                    invoice_number=curr.invoice_number,
                    detail=(
                        f"Counter jumps from {prev.icv} to {curr.icv}. "
                        f"{missing} invoice(s) generated and lost, never generated, or "
                        f"generated out of sequence."
                    ),
                )
            )

        if curr.pih != prev.invoice_hash:
            findings.append(
                ChainFinding(
                    egs_unit_id=unit_id,
                    finding_type="hash_mismatch",
                    icv_from=prev.icv,
                    icv_to=curr.icv,
                    invoice_number=curr.invoice_number,
                    detail=(
                        f"Invoice {curr.invoice_number} (counter {curr.icv}) carries a "
                        f"previous-invoice hash that does not correspond to invoice "
                        f"{prev.invoice_number} (counter {prev.icv}). The chain is broken "
                        f"at this point even though both invoices may have submitted "
                        f"successfully."
                    ),
                )
            )

    # --- generation timestamps out of order --------------------------------------
    for prev, curr in zip(unique, unique[1:]):
        if curr.generated_at < prev.generated_at:
            findings.append(
                ChainFinding(
                    egs_unit_id=unit_id,
                    finding_type="out_of_order",
                    icv_from=prev.icv,
                    icv_to=curr.icv,
                    invoice_number=curr.invoice_number,
                    detail=(
                        f"Counter {curr.icv} was generated at {curr.generated_at.isoformat()}, "
                        f"before counter {prev.icv} at {prev.generated_at.isoformat()}."
                    ),
                )
            )

    return findings


def chain_summary(findings: Sequence[ChainFinding]) -> dict[str, int]:
    """Counts by finding type, for reporting."""
    summary: dict[str, int] = defaultdict(int)
    for f in findings:
        summary[f.finding_type] += 1
    return dict(summary)
