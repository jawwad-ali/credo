data "aws_caller_identity" "current" {}

locals {
  account_id       = data.aws_caller_identity.current.account_id
  github_oidc_host = "token.actions.githubusercontent.com"
}

# ---------------------------------------------------------------------------
# Container registry
# ---------------------------------------------------------------------------

# One repository per tier, so each server can be limited to its own image.
resource "aws_ecr_repository" "credo" {
  name                 = "credo"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "credo" {
  repository = aws_ecr_repository.credo.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Remove untagged images after 1 day (build leftovers)"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 1
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep only the 10 most recent tagged images"
        selection = {
          tagStatus      = "tagged"
          tagPatternList = ["*"]
          countType      = "imageCountMoreThan"
          countNumber    = 10
        }
        action = { type = "expire" }
      },
    ]
  })
}

resource "aws_ecr_repository" "web" {
  name                 = "credo-web"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "web" {
  repository = aws_ecr_repository.web.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Remove untagged images after 1 day (build leftovers)"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 1
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep only the 10 most recent tagged images"
        selection = {
          tagStatus      = "tagged"
          tagPatternList = ["*"]
          countType      = "imageCountMoreThan"
          countNumber    = 10
        }
        action = { type = "expire" }
      },
    ]
  })
}

# ---------------------------------------------------------------------------
# GitHub Actions access (OIDC: no permanent AWS keys in GitHub)
# ---------------------------------------------------------------------------

resource "aws_iam_openid_connect_provider" "github" {
  url             = "https://${local.github_oidc_host}"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${local.github_oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "${local.github_oidc_host}:sub"
      values   = [var.github_repo_sub]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name               = "credo-github-deploy"
  description        = "GitHub Actions on jawwad-ali/credo main: push images, deploy them"
  assume_role_policy = data.aws_iam_policy_document.github_trust.json
}

data "aws_iam_policy_document" "github_ecr_push" {
  statement {
    sid       = "EcrLogin"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "EcrPushBothImages"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
    ]
    resources = [aws_ecr_repository.credo.arn, aws_ecr_repository.web.arn]
  }
}

resource "aws_iam_role_policy" "github_ecr_push" {
  name   = "ecr-push-credo"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_ecr_push.json
}

# The only thing GitHub may run on a server: "deploy this commit". Not the
# general AWS-RunShellScript document, so it cannot send arbitrary commands.
resource "aws_ssm_document" "deploy" {
  name            = "credo-deploy"
  document_type   = "Command"
  document_format = "JSON"

  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Deploy one Credo image on a Credo server."
    parameters = {
      tag = {
        type        = "String"
        description = "Git commit SHA of the image."
        # Only a commit SHA gets through, so the value cannot smuggle in a command.
        allowedPattern = "^[0-9a-f]{40}$"
      }
    }
    mainSteps = [{
      action = "aws:runShellScript"
      name   = "deploy"
      inputs = {
        timeoutSeconds = "1800"
        runCommand = [
          # A server that has just started may still be running its boot script.
          "cloud-init status --wait >/dev/null 2>&1 || true",
          "/usr/local/bin/credo-deploy {{ tag }} 2>&1",
        ]
      }
    }]
  })
}

