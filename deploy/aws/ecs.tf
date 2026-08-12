# Compute.
#
# ECS Fargate behind an *internal* load balancer. There is no public ingress:
# the ALB has no internet-facing scheme, the tasks sit in private subnets with
# no public IP, and the only route in is from inside the VPC or whatever is
# attached to it. This is the equivalent of the Cloud Run service configured
# with INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER.

locals {
  image = var.container_image != "" ? var.container_image : "${aws_ecr_repository.this.repository_url}:${var.image_tag}"

  # An image reference this stack did not invent. Until one is given, the
  # service and the schedule stay at rest.
  image_exists = var.container_image != ""

  staging_uri = "s3://${aws_s3_bucket.staging.id}"

  source_locations = {
    opera  = try(var.source_locations.opera, "") != "" ? var.source_locations.opera : "${local.staging_uri}/opera"
    egs    = try(var.source_locations.egs, "") != "" ? var.source_locations.egs : "${local.staging_uri}/egs"
    zatca  = try(var.source_locations.zatca, "") != "" ? var.source_locations.zatca : "${local.staging_uri}/zatca"
    ledger = try(var.source_locations.ledger, "") != "" ? var.source_locations.ledger : "${local.staging_uri}/ledger"
  }

  base_environment = [
    { name = "ENVIRONMENT", value = var.environment },
    { name = "TENANT_ID", value = var.tenant_id },
    { name = "AWS_REGION", value = var.region },
    { name = "EVIDENCE_BUCKET", value = aws_s3_bucket.evidence.id },
    { name = "STAGING_BUCKET", value = aws_s3_bucket.staging.id },
    { name = "KMS_KEY_ARN", value = aws_kms_key.signing.arn },
    { name = "VALUE_TOLERANCE", value = var.value_tolerance },
    { name = "SIMPLIFIED_WINDOW_DAYS", value = tostring(var.simplified_window_days) },
    { name = "STANDARD_WINDOW_DAYS", value = tostring(var.standard_window_days) },
    { name = "GENESIS_PIH", value = var.genesis_pih },
    { name = "OPERA_LOCATION", value = local.source_locations.opera },
    { name = "EGS_LOCATION", value = local.source_locations.egs },
    { name = "ZATCA_LOCATION", value = local.source_locations.zatca },
    { name = "LEDGER_LOCATION", value = local.source_locations.ledger },
    { name = "OPERA_SECRET_REF", value = try(var.source_secret_arns.opera, "") },
    { name = "EGS_SECRET_REF", value = try(var.source_secret_arns.egs, "") },
    { name = "ZATCA_SECRET_REF", value = try(var.source_secret_arns.zatca, "") },
    { name = "LEDGER_SECRET_REF", value = try(var.source_secret_arns.ledger, "") },
    { name = "LOG_LEVEL", value = "INFO" },
  ]

  database_environment = var.create_database ? [
    { name = "DB_HOST", value = aws_db_instance.this[0].address },
    { name = "DB_PORT", value = tostring(aws_db_instance.this[0].port) },
    { name = "DB_NAME", value = aws_db_instance.this[0].db_name },
    { name = "DB_USER", value = aws_db_instance.this[0].username },
    { name = "DB_SSLMODE", value = "require" },
  ] : []

  container_secrets = var.create_database ? [
    {
      name      = "DB_PASSWORD"
      valueFrom = "${aws_db_instance.this[0].master_user_secret[0].secret_arn}:password::"
    },
  ] : []

  container_environment = concat(local.base_environment, local.database_environment)
}

resource "aws_ecs_cluster" "this" {
  name = local.name

  setting {
    name  = "containerInsights"
    value = "enhanced"
  }
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE"]

  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

resource "aws_cloudwatch_log_group" "service" {
  name              = "/ecs/${local.name}/service"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.storage.arn
}

resource "aws_cloudwatch_log_group" "job" {
  name              = "/ecs/${local.name}/job"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.storage.arn
}

# --- security groups ------------------------------------------------------------

resource "aws_security_group" "alb" {
  name        = "${local.name}-alb"
  description = "Internal load balancer"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name}-alb" }
}

resource "aws_vpc_security_group_ingress_rule" "alb_in" {
  for_each = toset(length(var.allowed_client_cidrs) > 0 ? var.allowed_client_cidrs : [var.vpc_cidr])

  security_group_id = aws_security_group.alb.id
  description       = "Client traffic"
  cidr_ipv4         = each.value
  from_port         = var.certificate_arn != "" ? 443 : 80
  to_port           = var.certificate_arn != "" ? 443 : 80
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "alb_to_tasks" {
  security_group_id            = aws_security_group.alb.id
  description                  = "To the service tasks"
  referenced_security_group_id = aws_security_group.tasks.id
  from_port                    = 8080
  to_port                      = 8080
  ip_protocol                  = "tcp"
}

resource "aws_security_group" "tasks" {
  name        = "${local.name}-tasks"
  description = "Service and job tasks"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name}-tasks" }
}

resource "aws_vpc_security_group_ingress_rule" "tasks_from_alb" {
  security_group_id            = aws_security_group.tasks.id
  description                  = "From the internal load balancer"
  referenced_security_group_id = aws_security_group.alb.id
  from_port                    = 8080
  to_port                      = 8080
  ip_protocol                  = "tcp"
}

