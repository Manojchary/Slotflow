# Decisions without a default. Terraform asks for them instead of guessing.

variable "account_id" {
  description = "The AWS account to use. Terraform refuses to work in any other."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "An account id has 12 digits."
  }
}

variable "region" {
  description = "Where everything runs, except CloudFront, which is global."
  type        = string
}

variable "domain_name" {
  description = <<-EOT
    The site's own address, such as slotflow.example.com. With null, the site uses CloudFront's
    address, and CloudFront then talks to the load balancer without encryption.
  EOT
  type        = string
}

variable "hosted_zone_id" {
  description = "The existing Route 53 zone that contains `domain_name`. Null without a domain."
  type        = string

  validation {
    condition     = (var.domain_name == null) == (var.hosted_zone_id == null)
    error_message = "Set both domain_name and hosted_zone_id, or neither."
  }
}

# Deployment

variable "image_tag" {
  description = "The commit whose image runs. With null, nothing runs yet, so that the first image can be pushed."
  type        = string
  default     = null

  validation {
    condition     = var.image_tag == null || can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "Use a full commit id, so that it is always clear what runs."
  }
}

variable "alarm_email" {
  description = "Who gets the alarms. AWS sends a confirmation email first. With null, alarms are only visible in the console."
  type        = string
  default     = null
}

variable "github_subject" {
  description = <<-EOT
    The only GitHub Actions jobs that may deploy: those of this repository that use the environment
    `production`. The numbers are GitHub's ids of the owner and repository, which newer
    repositories include, so that nobody can take over a renamed repository's access.
  EOT
  type        = string
  default     = "repo:Manojchary@108991891/Slotflow@1497382709:environment:production"

  validation {
    condition     = !strcontains(var.github_subject, "*")
    error_message = "A wildcard would let other branches or repositories deploy."
  }
}

variable "create_github_oidc_provider" {
  description = "False if the account already trusts GitHub. An account can have this only once."
  type        = bool
  default     = true
}

# Sizes. Small on purpose.

variable "name" {
  type    = string
  default = "slotflow"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "api_tasks" {
  type    = number
  default = 1
}

variable "api_size" {
  description = "Fargate CPU units (1024 are one CPU) and memory in MiB."
  type        = object({ cpu = number, memory = number })
  default     = { cpu = 512, memory = 1024 }
}

variable "worker_size" {
  type    = object({ cpu = number, memory = number })
  default = { cpu = 256, memory = 1024 }
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_storage_gb" {
  type    = number
  default = 20
}

variable "db_backup_days" {
  description = "How far back the database can be restored."
  type        = number
  default     = 7
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "deletion_protection" {
  description = "Set to false, and apply, before `terraform destroy`."
  type        = bool
  default     = true
}