data "aws_iam_policy_document" "github_deploy_to_server" {
  statement {
    sid       = "FindTheServers"
    effect    = "Allow"
    actions   = ["ec2:DescribeInstances"] # AWS cannot narrow this to one instance
    resources = ["*"]
  }

  # SendCommand is checked twice: against the document and against the server.
  statement {
    sid       = "SendOnlyTheDeployDocument"
    effect    = "Allow"
    actions   = ["ssm:SendCommand"]
    resources = [aws_ssm_document.deploy.arn]
  }

  statement {
    sid       = "OnlyToTheCredoServers"
    effect    = "Allow"
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ec2:${var.region}:${local.account_id}:instance/*"]

    condition {
      test     = "StringEquals"
      variable = "ssm:resourceTag/Name"
      values   = ["credo-app", "credo-web"]
    }
  }

  statement {
    sid       = "ReadTheResult"
    effect    = "Allow"
    actions   = ["ssm:GetCommandInvocation"] # has no resource-level permissions
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_deploy_to_server" {
  name   = "deploy-to-server"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy_to_server.json
}

# ---------------------------------------------------------------------------
# What each server may do. One role per tier: the dashboard server cannot read the
# Stripe key or the database password, and the API server cannot read the dashboard's.
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "ec2_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

locals {
  parameter_arn = "arn:aws:ssm:${var.region}:${local.account_id}:parameter"

  # The only SSM parameters each server reads (see server/credo-deploy.sh).
  app_parameters = [
    for name in ["stripe_secret_key", "stripe_webhook_secret", "api_key_hash"] :
    "${local.parameter_arn}/credo/${name}"
  ]
  web_parameters = [
    for name in ["api_key", "dashboard_password_hash", "session_password", "stripe_publishable_key"] :
    "${local.parameter_arn}/credo/web/${name}"
  ]

  parameter_actions = [
    "ssm:GetParameter",
    "ssm:GetParameters",
    "ssm:GetParametersByPath",
    "ssm:GetParameterHistory",
  ]
}

data "aws_iam_policy_document" "ec2_common" {
  for_each = {
    app = { repository = aws_ecr_repository.credo.arn, log_group = "/credo/app", parameters = local.app_parameters }
    web = { repository = aws_ecr_repository.web.arn, log_group = "/credo/web", parameters = local.web_parameters }
  }

  statement {
    sid       = "EcrLogin"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "PullOwnImage"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = [each.value.repository]
  }

  statement {
    sid       = "ReadOwnSecrets"
    effect    = "Allow"
    actions   = local.parameter_actions
    resources = each.value.parameters
  }

  # AWS's own SSM policy (attached below for Session Manager) allows reading EVERY
  # parameter. A deny wins over any allow, so this is what keeps the tiers apart.
  statement {
    sid           = "ReadNoOtherSecrets"
    effect        = "Deny"
    actions       = local.parameter_actions
    not_resources = each.value.parameters
  }

  statement {
    sid    = "WriteOwnLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams",
    ]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:${each.value.log_group}:*"]
  }
}

# The database password: RDS creates and rotates it in Secrets Manager, in a secret
# whose name starts with "rds!db-". Read only, only those secrets, only the API server.
data "aws_iam_policy_document" "ec2_app" {
  source_policy_documents = [data.aws_iam_policy_document.ec2_common["app"].json]

  statement {
    sid       = "ReadRdsManagedPassword"
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["arn:aws:secretsmanager:${var.region}:${local.account_id}:secret:rds!db-*"]
  }
}

resource "aws_iam_role" "ec2_app" {
  name               = "credo-ec2-app"
  description        = "Credo API server: pull its image, read its secrets, write logs"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

resource "aws_iam_role_policy" "ec2_server" {
  name   = "credo-server"
  role   = aws_iam_role.ec2_app.id
  policy = data.aws_iam_policy_document.ec2_app.json
}

resource "aws_iam_role_policy_attachment" "ec2_ssm" {
  role       = aws_iam_role.ec2_app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "ec2_app" {
  name = "credo-ec2-app"
  role = aws_iam_role.ec2_app.name
}

resource "aws_iam_role" "ec2_web" {
  name               = "credo-ec2-web"
  description        = "Credo dashboard server: pull its image, read its secrets, write logs"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

resource "aws_iam_role_policy" "ec2_web" {
  name   = "credo-server"
  role   = aws_iam_role.ec2_web.id
  policy = data.aws_iam_policy_document.ec2_common["web"].json
}

resource "aws_iam_role_policy_attachment" "ec2_web_ssm" {
  role       = aws_iam_role.ec2_web.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "ec2_web" {
  name = "credo-ec2-web"
  role = aws_iam_role.ec2_web.name
}

# ---------------------------------------------------------------------------
# Cost guard: $5 per month, email at 80% and 100%
# ---------------------------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  name         = "credo-monthly-5usd"
  budget_type  = "COST"
  limit_amount = "5"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert_email]
  }
}
