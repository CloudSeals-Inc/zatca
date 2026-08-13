# Identity and permissions.
#
# One role for the application, one for the scheduler.
#
# The ECS variant of this stack needed two application roles: an execution role
# used by the ECS agent to pull the image and inject secrets before the container
# started, and a task role used by the code. Lambda has no equivalent split --
# the service pulls the image under its own service principal, granted in the ECR
# repository policy -- so the execution role is gone and the role named "task"
# here is the only identity the application ever has.
#
# That role can create evidence objects. It cannot delete them, cannot overwrite
# a retention period, and cannot decrypt with the signing key. That separation --
# write history, not rewrite it -- is the whole point, and it is expressed as an
# explicit Deny so that a later grant cannot quietly widen it.

resource "aws_iam_role" "task" {
  name = "${local.name}-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

# Creating and deleting the elastic network interfaces that put the function in
# the private subnets. This is the one place a managed policy is the right answer:
# the actions are account-wide by necessity and AWS keeps the list current.
resource "aws_iam_role_policy_attachment" "task_vpc_access" {
  role       = aws_iam_role.task.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

locals {
  configured_secret_arns = compact([
    try(var.source_secret_arns.opera, ""),
    try(var.source_secret_arns.egs, ""),
    try(var.source_secret_arns.zatca, ""),
    try(var.source_secret_arns.ledger, ""),
  ])

  # The database master secret, read at call time by config.py. Under ECS this
  # was injected by the agent; a Lambda function has to fetch it itself, which is
  # the better arrangement anyway -- the value never lands in a configuration
  # object that lambda:GetFunction would return.
  database_secret_arns = var.create_database ? [
    aws_db_instance.this[0].master_user_secret[0].secret_arn
  ] : []
}

resource "aws_iam_role_policy" "task" {
  name = "assurance"
  role = aws_iam_role.task.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid      = "CreateEvidenceOnly"
          Effect   = "Allow"
          Action   = ["s3:PutObject"]
          Resource = "${aws_s3_bucket.evidence.arn}/*"
          Condition = {
            StringEquals = {
              "s3:x-amz-server-side-encryption" = "aws:kms"
            }
          }
        },
        {
          Sid    = "ReadEvidenceForVerification"
          Effect = "Allow"
          Action = ["s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket", "s3:GetObjectRetention"]
          Resource = [
            aws_s3_bucket.evidence.arn,
            "${aws_s3_bucket.evidence.arn}/*",
          ]
        },
        {
          Sid    = "NeverRewriteHistory"
          Effect = "Deny"
          Action = [
            "s3:DeleteObject",
            "s3:DeleteObjectVersion",
            "s3:PutObjectRetention",
            "s3:PutObjectLegalHold",
            "s3:BypassGovernanceRetention",
            "s3:PutBucketObjectLockConfiguration",
            "s3:PutBucketVersioning",
            "s3:PutLifecycleConfiguration",
            "s3:PutBucketPolicy",
          ]
          Resource = [
            aws_s3_bucket.evidence.arn,
            "${aws_s3_bucket.evidence.arn}/*",
          ]
        },
        {
          Sid    = "StagingReadWrite"
          Effect = "Allow"
          Action = ["s3:GetObject", "s3:PutObject", "s3:ListBucket", "s3:DeleteObject"]
          Resource = [
            aws_s3_bucket.staging.arn,
            "${aws_s3_bucket.staging.arn}/*",
          ]
        },
        {
          Sid      = "SignEvidence"
          Effect   = "Allow"
          Action   = ["kms:Sign", "kms:GetPublicKey", "kms:DescribeKey"]
          Resource = aws_kms_key.signing.arn
        },
        {
          Sid      = "NeverDecryptWithTheSigningKey"
          Effect   = "Deny"
          Action   = ["kms:Decrypt", "kms:Encrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*"]
          Resource = aws_kms_key.signing.arn
        },
        {
          Sid      = "StorageEncryption"
          Effect   = "Allow"
          Action   = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:DescribeKey"]
          Resource = aws_kms_key.storage.arn
        },
        {
          Sid    = "Telemetry"
          Effect = "Allow"
          Action = [
            "logs:CreateLogStream",
            "logs:PutLogEvents",
            "cloudwatch:PutMetricData",
          ]
          Resource = "*"
        },
      ],
      length(concat(local.configured_secret_arns, local.database_secret_arns)) > 0 ? [
        {
          Sid      = "ResolveCredentialsAtCallTime"
          Effect   = "Allow"
          Action   = ["secretsmanager:GetSecretValue"]
          Resource = concat(local.configured_secret_arns, local.database_secret_arns)
        },
      ] : [],
      var.create_database ? [
        {
          Sid      = "DatabaseIamAuth"
          Effect   = "Allow"
          Action   = ["rds-db:connect"]
          Resource = "arn:${local.partition}:rds-db:${var.region}:${local.account_id}:dbuser:${aws_db_instance.this[0].resource_id}/zatca_service"
        },
      ] : []
    )
  })
}

# --- scheduler role -----------------------------------------------------------

resource "aws_iam_role" "scheduler" {
  name = "${local.name}-scheduler"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "invoke-reconciliation"
  role = aws_iam_role.scheduler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      local.image_exists ? [
        {
          Sid      = "InvokeTheJobFunction"
          Effect   = "Allow"
          Action   = ["lambda:InvokeFunction"]
          Resource = [
            aws_lambda_function.job[0].arn,
            "${aws_lambda_function.job[0].arn}:*",
          ]
        },
      ] : [],
      [
        {
          Sid      = "DeadLetter"
          Effect   = "Allow"
          Action   = ["sqs:SendMessage"]
          Resource = aws_sqs_queue.scheduler_dlq.arn
        },
        {
          Sid      = "EncryptDeadLetterMessages"
          Effect   = "Allow"
          Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
          Resource = aws_kms_key.storage.arn
        },
      ]
    )
  })
}
