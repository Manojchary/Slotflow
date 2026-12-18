resource "aws_sns_topic" "alarms" {
  name = "${var.name}-alarms"
}

resource "aws_sns_topic_subscription" "alarm_email" {
  count     = var.alarm_email == null ? 0 : 1
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# Numbers taken from the app's JSON logs.
locals {
  log_metrics = {
    errors = "{ $.level = \"ERROR\" || $.level = \"CRITICAL\" }"
    # Shows that the scheduler, Redis, the worker and the database all work.
    finished_sweeps = "{ $.message = \"Task slotflow.sweep_overdue_holds*succeeded*\" }"
    # Razorpay turns a webhook off after 24 hours of failures.
    failed_webhooks = "{ $.route = \"/api/v1/payments/webhooks/razorpay\" && $.status >= 400 }"
  }
}

resource "aws_cloudwatch_log_metric_filter" "this" {
  for_each       = local.log_metrics
  name           = "${var.name}-${each.key}"
  log_group_name = aws_cloudwatch_log_group.app.name
  pattern        = each.value

  metric_transformation {
    namespace = var.name
    name      = each.key
    value     = "1"
  }
}

locals {
  load_balancer = { LoadBalancer = aws_lb.main.arn_suffix }
  api_service   = { ClusterName = aws_ecs_cluster.main.name, ServiceName = aws_ecs_service.api.name }
  worker        = { ClusterName = aws_ecs_cluster.main.name, ServiceName = aws_ecs_service.worker.name }
  database      = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  redis         = { CacheClusterId = "${aws_elasticache_replication_group.main.id}-001" }

  # `above` or `below` is the limit. `periods` is how often in a row it must be crossed.
  alarms = {
    api-errors = {
      about      = "The API answered 5 or more requests with a server error in 5 minutes"
      space      = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", statistic = "Sum"
      dimensions = local.load_balancer, above = 4, seconds = 300, periods = 1
    }
    api-unreachable = {
      about      = "The load balancer itself answered with a server error, usually because no API task works"
      space      = "AWS/ApplicationELB", metric = "HTTPCode_ELB_5XX_Count", statistic = "Sum"
      dimensions = local.load_balancer, above = 4, seconds = 300, periods = 1
    }
    api-unhealthy = {
      about      = "An API task fails its health check"
      space      = "AWS/ApplicationELB", metric = "UnHealthyHostCount", statistic = "Maximum"
      dimensions = merge(local.load_balancer, { TargetGroup = aws_lb_target_group.api.arn_suffix })
      above      = 0, seconds = 60, periods = 5
    }
    api-slow = {
      about      = "5% of the requests take longer than 1 second"
      space      = "AWS/ApplicationELB", metric = "TargetResponseTime", statistic = "p95"
      dimensions = local.load_balancer, above = 1, seconds = 300, periods = 3
    }
    api-cpu = {
      about      = "The API needs more CPU or another task"
      space      = "AWS/ECS", metric = "CPUUtilization", statistic = "Average"
      dimensions = local.api_service, above = 80, seconds = 300, periods = 3
    }
    worker-memory = {
      about      = "The worker is close to its memory limit"
      space      = "AWS/ECS", metric = "MemoryUtilization", statistic = "Maximum"
      dimensions = local.worker, above = 85, seconds = 300, periods = 3
    }
    background-work-stopped = {
      about      = "No cleanup of overdue holds finished for 10 minutes. Bookings stay correct."
      space      = var.name, metric = "finished_sweeps", statistic = "Sum"
      dimensions = {}, below = 1, seconds = 300, periods = 2, missing = "breaching"
    }
    logged-errors = {
      about      = "The app logged an error"
      space      = var.name, metric = "errors", statistic = "Sum"
      dimensions = {}, above = 0, seconds = 300, periods = 1
    }
    failed-webhooks = {
      about      = "Payment messages from Razorpay are refused or fail"
      space      = var.name, metric = "failed_webhooks", statistic = "Sum"
      dimensions = {}, above = 2, seconds = 900, periods = 1
    }
    database-cpu = {
      about      = "The database is busy for 15 minutes"
      space      = "AWS/RDS", metric = "CPUUtilization", statistic = "Average"
      dimensions = local.database, above = 80, seconds = 300, periods = 3
    }
    database-space = {
      about      = "Less than 2 GB of database storage is free"
      space      = "AWS/RDS", metric = "FreeStorageSpace", statistic = "Minimum"
      dimensions = local.database, below = 2 * 1024 * 1024 * 1024, seconds = 300, periods = 1
    }
    database-connections = {
      about      = "Many connections. The smallest database accepts roughly 100."
      space      = "AWS/RDS", metric = "DatabaseConnections", statistic = "Maximum"
      dimensions = local.database, above = 70, seconds = 300, periods = 2
    }
    redis-memory = {
      about      = "Redis is nearly full"
      space      = "AWS/ElastiCache", metric = "DatabaseMemoryUsagePercentage", statistic = "Maximum"
      dimensions = local.redis, above = 80, seconds = 300, periods = 3
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each          = local.alarms
  alarm_name        = "${var.name}-${each.key}"
  alarm_description = each.value.about

  namespace          = each.value.space
  metric_name        = each.value.metric
  dimensions         = each.value.dimensions
  statistic          = startswith(each.value.statistic, "p") ? null : each.value.statistic
  extended_statistic = startswith(each.value.statistic, "p") ? each.value.statistic : null

  comparison_operator = can(each.value.above) ? "GreaterThanThreshold" : "LessThanThreshold"
  threshold           = try(each.value.above, each.value.below)
  period              = each.value.seconds
  evaluation_periods  = each.value.periods
  treat_missing_data  = try(each.value.missing, "notBreaching")

  # Nothing runs before the first image is there.
  actions_enabled = local.running
  alarm_actions   = [aws_sns_topic.alarms.arn]
  ok_actions      = [aws_sns_topic.alarms.arn]
}
