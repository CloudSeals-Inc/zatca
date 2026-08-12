# Deployment runbook

Run this from your own machine — Terraform calls the AWS API directly from
wherever it runs. Every command is copy-pasteable in order.

## 0. Connect the machine you are deploying from

Terraform talks to the AWS API directly from wherever you run it, so this
machine needs three tools and one set of credentials.

```bash
brew install terraform awscli
brew install --cask docker      # then start Docker Desktop

terraform version               # >= 1.6
aws --version                   # v2
docker buildx version
```

### Credentials

Prefer IAM Identity Center over long-lived access keys. A key that sits in a
file on a laptop is a key that can be copied off it, and this stack can create
KMS keys and IAM roles.

```bash
aws configure sso
# SSO start URL:  https://<your-org>.awsapps.com/start
# SSO region:     the region your Identity Center lives in
# profile name:   cloudseals-zatca

export AWS_PROFILE=cloudseals-zatca
aws sso login
```

If the account only issues access keys, `aws configure --profile cloudseals-zatca`
and set `AWS_PROFILE` the same way. Do not put credentials in `terraform.tfvars`
or in any file inside this repository.

### Confirm before going further

```bash
aws sts get-caller-identity
aws ec2 describe-regions --region me-central-1 --query 'Regions[0].RegionName'
```

The first names the account and principal Terraform will act as. The second
proves the region is enabled on this account — opt-in regions are off by default
and the apply will fail some way in if it is not.

### Permissions the deploying principal needs

Administrator access is the simple answer and is usually what a first
deployment is done with. If the account is more tightly held, the apply needs
create and describe rights across: `ec2` (VPC, subnets, security groups, VPC
endpoints, flow logs), `s3`, `kms`, `rds`, `ecs`, `ecr`, `elasticloadbalancing`,
`application-autoscaling`, `scheduler`, `sqs`, `sns`, `logs`, and `iam` —
including `iam:CreateRole`, `iam:PutRolePolicy` and `iam:PassRole`, which is the
part a restricted role most often lacks.

## 1. Before you start

Confirm `aws sts get-caller-identity` names **the account you intend to deploy
into**. Two things in this stack cannot be undone by a later apply:

- the evidence bucket with Object Lock in `COMPLIANCE` mode — no principal,
  including the account root, can shorten the retention or delete an object
  before it expires, and you are billed for the storage until it does;
- the two KMS keys carry `prevent_destroy`, so `terraform destroy` will refuse
  until you remove that lifecycle block by hand.

Deploy into a non-production account first if there is any doubt.

## 2. Configure

```bash
cd deploy/aws
cp terraform.tfvars.example terraform.tfvars
$EDITOR terraform.tfvars
```

Decide these before the first apply:

| Setting | Why it matters now |
|---|---|
| `region` | Default `me-central-1` is **not in-Kingdom**. Moving an Object Lock bucket afterwards is not a small piece of work. |
| `evidence_object_lock_mode` | Start on `GOVERNANCE` while proving the deployment out. `COMPLIANCE` before real evidence lands, and it is one-way. |
| `create_database` | `false` for a proof of concept. It is the largest standing cost and the engine holds no persistent state yet. |
| `tenant_id` | Appears in bucket names, which are globally unique and cannot be renamed. |

## 3. First apply — infrastructure only

```bash
terraform init
terraform plan -out tfplan
terraform apply tfplan
```

Expect roughly 60 resources and 10–15 minutes, most of it the RDS instance if
you enabled it. Nothing is running yet: `container_image` is unset, so the
service holds at zero tasks and the daily schedule stays disabled rather than
retrying a pull that cannot succeed.

## 4. Build and push the image

```bash
./build_and_push.sh 2026-08-12
```

## 5. Second apply — start the service

```bash
terraform apply -var container_image="$(terraform output -raw ecr_repository_url):2026-08-12"
```

Pin the tag. `latest` on a service that reconciles tax filings means you cannot
say afterwards which code produced a given result.

## 6. Verify

```bash
aws ecs describe-services \
  --cluster "$(terraform output -raw schedule_name | sed 's/-daily-reconciliation//')" \
  --services "$(terraform output -raw schedule_name | sed 's/-daily-reconciliation//')-service" \
  --query 'services[0].{running:runningCount,desired:desiredCount,status:status}'
```

From a host inside the VPC (bastion, VPN, or transit-attached network — the load
balancer is internal and will not resolve from the public internet):

```bash
curl "$(terraform output -raw service_url)/healthz"
```

Expect `signing: "kms"` and an `evidence` bucket name. If it says `local-dev`,
`KMS_KEY_ARN` did not reach the task and the evidence it produces is not
trustworthy — stop and fix that before loading data.

## 7. Load source extracts

```bash
STAGING="$(terraform output -raw staging_bucket)"
aws s3 cp invoices.csv    "s3://${STAGING}/opera/invoices.csv"
aws s3 cp generation.csv  "s3://${STAGING}/egs/generation.csv"
aws s3 cp submissions.csv "s3://${STAGING}/zatca/submissions.csv"
aws s3 cp ledger.csv      "s3://${STAGING}/ledger/ledger.csv"
```

## 8. Run one reconciliation by hand before trusting the schedule

```bash
CLUSTER="$(terraform output -raw ecr_repository_url | sed 's|.*/||;s|-assurance$||')"

aws ecs run-task \
  --cluster "${CLUSTER}" \
  --task-definition "${CLUSTER}-job" \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[<private-subnet-ids>],securityGroups=[<tasks-sg>],assignPublicIp=DISABLED}" \
  --overrides '{"containerOverrides":[{"name":"assurance","command":["python","-m","zatca_assurance.jobs.cli","--start","2026-07-01","--end","2026-07-31"]}]}'
```

Then read the logs:

```bash
aws logs tail "/ecs/${CLUSTER}/job" --follow
```

Exit codes: `0` clean, `1` exceptions found — which is the service working, not
failing — `2` the run could not be completed.

## 9. Subscribe to alerts

```bash
aws sns subscribe \
  --topic-arn "$(terraform output -raw alerts_topic_arn)" \
  --protocol email \
  --notification-endpoint operations@example.com
```

Do this before go-live. A reconciliation that silently did not run is worse than
one that failed loudly, and the dead-letter alarm is the only thing that tells
you.

## 10. Confirm the evidence verifies independently

```bash
aws kms get-public-key --key-id "$(terraform output -raw signing_key_arn)" \
  --query PublicKey --output text | base64 -d > evidence-signing.der
openssl pkey -pubin -inform DER -in evidence-signing.der -out evidence-signing.pem
```

Hand that PEM and a downloaded run to someone with no access to the platform and
have them run `verify_chain(records, public_key_pem=...)`. If that has not been
done once, the independence claim is untested.

## Tearing it down

```bash
terraform destroy
```

This will fail on the KMS keys (`prevent_destroy`) and on the evidence bucket,
which cannot be emptied while objects are under retention. That is the design.
Removing it is a deliberate act: strip the `lifecycle` blocks, and understand
that `COMPLIANCE`-mode objects cannot be deleted before their retention expires
by anyone at all — the bucket will outlive the stack.
