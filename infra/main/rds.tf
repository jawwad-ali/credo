# ---------------------------------------------------------------------------
# Database: RDS PostgreSQL, in subnets with no route out of the VPC. Reachable only
# from the app server's security group.
# Test session: created, used, then destroyed (see docs/deploy.md).
# ---------------------------------------------------------------------------

resource "aws_db_subnet_group" "credo" {
  name       = "credo-private"
  subnet_ids = [aws_subnet.this["db_a"].id, aws_subnet.this["db_b"].id]
}

resource "aws_db_instance" "credo" {
  count = var.run_servers ? 1 : 0

  identifier        = "credo-db"
  engine            = "postgres"
  engine_version    = "16"
  instance_class    = "db.t3.micro"
  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true
  db_name           = "credo"
  username          = "credo_admin"

  # AWS generates the password and stores it in Secrets Manager. It never appears in code or state as plain text.
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.credo.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = false

  backup_retention_period    = 1
  auto_minor_version_upgrade = true

  # Test session: no final snapshot, so destroy removes everything. Set these back for production.
  skip_final_snapshot = true
  deletion_protection = false

  tags = {
    Name = "credo-db"
  }
}

output "db_endpoint" {
  description = "Private endpoint. Only the app server can reach it."
  value       = var.run_servers ? aws_db_instance.credo[0].address : null
}
