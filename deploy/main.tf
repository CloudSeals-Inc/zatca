# GCP infrastructure for the ZATCA assurance service.
# Region defaults to me-central2 (Dammam) so that data remains in-Kingdom.

terraform {
  required_version = ">= 1.6"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
}

variable "project_id" { type = string }
variable "region"     { type = string, default = "me-central2" }
variable "tenant_id"  { type = string }

provider "google" {
  project = var.project_id
  region  = var.region
}

# --- service identity, least privilege ---------------------------------------
resource "google_service_account" "svc" {
  account_id   = "zatca-assurance"
  display_name = "ZATCA Submission Assurance"
}

# --- evidence storage: immutability enforced at the storage layer -------------
resource "google_storage_bucket" "evidence" {
  name                        = "${var.project_id}-zatca-evidence"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Object retention. Application-level immutability is not sufficient on its own:
  # a compromise of the application must not permit history to be rewritten.
  retention_policy {
    is_locked        = true
    retention_period = 220752000 # 7 years, in seconds
  }

  versioning { enabled = true }

  encryption { default_kms_key_name = google_kms_crypto_key.storage.id }
}

resource "google_storage_bucket" "staging" {
  name                        = "${var.project_id}-zatca-staging"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle_rule {
    condition { age = 30 }
    action    { type = "Delete" }
  }
}

# --- keys ---------------------------------------------------------------------
resource "google_kms_key_ring" "ring" {
  name     = "zatca-assurance"
  location = var.region
}

# Asymmetric key used to sign evidence records. The platform can sign; it cannot
# export the private key, and it cannot rewrite history.
resource "google_kms_crypto_key" "signing" {
  name     = "evidence-signing"
  key_ring = google_kms_key_ring.ring.id
  purpose  = "ASYMMETRIC_SIGN"
  version_template {
    algorithm        = "EC_SIGN_P256_SHA256"
    protection_level = "HSM"
  }
  lifecycle { prevent_destroy = true }
}

resource "google_kms_crypto_key" "storage" {
  name            = "storage-encryption"
  key_ring        = google_kms_key_ring.ring.id
  rotation_period = "7776000s" # 90 days
  lifecycle { prevent_destroy = true }
}

# --- database -----------------------------------------------------------------
resource "google_sql_database_instance" "db" {
  name             = "zatca-assurance"
  database_version = "POSTGRES_16"
  region           = var.region
  settings {
    tier              = "db-custom-2-7680"
    availability_type = "REGIONAL"
    disk_autoresize   = true
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      transaction_log_retention_days  = 7
    }
    ip_configuration {
      ipv4_enabled    = false          # private IP only
      private_network = google_compute_network.vpc.id
      require_ssl     = true
    }
  }
  deletion_protection = true
}

resource "google_compute_network" "vpc" {
  name                    = "zatca-vpc"
  auto_create_subnetworks = false
}

# --- IAM: only what the service actually needs --------------------------------
resource "google_kms_crypto_key_iam_member" "sign" {
  crypto_key_id = google_kms_crypto_key.signing.id
  role          = "roles/cloudkms.signerVerifier"
  member        = "serviceAccount:${google_service_account.svc.email}"
}

resource "google_storage_bucket_iam_member" "evidence_write" {
  bucket = google_storage_bucket.evidence.name
  role   = "roles/storage.objectCreator" # create only; no delete, no overwrite
  member = "serviceAccount:${google_service_account.svc.email}"
}

resource "google_storage_bucket_iam_member" "evidence_read" {
  bucket = google_storage_bucket.evidence.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.svc.email}"
}

# --- scheduled daily run ------------------------------------------------------
resource "google_cloud_scheduler_job" "daily" {
  name      = "zatca-daily-reconciliation"
  region    = var.region
  schedule  = "0 3 * * *"        # 03:00, after the overnight audit
  time_zone = "Asia/Riyadh"

  http_target {
    http_method = "POST"
    uri         = "${google_cloud_run_v2_service.svc.uri}/v1/reconciliations"
    oidc_token { service_account_email = google_service_account.svc.email }
  }
  retry_config {
    retry_count          = 3
    min_backoff_duration = "60s"
  }
}

resource "google_cloud_run_v2_service" "svc" {
  name     = "zatca-assurance"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"

  template {
    service_account = google_service_account.svc.email
    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/cloudseals/zatca-assurance:latest"
      resources { limits = { cpu = "2", memory = "2Gi" } }
      env { name = "ENVIRONMENT"      value = "prod" }
      env { name = "TENANT_ID"        value = var.tenant_id }
      env { name = "GCP_PROJECT"      value = var.project_id }
      env { name = "GCP_REGION"       value = var.region }
      env { name = "EVIDENCE_BUCKET"  value = google_storage_bucket.evidence.name }
      env { name = "STAGING_BUCKET"   value = google_storage_bucket.staging.name }
      env { name = "KMS_KEY_NAME"     value = "${google_kms_crypto_key.signing.id}/cryptoKeyVersions/1" }
    }
  }
}

output "service_url"     { value = google_cloud_run_v2_service.svc.uri }
output "evidence_bucket" { value = google_storage_bucket.evidence.name }
