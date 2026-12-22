# ---------------------------------------------------------------------------
# Firewalls, one per tier, each opening only to the tier in front of it:
#   CloudFront -> web:80 -> app:80 -> db:5432
# No SSH anywhere; login to a server is through SSM.
# ---------------------------------------------------------------------------

resource "aws_security_group" "web" {
  name        = "credo-web"
  description = "Dashboard server: HTTP from CloudFront only"
  vpc_id      = aws_vpc.credo.id
  tags        = { Name = "credo-web" }
}

resource "aws_security_group" "app" {
  name        = "credo-app"
  description = "API server: HTTP from the web server only"
  vpc_id      = aws_vpc.credo.id
  tags        = { Name = "credo-app" }
}

resource "aws_security_group" "db" {
  name        = "credo-db"
  description = "Postgres: from the API server only"
  vpc_id      = aws_vpc.credo.id
  tags        = { Name = "credo-db" }
}

# The addresses CloudFront connects from. The web server has no public address, so the
# only way in is our own distribution, through its VPC origin.
data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_vpc_security_group_ingress_rule" "web_from_cloudfront" {
  security_group_id = aws_security_group.web.id
  description       = "HTTP from CloudFront"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_ingress_rule" "app_from_web" {
  security_group_id            = aws_security_group.app.id
  description                  = "HTTP from the web server"
  referenced_security_group_id = aws_security_group.web.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}

resource "aws_vpc_security_group_ingress_rule" "db_from_app" {
  security_group_id            = aws_security_group.db.id
  description                  = "Postgres from the API server"
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

# Outbound. HTTPS covers packages, images, SSM, logs, secrets and Stripe.
resource "aws_vpc_security_group_egress_rule" "https" {
  for_each = { web = aws_security_group.web.id, app = aws_security_group.app.id }

  security_group_id = each.value
  description       = "HTTPS out"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "web_to_app" {
  security_group_id            = aws_security_group.web.id
  description                  = "HTTP to the API server"
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}

resource "aws_vpc_security_group_egress_rule" "app_to_db" {
  security_group_id            = aws_security_group.app.id
  description                  = "Postgres"
  referenced_security_group_id = aws_security_group.db.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}
