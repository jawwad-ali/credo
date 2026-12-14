# ---------------------------------------------------------------------------
# Database: RDS PostgreSQL. Private: reachable only from the app's security group.
# Test session: created, used, then destroyed (see docs/deploy.md).
# ---------------------------------------------------------------------------

resource "aws_db_subnet_group" "credo" {
  name       = "credo-db"
  subnet_ids = data.aws_subnets.default.ids
}

resource "aws_security_group" "db" {
  name        = "credo-db"
  description = "Postgres: only from the Credo app server"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Postgres from the app server only"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app.id]
  }
}

resource "aws_db_instance" "credo" {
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
  value       = aws_db_instance.credo.address
}
