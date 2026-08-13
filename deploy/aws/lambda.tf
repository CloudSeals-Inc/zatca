# Compute.
#
# Two Lambda functions built from one container image. The API function is
# fronted by a Function URL -- a public HTTPS endpoint managed by Lambda, with no
# load balancer, no CloudFront distribution and no VPC origin between the caller
# and the code. The job function is invoked by EventBridge Scheduler.
#
# Both functions are attached to the private subnets, because the evidence ledger
# lives in RDS and that instance has no public address. Attaching Lambda to the
# VPC gives it a private ENI and takes away its default route to the internet;
# that is the same posture the Fargate tasks had, and the VPC endpoints in
# network.tf are what makes S3, KMS and Secrets Manager reachable regardless.
#
# What this replaces: an ECS cluster, a service, two task definitions, an
# internal ALB with two listeners and a target group, application autoscaling, a
# CloudFront distribution, a CloudFront VPC origin, and an internet gateway that
# existed only to satisfy the VPC origin's entitlement check. The trade is real
# and worth naming: cold starts on an idle endpoint, and a 15-minute ceiling on
# any single reconciliation run.

locals {
  image = var.container_image != "" ? var.container_image : "${aws_ecr_repository.this.repository_url}:${var.image_tag}"

  # An image reference this stack did not invent. A Lambda function cannot be
  # created against an image that does not exist -- unlike an ECS service, which
  # will happily sit at desired_count 0 -- so the functions themselves are gated
  # on this. First apply builds the repository; then push; then apply again.
  image_exists = var.container_image != ""

  lambda_architecture = var.cpu_architecture == "ARM64" ? "arm64" : "x86_64"

  staging_uri = "s3://${aws_s3_bucket.staging.id}"

  source_locations = {
    opera  = try(var.source_locations.opera, "") != "" ? var.source_locations.opera : "${local.staging_uri}/opera"
    egs    = try(var.source_locations.egs, "") != "" ? var.source_locations.egs : "${local.staging_uri}/egs"
    zatca  = try(var.source_locations.zatca, "") != "" ? var.source_locations.zatca : "${local.staging_uri}/zatca"
    ledger = try(var.source_locations.ledger, "") != "" ? var.source_locations.ledger : "${local.staging_uri}/ledger"
  }

  # A map, not a list of name/value pairs: Lambda takes environment as a map.
  #
  # AWS_REGION is deliberately absent. Lambda reserves it and rejects any
  # function whose configuration sets it; the runtime populates it, and
  # config.py reads it from there.
  base_environment = {
    ENVIRONMENT            = var.environment
    TENANT_ID              = var.tenant_id
    EVIDENCE_BUCKET        = aws_s3_bucket.evidence.id
    STAGING_BUCKET         = aws_s3_bucket.staging.id
    KMS_KEY_ARN            = aws_kms_key.signing.arn
    VALUE_TOLERANCE        = var.value_tolerance
    SIMPLIFIED_WINDOW_DAYS = tostring(var.simplified_window_days)
    STANDARD_WINDOW_DAYS   = tostring(var.standard_window_days)
    GENESIS_PIH            = var.genesis_pih
    OPERA_LOCATION         = local.source_locations.opera
    EGS_LOCATION           = local.source_locations.egs
    ZATCA_LOCATION         = local.source_locations.zatca
    LEDGER_LOCATION        = local.source_locations.ledger
    OPERA_SECRET_REF       = try(var.source_secret_arns.opera, "")
    EGS_SECRET_REF         = try(var.source_secret_arns.egs, "")
    ZATCA_SECRET_REF       = try(var.source_secret_arns.zatca, "")
    LEDGER_SECRET_REF      = try(var.source_secret_arns.ledger, "")
    LOG_LEVEL              = "INFO"
  }

  # The password itself is never here. DB_SECRET_ARN names the secret RDS owns
  # and rotates, and config.py resolves it at call time. An environment variable
  # holding the password would be readable by anyone with lambda:GetFunction.
  database_environment = var.create_database ? {
    DB_HOST       = aws_db_instance.this[0].address
    DB_PORT       = tostring(aws_db_instance.this[0].port)
    DB_NAME       = aws_db_instance.this[0].db_name
    DB_USER       = aws_db_instance.this[0].username
    DB_SSLMODE    = "require"
    DB_SECRET_ARN = aws_db_instance.this[0].master_user_secret[0].secret_arn
  } : {}

  lambda_environment = merge(local.base_environment, local.database_environment)
}

# --- network placement ----------------------------------------------------------

resource "aws_security_group" "lambda" {
  name        = "${local.name}-lambda"
  description = "API and reconciliation functions"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name}-lambda" }
}

# No ingress rule at all. Lambda is invoked through the Lambda API, never by a
# packet arriving at the ENI, so an inbound rule would be decoration.

