"""Verify a run's evidence independently.

This is the script a customer's audit function runs. It reads the records from
the evidence bucket, fetches the public half of the signing key, and recomputes
the hash chain and every signature using nothing but the records and that public
key. It never calls the assurance service, and it does not need to: if
verification depended on the platform, it would be the platform vouching for
itself, which is not evidence of anything.

    PYTHONPATH=src python tools/verify_evidence.py \\
        --bucket zatca-elect-group-evidence-086134882146 \\
        --key-arn arn:aws:kms:eu-west-1:...:key/... \\
        --run-id 0bd056b4-1980-47a0-b8cb-3c9d85ebd514

Omit --run-id to verify the most recent run found in the bucket.

Exit codes: 0 the chain is intact, 1 problems were found, 2 the run could not
be read.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from zatca_assurance.evidence.ledger import EvidenceRecord, verify_chain  # noqa: E402


def public_key_pem(key_arn: str, region: str) -> str:
    import boto3

    response = boto3.client("kms", region_name=region).get_public_key(KeyId=key_arn)
    der = base64.b64encode(response["PublicKey"]).decode("ascii")
    body = "\n".join(der[i:i + 64] for i in range(0, len(der), 64))
    return f"-----BEGIN PUBLIC KEY-----\n{body}\n-----END PUBLIC KEY-----\n"


def find_latest_run(client, bucket: str) -> str | None:
    """The most recently written manifest wins. Ordering by key would order by
    run id, which is a uuid and therefore meaningless as a sort key."""
    latest_key, latest_time = None, None
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        for item in page.get("Contents", []):
            if item["Key"].endswith("manifest.json"):
                if latest_time is None or item["LastModified"] > latest_time:
                    latest_key, latest_time = item["Key"], item["LastModified"]
    return latest_key


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify evidence independently.")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--key-arn", required=True)
    parser.add_argument("--region", default="eu-west-1")
    parser.add_argument("--run-id", help="Defaults to the most recent run in the bucket.")
    args = parser.parse_args()

    import boto3

    s3 = boto3.client("s3", region_name=args.region)

    if args.run_id:
        prefixes = [
            item["Key"]
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=args.bucket)
            for item in page.get("Contents", [])
            if item["Key"].endswith("manifest.json") and f"run={args.run_id}/" in item["Key"]
        ]
        manifest_key = prefixes[0] if prefixes else None
    else:
        manifest_key = find_latest_run(s3, args.bucket)

    if not manifest_key:
        print("no manifest found — nothing to verify", file=sys.stderr)
        return 2

    manifest = json.loads(s3.get_object(Bucket=args.bucket, Key=manifest_key)["Body"].read())
    print(f"run          {manifest['run_id']}")
    print(f"written      {manifest['written_at']}")
    print(f"records      {manifest['record_count']}")
    print(f"signing key  {manifest['key_id']}")

    records = []
    for key in manifest["records"]:
        body = s3.get_object(Bucket=args.bucket, Key=key)["Body"].read()
        records.append(EvidenceRecord(**json.loads(body)))

    if len(records) != manifest["record_count"]:
        print(f"\nMANIFEST DISAGREES WITH THE BUCKET: manifest claims "
              f"{manifest['record_count']} records, {len(records)} were read")
        return 1

    problems = verify_chain(records, public_key_pem=public_key_pem(args.key_arn, args.region))

    head = records[-1].record_hash()
    if head != manifest["head_hash"]:
        problems.append(
            f"head hash {head[:12]}… does not match the manifest "
            f"({manifest['head_hash'][:12]}…) — records may be missing from the end"
        )

    print()
    if problems:
        print(f"CHAIN NOT INTACT — {len(problems)} problem(s):")
        for p in problems:
            print(f"  - {p}")
        return 1

    print(f"CHAIN INTACT — {len(records)} records, every signature verifies")
    print(f"head {head}")
    print("\nVerified with the public key alone: no call to the assurance service,")
    print("no access to the private key, no trust in the platform that wrote it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
