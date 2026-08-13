# Keys.
#
# Two keys, deliberately separate:
#
#   signing  — asymmetric, ECDSA P-256. The service can produce a signature and
#              read the public key. It cannot decrypt with it, cannot export it,
#              and cannot schedule its deletion. Evidence signed with this key
#              can be verified by anyone holding the public key, without access
#              to this platform.
#
#   storage  — symmetric, used for S3, RDS, CloudWatch and SQS encryption, with
#              annual rotation.
#
# AWS KMS keys are generated and used only inside FIPS 140-3 validated hardware
# security modules, which is what the HSM protection level on the GCP key bought.

resource "aws_kms_key" "signing" {
  description              = "${local.name} evidence signing (ECDSA P-256)"
  key_usage                = "SIGN_VERIFY"
  customer_master_key_spec = "ECC_NIST_P256"
  deletion_window_in_days  = 30
  # Asymmetric keys are not rotated in place; a new key version means a new key,
  # and old evidence must remain verifiable against the key that signed it.

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AccountAdministration"
        Effect    = "Allow"
        Principal = { AWS = "arn:${local.partition}:iam::${local.account_id}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "ServiceMaySignAndReadPublicKeyOnly"
        Effect    = "Allow"
        Principal = { AWS = aws_iam_role.task.arn }
        Action    = ["kms:Sign", "kms:GetPublicKey", "kms:DescribeKey"]
        Resource  = "*"
      },
      {
        Sid       = "ServiceMayNotDestroyTheKey"
        Effect    = "Deny"
        Principal = { AWS = aws_iam_role.task.arn }
        Action    = ["kms:ScheduleKeyDeletion", "kms:DisableKey", "kms:PutKeyPolicy"]
        Resource  = "*"
      },
    ]
  })

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "signing" {
  name          = "alias/${local.name}-evidence-signing"
  target_key_id = aws_kms_key.signing.key_id
}

resource "aws_kms_key" "storage" {
  description             = "${local.name} storage encryption"
  key_usage               = "ENCRYPT_DECRYPT"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  rotation_period_in_days = 90

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AccountAdministration"
        Effect    = "Allow"
        Principal = { AWS = "arn:${local.partition}:iam::${local.account_id}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "ServiceUse"
        Effect    = "Allow"
        Principal = { AWS = aws_iam_role.task.arn }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:DescribeKey",
        ]
        Resource = "*"
      },
      {
        Sid       = "CloudWatchLogs"
        Effect    = "Allow"
        Principal = { Service = "logs.${var.region}.amazonaws.com" }
        Action = [
          "kms:Encrypt*",
          "kms:Decrypt*",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:Describe*",
        ]
        Resource = "*"
        Condition = {
          ArnLike = {
            "kms:EncryptionContext:aws:logs:arn" = "arn:${local.partition}:logs:${var.region}:${local.account_id}:log-group:*"
          }
        }
      },
      {
        Sid       = "AwsServiceUse"
        Effect    = "Allow"
        Principal = { Service = [
          "s3.amazonaws.com",
          "sqs.amazonaws.com",
          "sns.amazonaws.com",
          "rds.amazonaws.com",
          "cloudwatch.amazonaws.com",
          "scheduler.amazonaws.com",
          # The ECR repository is encrypted with this key. Lambda decrypts the
          # image layers when it creates or updates a function; without this the
          # function create fails with an opaque KMSAccessDenied.
          "lambda.amazonaws.com",
          "ecr.amazonaws.com",
        ] }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:CreateGrant",
          "kms:DescribeKey",
        ]
        Resource = "*"
        Condition = {
          StringEquals = { "aws:SourceAccount" = local.account_id }
        }
      },
    ]
  })

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "storage" {
  name          = "alias/${local.name}-storage"
  target_key_id = aws_kms_key.storage.key_id
}
