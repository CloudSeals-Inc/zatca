# The daily reconciliation.
#
# EventBridge Scheduler invokes the job function directly. It does not call the
# API over HTTP: a long reconciliation run is a batch job, not a request, and
# routing it through the public Function URL would make the schedule depend on an
# endpoint that exists for humans.
#
# Failures go to a dead letter queue rather than disappearing. A reconciliation
# that silently did not run is worse than one that failed loudly -- which is why
# job_handler raises on an exit code of 2 instead of returning quietly.

resource "aws_sqs_queue" "scheduler_dlq" {
  name                              = "${local.name}-scheduler-dlq"
  message_retention_seconds         = 1209600 # 14 days
  kms_master_key_id                 = aws_kms_key.storage.arn
  kms_data_key_reuse_period_seconds = 300
}

resource "aws_sqs_queue_policy" "scheduler_dlq" {
  queue_url = aws_sqs_queue.scheduler_dlq.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = aws_iam_role.scheduler.arn }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.scheduler_dlq.arn
    }]
  })
}

# The schedule gained a count when it stopped being unconditional, which changes
# its address in state. Without this, migrating from the ECS variant destroys and
# recreates it for no reason. A no-op on a fresh deployment.
moved {
  from = aws_scheduler_schedule.daily
  to   = aws_scheduler_schedule.daily[0]
}

resource "aws_scheduler_schedule" "daily" {
  count = local.image_exists ? 1 : 0

  name        = "${local.name}-daily-reconciliation"
  description = "Daily three-way reconciliation, after the overnight audit"
  state       = var.schedule_enabled ? "ENABLED" : "DISABLED"

  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = var.schedule_timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.job[0].arn
    role_arn = aws_iam_role.scheduler.arn

    # The payload job_handler parses. Changing the period here does not require a
    # rebuild -- the same function serves a backfill invoked by hand with
    # {"start": "...", "end": "..."}.
    input = jsonencode({
      period = var.schedule_period
    })

    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 3600
    }

    dead_letter_config {
      arn = aws_sqs_queue.scheduler_dlq.arn
    }
  }
}

# --- alarms ---------------------------------------------------------------------

resource "aws_sns_topic" "alerts" {
  name              = "${local.name}-alerts"
  kms_master_key_id = aws_kms_key.storage.arn
}

resource "aws_cloudwatch_metric_alarm" "scheduler_failures" {
  alarm_name          = "${local.name}-reconciliation-not-started"
  alarm_description   = "The daily reconciliation could not be started and went to the dead letter queue."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.scheduler_dlq.name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# The scheduler DLQ catches invocations that never started. This catches the
# other failure: the function started and raised. Scheduler's own retries mean a
# transient error resolves itself, so a single datapoint is deliberately not
# enough to alarm.
resource "aws_cloudwatch_metric_alarm" "job_errors" {
  count = local.image_exists ? 1 : 0

  alarm_name          = "${local.name}-reconciliation-failed"
  alarm_description   = "The reconciliation function raised. Exit code 2: the run could not complete."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 2
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.job[0].function_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}

# Replaces the ALB HealthyHostCount alarm. There is no target group to be
# unhealthy any more; the equivalent signal is the function erroring on requests.
resource "aws_cloudwatch_metric_alarm" "api_errors" {
  count = local.image_exists ? 1 : 0

  alarm_name          = "${local.name}-api-erroring"
  alarm_description   = "The assurance API is returning errors."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 2
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.api[0].function_name
  }

  alarm_actions = [aws_sns_topic.alerts.arn]
}
