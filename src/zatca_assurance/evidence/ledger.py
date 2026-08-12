"""Evidence Fabric.

Every action the platform takes is written to an append-only, hash-chained,
signed record before that action is considered complete. If the evidence write
fails, the action does not commit.

Two details matter and are easy to get wrong:

1.  Canonical serialisation. Records are hashed over a serialisation in which
    object keys are sorted *recursively*. Without that, two semantically
    identical records can produce different digests depending on the order in
    which fields were assembled, and a verifier will report tampering where none
    occurred.

2.  Verification independence. A holder of a record set must be able to
    recompute the chain without access to this platform. ``verify_chain`` below
    depends on nothing but the records themselves and, optionally, a public key.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Iterable, Optional, Protocol, Sequence

GENESIS_HASH = "0" * 64
SERIALISER_VERSION = "1.0"


# --------------------------------------------------------------------------- canonical


def canonical_json(payload: Any) -> str:
    """Deterministic JSON: keys sorted recursively, no insignificant whitespace.

    ``json.dumps(sort_keys=True)`` already sorts recursively for dicts, but we
    normalise non-JSON-native types explicitly so that Decimals, dates and tuples
    cannot vary between producers.
    """
    return json.dumps(
        _normalise(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _normalise(value: Any) -> Any:
    from decimal import Decimal
    from datetime import date

    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalise(v) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "model_dump"):          # pydantic
        return _normalise(value.model_dump())
    return str(value)


def digest(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- signer


class Signer(Protocol):
    """Anything that can sign a digest. Implemented by KMS and local signers."""

    def sign(self, message: bytes) -> str: ...

    @property
    def key_id(self) -> str: ...


class LocalEd25519Signer:
    """Development and test signer. NOT for production use.

    Production deployments use :class:`KmsSigner`, which keeps the private key
    inside AWS KMS so that the platform can sign but cannot export the key.
    """

    def __init__(self, private_key_bytes: Optional[bytes] = None) -> None:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self._key = (
            Ed25519PrivateKey.from_private_bytes(private_key_bytes)
            if private_key_bytes
            else Ed25519PrivateKey.generate()
        )

    def sign(self, message: bytes) -> str:
        return self._key.sign(message).hex()

    @property
    def key_id(self) -> str:
        return "local-ed25519-dev"

    def public_key_hex(self) -> str:
        from cryptography.hazmat.primitives import serialization

        return self._key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ).hex()


class KmsSigner:
    """Signs via AWS KMS. The private key never leaves the HSM boundary.

    The key is an asymmetric ECC_NIST_P256 key with SIGN_VERIFY usage. The task
    role is granted ``kms:Sign`` and ``kms:GetPublicKey`` and nothing else on it:
    the platform can produce a signature and publish the public key, and cannot
    decrypt with the key, export it, or schedule its deletion.

    Signatures are DER-encoded ECDSA, which is what :func:`verify_chain` expects
    when given a public key in PEM form. Requires ``boto3``; constructed lazily
    so the package stays importable where the dependency is absent.
    """

    SIGNING_ALGORITHM = "ECDSA_SHA_256"

    def __init__(self, key_arn: str, region_name: Optional[str] = None) -> None:
        import boto3  # noqa: F401  (import-time check)

        self._key_arn = key_arn
        self._region = region_name
        self._client = None

    def _get_client(self):
        if self._client is None:
            import boto3

            self._client = boto3.client("kms", region_name=self._region)
        return self._client

    def sign(self, message: bytes) -> str:
        """Sign the SHA-256 digest of ``message``.

        The digest is computed here and sent with ``MessageType='DIGEST'`` so
        that the record content itself never crosses the wire to KMS.
        """
        client = self._get_client()
        sha = hashlib.sha256(message).digest()
        response = client.sign(
            KeyId=self._key_arn,
            Message=sha,
            MessageType="DIGEST",
            SigningAlgorithm=self.SIGNING_ALGORITHM,
        )
        return response["Signature"].hex()

    def public_key_pem(self) -> str:
        """The public half, for a verifier that has no access to this platform."""
        import base64

        response = self._get_client().get_public_key(KeyId=self._key_arn)
        der = base64.b64encode(response["PublicKey"]).decode("ascii")
        body = "\n".join(der[i:i + 64] for i in range(0, len(der), 64))
        return f"-----BEGIN PUBLIC KEY-----\n{body}\n-----END PUBLIC KEY-----\n"

    @property
    def key_id(self) -> str:
        return self._key_arn


# --------------------------------------------------------------------------- record


@dataclass(frozen=True)
class EvidenceRecord:
    """The ten-field evidence record.

    Field order here is documentation only; hashing uses canonical serialisation
    and is therefore independent of declaration order.
    """

    event_id: str
    tenant_id: str
    timestamp: str            # UTC, ISO-8601
    actor: str                # human identity or named agent
    action: str
    subject: str              # transaction or document reference
    inputs_digest: str
    outcome: dict[str, Any]   # includes rationale and, where relevant, confidence
    prev_record_hash: str
    signature: str = ""
    key_id: str = ""
    serialiser_version: str = SERIALISER_VERSION

    def signable_payload(self) -> dict[str, Any]:
        """Everything except the signature itself."""
        d = asdict(self)
        d.pop("signature", None)
        return d

    def record_hash(self) -> str:
        return digest(self.signable_payload())


class EvidenceLedger:
    """Append-only, hash-chained, signed ledger.

    In production the ``store`` is Cloud Storage with object-lock or an
    append-only table; immutability is enforced at the storage layer rather than
    by this class, because application-level immutability is only as strong as
    the application.
    """

    def __init__(self, tenant_id: str, signer: Signer, records: Optional[list[EvidenceRecord]] = None) -> None:
        self.tenant_id = tenant_id
        self.signer = signer
        self._records: list[EvidenceRecord] = list(records or [])

    @property
    def records(self) -> Sequence[EvidenceRecord]:
        return tuple(self._records)

    @property
    def head_hash(self) -> str:
        return self._records[-1].record_hash() if self._records else GENESIS_HASH

    def append(
        self,
        *,
        event_id: str,
        actor: str,
        action: str,
        subject: str,
        inputs: Any,
        outcome: dict[str, Any],
        timestamp: Optional[datetime] = None,
    ) -> EvidenceRecord:
        ts = (timestamp or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        unsigned = EvidenceRecord(
            event_id=event_id,
            tenant_id=self.tenant_id,
            timestamp=ts,
            actor=actor,
            action=action,
            subject=subject,
            inputs_digest=digest(inputs),
            outcome=outcome,
            prev_record_hash=self.head_hash,
            signature="",
            key_id=self.signer.key_id,
        )
        signature = self.signer.sign(unsigned.record_hash().encode("utf-8"))
        signed = EvidenceRecord(**{**asdict(unsigned), "signature": signature})
        self._records.append(signed)
        return signed


def _ed25519_verifier(public_key_hex: str):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))

    def verify(signature: bytes, message: bytes) -> None:
        key.verify(signature, message)

    return verify


def _ecdsa_verifier(public_key_pem: str):
    """Verifier for signatures produced by AWS KMS with ECDSA_SHA_256.

    Depends on the public key and the ``cryptography`` package only. No AWS
    credentials, no network call, no access to this platform.
    """
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(public_key_pem.encode("utf-8"))

    def verify(signature: bytes, message: bytes) -> None:
        key.verify(signature, message, ec.ECDSA(hashes.SHA256()))

    return verify


def verify_chain(
    records: Sequence[EvidenceRecord],
    *,
    public_key_hex: Optional[str] = None,
    public_key_pem: Optional[str] = None,
) -> list[str]:
    """Recompute the chain independently. Returns a list of problems; empty means intact.

    This function deliberately depends on nothing but the records themselves, so
    that a customer's audit function can run it without access to the platform.

    Pass ``public_key_pem`` to check signatures produced in production by AWS
    KMS, or ``public_key_hex`` for the Ed25519 development signer. Passing
    neither checks the hash linkage only, which is still worth doing: a broken
    chain is a finding regardless of whether the signatures verify.
    """
    problems: list[str] = []
    expected_prev = GENESIS_HASH

    verifier = None
    if public_key_pem and public_key_hex:
        raise ValueError("pass public_key_pem or public_key_hex, not both")
    if public_key_pem:
        verifier = _ecdsa_verifier(public_key_pem)
    elif public_key_hex:
        verifier = _ed25519_verifier(public_key_hex)

    for i, rec in enumerate(records):
        if rec.prev_record_hash != expected_prev:
            problems.append(
                f"record {i} ({rec.event_id}): previous hash {rec.prev_record_hash[:12]}… "
                f"does not match the preceding record {expected_prev[:12]}…"
            )
        current = rec.record_hash()

        if verifier is not None and rec.signature:
            try:
                verifier(bytes.fromhex(rec.signature), current.encode("utf-8"))
            except Exception:
                problems.append(f"record {i} ({rec.event_id}): signature does not verify")

        expected_prev = current

    return problems
