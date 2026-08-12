"""File-based adapters: CSV from a local path or an S3 prefix.

This is the pattern to use for a proof of concept and, in many deployments, in
production too — banking, settlement and authority acknowledgement data is far
more often available as a scheduled export than as a live interface.

Column mappings are configuration, so a customer's own export column names are
accommodated without code changes.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Sequence

from ..models import (
    GenerationRecord, InvoiceType, LedgerEntry, OperaInvoice,
    SubmissionRecord, SubmissionStatus,
)

DEFAULT_INVOICE_MAP = {
    "invoice_number": "invoice_number", "property_code": "property_code",
    "issue_datetime": "issue_datetime", "invoice_type": "invoice_type",
    "net_amount": "net_amount", "vat_amount": "vat_amount",
    "total_amount": "total_amount", "customer_vat_number": "customer_vat_number",
}


def _read_rows(location: str, name: str) -> list[dict]:
    """Read a CSV from a local path or an S3 object.

    S3 is used when ``location`` starts with ``s3://``; boto3 is imported lazily
    so the package stays importable without it. A missing object is treated the
    same way as a missing local file — an empty result, not an exception. The
    job's own quality gate is what refuses to report a clean reconciliation on
    absent data; a reader that raised here would only obscure which source was
    missing.
    """
    if location.startswith("s3://"):
        import boto3
        from botocore.exceptions import ClientError

        bucket_name, _, prefix = location[5:].partition("/")
        key = f"{prefix.rstrip('/')}/{name}" if prefix else name
        client = boto3.client("s3")
        try:
            obj = client.get_object(Bucket=bucket_name, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return []
            raise
        text = obj["Body"].read().decode("utf-8")
    else:
        path = Path(location) / name
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def _dt(value: str) -> datetime:
    d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class FileInvoiceSource:
    def __init__(self, location: str, filename: str = "invoices.csv",
                 column_map: dict | None = None) -> None:
        self.location, self.filename = location, filename
        self.map = {**DEFAULT_INVOICE_MAP, **(column_map or {})}

    def fetch_invoices(self, start: date, end: date,
                       properties: Sequence[str] | None = None) -> list[OperaInvoice]:
        out: list[OperaInvoice] = []
        for row in _read_rows(self.location, self.filename):
            issued = _dt(row[self.map["issue_datetime"]])
            if not (start <= issued.date() <= end):
                continue
            prop = row[self.map["property_code"]]
            if properties and prop not in properties:
                continue
            net = Decimal(row[self.map["net_amount"]])
            vat = Decimal(row[self.map["vat_amount"]])
            out.append(OperaInvoice(
                invoice_number=row[self.map["invoice_number"]],
                property_code=prop, issue_datetime=issued,
                invoice_type=InvoiceType(row[self.map["invoice_type"]].lower()),
                net_amount=net, vat_amount=vat,
                total_amount=Decimal(row.get(self.map["total_amount"]) or (net + vat)),
                customer_vat_number=row.get(self.map["customer_vat_number"]) or None,
            ))
        return out


class FileGenerationSource:
    def __init__(self, location: str, filename: str = "generation.csv") -> None:
        self.location, self.filename = location, filename

    def fetch_generation(self, start: date, end: date) -> list[GenerationRecord]:
        out: list[GenerationRecord] = []
        for row in _read_rows(self.location, self.filename):
            gen_at = _dt(row["generated_at"])
            if not (start <= gen_at.date() <= end):
                continue
            out.append(GenerationRecord(
                invoice_number=row["invoice_number"], egs_unit_id=row["egs_unit_id"],
                icv=int(row["icv"]), invoice_hash=row["invoice_hash"],
                pih=row["pih"], generated_at=gen_at, uuid=row.get("uuid") or None,
            ))
        return out


class FileSubmissionSource:
    def __init__(self, location: str, filename: str = "submissions.csv") -> None:
        self.location, self.filename = location, filename

    def fetch_submissions(self, start: date, end: date) -> list[SubmissionRecord]:
        out: list[SubmissionRecord] = []
        for row in _read_rows(self.location, self.filename):
            submitted = _dt(row["submitted_at"]) if row.get("submitted_at") else None
            if submitted and not (start <= submitted.date() <= end):
                continue
            warnings = tuple(w for w in (row.get("warnings") or "").split("|") if w)
            errors = tuple(e for e in (row.get("errors") or "").split("|") if e)
            out.append(SubmissionRecord(
                invoice_number=row["invoice_number"], submitted_at=submitted,
                responded_at=_dt(row["responded_at"]) if row.get("responded_at") else None,
                status=SubmissionStatus(row["status"].lower()),
                response_code=row.get("response_code") or None,
                warnings=warnings, errors=errors,
                authority_reference=row.get("authority_reference") or None,
            ))
        return out


class FileLedgerSource:
    def __init__(self, location: str, filename: str = "ledger.csv") -> None:
        self.location, self.filename = location, filename

    def fetch_ledger(self, start: date, end: date) -> list[LedgerEntry]:
        out: list[LedgerEntry] = []
        for row in _read_rows(self.location, self.filename):
            posting = date.fromisoformat(row["posting_date"])
            if not (start <= posting <= end):
                continue
            out.append(LedgerEntry(
                invoice_number=row["invoice_number"], property_code=row["property_code"],
                posting_date=posting, net_amount=Decimal(row["net_amount"]),
                vat_amount=Decimal(row["vat_amount"]),
            ))
        return out
