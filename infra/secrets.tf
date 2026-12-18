# Terraform makes the passwords but never stores them: `ephemeral` values and `_wo` (write-only)
# arguments are left out of the state and of plans.

ephemeral "random_password" "this" {
  for_each = toset(["database", "redis", "jwt"])
  length   = 48
  # Letters and digits only, because two of them become part of an address.
  special = false
}

# Saved first and read back, so that a repeated or interrupted apply uses the same passwords.
resource "aws_secretsmanager_secret" "passwords" {
  name        = "${var.name}/passwords"
  description = "Passwords of PostgreSQL and Redis. Only Terraform reads this."
}

resource "aws_secretsmanager_secret_version" "passwords" {
  secret_id = aws_secretsmanager_secret.passwords.id
  secret_string_wo = jsonencode({
    database = ephemeral.random_password.this["database"].result
    redis    = ephemeral.random_password.this["redis"].result
  })
  secret_string_wo_version = 1
}

ephemeral "aws_secretsmanager_secret_version" "passwords" {
  secret_id  = aws_secretsmanager_secret.passwords.id
  version_id = aws_secretsmanager_secret_version.passwords.version_id
}

locals {
  stored_passwords = jsondecode(ephemeral.aws_secretsmanager_secret_version.passwords.secret_string)
}

# What the containers get.

resource "aws_secretsmanager_secret" "connections" {
  name        = "${var.name}/connections"
  description = "Addresses of PostgreSQL and Redis, with their passwords"
}

resource "aws_secretsmanager_secret_version" "connections" {
  secret_id = aws_secretsmanager_secret.connections.id
  secret_string_wo = jsonencode({
    database_url = "postgresql+psycopg://${aws_db_instance.main.username}:${local.stored_passwords.database}@${aws_db_instance.main.endpoint}/${aws_db_instance.main.db_name}?sslmode=require"
    redis_url    = "rediss://:${local.stored_passwords.redis}@${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
  })
  secret_string_wo_version = 1
}

resource "aws_secretsmanager_secret" "api" {
  name        = "${var.name}/api"
  description = "The login signing key and the Razorpay test keys"
}

# A person adds the Razorpay values in the AWS console. Terraform writes this only once, so it
# does not overwrite them. Payments stay off while they are empty.
resource "aws_secretsmanager_secret_version" "api" {
  secret_id = aws_secretsmanager_secret.api.id
  secret_string_wo = jsonencode({
    jwt_secret              = ephemeral.random_password.this["jwt"].result
    jwt_previous_secret     = ""
    razorpay_key_id         = ""
    razorpay_key_secret     = ""
    razorpay_webhook_secret = ""
  })
  secret_string_wo_version = 1
}
