# PostgreSQL, private subnets only, TLS required.
#
# The master password is generated and rotated by RDS into Secrets Manager. It
# is never written to Terraform state as a plaintext value and never appears in
# a variable file.

resource "aws_db_subnet_group" "this" {
  count = var.create_database ? 1 : 0

  name       = "${local.name}-db"
  subnet_ids = aws_subnet.private[*].id

  tags = { Name = "${local.name}-db" }
}

resource "aws_security_group" "db" {
  count = var.create_database ? 1 : 0

  name        = "${local.name}-db"
  description = "PostgreSQL, reachable only from the application functions"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name}-db" }
}

resource "aws_vpc_security_group_ingress_rule" "db_from_lambda" {
  count = var.create_database ? 1 : 0

  security_group_id            = aws_security_group.db[0].id
  description                  = "PostgreSQL from the API and job functions"
  referenced_security_group_id = aws_security_group.lambda.id
  from_port                    = 5432
  to_port                      = 5432
  ip_protocol                  = "tcp"
}

# force_ssl = 1 is the equivalent of require_ssl on the Cloud SQL instance.
resource "aws_db_parameter_group" "this" {
  count = var.create_database ? 1 : 0

  name_prefix = "${local.name}-pg16-"
  family      = "postgres16"

  # Static parameter: it takes effect on reboot, not immediately. Declaring that
  # here is what stops the first apply failing.
  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }

  parameter {
    name         = "log_min_duration_statement"
    value        = "1000"
    apply_method = "immediate"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "this" {
  count = var.create_database ? 1 : 0

  identifier     = "${local.name}-db"
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.db_instance_class

  allocated_storage     = var.db_allocated_storage
  max_allocated_storage = var.db_max_allocated_storage
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.storage.arn

  db_name  = "zatca_assurance"
  username = "zatca_admin"

  # RDS creates and rotates the master secret. Nothing here holds the password.
  manage_master_user_password   = true
  master_user_secret_kms_key_id = aws_kms_key.storage.arn

  db_subnet_group_name   = aws_db_subnet_group.this[0].name
  vpc_security_group_ids = [aws_security_group.db[0].id]
  publicly_accessible    = false
  parameter_group_name   = aws_db_parameter_group.this[0].name

  multi_az                = var.db_multi_az
  backup_retention_period = var.db_backup_retention_days
  backup_window           = "23:00-23:59" # 02:00 Riyadh, before the reconciliation
  maintenance_window      = "Sat:00:00-Sat:02:00"
  copy_tags_to_snapshot   = true

  iam_database_authentication_enabled = true
  performance_insights_enabled        = true
  performance_insights_kms_key_id     = aws_kms_key.storage.arn
  enabled_cloudwatch_logs_exports     = ["postgresql", "upgrade"]

  auto_minor_version_upgrade = true
  deletion_protection        = true
  skip_final_snapshot        = false
  final_snapshot_identifier  = "${local.name}-db-final"

  lifecycle {
    ignore_changes = [engine_version] # minor upgrades are applied by RDS
  }
}
