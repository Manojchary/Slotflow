# The public entry to the API. Only this site's CloudFront distribution gets an answer.

locals {
  has_domain  = var.domain_name != null
  origin_port = local.has_domain ? 443 : 80
  origin_host = local.has_domain ? "origin.${var.domain_name}" : aws_lb.main.dns_name
}

resource "aws_lb" "main" {
  name                       = var.name
  load_balancer_type         = "application"
  internal                   = false
  subnets                    = [for subnet in aws_subnet.public : subnet.id]
  security_groups            = [aws_security_group.this["alb"].id]
  drop_invalid_header_fields = true
  enable_deletion_protection = var.deletion_protection
}

resource "aws_lb_target_group" "api" {
  name        = "${var.name}-api"
  vpc_id      = aws_vpc.main.id
  target_type = "ip"
  protocol    = "HTTP"
  port        = local.api_port
  # The API gives running requests 20 seconds when it stops.
  deregistration_delay = 30

  health_check {
    # Not /health/ready: restarting the API does not help when the database is down.
    path                = "/api/v1/health"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "main" {
  load_balancer_arn = aws_lb.main.arn
  port              = local.origin_port
  protocol          = local.has_domain ? "HTTPS" : "HTTP"
  ssl_policy        = local.has_domain ? "ELBSecurityPolicy-TLS13-1-2-2021-06" : null
  certificate_arn   = local.has_domain ? aws_acm_certificate_validation.origin[0].certificate_arn : null

  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      status_code  = "403"
    }
  }
}

# The security group lets in all of CloudFront, also other people's distributions. Only ours
# knows this value. It is stored in the Terraform state.
resource "random_password" "origin_key" {
  length  = 40
  special = false
}

resource "aws_lb_listener_rule" "from_cloudfront" {
  listener_arn = aws_lb_listener.main.arn
  priority     = 1

  condition {
    http_header {
      http_header_name = "X-Origin-Key"
      values           = [random_password.origin_key.result]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}