resource "aws_vpc_security_group_egress_rule" "lambda_https" {
  security_group_id = aws_security_group.lambda.id
  description       = "HTTPS to AWS service endpoints"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "lambda_db" {
  count = var.create_database ? 1 : 0

  security_group_id            = aws_security_group.lambda.id
  description                  = "PostgreSQL"
  referenced_security_group_id = aws_security_group.db[0].id
  from_port                    = 5432
  to_port                      = 5432
  ip_protocol                  = "tcp"
}

# --- logs -----------------------------------------------------------------------

# Created here rather than left to Lambda, which would create them unencrypted
# and with infinite retention. logging_config below points each function at its
# group, so the function never needs logs:CreateLogGroup.

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.storage.arn
}

resource "aws_cloudwatch_log_group" "job" {
  name              = "/aws/lambda/${local.name}-job"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.storage.arn
}

# --- the API ---------------------------------------------------------------------

resource "aws_lambda_function" "api" {
  count = local.image_exists ? 1 : 0

  function_name = "${local.name}-api"
  description   = "ZATCA submission assurance API and UI"
  role          = aws_iam_role.task.arn

  package_type  = "Image"
  image_uri     = local.image
  architectures = [local.lambda_architecture]

  image_config {
    command = ["zatca_assurance.lambda_handlers.api_handler"]
  }

  # POST /v1/reconciliations runs a reconciliation inline, and a full-population
  # run is not fast. This is the ceiling Lambda imposes and the reason the
  # scheduled job exists as a separate function rather than an HTTP call.
  timeout     = var.lambda_timeout_seconds
  memory_size = var.lambda_memory_mb

  environment {
    variables = local.lambda_environment
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  # No tracing_config. X-Ray needs an interface endpoint to be reachable from a
  # VPC with no NAT, and paying for two more ENIs to trace a demo is not worth it.
  # Add com.amazonaws.<region>.xray to network.tf first if this is ever turned on.

  depends_on = [
    aws_cloudwatch_log_group.api,
    aws_iam_role_policy.task,
    aws_vpc_endpoint.interface,
  ]
}

# A public HTTPS endpoint with no infrastructure in front of it.
#
# authorization_type NONE means anyone with the URL reaches the application. That
# is what was asked for, and it is the one thing in this stack that is open by
# configuration rather than by accident -- set it to AWS_IAM, or put CloudFront
# with a viewer-request function in front, when the link stops being a demo.
#
resource "aws_lambda_function_url" "api" {
  count = local.image_exists ? 1 : 0

  function_name      = aws_lambda_function.api[0].function_name
  authorization_type = "NONE"
}

# Function URLs created outside the console do not get the public resource policy
# automatically. Without both statements below, a NONE-auth URL still returns 403.
resource "aws_lambda_permission" "api_function_url" {
  count = local.image_exists ? 1 : 0

  statement_id           = "AllowPublicFunctionUrlInvoke"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.api[0].function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "api_function_url_invoke" {
  count = local.image_exists ? 1 : 0

  # AWS now requires this alongside InvokeFunctionUrl for public Function URLs.
  # The AWS provider version pinned here does not expose Lambda's
  # InvokedViaFunctionUrl condition yet, so this is intentionally broad for the
  # demo endpoint. Put IAM or CloudFront in front before real data lands.
  statement_id  = "AllowPublicFunctionInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api[0].function_name
  principal     = "*"
}

# --- the daily reconciliation ------------------------------------------------------

resource "aws_lambda_function" "job" {
  count = local.image_exists ? 1 : 0

  function_name = "${local.name}-job"
  description   = "Three-way reconciliation, invoked by EventBridge Scheduler"
  role          = aws_iam_role.task.arn

  package_type  = "Image"
  image_uri     = local.image
  architectures = [local.lambda_architecture]

  # Same image, same role, same environment -- a different entry point. The
  # scheduled run and the API therefore cannot drift apart in behaviour.
  image_config {
    command = ["zatca_assurance.lambda_handlers.job_handler"]
  }

  timeout     = var.lambda_timeout_seconds
  memory_size = var.lambda_job_memory_mb

  environment {
    variables = local.lambda_environment
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.job.name
  }

  # One reconciliation at a time would be the right setting: two concurrent runs
  # over the same period both write evidence, and the ledger's hash chain has one
  # head. It is off by default because it cannot be set on a new account.
  #
  # Reserving any concurrency subtracts it from the account's unreserved pool, and
  # AWS refuses to take that pool below 10. A new account's total concurrency
  # quota *is* 10, so reserving even 1 is rejected. Raise the account quota
  # (Service Quotas -> Lambda -> "Concurrent executions"), then set
  # job_reserved_concurrency = 1 and the guarantee comes back.
  #
  # What protects the chain until then: the schedule fires once, with
  # flexible_time_window OFF. The exposure is a hand-run invoke landing on top of
  # a scheduled run -- so do not invoke the job by hand while one is due.
  reserved_concurrent_executions = var.job_reserved_concurrency

  depends_on = [
    aws_cloudwatch_log_group.job,
    aws_iam_role_policy.task,
    aws_vpc_endpoint.interface,
  ]
}
