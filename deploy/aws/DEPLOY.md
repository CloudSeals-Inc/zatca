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

## Migrating from the ECS variant

If this directory has already been applied as the ECS/Fargate stack, the next
apply is a replacement, not an edit. Terraform will destroy:

| Going | Replaced by |
|---|---|
| ECS cluster, service, two task definitions | two Lambda functions from one image |
| internal ALB, two listeners, target group | the Function URL |
| application autoscaling target and policy | Lambda concurrency |
| CloudFront distribution, function, VPC origin | nothing — the Function URL is the endpoint |
| ACM certificate and Route 53 records | nothing, until a custom domain is wanted again |
| internet gateway | nothing; it existed only to satisfy the VPC origin's check |
| ALB access-log bucket | the functions' own log groups |

What survives untouched: the VPC and its endpoints, both KMS keys, the evidence
and staging buckets, the RDS instance, the ECR repository, the SQS dead letter
queue and the SNS topic. **No evidence is destroyed by this migration** — the
Object Lock bucket is not in the plan.

Read the plan before approving it, and check two things specifically:

```bash
terraform plan -out tfplan
terraform show -json tfplan | python3 -c '
import json,sys
p=json.load(sys.stdin)
for c in p["resource_changes"]:
    if "delete" in c["change"]["actions"]:
        print(" ".join(c["change"]["actions"]), c["address"])
'
```

Nothing named `aws_s3_bucket.evidence`, `aws_kms_key.*` or `aws_db_instance.*`
should appear in that list. If it does, stop.

Two things will stop the first migrating apply, both of them predictable:

**The load balancer refuses to be deleted.** `enable_deletion_protection` was set
to `var.environment == "prod"`, and `environment` defaults to `prod`. Terraform
cannot turn the attribute off first, because the resource is no longer in the
configuration — the only plan it has for the load balancer is *destroy*. Clear the
flag out of band, then apply again:

```bash
ARN="$(aws elbv2 describe-load-balancers \
  --names "$(terraform output -raw region >/dev/null; echo zatca-elect-group-alb)" \
  --query 'LoadBalancers[0].LoadBalancerArn' --output text)"

aws elbv2 modify-load-balancer-attributes --load-balancer-arn "$ARN" \
  --attributes Key=deletion_protection.enabled,Value=false
```

This is the protection working. It is worth leaving on for the next thing that
matters; it is only in the way because this particular load balancer is meant to
go.

**Lambda rejects the job function's reserved concurrency.** Reserving concurrency
subtracts from the account's unreserved pool, and AWS will not take that pool below
10 — while a new account's *entire* concurrency quota is 10. Reserving even 1 is
therefore rejected. `job_reserved_concurrency` defaults to `-1` (unreserved) for
that reason. Check where the account stands:

```bash
aws lambda get-account-settings --query 'AccountLimit.{total:ConcurrentExecutions,unreserved:UnreservedConcurrentExecutions}'
```

`total: 10` means the account has never had the quota raised. Raise it under
Service Quotas → Lambda → "Concurrent executions", then set
`job_reserved_concurrency = 1`. That quota is also the ceiling on how many API
requests can be served at once, so it is worth raising before anyone but the demo
audience holds the link.

**Lambda rejects the job function's memory.** `MemorySize` is capped by a
*per-account quota*, not by the product: a fresh account starts at 3008 MiB even
though the documented maximum is 10240. `lambda_job_memory_mb` therefore defaults
to 3008. Raise the quota under Service Quotas → Lambda → "Function memory" before
raising the variable.

The old ECS configuration is kept at `_to_delete/ecs-variant/` rather than
deleted outright, so the ALB-and-CloudFront arrangement is still readable if the
15-minute job ceiling turns out to be the wrong trade.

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

