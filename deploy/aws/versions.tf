terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }

  # Remote state. Uncomment and point at a bucket you create once, by hand,
  # before the first apply. State for this stack contains the database endpoint
  # and KMS key ARNs; it does not belong in a working directory.
  #
  # backend "s3" {
  #   bucket       = "cloudseals-tfstate-<account_id>"
  #   key          = "zatca-assurance/terraform.tfstate"
  #   region       = "me-central-1"
  #   encrypt      = true
  #   use_lockfile = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Application = "zatca-submission-assurance"
      Tenant      = var.tenant_id
      Environment = var.environment
      ManagedBy   = "terraform"
      Owner       = "cloudseals"
    }
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}
data "aws_region" "current" {}

locals {
  name           = "${var.name_prefix}-${var.tenant_id}"
  account_id     = data.aws_caller_identity.current.account_id
  partition      = data.aws_partition.current.partition
  container_name = "assurance"

  # Evidence is retained for seven years. Expressed in days here because S3
  # Object Lock takes days; the GCP stack expressed the same period in seconds.
  evidence_retention_days = var.evidence_retention_years * 365
}
