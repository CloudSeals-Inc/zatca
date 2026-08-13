variable "region" {
  type        = string
  default     = "me-central-1"
  description = <<-EOT
    AWS region. Defaults to me-central-1 (UAE), the closest generally available
    Middle East region at the time of writing.

    NOTE ON RESIDENCY: the GCP stack this replaces used me-central2 (Dammam),
    which is in-Kingdom. me-central-1 is not. If the customer's ZATCA obligations
    or their own policy require data to remain inside Saudi Arabia, confirm the
    current availability of an in-Kingdom AWS region and set this variable
    accordingly before any production data is loaded. This is a decision to be
    confirmed with the customer, not assumed by the platform.
  EOT
}

variable "tenant_id" {
  type        = string
  description = "Tenant identifier, e.g. elect-group. Used in resource names."

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,20}[a-z0-9]$", var.tenant_id))
    error_message = "tenant_id must be lowercase alphanumeric with hyphens, 3-22 characters."
  }
}

variable "name_prefix" {
  type        = string
  default     = "zatca"
  description = "Prefix applied to resource names."
}

variable "environment" {
  type        = string
  default     = "prod"
  description = "Deployment environment: dev or prod. Controls the signing posture."

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod."
  }
}

# --- network -----------------------------------------------------------------

variable "vpc_cidr" {
  type        = string
  default     = "10.60.0.0/16"
  description = "CIDR block for the VPC."
}

variable "az_count" {
  type        = number
  default     = 2
  description = "Number of availability zones. Two is the minimum for a regional database and an ALB."

  validation {
    condition     = var.az_count >= 2 && var.az_count <= 4
    error_message = "az_count must be between 2 and 4."
  }
}

variable "enable_nat_gateway" {
  type        = bool
  default     = false
  description = <<-EOT
    Whether to give the private subnets outbound internet access.

    Default is false: the service reads from S3 and signs with KMS, both reached
    over VPC endpoints, so it needs no route to the internet. Set this to true
    only when the Opera Cloud API adapter is completed and must reach an external
    endpoint. An egress path that is not needed is an egress path that can be
    abused.
  EOT
}

# --- storage -----------------------------------------------------------------

variable "evidence_retention_years" {
  type        = number
  default     = 7
  description = "Object Lock retention on the evidence bucket, in years."
}

variable "evidence_object_lock_mode" {
  type        = string
  default     = "COMPLIANCE"
  description = <<-EOT
    COMPLIANCE or GOVERNANCE.

    COMPLIANCE is the correct setting for evidence: no principal, including the
    account root, can shorten the retention or delete a locked object before it
    expires. That is the point of it — and it means a mistake is not reversible
    and the storage is billed until the retention expires. Use GOVERNANCE while
    proving the deployment out, then move to COMPLIANCE before real data lands.
  EOT

  validation {
    condition     = contains(["COMPLIANCE", "GOVERNANCE"], var.evidence_object_lock_mode)
    error_message = "evidence_object_lock_mode must be COMPLIANCE or GOVERNANCE."
  }
}

variable "staging_expiration_days" {
  type        = number
  default     = 30
  description = "Lifecycle expiry for the staging bucket, in days."
}

variable "log_retention_days" {
  type        = number
  default     = 365
  description = "CloudWatch log retention. Application logs are not evidence; evidence lives in S3."
}

# --- compute -----------------------------------------------------------------

variable "container_image" {
  type        = string
  default     = ""
  description = <<-EOT
    Full image reference to deploy, for example
    <account>.dkr.ecr.me-central-1.amazonaws.com/zatca-elect-group-assurance:2026-08-12.

    Leave it empty on the first apply. The ECR repository is created by this
    stack, so on the first run there is no image to deploy — and while this is
    empty the service holds at zero tasks and the daily schedule stays disabled,
    rather than retrying a pull that cannot succeed. Push an image with
    ./build_and_push.sh, set this, and apply again.
  EOT
}

variable "image_tag" {
  type        = string
  default     = "latest"
  description = "Tag used when container_image is empty."
}

variable "lambda_memory_mb" {
  type        = number
  default     = 2048
  description = <<-EOT
    Memory for the API function, in MiB. Lambda allocates CPU in proportion to
    memory — roughly one full vCPU at 1769 MiB — so this is the CPU dial as well.
    2048 is a little over one vCPU, which is where a FastAPI cold start stops
    being noticeable.
  EOT

  validation {
    condition     = var.lambda_memory_mb >= 512 && var.lambda_memory_mb <= 10240
    error_message = "lambda_memory_mb must be between 512 and 10240."
  }
}

variable "lambda_job_memory_mb" {
  type        = number
  default     = 3008
  description = <<-EOT
    Memory for the reconciliation function, in MiB. Higher than the API because
    a full-population run holds the whole period in memory, and because more
    memory means more CPU and therefore a run that finishes further inside the
    15-minute ceiling. This is the first thing to raise if a run times out.

    3008 rather than a round 4096 for a reason worth knowing: Lambda's documented
    ceiling is 10240 MiB, but that is a *per-account quota* and a fresh account
    starts at 3008. CreateFunction above the quota fails with a ValidationException
    that names the limit but not the quota, which reads like a hard product limit
    and is not one. Raise it under Service Quotas → Lambda → "Function memory",
    then raise this.
  EOT

  validation {
    condition     = var.lambda_job_memory_mb >= 512 && var.lambda_job_memory_mb <= 10240
    error_message = "lambda_job_memory_mb must be between 512 and 10240 — and no higher than the account's Lambda function-memory quota, which starts at 3008."
  }
}

