# The API, the worker and one-off database commands. All run the same image.

locals {
  api_port = 8000
  # Until the first image is pushed there is nothing to run.
  running = var.image_tag != null
  image   = "${aws_ecr_repository.backend.repository_url}:${coalesce(var.image_tag, "not-pushed-yet")}"

  connection_secrets = [
    { name = "DATABASE_URL", valueFrom = "${aws_secretsmanager_secret.connections.arn}:database_url::" },
    { name = "REDIS_URL", valueFrom = "${aws_secretsmanager_secret.connections.arn}:redis_url::" },
  ]
  api_secrets = [
    for name in ["jwt_secret", "jwt_previous_secret", "razorpay_key_id", "razorpay_key_secret", "razorpay_webhook_secret"] :
    { name = upper(name), valueFrom = "${aws_secretsmanager_secret.api.arn}:${name}::" }
  ]

  # The same limits as in docker-compose.runtime.yml. The image itself does not run as root.
  container = {
    image                  = local.image
    essential              = true
    readonlyRootFilesystem = true
    stopTimeout            = 30
    linuxParameters = {
      capabilities = { drop = ["ALL"] }
      tmpfs        = [{ containerPath = "/tmp", size = 64 }]
    }
  }
  logging = {
    for name in ["api", "worker", "scheduler", "commands"] : name => {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = var.region
        awslogs-stream-prefix = name
      }
    }
  }
}

resource "aws_ecr_repository" "backend" {
  name = "${var.name}-backend"
  # A tag always means the same image.
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep enough images to go back to an earlier version"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 20 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/${var.name}/app"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_cluster" "main" {
  name = var.name

  # Extra metrics that cost money. The free ones are enough for the alarms.
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.name}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_size.cpu
  memory                   = var.api_size.memory
  execution_role_arn       = aws_iam_role.start_task["api"].arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([merge(local.container, {
    name         = "api"
    portMappings = [{ containerPort = local.api_port, protocol = "tcp" }]
    environment  = [{ name = "CLIENT_ADDRESS_HEADER", value = "CloudFront-Viewer-Address" }]
    secrets      = concat(local.connection_secrets, local.api_secrets)
    healthCheck = {
      command     = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${local.api_port}/api/v1/health', timeout=3)"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 30
    }
    logConfiguration = local.logging.api
  })])
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${var.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.worker_size.cpu
  memory                   = var.worker_size.memory
  execution_role_arn       = aws_iam_role.start_task["worker"].arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([
    merge(local.container, {
      name             = "worker"
      command          = ["celery", "--quiet", "-A", "app.worker", "worker", "--concurrency", "2", "--without-gossip", "--without-mingle"]
      secrets          = local.connection_secrets
      logConfiguration = local.logging.worker
    }),
    # Shares the worker's task, which is cheaper than a task of its own. If one of the two stops,
    # ECS replaces both.
    merge(local.container, {
      name             = "scheduler"
      command          = ["celery", "--quiet", "-A", "app.worker", "beat", "--schedule", "/tmp/celerybeat-schedule", "--pidfile="]
      secrets          = local.connection_secrets
      logConfiguration = local.logging.scheduler
    }),
  ])
}

# Run by hand or by a deployment, never by a service. Runs the migrations unless told otherwise,
# for example `python -m app.cli set-role person@example.com owner`.
resource "aws_ecs_task_definition" "commands" {
  family                   = "${var.name}-commands"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.start_task["worker"].arn
  task_role_arn            = aws_iam_role.task.arn

  container_definitions = jsonencode([merge(local.container, {
    name             = "commands"
    command          = ["alembic", "upgrade", "head"]
    secrets          = local.connection_secrets
    logConfiguration = local.logging.commands
  })])
}

resource "aws_ecs_service" "api" {
  name            = "api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  launch_type     = "FARGATE"
  desired_count   = local.running ? var.api_tasks : 0

  # New tasks must be healthy before old ones stop.
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = 60

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = [for subnet in aws_subnet.app : subnet.id]
    security_groups  = [aws_security_group.this["api"].id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = local.api_port
  }

  depends_on = [aws_lb_listener_rule.from_cloudfront, aws_iam_role_policy.start_task]
}

resource "aws_ecs_service" "worker" {
  name            = "worker"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.worker.arn
  launch_type     = "FARGATE"
  # Keep this at one, because the task contains the only scheduler. For more workers, move the
  # scheduler to a service of its own first.
  desired_count = local.running ? 1 : 0

  # Stop the old task first, so that there are never two schedulers. Work waits in Redis.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = [for subnet in aws_subnet.app : subnet.id]
    security_groups  = [aws_security_group.this["worker"].id]
    assign_public_ip = false
  }

  depends_on = [aws_iam_role_policy.start_task]
}
