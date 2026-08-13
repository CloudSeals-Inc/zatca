output "region" {
  description = "Region this stack is deployed in."
  value       = var.region
}

output "public_url" {
  description = <<-EOT
    The application. A Lambda Function URL: public HTTPS, no load balancer and no
    CloudFront distribution in front of it, and — because authorization_type is
    NONE — no authentication either. Anyone with this URL reaches the app.

    Empty until an image has been pushed and container_image is set: a Lambda
    function cannot be created against an image that does not exist yet.
  EOT
  value = local.image_exists ? aws_lambda_function_url.api[0].function_url : null
}

output "api_function_name" {
  description = "For logs: aws logs tail /aws/lambda/<this> --follow"
  value       = local.image_exists ? aws_lambda_function.api[0].function_name : null
}

output "job_function_name" {
  description = <<-EOT
    The reconciliation function. Run one by hand:

        aws lambda invoke --function-name <this> \
          --payload '{"period":"yesterday"}' --cli-binary-format raw-in-base64-out \
          /dev/stdout
  EOT
  value = local.image_exists ? aws_lambda_function.job[0].function_name : null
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
    other architecture is accepted by ECR and then fails at the first invocation
    with an exec format error, which is a slow thing to work out from a cold
    start. build_and_push.sh reads this rather than assuming.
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
  value       = local.image_exists ? aws_scheduler_schedule.daily[0].name : null
}
