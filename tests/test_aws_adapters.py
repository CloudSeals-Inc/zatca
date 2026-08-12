"""Tests for the AWS adapters.

None of these reach AWS. The point of testing an adapter is to test the contract
it depends on — the shape of the call, the shape of the response, and what the
code does when the call fails — and a stub states that contract explicitly where
a live call would only state it accidentally.

The KMS signing test is the one that matters most: it proves that a signature
produced the way the platform produces it verifies with nothing but the public
key and the ``cryptography`` package. That is the property the whole evidence
argument rests on, and it would be worth very little if it were only ever
checked by the same code that produced it.
"""
from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from zatca_assurance.evidence.ledger import (  # noqa: E402
    EvidenceLedger, LocalEd25519Signer, verify_chain,
)
from zatca_assurance.evidence.store import (  # noqa: E402
    EvidenceWriteError, S3EvidenceStore,
)
from zatca_assurance.ingestion.files import FileInvoiceSource  # noqa: E402
from zatca_assurance.jobs.cli import resolve_period  # noqa: E402


# --------------------------------------------------------------------- fakes


class FakeClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """Enough of the S3 client to state what the store depends on."""

    def __init__(self, existing: dict[str, bytes] | None = None) -> None:
        self.objects: dict[str, bytes] = dict(existing or {})
        self.calls: list[dict] = []

    def put_object(self, **kwargs):
        self.calls.append(kwargs)
        key = kwargs["Key"]
        if kwargs.get("IfNoneMatch") == "*" and key in self.objects:
            raise FakeClientError("PreconditionFailed")
        self.objects[key] = kwargs["Body"]
        return {}

    def get_object(self, Bucket, Key):  # noqa: N803 - boto3 casing
        if Key not in self.objects:
            raise FakeClientError("NoSuchKey")

        class _Body:
            def __init__(self, data): self._data = data
            def read(self): return self._data

        return {"Body": _Body(self.objects[Key])}


class _Signer:
    """An ECDSA P-256 signer that behaves the way KmsSigner does.

    KmsSigner sends the SHA-256 digest to KMS with MessageType='DIGEST' and gets
    back a DER signature. This produces the same thing locally, so the
    verification path can be exercised without AWS.
    """

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ec

        self._key = ec.generate_private_key(ec.SECP256R1())

    def sign(self, message: bytes) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        sha = hashlib.sha256(message).digest()
        return self._key.sign(
            sha, ec.ECDSA(utils.Prehashed(hashes.SHA256()))
        ).hex()

    @property
    def key_id(self) -> str:
        return "arn:aws:kms:me-central-1:123456789012:key/test"

    def public_key_pem(self) -> str:
        from cryptography.hazmat.primitives import serialization

        return self._key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")


def _ledger(signer) -> EvidenceLedger:
    ledger = EvidenceLedger("elect-group", signer)
    ledger.append(event_id="r1:ingest", actor="agent:collector", action="ingest",
                  subject="2026-07-01..2026-07-31", inputs={"properties": []},
                  outcome={"invoices": 3})
    ledger.append(event_id="r1:reconcile", actor="agent:reconciler",
                  action="three_way_reconciliation", subject="2026-07-01..2026-07-31",
                  inputs={}, outcome={"exceptions": 0})
    return ledger


# ------------------------------------------------------------------- signing


class TestKmsSignatureVerification:
    def test_signature_verifies_with_the_public_key_alone(self):
        signer = _Signer()
        ledger = _ledger(signer)

        assert verify_chain(ledger.records, public_key_pem=signer.public_key_pem()) == []

    def test_a_tampered_outcome_is_detected(self):
        signer = _Signer()
        ledger = _ledger(signer)

        import dataclasses

        records = list(ledger.records)
        records[0] = dataclasses.replace(records[0], outcome={"invoices": 4})

        problems = verify_chain(records, public_key_pem=signer.public_key_pem())
        assert problems, "an altered record must not verify"

    def test_a_signature_from_a_different_key_is_rejected(self):
        ledger = _ledger(_Signer())
        other = _Signer()

        problems = verify_chain(ledger.records, public_key_pem=other.public_key_pem())
        assert len(problems) == len(ledger.records)

    def test_hash_linkage_is_checked_without_any_key(self):
        ledger = _ledger(LocalEd25519Signer())
        assert verify_chain(ledger.records) == []

    def test_two_key_forms_are_mutually_exclusive(self):
        ledger = _ledger(LocalEd25519Signer())
        with pytest.raises(ValueError):
            verify_chain(ledger.records, public_key_hex="00", public_key_pem="x")


