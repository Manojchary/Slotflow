# Who may talk to whom. Everything not listed here is refused.
#   CloudFront -> load balancer -> API -> database, Redis, internet (443)
#                                  worker -> database, Redis, internet (443)

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "this" {
  for_each = {
    alb    = "Load balancer, only for CloudFront"
    api    = "API tasks"
    worker = "Worker and scheduler, nothing connects to them"
    db     = "PostgreSQL"
    redis  = "Redis"
  }
  name        = "${var.name}-${each.key}"
  description = each.value
  vpc_id      = aws_vpc.main.id
  tags        = { Name = "${var.name}-${each.key}" }
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront" {
  security_group_id = aws_security_group.this["alb"].id
  description       = "CloudFront"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = local.origin_port
  to_port           = local.origin_port
}

locals {
  internal_traffic = {
    alb_to_api      = { from = "alb", to = "api", port = local.api_port }
    api_to_db       = { from = "api", to = "db", port = 5432 }
    api_to_redis    = { from = "api", to = "redis", port = 6379 }
    worker_to_db    = { from = "worker", to = "db", port = 5432 }
    worker_to_redis = { from = "worker", to = "redis", port = 6379 }
  }
}

resource "aws_vpc_security_group_egress_rule" "internal" {
  for_each                     = local.internal_traffic
  security_group_id            = aws_security_group.this[each.value.from].id
  referenced_security_group_id = aws_security_group.this[each.value.to].id
  description                  = "To ${each.value.to}"
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

resource "aws_vpc_security_group_ingress_rule" "internal" {
  for_each                     = local.internal_traffic
  security_group_id            = aws_security_group.this[each.value.to].id
  referenced_security_group_id = aws_security_group.this[each.value.from].id
  description                  = "From ${each.value.from}"
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
}

# Razorpay, and the AWS services that start a task: images, secrets and logs.
resource "aws_vpc_security_group_egress_rule" "https" {
  for_each          = toset(["api", "worker"])
  security_group_id = aws_security_group.this[each.key].id
  description       = "HTTPS to the internet"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
