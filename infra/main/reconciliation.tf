# ---------------------------------------------------------------------------
# Daily reconciliation without a server of its own:
#   EventBridge Scheduler (when) -> Lambda (the work) -> S3 (the report)
# The function runs in the app subnet so it can reach the database, from the same
# image as the API. What costs nothing stays between sessions; the function, its
# schedule and its alarms exist only while there is a database (run_servers).
# ---------------------------------------------------------------------------

locals {
  reconciliation_name = "credo-reconciliation"
  reconciliation_arn  = "arn:aws:lambda:${var.region}:${local.account_id}:function:credo-reconciliation"
}

# --- Reports ----------------------------------------------------------------

resource "aws_s3_bucket" "reports" {
  bucket = "credo-reports-${local.account_id}"
}

resource "aws_s3_bucket_public_access_block" "reports" {
  bucket                  = aws_s3_bucket.reports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# A rerun of a day writes the same key; the earlier report is kept as a version.
resource "aws_s3_bucket_versioning" "reports" {
  bucket = aws_s3_bucket.reports.id

  versioning_configuration {
    status = "Enabled"
  }
}

data "aws_iam_policy_document" "reports_tls_only" {
  statement {
    sid       = "TlsOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.reports.arn, "${aws_s3_bucket.reports.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "reports" {
  bucket     = aws_s3_bucket.reports.id
  policy     = data.aws_iam_policy_document.reports_tls_only.json
  depends_on = [aws_s3_bucket_public_access_block.reports]
}

# --- Network: nothing in; out to Stripe and AWS, and to the database ---------

resource "aws_security_group" "reconciliation" {
  name        = "credo-reconciliation"
  description = "Reconciliation function: HTTPS and Postgres out, nothing in"
  vpc_id      = aws_vpc.credo.id
  tags        = { Name = "credo-reconciliation" }
}

resource "aws_vpc_security_group_egress_rule" "reconciliation_https" {
  security_group_id = aws_security_group.reconciliation.id
  description       = "HTTPS out"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "reconciliation_to_db" {
  security_group_id            = aws_security_group.reconciliation.id
  description                  = "Postgres"
  referenced_security_group_id = aws_security_group.db.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "db_from_reconciliation" {
  security_group_id            = aws_security_group.db.id
  description                  = "Postgres from the reconciliation function"
  referenced_security_group_id = aws_security_group.reconciliation.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

# --- What the function and the schedule may do ------------------------------

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "reconciliation" {
  name               = local.reconciliation_name
  description        = "Credo reconciliation: read two secrets, write reports"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

# Logs, and the network interface a function needs inside a VPC.
resource "aws_iam_role_policy_attachment" "reconciliation_vpc" {
  role       = aws_iam_role.reconciliation.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

data "aws_iam_policy_document" "reconciliation" {
  statement {
    sid       = "ReadStripeKey"
    actions   = ["ssm:GetParameter"]
    resources = ["${local.parameter_arn}/credo/stripe_secret_key"]
  }

  statement {
    sid       = "ReadRdsManagedPassword"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["arn:aws:secretsmanager:${var.region}:${local.account_id}:secret:rds!db-*"]
  }

  statement {
    sid       = "WriteReports"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.reports.arn}/reports/*"]
  }
}

resource "aws_iam_role_policy" "reconciliation" {
  name   = "credo-reconciliation"
  role   = aws_iam_role.reconciliation.id
  policy = data.aws_iam_policy_document.reconciliation.json
}

data "aws_iam_policy_document" "scheduler_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "credo-scheduler"
  description        = "EventBridge Scheduler: start the reconciliation function"
  assume_role_policy = data.aws_iam_policy_document.scheduler_trust.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [local.reconciliation_arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "invoke-reconciliation"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

# Lambda pulls the image itself, so the repository has to let it.
data "aws_iam_policy_document" "lambda_pull" {
  statement {
    sid     = "ReconciliationPullsImage"
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:sourceArn"
      values   = [local.reconciliation_arn]
    }
  }
}

resource "aws_ecr_repository_policy" "credo" {
  repository = aws_ecr_repository.credo.name
  policy     = data.aws_iam_policy_document.lambda_pull.json
}

# The deploy pipeline may move this one function to a new image, and nothing more.
data "aws_iam_policy_document" "github_deploy_reconciliation" {
  statement {
    actions = [
      "lambda:GetFunction",
      "lambda:GetFunctionConfiguration",
      "lambda:UpdateFunctionCode",
    ]
    resources = [local.reconciliation_arn]
  }
}

resource "aws_iam_role_policy" "github_deploy_reconciliation" {
  name   = "deploy-reconciliation"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy_reconciliation.json
}

# --- The function and when it runs ------------------------------------------

resource "aws_cloudwatch_log_group" "reconciliation" {
  name              = "/credo/reconciliation"
  retention_in_days = 7
}

resource "aws_lambda_function" "reconciliation" {
  count = var.run_servers ? 1 : 0

  function_name = local.reconciliation_name
  description   = "Compares the ledger with Stripe and files a report"
  role          = aws_iam_role.reconciliation.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.credo.repository_url}:${var.image_tag}"
  architectures = ["x86_64"]
  timeout       = 900 # the most Lambda allows; an alarm warns at 10 minutes
  memory_size   = 512

  image_config {
    entry_point       = ["/opt/venv/bin/python", "-m", "awslambdaric"]
    command           = ["app.reconciliation.lambda_handler.handler"]
    working_directory = "/app"
  }

  vpc_config {
    subnet_ids         = [aws_subnet.this["app"].id]
    security_group_ids = [aws_security_group.reconciliation.id]
  }

  # Where things are, never what the secrets are: the function reads those itself.
  environment {
    variables = {
      DB_HOST              = aws_db_instance.credo[0].address
      DB_NAME              = aws_db_instance.credo[0].db_name
      DB_SECRET_ARN        = aws_db_instance.credo[0].master_user_secret[0].secret_arn
      STRIPE_KEY_PARAMETER = "/credo/stripe_secret_key"
      REPORTS_BUCKET       = aws_s3_bucket.reports.bucket
      APP_ENV              = "production"
    }
  }

  logging_config {
    log_format = "Text" # the app writes its own JSON lines
    log_group  = aws_cloudwatch_log_group.reconciliation.name
  }

  depends_on = [
    aws_ecr_repository_policy.credo,
    aws_iam_role_policy.reconciliation,
    aws_iam_role_policy_attachment.reconciliation_vpc,
    aws_route.private_internet,
    aws_route_table_association.this,
  ]
}

# A run that ends in an error is tried twice more.
resource "aws_lambda_function_event_invoke_config" "reconciliation" {
  count = var.run_servers ? 1 : 0

  function_name          = aws_lambda_function.reconciliation[0].function_name
  maximum_retry_attempts = 2
}

resource "aws_scheduler_schedule" "reconciliation" {
  count = var.run_servers ? 1 : 0

  name                         = local.reconciliation_name
  description                  = "Daily check of the ledger against Stripe"
  schedule_expression          = var.reconciliation_schedule
  schedule_expression_timezone = "UTC"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.reconciliation[0].arn
    role_arn = aws_iam_role.scheduler.arn
    # Written out by hand: jsonencode would escape < and >, and the scheduler would
    # not recognise the keyword it replaces with the time the run was due.
    input = "{\"scheduled_time\": \"<aws.scheduler.scheduled-time>\"}"

    retry_policy {
      maximum_retry_attempts       = 3
      maximum_event_age_in_seconds = 3600
    }
  }
}

# --- Somebody has to hear about it ------------------------------------------

# Kept between sessions, so the address is confirmed once.
resource "aws_sns_topic" "alerts" {
  name = "credo-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.budget_alert_email
}

locals {
  reconciliation_alarms = {
    failed = {
      description = "A reconciliation run ended in an error"
      metric      = "Errors"
      statistic   = "Sum"
      period      = 300
      comparison  = "GreaterThanOrEqualToThreshold"
      threshold   = 1
      missing     = "notBreaching"
    }
    slow = {
      description = "A run took over 10 minutes; Lambda stops at 15, so split the work"
      metric      = "Duration"
      statistic   = "Maximum"
      period      = 300
      comparison  = "GreaterThanThreshold"
      threshold   = 600000 # milliseconds
      missing     = "notBreaching"
    }
    # A job that never starts reports no error, so silence needs its own alarm.
    silent = {
      description = "No reconciliation run in the last 24 hours"
      metric      = "Invocations"
      statistic   = "Sum"
      period      = 86400
      comparison  = "LessThanThreshold"
      threshold   = 1
      missing     = "breaching"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "reconciliation" {
  for_each = { for name, alarm in local.reconciliation_alarms : name => alarm if var.run_servers }

  alarm_name          = "credo-reconciliation-${each.key}"
  alarm_description   = each.value.description
  namespace           = "AWS/Lambda"
  metric_name         = each.value.metric
  dimensions          = { FunctionName = local.reconciliation_name }
  statistic           = each.value.statistic
  period              = each.value.period
  evaluation_periods  = 1
  comparison_operator = each.value.comparison
  threshold           = each.value.threshold
  treat_missing_data  = each.value.missing
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

output "reports_bucket" {
  description = "Where the daily reports are filed."
  value       = aws_s3_bucket.reports.bucket
}
