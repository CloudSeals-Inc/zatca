"""Persisting evidence to object storage.

The ledger in :mod:`zatca_assurance.evidence.ledger` builds and signs the chain.
This module is what makes it durable, and the split matters: the ledger has no
dependency on any cloud, so ``verify_chain`` can be handed to a customer's audit
function and run anywhere.

Three properties are enforced here, and each one is enforced again by the
infrastructure so that neither layer is load-bearing on its own:

1.  Every record is written before the run is reported as complete. A run whose
    evidence did not persist did not happen.
2.  Writes are conditional on the object not already existing, so a repeated
    write cannot silently replace a record.
3.  The bucket has Object Lock in COMPLIANCE mode. Even with this module
    compromised and the conditional write removed, the object cannot be
    overwritten or deleted before its retention expires.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Optional, Sequence

from .ledger import EvidenceRecord, canonical_json, digest

log = logging.getLogger("zatca.evidence")


class EvidenceWriteError(RuntimeError):
    """Raised when evidence could not be persisted. The caller must not proceed."""


class S3EvidenceStore:
    """Writes evidence records to the object-locked bucket.

    Layout is partitioned by tenant and date so that a period can be retrieved
    without scanning the bucket, and each record is a separate object so that a
    single record can be produced in response to a request without disclosing
    the rest of the chain.
    """

    def __init__(self, bucket: str, *, prefix: str = "evidence",
                 region_name: Optional[str] = None, client=None) -> None:
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self._conditional_writes = True
        if client is not None:
            self._client = client
        else:
            import boto3

            self._client = boto3.client("s3", region_name=region_name)

    # -- keys ---------------------------------------------------------------

    def _run_prefix(self, tenant_id: str, run_id: str, when: datetime) -> str:
        return (
            f"{self.prefix}/tenant={tenant_id}/date={when.date().isoformat()}"
            f"/run={run_id}"
        )

    # -- write --------------------------------------------------------------

    def _put(self, key: str, body: bytes) -> None:
        params = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": body,
            "ContentType": "application/json",
            # The bucket policy and the task role both refuse a write that does
            # not carry this header, so it is sent explicitly rather than relying
            # on the bucket default.
            "ServerSideEncryption": "aws:kms",
        }

        if self._conditional_writes:
            try:
                self._client.put_object(**params, IfNoneMatch="*")
                return
            except Exception as exc:  # noqa: BLE001 - re-raised as EvidenceWriteError
                code = getattr(exc, "response", {}).get("Error", {}).get("Code")
                if code in ("PreconditionFailed", "ConditionalRequestConflict"):
                    raise EvidenceWriteError(
                        f"evidence object {key} already exists; refusing to overwrite"
                    ) from exc
                if type(exc).__name__ not in ("ParamValidationError", "TypeError"):
                    raise EvidenceWriteError(
                        f"could not write evidence object {key}: {exc}"
                    ) from exc
                # botocore predates conditional writes. Object Lock still
                # prevents an overwrite; say so rather than failing silently.
                self._conditional_writes = False
                log.warning(
                    "botocore does not support conditional writes; relying on "
                    "Object Lock alone for write-once semantics"
                )

        try:
            self._client.put_object(**params)
        except Exception as exc:  # noqa: BLE001
            raise EvidenceWriteError(f"could not write evidence object {key}: {exc}") from exc

    def persist(
        self,
        tenant_id: str,
        run_id: str,
        records: Sequence[EvidenceRecord],
        *,
        when: Optional[datetime] = None,
    ) -> dict:
        """Write every record plus a manifest. Returns the manifest.

        The manifest is written last and carries the head hash and the record
        count, so a verifier can tell a truncated run from a complete one.
        """
        if not records:
            raise EvidenceWriteError("refusing to persist an empty evidence chain")

        stamp = when or datetime.now(timezone.utc)
        run_prefix = self._run_prefix(tenant_id, run_id, stamp)

        keys: list[str] = []
        for index, record in enumerate(records):
            key = f"{run_prefix}/{index:06d}-{record.event_id.replace('/', '_')}.json"
            self._put(key, canonical_json(asdict(record)).encode("utf-8"))
            keys.append(key)

        manifest = {
            "run_id": run_id,
            "tenant_id": tenant_id,
            "written_at": stamp.astimezone(timezone.utc).isoformat(),
            "record_count": len(records),
            "head_hash": records[-1].record_hash(),
            "key_id": records[-1].key_id,
            "serialiser_version": records[-1].serialiser_version,
            "records": keys,
            "records_digest": digest([r.record_hash() for r in records]),
        }
        self._put(f"{run_prefix}/manifest.json", canonical_json(manifest).encode("utf-8"))

        log.info("evidence persisted: %d records under s3://%s/%s",
                 len(records), self.bucket, run_prefix)
        return manifest

    # -- read ---------------------------------------------------------------

    def load_run(self, tenant_id: str, run_id: str, when: datetime) -> list[EvidenceRecord]:
        """Retrieve a run's records in order, for independent verification."""
        run_prefix = self._run_prefix(tenant_id, run_id, when)
        paginator = self._client.get_paginator("list_objects_v2")

        keys: list[str] = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=run_prefix):
            for item in page.get("Contents", []):
                if not item["Key"].endswith("manifest.json"):
                    keys.append(item["Key"])

        records: list[EvidenceRecord] = []
        for key in sorted(keys):
            body = self._client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            records.append(EvidenceRecord(**json.loads(body)))
        return records
