# Plans the whole setup without an AWS account: the key below is made up, and everything that
# would be read from AWS is replaced. No run applies anything.

provider "aws" {
  region                      = "ap-south-1"
  access_key                  = "made-up"
  secret_key                  = "made-up"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_region_validation      = true
  skip_requesting_account_id  = true
}

provider "aws" {
  alias                       = "us_east_1"
  region                      = "us-east-1"
  access_key                  = "made-up"
  secret_key                  = "made-up"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}

override_data {
  target = data.aws_availability_zones.available
  values = { names = ["zone-1", "zone-2", "zone-3"] }
}

override_data {
  target = data.aws_ec2_managed_prefix_list.cloudfront
  values = { id = "pl-cloudfront" }
}

override_data {
  target = data.aws_cloudfront_cache_policy.optimized
  values = { id = "optimized" }
}

override_data {
  target = data.aws_cloudfront_cache_policy.disabled
  values = { id = "disabled" }
}

variables {
  account_id     = "123456789012"
  region         = "ap-south-1"
  domain_name    = null
  hosted_zone_id = null
  image_tag      = "0123456789abcdef0123456789abcdef01234567"
}

run "nothing_private_is_public" {
  command = plan

  assert {
    condition     = !aws_db_instance.main.publicly_accessible && aws_db_instance.main.storage_encrypted
    error_message = "The database must be private and encrypted."
  }
  assert {
    condition     = aws_elasticache_replication_group.main.transit_encryption_enabled
    error_message = "Redis must use encrypted connections."
  }
  assert {
    condition = alltrue([
      for service in [aws_ecs_service.api, aws_ecs_service.worker] : !service.network_configuration[0].assign_public_ip
    ])
    error_message = "Tasks must not have public addresses."
  }
  assert {
    condition = alltrue([
      for subnet in concat(values(aws_subnet.public), values(aws_subnet.app), values(aws_subnet.data)) : subnet.map_public_ip_on_launch != true
    ])
    error_message = "Subnets must not hand out public addresses."
  }
  assert {
    condition = alltrue([
      for rule in concat([aws_vpc_security_group_ingress_rule.alb_from_cloudfront], values(aws_vpc_security_group_ingress_rule.internal)) :
      rule.cidr_ipv4 == null && rule.cidr_ipv6 == null
    ])
    error_message = "Only CloudFront and our own groups may connect, never an open address range."
  }
  assert {
    condition     = toset([for rule in values(local.internal_traffic) : rule.to if rule.from == "alb"]) == toset(["api"])
    error_message = "The load balancer may only reach the API."
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.website.block_public_acls,
      aws_s3_bucket_public_access_block.website.block_public_policy,
      aws_s3_bucket_public_access_block.website.ignore_public_acls,
      aws_s3_bucket_public_access_block.website.restrict_public_buckets,
    ])
    error_message = "The website bucket must stay private."
  }
  assert {
    condition     = aws_ecs_service.worker.desired_count == 1 && aws_ecs_service.worker.deployment_maximum_percent == 100
    error_message = "There must never be two schedulers."
  }
}

run "only_this_repository_may_deploy" {
  command = plan

  assert {
    condition = (
      jsondecode(aws_iam_role.deploy.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]
      == "repo:Manojchary@108991891/Slotflow@1497382709:environment:production"
    )
    error_message = "The deployment role must trust one repository and environment only."
  }
}

run "nothing_runs_before_the_first_image" {
  command = plan

  variables {
    image_tag = null
  }

  assert {
    condition     = aws_ecs_service.api.desired_count == 0 && aws_ecs_service.worker.desired_count == 0
    error_message = "Without an image there is nothing to run."
  }
  assert {
    condition     = alltrue([for alarm in aws_cloudwatch_metric_alarm.this : !alarm.actions_enabled])
    error_message = "Alarms must stay quiet until the app runs."
  }
}

run "a_domain_encrypts_every_connection" {
  command = plan

  variables {
    domain_name    = "slotflow.example.com"
    hosted_zone_id = "Z0123456789ABC"
  }

  assert {
    condition     = aws_lb_listener.main.protocol == "HTTPS" && aws_vpc_security_group_ingress_rule.alb_from_cloudfront.from_port == 443
    error_message = "With a domain, the load balancer must use HTTPS only."
  }
  assert {
    condition     = one([for origin in aws_cloudfront_distribution.main.origin : origin.custom_origin_config[0].origin_protocol_policy if origin.origin_id == "api"]) == "https-only"
    error_message = "CloudFront must connect with HTTPS."
  }
  assert {
    condition     = output.site_url == "https://slotflow.example.com"
    error_message = "The site must use the domain."
  }
}

run "a_wildcard_for_github_is_refused" {
  command = plan

  variables {
    github_subject = "repo:Manojchary@108991891/Slotflow@1497382709:*"
  }
  expect_failures = [var.github_subject]
}

run "an_unclear_image_is_refused" {
  command = plan

  variables {
    image_tag = "latest"
  }
  expect_failures = [var.image_tag]
}

run "half_a_domain_is_refused" {
  command = plan

  variables {
    domain_name = "slotflow.example.com"
  }
  expect_failures = [var.hosted_zone_id]
}
