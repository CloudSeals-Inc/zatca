"""Write the synthetic dataset as the four CSV extracts the file adapters read.

This is the bridge between the generator, which produces objects, and a
deployment, which reads scheduled exports from a bucket. Column names here are
the defaults in ``ingestion/files.py``; a customer's own export names are
accommodated by configuration, not by editing this.

    PYTHONPATH=src python synthetic/export_csv.py ./data
    aws s3 cp ./data/invoices.csv s3://<staging>/opera/invoices.csv
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from generate import generate  # noqa: E402


def _write(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{path}  {len(rows)} rows")


def main(out_dir: str = "./data") -> None:
    invoices, generation, submissions, ledger = generate()

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    _write(
        out / "invoices.csv",
        ["invoice_number", "property_code", "issue_datetime", "invoice_type",
         "net_amount", "vat_amount", "total_amount", "customer_vat_number"],
        [{
            "invoice_number": i.invoice_number,
            "property_code": i.property_code,
            "issue_datetime": i.issue_datetime.isoformat(),
            "invoice_type": i.invoice_type.value,
            "net_amount": str(i.net_amount),
            "vat_amount": str(i.vat_amount),
            "total_amount": str(i.total_amount),
            "customer_vat_number": i.customer_vat_number or "",
        } for i in invoices],
    )

    _write(
        out / "generation.csv",
        ["invoice_number", "egs_unit_id", "icv", "invoice_hash", "pih",
         "generated_at", "uuid"],
        [{
            "invoice_number": g.invoice_number,
            "egs_unit_id": g.egs_unit_id,
            "icv": g.icv,
            "invoice_hash": g.invoice_hash,
            "pih": g.pih,
            "generated_at": g.generated_at.isoformat(),
            "uuid": g.uuid or "",
        } for g in generation],
    )

    _write(
        out / "submissions.csv",
        ["invoice_number", "submitted_at", "responded_at", "status",
         "response_code", "warnings", "errors", "authority_reference"],
        [{
            "invoice_number": s.invoice_number,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else "",
            "responded_at": s.responded_at.isoformat() if s.responded_at else "",
            "status": s.status.value,
            "response_code": s.response_code or "",
            # Pipe-separated: a comma would collide with the delimiter, and a
            # warning list is short enough that a nested format is not worth it.
            "warnings": "|".join(s.warnings),
            "errors": "|".join(s.errors),
            "authority_reference": s.authority_reference or "",
        } for s in submissions],
    )

    _write(
        out / "ledger.csv",
        ["invoice_number", "property_code", "posting_date", "net_amount", "vat_amount"],
        [{
            "invoice_number": l.invoice_number,
            "property_code": l.property_code,
            "posting_date": l.posting_date.isoformat(),
            "net_amount": str(l.net_amount),
            "vat_amount": str(l.vat_amount),
        } for l in ledger],
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "./data")
