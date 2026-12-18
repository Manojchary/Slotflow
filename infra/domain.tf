# Only with a domain of your own. The zone must already exist in Route 53.

# CloudFront checks this certificate when it connects to the load balancer.
resource "aws_acm_certificate" "origin" {
  count                     = local.has_domain ? 1 : 0
  domain_name               = var.domain_name
  subject_alternative_names = ["origin.${var.domain_name}"]
  validation_method         = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

# Browsers see this one.
resource "aws_acm_certificate" "website" {
  count             = local.has_domain ? 1 : 0
  provider          = aws.us_east_1
  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

# Both certificates ask for the same record for the main name, because they are in one account.
resource "aws_route53_record" "certificate" {
  for_each = local.has_domain ? toset([var.domain_name, "origin.${var.domain_name}"]) : toset([])
  zone_id  = var.hosted_zone_id
  name = one([
    for option in aws_acm_certificate.origin[0].domain_validation_options : option.resource_record_name
    if option.domain_name == each.key
  ])
  type = "CNAME"
  ttl  = 300
  records = [one([
    for option in aws_acm_certificate.origin[0].domain_validation_options : option.resource_record_value
    if option.domain_name == each.key
  ])]
}

resource "aws_acm_certificate_validation" "origin" {
  count           = local.has_domain ? 1 : 0
  certificate_arn = aws_acm_certificate.origin[0].arn
  depends_on      = [aws_route53_record.certificate]
}

resource "aws_acm_certificate_validation" "website" {
  count           = local.has_domain ? 1 : 0
  provider        = aws.us_east_1
  certificate_arn = aws_acm_certificate.website[0].arn
  depends_on      = [aws_route53_record.certificate]
}

resource "aws_route53_record" "website" {
  for_each = local.has_domain ? toset(["A", "AAAA"]) : toset([])
  zone_id  = var.hosted_zone_id
  name     = var.domain_name
  type     = each.key

  alias {
    name                   = aws_cloudfront_distribution.main.domain_name
    zone_id                = aws_cloudfront_distribution.main.hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "origin" {
  count   = local.has_domain ? 1 : 0
  zone_id = var.hosted_zone_id
  name    = "origin.${var.domain_name}"
  type    = "A"

  alias {
    name                   = aws_lb.main.dns_name
    zone_id                = aws_lb.main.zone_id
    evaluate_target_health = false
  }
}
