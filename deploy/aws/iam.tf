# Identity and permissions.
#
# Two roles, because they are used at different times by different components:
#
#   execution — used by the ECS agent before the container starts, to pull the
#               image and inject secrets. The application never assumes it.
#   task      — used by the application itself. This is the one that matters.
#
# The task role can create evidence objects. It cannot delete them, cannot
# overwrite a retention period, and cannot decrypt with the signing key. That
# separation — write history, not rewrite it — is the whole point, and it is
# expressed as an explicit Deny so that a later grant cannot quietly widen it.

# --- execution role -----------------------------------------------------------

resource "aws_iam_role" "execution" {
  name = "${local.name}-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "execution_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:${local.partition}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "execution_secrets" {
  name = "read-injected-secrets"
  role = aws_iam_role.execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid      = "DecryptForSecretsAndLogs"
          Effect   = "Allow"
          Action   = ["kms:Decrypt", "kms:DescribeKey"]
          Resource = aws_kms_key.storage.arn
        },
      ],
      length(local.injected_secret_arns) > 0 ? [
        {
          Sid      = "ReadSecrets"
          Effect   = "Allow"
          Action   = ["secretsmanager:GetSecretValue"]
          Resource = local.injected_secret_arns
        },
      ] : []
    )
  })
}

# --- task role ----------------------------------------------------------------

resource "aws_iam_role" "task" {
  name = "${local.name}-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

locals {
  configured_secret_arns = compact([
    try(var.source_secret_arns.opera, ""),
    try(var.source_secret_arns.egs, ""),
    try(var.source_secret_arns.zatca, ""),
    try(var.source_secret_arns.ledger, ""),
  ])

  # The database master secret is injected at container start; source
  # credentials are resolved at call time by the adapter that needs them.
  injected_secret_arns = var.create_database ? [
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
      length(local.configured_secret_arns) > 0 ? [
        {
          Sid      = "ResolveSourceCredentialsAtCallTime"
          Effect   = "Allow"
          Action   = ["secretsmanager:GetSecretValue"]
          Resource = local.configured_secret_arns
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
  name = "run-reconciliation-task"
  role = aws_iam_role.scheduler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "RunTheJobTask"
        Effect   = "Allow"
        Action   = ["ecs:RunTask"]
        Resource = "arn:${local.partition}:ecs:${var.region}:${local.account_id}:task-definition/${aws_ecs_task_definition.job.family}:*"
        Condition = {
          ArnEquals = { "ecs:cluster" = aws_ecs_cluster.this.arn }
        }
      },
      {
        Sid      = "PassTheTaskRoles"
        Effect   = "Allow"
        Action   = ["iam:PassRole"]
        Resource = [aws_iam_role.task.arn, aws_iam_role.execution.arn]
        Condition = {
          StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" }
        }
      },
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
  })
}
