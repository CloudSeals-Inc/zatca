"""Domain models.

These are deliberately independent of any source system. Adapters in
``zatca_assurance.ingestion`` map vendor payloads onto these types, which is what
allows the engine to be reused across Opera Cloud, a different PMS, or a direct
ERP feed without touching the reconciliation logic.
"""
from __future__ import annotations

from datetime import datetime, date
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict


class InvoiceType(str, Enum):
    """ZATCA distinguishes two categories with different obligations."""

    SIMPLIFIED = "simplified"  # B2C — reported to the authority after issue
    STANDARD = "standard"      # B2B — cleared by the authority before issue


class SubmissionStatus(str, Enum):
    CLEARED = "cleared"
    REPORTED = "reported"
    ACCEPTED_WITH_WARNING = "accepted_with_warning"
    REJECTED = "rejected"
    NO_RESPONSE = "no_response"
    NOT_SUBMITTED = "not_submitted"


class ExceptionCategory(str, Enum):
    NEVER_SUBMITTED = "never_submitted"
    NO_RESPONSE = "no_response"
    REJECTED = "rejected"
    ACCEPTED_WITH_WARNING = "accepted_with_warning"
    CHAIN_BREAK = "chain_break"
    VALUE_MISMATCH = "value_mismatch"
    NOT_POSTED = "not_posted"
    POSTED_NOT_ACCEPTED = "posted_not_accepted"


class Priority(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class _Base(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OperaInvoice(_Base):
    """An invoice as raised in the property management system."""

    invoice_number: str
    property_code: str
    issue_datetime: datetime
    invoice_type: InvoiceType
    currency: str = "SAR"
    net_amount: Decimal
    vat_amount: Decimal
    total_amount: Decimal
    customer_vat_number: Optional[str] = None
    is_credit_note: bool = False
    original_invoice_number: Optional[str] = None

    @property
    def business_date(self) -> date:
        return self.issue_datetime.date()


class GenerationRecord(_Base):
    """A record produced by the e-invoice generation solution (the EGS unit).

    ``icv`` is the invoice counter value and ``pih`` the previous invoice hash.
    Together these form the chain that :mod:`zatca_assurance.engine.chain` verifies.
    """

    invoice_number: str
    egs_unit_id: str
    icv: int
    invoice_hash: str
    pih: str
    generated_at: datetime
    uuid: Optional[str] = None


class SubmissionRecord(_Base):
    """The outcome of submitting one invoice to the authority."""

    invoice_number: str
    submitted_at: Optional[datetime] = None
    responded_at: Optional[datetime] = None
    status: SubmissionStatus
    response_code: Optional[str] = None
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    authority_reference: Optional[str] = None


class LedgerEntry(_Base):
    """Revenue and output VAT as posted to the general ledger."""

    invoice_number: str
    property_code: str
    posting_date: date
    net_amount: Decimal
    vat_amount: Decimal


class ChainFinding(_Base):
    egs_unit_id: str
    finding_type: str          # gap | duplicate_icv | hash_mismatch | out_of_order
    icv_from: Optional[int] = None
    icv_to: Optional[int] = None
    invoice_number: Optional[str] = None
    detail: str


class ReconciliationException(_Base):
    invoice_number: Optional[str]
    property_code: Optional[str]
    category: ExceptionCategory
    priority: Priority
    owner: str
    value_sar: Decimal
    vat_sar: Decimal
    detail: str
    deadline: Optional[date] = None
    days_remaining: Optional[int] = None


class PopulationTotals(_Base):
    count: int
    net_total: Decimal
    vat_total: Decimal


class ReconciliationResult(_Base):
    """The complete output of one reconciliation run."""

    run_id: str
    period_start: date
    period_end: date
    property_codes: tuple[str, ...]

    issued: PopulationTotals            # A — raised in the PMS
    accepted: PopulationTotals          # B — accepted by the authority
    posted: PopulationTotals            # C — posted to the ledger

    issued_not_accepted: tuple[str, ...] = Field(default_factory=tuple)   # A \ B
    accepted_not_issued: tuple[str, ...] = Field(default_factory=tuple)   # B \ A
    issued_not_posted: tuple[str, ...] = Field(default_factory=tuple)     # A \ C
    posted_not_accepted: tuple[str, ...] = Field(default_factory=tuple)   # C \ B

    # Count and value for each of the four differences, keyed by the field names
    # above. A count on its own does not tell a CFO whether a difference matters:
    # four invoices can be a rounding artefact or a material exposure, and only
    # the value distinguishes them.
    difference_totals: dict[str, PopulationTotals] = Field(default_factory=dict)

    chain_findings: tuple[ChainFinding, ...] = Field(default_factory=tuple)
    exceptions: tuple[ReconciliationException, ...] = Field(default_factory=tuple)

    @property
    def exposure_sar(self) -> Decimal:
        """Total value of invoices carried in the ledger that the authority has no record of."""
        return sum(
            (e.value_sar for e in self.exceptions
             if e.category is ExceptionCategory.POSTED_NOT_ACCEPTED),
            Decimal("0"),
        )

    @property
    def is_clean(self) -> bool:
        return not self.exceptions and not self.chain_findings
