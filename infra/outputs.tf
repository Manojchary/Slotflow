output "site_url" {
  value = "https://${coalesce(var.domain_name, aws_cloudfront_distribution.main.domain_name)}"
}

output "webhook_url" {
  description = "Enter this in the Razorpay Dashboard, in test mode."
  value       = "https://${coalesce(var.domain_name, aws_cloudfront_distribution.main.domain_name)}/api/v1/payments/webhooks/razorpay"
}

output "image_repository" {
  value = aws_ecr_repository.backend.repository_url
}

output "website_bucket" {
  value = aws_s3_bucket.website.id
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.main.id
}

output "deploy_role_arn" {
  value = aws_iam_role.deploy.arn
}

output "command_task" {
  description = "For `aws ecs run-task`, to run migrations or maintenance commands."
  value = {
    cluster         = aws_ecs_cluster.main.name
    task_definition = aws_ecs_task_definition.commands.family
    subnets         = [for subnet in aws_subnet.app : subnet.id]
    security_group  = aws_security_group.this["worker"].id
  }
}
