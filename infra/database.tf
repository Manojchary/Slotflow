resource "aws_db_subnet_group" "main" {
  name       = var.name
  subnet_ids = [for subnet in aws_subnet.data : subnet.id]
}

resource "aws_db_instance" "main" {
  identifier     = var.name
  engine         = "postgres"
  engine_version = "18"
  instance_class = var.db_instance_class

  db_name             = "slotflow"
  username            = "slotflow"
  password_wo         = local.stored_passwords.database
  password_wo_version = 1

  storage_type          = "gp3"
  allocated_storage     = var.db_storage_gb
  max_allocated_storage = var.db_storage_gb * 2
  storage_encrypted     = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.this["db"].id]
  publicly_accessible    = false
  # One zone. A second one roughly doubles the price and survives the loss of a zone.
  multi_az = false

  backup_retention_period   = var.db_backup_days
  backup_window             = "19:30-20:00" # 01:00 in India
  maintenance_window        = "sun:20:30-sun:21:30"
  copy_tags_to_snapshot     = true
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-final"

  auto_minor_version_upgrade = true
}

resource "aws_elasticache_subnet_group" "main" {
  name       = var.name
  subnet_ids = [for subnet in aws_subnet.data : subnet.id]
}

# Holds nothing that cannot be rebuilt, so it has no copy and no backups. The default settings
# only ever remove keys that expire anyway, so a full memory does not lose background tasks.
resource "aws_elasticache_replication_group" "main" {
  replication_group_id = var.name
  description          = "Availability cache, login limits and background tasks"
  engine               = "redis"
  engine_version       = "7.1"
  node_type            = var.redis_node_type
  num_cache_clusters   = 1

  subnet_group_name  = aws_elasticache_subnet_group.main.name
  security_group_ids = [aws_security_group.this["redis"].id]

  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  auth_token_wo              = local.stored_passwords.redis
  auth_token_wo_version      = 1
  auth_token_update_strategy = "SET"

  auto_minor_version_upgrade = true
  maintenance_window         = "sun:20:30-sun:21:30"
}
