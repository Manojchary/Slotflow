# Two kinds of roles. ECS itself uses a "start" role to fetch the image and secrets and to write
# logs. The program inside the container has the "task" role, which may do nothing, because
# SlotFlow never calls AWS.

data "aws_iam_policy_document" "ecs_may_use" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
  }
}

resource "aws_iam_role" "task" {
  name               = "${var.name}-task"
  description        = "The running containers. Has no permissions on purpose."
  assume_role_policy = data.aws_iam_policy_document.ecs_may_use.json
}

locals {
  # The worker cannot read the login signing key or the Razorpay keys.
  readable_secrets = {
    api    = [aws_secretsmanager_secret.connections.arn, aws_secretsmanager_secret.api.arn]
    worker = [aws_secretsmanager_secret.connections.arn]
  }
}

resource "aws_iam_role" "start_task" {
  for_each           = local.readable_secrets
  name               = "${var.name}-start-${each.key}"
  description        = "Lets ECS start ${each.key} containers"
  assume_role_policy = data.aws_iam_policy_document.ecs_may_use.json
}

data "aws_iam_policy_document" "start_task" {
  for_each = local.readable_secrets

  statement {
    sid       = "Secrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = each.value
  }

  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.app.arn}:*"]
  }

  statement {
    sid       = "Image"
    actions   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [aws_ecr_repository.backend.arn]
  }

  statement {
    sid = "ImageLogin"
    # AWS offers this action only for everything.
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "start_task" {
  for_each = local.readable_secrets
  name     = "start-task"
  role     = aws_iam_role.start_task[each.key].id
  policy   = data.aws_iam_policy_document.start_task[each.key].json
}