variable "lambda_timeout_seconds" {
  type        = number
  default     = 900
  description = <<-EOT
    Invocation timeout. 900 is Lambda's maximum and there is no reason to ask for
    less: a reconciliation either finishes or it does not, and a shorter timeout
    only turns a slow run into a failed one.

    This ceiling is the real constraint the Lambda deployment imposes. If a
    reconciliation cannot finish in fifteen minutes, raising memory buys some
    headroom, but the answer past that is to partition the run by property or to
    move the job — and only the job — back to a Fargate task.
  EOT

  validation {
    condition     = var.lambda_timeout_seconds >= 30 && var.lambda_timeout_seconds <= 900
    error_message = "lambda_timeout_seconds must be between 30 and 900."
  }
}

variable "job_reserved_concurrency" {
  type        = number
  default     = -1
  description = <<-EOT
    Reserved concurrency for the reconciliation function. -1 means unreserved.

    1 is the correct value: two concurrent runs over the same period both write
    evidence, and the ledger's hash chain has one head. It is not the default
    because reserving concurrency subtracts from the account's unreserved pool and
    AWS will not take that pool below 10 — and a new account's entire concurrency
    quota is 10, so reserving even 1 is rejected with InvalidParameterValueException.

    Raise Service Quotas -> Lambda -> "Concurrent executions" first, then set this
    to 1. The same quota caps how many API requests can be served at once, so it is
    worth raising for its own sake before anyone but the demo audience uses the link.
  EOT

  validation {
    condition     = var.job_reserved_concurrency == -1 || var.job_reserved_concurrency >= 1
    error_message = "job_reserved_concurrency must be -1 (unreserved) or at least 1."
  }
}

variable "cpu_architecture" {
  type        = string
  default     = "X86_64"
  description = "X86_64 or ARM64. ARM64 is cheaper; confirm the image is built for it."

  validation {
    condition     = contains(["X86_64", "ARM64"], var.cpu_architecture)
    error_message = "cpu_architecture must be X86_64 or ARM64."
  }
}

# --- database ----------------------------------------------------------------

variable "create_database" {
  type        = bool
  default     = true
  description = <<-EOT
    Create the RDS PostgreSQL instance.

    The reconciliation engine currently holds no persistent state — evidence goes
    to S3 and results are returned by the API — so a proof of concept can run
    with this set to false and save the standing cost. Set it to true when run
    history is to be retained in the database.
  EOT
}

variable "db_instance_class" {
  type        = string
  default     = "db.m6g.large"
  description = "RDS instance class. db.m6g.large ~ the 2 vCPU / 8 GB Cloud SQL tier it replaces."
}

variable "db_allocated_storage" {
  type        = number
  default     = 100
  description = "Allocated storage in GB. Autoscales to db_max_allocated_storage."
}

variable "db_max_allocated_storage" {
  type        = number
  default     = 1000
  description = "Storage autoscaling ceiling in GB."
}

variable "db_multi_az" {
  type        = bool
  default     = true
  description = "Multi-AZ, replacing the REGIONAL availability type of the Cloud SQL instance."
}

variable "db_backup_retention_days" {
  type        = number
  default     = 14
  description = "Automated backup retention. Point-in-time recovery follows from this being non-zero."
}

# --- application behaviour ---------------------------------------------------

variable "genesis_pih" {
  type        = string
  default     = ""
  description = "Genesis previous-invoice-hash. Confirm against the customer's generation solution."
}

variable "simplified_window_days" {
  type        = number
  default     = 30
  description = "Correction window for simplified invoices. Configuration, not a constant — confirm against the current specification."
}

variable "standard_window_days" {
  type        = number
  default     = 14
  description = "Correction window for standard invoices. Confirm against the current specification."
}

variable "value_tolerance" {
  type        = string
  default     = "0.01"
  description = "Absolute value tolerance, in SAR, below which a difference is not an exception."
}

variable "source_locations" {
  type = object({
    opera  = optional(string, "")
    egs    = optional(string, "")
    zatca  = optional(string, "")
    ledger = optional(string, "")
  })
  default     = {}
  description = <<-EOT
    Per-source read locations. Empty values default to prefixes under the staging
    bucket (s3://<staging>/opera and so on). Override when a source lands in a
    bucket this stack does not own.
  EOT
}

variable "source_secret_arns" {
  type = object({
    opera  = optional(string, "")
    egs    = optional(string, "")
    zatca  = optional(string, "")
    ledger = optional(string, "")
  })
  default     = {}
  description = "Secrets Manager ARNs holding source credentials, resolved at call time."
}

# --- schedule ----------------------------------------------------------------

variable "schedule_expression" {
  type        = string
  default     = "cron(0 3 * * ? *)"
  description = "Daily reconciliation schedule. 03:00, after the overnight audit."
}

variable "schedule_period" {
  type        = string
  default     = "month-to-date"
  description = <<-EOT
    Period the scheduled run reconciles. Passed to the job function as its event
    payload, so changing it needs an apply but not a rebuild.
  EOT

  validation {
    condition     = contains(["yesterday", "month-to-date", "last-month", "last-7-days"], var.schedule_period)
    error_message = "schedule_period must be one of: yesterday, month-to-date, last-month, last-7-days."
  }
}

variable "schedule_timezone" {
  type        = string
  default     = "Asia/Riyadh"
  description = "Timezone the schedule is evaluated in."
}

variable "schedule_enabled" {
  type        = bool
  default     = true
  description = "Whether the daily reconciliation runs. Set false until an image is deployed."
}