Expect roughly 55 resources and 10–15 minutes, most of it the RDS instance if you
enabled it. Nothing is running yet: `container_image` is unset, and a Lambda
function cannot be created against an image that does not exist, so both
functions, the Function URL and the daily schedule are all held back until an
image reference is given.

## 4. Build and push the image

```bash
./build_and_push.sh 2026-08-12
```

The image is built on the AWS Lambda base image, so it carries the Runtime
Interface Client and the entry point is a handler path rather than a process.
Terraform overrides it per function — `api_handler` for the API,
`job_handler` for the reconciliation — so one artifact serves both and they
cannot drift apart.

## 5. Second apply — create the functions

```bash
terraform apply -var container_image="$(terraform output -raw ecr_repository_url):2026-08-12"
```

Pin the tag. `latest` on a service that reconciles tax filings means you cannot
say afterwards which code produced a given result.

## 6. Verify

```bash
URL="$(terraform output -raw public_url)"
echo "${URL}"
curl -s "${URL}healthz" | python3 -m json.tool
```

This is a Lambda Function URL: public HTTPS, reachable from anywhere, and with
`authorization_type = NONE` there is nothing authenticating it. That is
deliberate for a demonstration and it is the first thing to change before real
data is loaded — set it to `AWS_IAM` in `lambda.tf`, or put CloudFront with a
viewer-request function in front.

Expect `signing: "kms"` and an `evidence` bucket name. If it says `local-dev`,
`KMS_KEY_ARN` did not reach the function and the evidence it produces is not
trustworthy — stop and fix that before loading data.

The first request after a period of inactivity pays a cold start: the image is
large, the function is attached to the VPC, and both cost time. A few seconds on
the first call and sub-second afterwards is normal, not a fault.

```bash
aws logs tail "/aws/lambda/$(terraform output -raw api_function_name)" --follow
```

## 7. Load source extracts

```bash
STAGING="$(terraform output -raw staging_bucket)"
aws s3 cp invoices.csv    "s3://${STAGING}/opera/invoices.csv"
aws s3 cp generation.csv  "s3://${STAGING}/egs/generation.csv"
aws s3 cp submissions.csv "s3://${STAGING}/zatca/submissions.csv"
aws s3 cp ledger.csv      "s3://${STAGING}/ledger/ledger.csv"
```

## 8. Run one reconciliation by hand before trusting the schedule

The scheduled run and a hand-run backfill are the same function and the same code
path; only the event payload differs.

```bash
JOB="$(terraform output -raw job_function_name)"

aws lambda invoke \
  --function-name "${JOB}" \
  --payload '{"start":"2026-07-01","end":"2026-07-31"}' \
  --cli-binary-format raw-in-base64-out \
  --cli-read-timeout 900 \
  /dev/stdout
```

Other payloads the handler accepts:

```json
{"period": "yesterday"}
{"period": "last-month"}
{"period": "month-to-date", "properties": "RUH01,JED02"}
```

Then read the logs:

```bash
aws logs tail "/aws/lambda/${JOB}" --follow
```

Exit codes, as reported in the response body: `0` clean, `1` exceptions found —
which is the service working, not failing, and deliberately **not** an error, so
Scheduler does not retry it — `2` the run could not be completed, which raises,
which Scheduler retries, and which lands in the dead letter queue if it keeps
failing.

`--cli-read-timeout 900` matters. The default is shorter than the function
timeout, so a long run appears to fail on the client while it is still going.

### The fifteen-minute ceiling

This is the one hard constraint the Lambda deployment adds. A reconciliation that
cannot finish inside `lambda_timeout_seconds` (900, the maximum) is killed
mid-run. In order, the answers are:

1. Raise `lambda_job_memory_mb` — Lambda scales CPU with memory, so more memory
   is a faster run, not just a larger one.
2. Partition the run: invoke once per property with `{"properties": "..."}`.
3. Move the job — and only the job — back to a Fargate task. The API has no such
   ceiling in practice; a single reconciliation over a full population does.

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
