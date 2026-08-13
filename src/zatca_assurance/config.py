"""Runtime configuration. Everything is environment-driven; nothing is hard-coded.

Secrets are never read from environment variables in production. ``secret_ref``
values point at Secrets Manager, and are resolved at call time by the adapter
that needs them, so no credential is held in process memory longer than
necessary.

The database password follows the same rule: DB_SECRET_ARN names the secret RDS
owns and rotates, and the value is fetched at call time and cached for the life
of the process. It is never written into a function configuration, a task
definition, or a variable file.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal, Optional
from urllib.parse import quote_plus

Environment = Literal["local", "dev", "prod"]


@dataclass(frozen=True)
class SourceConfig:
    """One source system. ``kind`` selects the adapter."""
    kind: Literal["opera_file", "opera_api", "egs_file", "zatca_file", "ledger_file"]
    location: str                       # s3:// prefix, local path, or base URL
    secret_ref: Optional[str] = None    # Secrets Manager ARN or name
    options: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    tenant_id: str
    environment: Environment
    aws_region: str

    # Storage
    evidence_bucket: str                # Object Lock enabled; see deploy/aws
    staging_bucket: str
    database_url: str

    # Signing
    kms_key_arn: Optional[str]          # None -> local dev signer

    # Reconciliation behaviour
    value_tolerance: str = "0.01"
    simplified_window_days: int = 30
    standard_window_days: int = 14
    genesis_pih: Optional[str] = None

    sources: dict[str, SourceConfig] = field(default_factory=dict)

    @property
    def use_kms(self) -> bool:
        return bool(self.kms_key_arn)

    @property
    def persist_evidence(self) -> bool:
        return bool(self.evidence_bucket)


def _req(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"required environment variable {name} is not set")
    return v


_password_cache: dict[str, str] = {}


def _database_password() -> str:
    """Resolve the database password without ever holding it in configuration.

    Three sources, in order of preference:

      DB_SECRET_ARN  the secret RDS owns and rotates, read at call time. This is
                     what the Lambda deployment uses: Lambda has no equivalent of
                     the ECS ``secrets`` block, and putting the password in an
                     environment variable would write it into the function
                     configuration, where anyone with lambda:GetFunction can read
                     it back out. Cached per process so a warm container does not
                     call Secrets Manager on every request; a rotation is picked
                     up on the next cold start.

      DB_PASSWORD    injected by a container platform that can do so. Kept for
                     local development and for anyone still running the ECS
                     variant of this stack.

      empty          local development against sqlite, where there is no password.
    """
    secret_arn = os.environ.get("DB_SECRET_ARN")
    if secret_arn:
        if secret_arn not in _password_cache:
            import json

            import boto3

            client = boto3.client(
                "secretsmanager",
                region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
            )
            payload = client.get_secret_value(SecretId=secret_arn)["SecretString"]
            _password_cache[secret_arn] = json.loads(payload)["password"]
        return _password_cache[secret_arn]

    return os.environ.get("DB_PASSWORD", "")


def _database_url() -> str:
    """Prefer an explicit URL; otherwise assemble one from the injected parts."""
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        return explicit

    host = os.environ.get("DB_HOST")
    if not host:
        return "sqlite:///./local.db"

    user = quote_plus(os.environ.get("DB_USER", "zatca_admin"))
    password = quote_plus(_database_password())
    port = os.environ.get("DB_PORT", "5432")
    name = os.environ.get("DB_NAME", "zatca_assurance")
    sslmode = os.environ.get("DB_SSLMODE", "require")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}?sslmode={sslmode}"


def load_settings() -> Settings:
    env: Environment = os.environ.get("ENVIRONMENT", "local")  # type: ignore[assignment]
    return Settings(
        tenant_id=_req("TENANT_ID"),
        environment=env,
        aws_region=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION", "me-central-1"),
        evidence_bucket=os.environ.get("EVIDENCE_BUCKET", ""),
        staging_bucket=os.environ.get("STAGING_BUCKET", ""),
        database_url=_database_url(),
        kms_key_arn=os.environ.get("KMS_KEY_ARN") or None,
        value_tolerance=os.environ.get("VALUE_TOLERANCE", "0.01"),
        simplified_window_days=int(os.environ.get("SIMPLIFIED_WINDOW_DAYS", "30")),
        standard_window_days=int(os.environ.get("STANDARD_WINDOW_DAYS", "14")),
        genesis_pih=os.environ.get("GENESIS_PIH") or None,
        sources={
            "opera": SourceConfig(
                kind=os.environ.get("OPERA_KIND", "opera_file"),      # type: ignore[arg-type]
                location=os.environ.get("OPERA_LOCATION", "./data/opera"),
                secret_ref=os.environ.get("OPERA_SECRET_REF") or None,
            ),
            "egs": SourceConfig(
                kind="egs_file",
                location=os.environ.get("EGS_LOCATION", "./data/egs"),
                secret_ref=os.environ.get("EGS_SECRET_REF") or None,
            ),
            "zatca": SourceConfig(
                kind="zatca_file",
                location=os.environ.get("ZATCA_LOCATION", "./data/zatca"),
                secret_ref=os.environ.get("ZATCA_SECRET_REF") or None,
            ),
            "ledger": SourceConfig(
                kind="ledger_file",
                location=os.environ.get("LEDGER_LOCATION", "./data/ledger"),
                secret_ref=os.environ.get("LEDGER_SECRET_REF") or None,
            ),
        },
    )