# ------------------------------------------------------------------- storage


class TestS3EvidenceStore:
    def test_every_record_and_a_manifest_are_written(self):
        client = FakeS3()
        store = S3EvidenceStore("evidence-bucket", client=client)
        ledger = _ledger(LocalEd25519Signer())

        manifest = store.persist(
            "elect-group", "run-1", ledger.records,
            when=datetime(2026, 8, 1, tzinfo=timezone.utc),
        )

        assert manifest["record_count"] == 2
        assert manifest["head_hash"] == ledger.records[-1].record_hash()
        assert len(client.objects) == 3  # two records, one manifest
        assert all(
            k.startswith("evidence/tenant=elect-group/date=2026-08-01/run=run-1/")
            for k in client.objects
        )

    def test_writes_are_encrypted_and_conditional(self):
        client = FakeS3()
        store = S3EvidenceStore("evidence-bucket", client=client)
        store.persist("elect-group", "run-1", _ledger(LocalEd25519Signer()).records)

        assert all(c["ServerSideEncryption"] == "aws:kms" for c in client.calls)
        assert all(c.get("IfNoneMatch") == "*" for c in client.calls)

    def test_an_existing_record_is_never_overwritten(self):
        client = FakeS3()
        store = S3EvidenceStore("evidence-bucket", client=client)
        ledger = _ledger(LocalEd25519Signer())
        when = datetime(2026, 8, 1, tzinfo=timezone.utc)

        store.persist("elect-group", "run-1", ledger.records, when=when)

        with pytest.raises(EvidenceWriteError, match="refusing to overwrite"):
            store.persist("elect-group", "run-1", ledger.records, when=when)

    def test_an_empty_chain_is_refused(self):
        store = S3EvidenceStore("evidence-bucket", client=FakeS3())
        with pytest.raises(EvidenceWriteError):
            store.persist("elect-group", "run-1", [])

    def test_a_write_failure_stops_the_run(self):
        class Failing(FakeS3):
            def put_object(self, **kwargs):
                raise FakeClientError("AccessDenied")

        store = S3EvidenceStore("evidence-bucket", client=Failing())
        with pytest.raises(EvidenceWriteError):
            store.persist("elect-group", "run-1", _ledger(LocalEd25519Signer()).records)


# ------------------------------------------------------------------ ingestion


class TestS3Ingestion:
    def test_a_missing_extract_reads_as_empty_not_as_an_error(self, monkeypatch):
        """A missing source file must not raise here.

        The job's quality gate is what refuses to report a clean reconciliation
        on absent data, and it names the period. A reader that raised would only
        say that something, somewhere, was not found.
        """
        import zatca_assurance.ingestion.files as files_module

        class _Boto:
            @staticmethod
            def client(_name):
                return FakeS3()

        class _Exceptions:
            ClientError = FakeClientError

        monkeypatch.setitem(sys.modules, "boto3", _Boto)
        monkeypatch.setitem(sys.modules, "botocore.exceptions", _Exceptions)

        source = FileInvoiceSource("s3://staging/opera")
        assert source.fetch_invoices(
            __import__("datetime").date(2026, 7, 1),
            __import__("datetime").date(2026, 7, 31),
        ) == []

        assert files_module is not None


# --------------------------------------------------------------------- periods


class TestPeriods:
    def test_month_to_date_ends_yesterday(self):
        import datetime as dt
        assert resolve_period("month-to-date", dt.date(2026, 8, 12)) == (
            dt.date(2026, 8, 1), dt.date(2026, 8, 11)
        )

    def test_last_month_covers_the_whole_month(self):
        import datetime as dt
        assert resolve_period("last-month", dt.date(2026, 3, 5)) == (
            dt.date(2026, 2, 1), dt.date(2026, 2, 28)
        )

    def test_month_to_date_on_the_first_covers_the_month_that_just_closed(self):
        """The window is anchored on yesterday, so it is never backwards.

        Anchored on today, the first of the month would produce a start after
        its own end and the daily reconciliation would fail every month. This
        test is here because that is exactly the kind of defect that surfaces in
        production on a date nobody tested.
        """
        import datetime as dt
        assert resolve_period("month-to-date", dt.date(2026, 8, 1)) == (
            dt.date(2026, 7, 1), dt.date(2026, 7, 31)
        )

    def test_an_unknown_period_is_refused(self):
        with pytest.raises(ValueError):
            resolve_period("since-forever")