# Egress is HTTPS only. With NAT disabled this reaches VPC endpoints and nothing
# else; with NAT enabled it is still restricted to 443.
resource "aws_vpc_security_group_egress_rule" "tasks_https" {
  security_group_id = aws_security_group.tasks.id
  description       = "HTTPS to AWS service endpoints"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "tasks_db" {
  count = var.create_database ? 1 : 0

  security_group_id            = aws_security_group.tasks.id
  description                  = "PostgreSQL"
  referenced_security_group_id = aws_security_group.db[0].id
  from_port                    = 5432
  to_port                      = 5432
  ip_protocol                  = "tcp"
}

# --- load balancer ---------------------------------------------------------------

resource "aws_lb" "this" {
  name               = trimsuffix(substr("${local.name}-alb", 0, 32), "-")
  internal           = true
  load_balancer_type = "application"
  subnets            = aws_subnet.private[*].id
  security_groups    = [aws_security_group.alb.id]

  drop_invalid_header_fields = true
  enable_deletion_protection = var.environment == "prod"
  idle_timeout               = 300 # a full-population reconciliation is not fast

  dynamic "access_logs" {
    for_each = var.enable_alb_access_logs ? [1] : []
    content {
      bucket  = aws_s3_bucket.alb_logs[0].id
      prefix  = "alb"
      enabled = true
    }
  }

  depends_on = [aws_s3_bucket_policy.alb_logs]
}

resource "aws_lb_target_group" "this" {
  name        = trimsuffix(substr("${local.name}-tg", 0, 32), "-")
  port        = 8080
  protocol    = "HTTP"
  vpc_id      = aws_vpc.this.id
  target_type = "ip"

  deregistration_delay = 30

  health_check {
    path                = "/healthz"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "https" {
  count = var.certificate_arn != "" ? 1 : 0

  load_balancer_arn = aws_lb.this.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.this.arn
  }
}

resource "aws_lb_listener" "http" {
  count = var.certificate_arn == "" ? 1 : 0

  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.this.arn
  }
}

# --- task definitions --------------------------------------------------------------

resource "aws_ecs_task_definition" "service" {
  family                   = "${local.name}-service"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  container_definitions = jsonencode([
    {
      name      = local.container_name
      image     = local.image
      essential = true
      readonlyRootFilesystem = true
      user      = "10001"

      portMappings = [{
        containerPort = 8080
        protocol      = "tcp"
      }]

      environment = local.container_environment
      secrets     = local.container_secrets

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.service.name
          "awslogs-region"        = var.region
          "awslogs-stream-prefix" = "api"
        }
      }

      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request;urllib.request.urlopen('http://localhost:8080/healthz')\" || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 20
      }

      # uvicorn needs somewhere to write; the root filesystem is read only.
      mountPoints = [{
        sourceVolume  = "tmp"
        containerPath = "/tmp"
        readOnly      = false
      }]
    },
  ])

  volume {
    name = "tmp"
  }
}

resource "aws_ecs_task_definition" "job" {
  family                   = "${local.name}-job"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  container_definitions = jsonencode([
    {
      name                   = local.container_name
      image                  = local.image
      essential              = true
      readonlyRootFilesystem = true
      user                   = "10001"

      command = ["python", "-m", "zatca_assurance.jobs.cli", "--period", "month-to-date"]

      environment = local.container_environment
      secrets     = local.container_secrets

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.job.name
          "awslogs-region"        = var.region
          "awslogs-stream-prefix" = "reconciliation"
        }
      }

      mountPoints = [{
        sourceVolume  = "tmp"
        containerPath = "/tmp"
        readOnly      = false
      }]
    },
  ])

  volume {
    name = "tmp"
  }
}

# --- service --------------------------------------------------------------------

resource "aws_ecs_service" "this" {
  name            = "${local.name}-service"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.service.arn
  launch_type     = "FARGATE"

  # On the first apply the ECR repository has just been created and holds no
  # image, so there is nothing to run. Starting tasks against a tag that does
  # not exist produces a service that fails to pull, forever, quietly.
  desired_count = local.image_exists ? var.service_desired_count : 0

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = 60
  enable_execute_command             = false
  propagate_tags                     = "SERVICE"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.this.arn
    container_name   = local.container_name
    container_port   = 8080
  }

  lifecycle {
    ignore_changes = [desired_count] # autoscaling owns this after the first apply
  }

  depends_on = [
    aws_lb_listener.http,
    aws_lb_listener.https,
    aws_iam_role_policy.task,
  ]
}

resource "aws_appautoscaling_target" "service" {
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.this.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = local.image_exists ? var.service_desired_count : 0
  max_capacity       = max(var.service_desired_count * 4, 4)
}

resource "aws_appautoscaling_policy" "cpu" {
  name               = "${local.name}-cpu"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.service.service_namespace
  resource_id        = aws_appautoscaling_target.service.resource_id
  scalable_dimension = aws_appautoscaling_target.service.scalable_dimension

  target_tracking_scaling_policy_configuration {
    target_value       = 65
    scale_in_cooldown  = 300
    scale_out_cooldown = 60

    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}
