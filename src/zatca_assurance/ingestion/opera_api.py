"""Opera Cloud API adapter — INTEGRATION POINT.

The structure is complete and the contract is fixed by ``InvoiceSource``. The
request path, authentication flow and response field names must be completed
against the customer's own Oracle Hospitality entitlement, because they vary by
edition and by what the customer's Oracle partner has enabled.

Deliberately left explicit rather than guessed: a wrong endpoint that looks
plausible is worse than one that is clearly marked as requiring completion.
"""
from __future__ import annotations

from datetime import date
from typing import Sequence

from ..models import OperaInvoice


class OperaApiSource:
    def __init__(self, base_url: str, secret_ref: str, hotel_ids: Sequence[str],
                 timeout_seconds: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.secret_ref = secret_ref
        self.hotel_ids = tuple(hotel_ids)
        self.timeout = timeout_seconds
        self._token: str | None = None

    # -- credentials ---------------------------------------------------------
    def _credentials(self) -> dict:
        """Resolve credentials from Secrets Manager at call time, never from env."""
        import json

        import boto3

        client = boto3.client("secretsmanager")
        payload = client.get_secret_value(SecretId=self.secret_ref)["SecretString"]
        return json.loads(payload)

    def _authenticate(self) -> str:
        raise NotImplementedError(
            "Complete against the customer's Oracle Hospitality OAuth configuration. "
            "Required: token endpoint, grant type, scope, and the app-key header name."
        )

    # -- fetch ---------------------------------------------------------------
    def fetch_invoices(self, start: date, end: date,
                       properties: Sequence[str] | None = None) -> list[OperaInvoice]:
        raise NotImplementedError(
            "Complete against the customer's entitled Opera Cloud interface. "
            "Confirm with the Oracle partner: (1) which folio or invoice resource "
            "exposes issued invoices with tax breakdown, (2) whether a reporting "
            "replica is preferable to the live interface for a full-population read, "
            "and (3) pagination limits for a period covering thousands of invoices "
            "per day. Until confirmed, use FileInvoiceSource with a scheduled export."
        )
