output "region" {
  description = "Region this stack is deployed in."
  value       = var.region
}

output "service_url" {
  description = "Internal endpoint. Resolvable only from inside the VPC or an attached network."
  value       = "${var.certificate_arn != "" ? "https" : "http"}://${aws_lb.this.dns_name}"
}

output "evidence_bucket" {
  description = "Object-locked evidence bucket."
  value       = aws_s3_bucket.evidence.id
}

output "staging_bucket" {
  description = "Source extract landing bucket. Drop invoices.csv, generation.csv, submissions.csv and ledger.csv under the per-source prefixes."
  value       = aws_s3_bucket.staging.id
}

output "source_locations" {
  description = "Where each adapter reads from."
  value       = local.source_locations
}

output "ecr_repository_url" {
  description = "Push the container image here, then set container_image and apply again."
  value       = aws_ecr_repository.this.repository_url
}

output "docker_platform" {
  description = <<-EOT
    The --platform value the image must be built for. An image built for the
    other architecture is accepted by ECR and then fails at task start with an
    exec format error, which is a slow thing to work out from a stopped task.
    build_and_push.sh reads this rather than assuming.
  EOT
  value       = var.cpu_architecture == "ARM64" ? "linux/arm64" : "linux/amd64"
}

output "signing_key_arn" {
  description = "Evidence signing key. Retrieve the public key with: aws kms get-public-key --key-id <arn>"
  value       = aws_kms_key.signing.arn
}

output "database_endpoint" {
  description = "PostgreSQL endpoint, private IP only."
  value       = var.create_database ? aws_db_instance.this[0].address : null
}

output "database_secret_arn" {
  description = "Secrets Manager ARN holding the master credentials, rotated by RDS."
  value       = var.create_database ? aws_db_instance.this[0].master_user_secret[0].secret_arn : null
}

output "alerts_topic_arn" {
  description = "Subscribe the operations mailbox to this before go-live."
  value       = aws_sns_topic.alerts.arn
}

output "schedule_name" {
  description = "Daily reconciliation schedule."
  value       = aws_scheduler_schedule.daily.name
}
