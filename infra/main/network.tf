# ---------------------------------------------------------------------------
# Our own network. Only the NAT gateway lives in a public subnet: no server has
# a public address. Everything here is free except the NAT gateway and its
# address, which exist only while run_servers is true.
#
#   public  10.20.0.0/24    NAT gateway (the way out: Stripe, ECR, SSM)
#   web     10.20.10.0/24   dashboard server; inbound only from CloudFront
#   app     10.20.20.0/24   API, workers, Kafka, Redis; inbound only from web
#   db      10.20.30-31/24  RDS; no route out of the VPC at all
# ---------------------------------------------------------------------------

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  az_a = data.aws_availability_zones.available.names[0]
  az_b = data.aws_availability_zones.available.names[1] # RDS needs two zones

  subnets = {
    public = { cidr = "10.20.0.0/24", az = local.az_a }
    web    = { cidr = "10.20.10.0/24", az = local.az_a }
    app    = { cidr = "10.20.20.0/24", az = local.az_a }
    db_a   = { cidr = "10.20.30.0/24", az = local.az_a }
    db_b   = { cidr = "10.20.31.0/24", az = local.az_b }
  }

  # Fixed, so the web server's settings survive the app server being replaced.
  app_private_ip = "10.20.20.10"
}

resource "aws_vpc" "credo" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true # CloudFront finds the web server by its private DNS name

  tags = { Name = "credo" }
}

# The VPC's built-in security group allows its members to talk freely. Emptied, so that
# anything left on it by mistake can reach nothing.
resource "aws_default_security_group" "credo" {
  vpc_id = aws_vpc.credo.id
  tags   = { Name = "credo-default-unused" }
}

# Needed for the NAT gateway, and CloudFront requires one to use a private origin.
resource "aws_internet_gateway" "credo" {
  vpc_id = aws_vpc.credo.id
  tags   = { Name = "credo" }
}

resource "aws_subnet" "this" {
  for_each = local.subnets

  vpc_id                  = aws_vpc.credo.id
  cidr_block              = each.value.cidr
  availability_zone       = each.value.az
  map_public_ip_on_launch = false

  tags = { Name = "credo-${each.key}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.credo.id
  tags   = { Name = "credo-public" }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.credo.id
  tags   = { Name = "credo-private" }
}

# No routes beyond the VPC itself: the database can neither reach nor be reached.
resource "aws_route_table" "db" {
  vpc_id = aws_vpc.credo.id
  tags   = { Name = "credo-db" }
}

resource "aws_route" "public_internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.credo.id
}

resource "aws_route_table_association" "this" {
  for_each = local.subnets

  subnet_id = aws_subnet.this[each.key].id
  route_table_id = (
    each.key == "public" ? aws_route_table.public.id :
    startswith(each.key, "db") ? aws_route_table.db.id :
    aws_route_table.private.id
  )
}

resource "aws_eip" "nat" {
  count  = var.run_servers ? 1 : 0
  domain = "vpc"
  tags   = { Name = "credo-nat" }
}

resource "aws_nat_gateway" "credo" {
  count         = var.run_servers ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.this["public"].id
  tags          = { Name = "credo" }

  depends_on = [aws_internet_gateway.credo]
}

resource "aws_route" "private_internet" {
  count                  = var.run_servers ? 1 : 0
  route_table_id         = aws_route_table.private.id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.credo[0].id
}

# Image layers come from S3. This free route keeps them off the NAT gateway, which
# charges per gigabyte.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.credo.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]

  tags = { Name = "credo-s3" }
}
