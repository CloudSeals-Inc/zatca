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

variable "enable_alb_access_logs" {
  type        = bool
  default     = false
  description = <<-EOT
    Write ALB access logs to a dedicated bucket. Off by default because the
    bucket policy depends on the log-delivery principal used by the target
    region; enable it once, confirm the first apply succeeds, and leave it on.
  EOT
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

variable "task_cpu" {
  type        = number
  default     = 2048
  description = "Fargate task CPU units. 2048 = 2 vCPU, matching the Cloud Run allocation."
}

variable "task_memory" {
  type        = number
  default     = 4096
  description = "Fargate task memory in MiB. 2 vCPU requires at least 4096."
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

variable "service_desired_count" {
  type        = number
  default     = 2
  description = "Number of API tasks. Set to 0 for the first apply, before an image exists."
}

variable "certificate_arn" {
  type        = string
  default     = ""
  description = <<-EOT
    ACM certificate for the internal load balancer. When set, the listener is
    HTTPS on 443 with a TLS 1.3 policy. When empty, the listener is plain HTTP on
    80 — acceptable only inside a private VPC during commissioning, and it should
    not stay that way.
  EOT
}

variable "allowed_client_cidrs" {
  type        = list(string)
  default     = []
  description = <<-EOT
    CIDR blocks permitted to reach the internal load balancer. Empty means the
    VPC CIDR only. Add the customer's on-premises or transit-attached ranges
    here; do not widen the security group by hand.
  EOT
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
