"""Source adapter interfaces.

The engine depends only on these protocols. Swapping a file drop for a live API
is a change of adapter, not a change to any reconciliation logic — which is what
allows a proof of concept to run on historical extracts and then move to live
feeds without rework.
"""
from __future__ import annotations

from datetime import date
from typing import Protocol, Sequence

from ..models import GenerationRecord, LedgerEntry, OperaInvoice, SubmissionRecord


class InvoiceSource(Protocol):
    def fetch_invoices(self, start: date, end: date,
                       properties: Sequence[str] | None = None) -> list[OperaInvoice]: ...


class GenerationSource(Protocol):
    def fetch_generation(self, start: date, end: date) -> list[GenerationRecord]: ...


class SubmissionSource(Protocol):
    def fetch_submissions(self, start: date, end: date) -> list[SubmissionRecord]: ...


class LedgerSource(Protocol):
    def fetch_ledger(self, start: date, end: date) -> list[LedgerEntry]: ...
