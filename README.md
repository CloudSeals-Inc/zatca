# ZATCA Submission Assurance

Independent verification that every invoice issued in the property system reached
the tax authority, that the VAT return agrees with what the authority holds, and
that the invoice chain is unbroken.

**We do not generate or submit invoices.** This service reads the source records
on both sides and reconciles them. That independence is the point: a vendor that
submits invoices and then verifies its own submissions is performing a
self-assessment, which is a weak control.

---

## What it does

| Capability | Module |
|---|---|
| Chain integrity — counter sequence, hash linkage, duplicates, per generation unit | `engine/chain.py` |
| Three-way reconciliation — issued / accepted / posted, four differences computed separately | `engine/reconcile.py` |
| Exception classification — cause, owner, value, deadline, ranked by money | `engine/reconcile.py` |
| Evidence — canonical JSON, hash chain, KMS signing, independently verifiable | `evidence/ledger.py` |
| Evidence durability — write-once objects under Object Lock, with a manifest | `evidence/store.py` |

## Run the demonstration

```bash
pip install -r requirements.txt
python demo.py
```

Generates a synthetic month for a three-property group with injected defects,
runs the full pipeline, and prints the reconciliation statement.

## Run the tests

```bash
PYTHONPATH=src python -m pytest tests -q
```

## Local API

```bash
export TENANT_ID=elect-group ENVIRONMENT=local
PYTHONPATH=src uvicorn zatca_assurance.api.main:app --reload --port 8080
curl -X POST "localhost:8080/v1/reconciliations?period_start=2026-07-01&period_end=2026-07-31"
```

## Assurance Control Room

The operator UI is a React and TypeScript application in `frontend/`. Its
production build is served by the same FastAPI/Lambda service; Node is not
required at runtime.

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm run test
npm run build
```

For live frontend development, start `./run_local.sh 8080`, then run
`npm run dev` inside `frontend/` and open the Vite URL. The development server
proxies the health and reconciliation routes to FastAPI.

With `ENVIRONMENT=local` and no `EVIDENCE_BUCKET`, evidence is built and
verified in memory but not persisted, and signing falls back to the development
Ed25519 signer. Neither is permitted when `ENVIRONMENT=prod`: the service
refuses to start a run it cannot produce trustworthy evidence for.

## Deploy to AWS

```bash
cd deploy/aws
cp terraform.tfvars.example terraform.tfvars   # then edit it
terraform init
terraform apply                                # brings up the stack, nothing running yet
./build_and_push.sh 2026-08-12                 # build and push the image
terraform apply -var container_image=<the URL the script printed>
```

Two applies, deliberately. The ECR repository is created by this stack, so on
the first run there is no image to deploy; while `container_image` is unset the
service holds at zero tasks and the schedule stays disabled rather than retrying
a pull that cannot succeed.

Run a reconciliation by hand, from inside the VPC:

```bash
curl -X POST "http://$(terraform output -raw service_url | sed 's|http://||')/v1/reconciliations?period_start=2026-07-01&period_end=2026-07-31"
```

Or as a one-off task, which is how the schedule runs it:

```bash
python -m zatca_assurance.jobs.cli --start 2026-07-01 --end 2026-07-31
```

### Region and data residency — decide this before loading data

Region defaults to `me-central-1` (UAE). **This is not in-Kingdom.** The GCP
stack this replaces used `me-central2` (Dammam), which is. If the customer's
obligations or their own policy require data to remain inside Saudi Arabia,
confirm the current in-Kingdom AWS region and set `region` accordingly before
any production data is loaded. Moving an Object Lock bucket after the fact is
not a small piece of work.

### Security posture

- ECS Fargate behind an **internal** load balancer — no internet-facing scheme,
  no public task IPs, and by default no NAT gateway at all: the service reaches
  S3, KMS, Secrets Manager and ECR over VPC endpoints and has no route out
- Evidence bucket with **S3 Object Lock in COMPLIANCE mode** — immutability
  enforced at the storage layer, not by application logic. No principal,
  including the account root, can shorten the retention or delete a locked
  object before it expires
- The task role holds `s3:PutObject` on the evidence bucket and an **explicit
  Deny** on `DeleteObject`, `PutObjectRetention`, `PutObjectLegalHold` and
  `BypassGovernanceRetention` — it can write history, not rewrite it
- Evidence writes are **conditional on the object not already existing**, so a
  repeat write fails rather than replacing a record
- Signing key is an asymmetric **ECC_NIST_P256 SIGN_VERIFY** KMS key. The task
  role has `kms:Sign` and `kms:GetPublicKey` and an explicit Deny on every
  decrypt operation; the private key cannot be exported
- RDS PostgreSQL in **private subnets only**, `rds.force_ssl` on, Multi-AZ,
  master password created and rotated by RDS into Secrets Manager
- Source credentials resolved from Secrets Manager at call time, never from
  environment variables
- VPC flow logs, ECS and job logs encrypted with the customer-managed key

### What it costs, roughly

The two standing costs are the load balancer and, if enabled, the database.
`create_database = false` is a reasonable setting for a proof of concept — the
engine holds no persistent state, evidence goes to S3, and results are returned
by the API — and it removes the largest line on the bill. The reconciliation
task itself runs for minutes a day.

### Verifying evidence without access to the platform

```bash
aws kms get-public-key --key-id "$(terraform output -raw signing_key_arn)" \
  --query PublicKey --output text | base64 -d > evidence-signing.der
openssl pkey -pubin -inform DER -in evidence-signing.der -out evidence-signing.pem
```

Then, holding only that PEM and the records:

```python
from zatca_assurance.evidence.ledger import verify_chain
problems = verify_chain(records, public_key_pem=open("evidence-signing.pem").read())
```

`verify_chain` depends on nothing but the records and the public key — no AWS
credentials, no network call, no access to this platform. That is the property
the whole evidence argument rests on.

### The GCP stack

`deploy/main.tf` is the original Google Cloud stack and is left in place for
reference. It is not maintained alongside the AWS one; pick one.

---

## Integration status — read before deployment

| Component | Status |
|---|---|
| Reconciliation engine | Complete and tested |
| Chain verification | Complete and tested |
| Evidence fabric | Complete and tested |
| File / S3 adapters | Complete — use for the proof of concept |
| AWS infrastructure (`deploy/aws`) | Complete — never applied against a live account |
| Opera Cloud API adapter | **Interface defined, implementation deliberately incomplete** |
| ZATCA acknowledgement retrieval | **Depends on how the customer's solution retains responses** |

`ingestion/opera_api.py` raises `NotImplementedError` with the specific questions
that must be answered by the customer's Oracle partner. This is intentional: a
plausible-looking endpoint that is wrong is worse than one that is clearly marked
as requiring completion.

### Specification items to confirm before relying on output

1. **Genesis PIH value** — configurable via `GENESIS_PIH`; confirm against the
   customer's generation solution.
2. **Correction window lengths** — `SIMPLIFIED_WINDOW_DAYS` / `STANDARD_WINDOW_DAYS`
   are configuration, not constants. Confirm against the current specification.
3. **Acknowledgement retention** — determines whether reconciliation can run
   against historical periods or only prospectively.
4. **Generation unit to property mapping** — chain verification is per unit.

CloudSeals is not a tax adviser. Every specification assertion above must be
confirmed with the customer's e-invoicing provider and tax advisers.
