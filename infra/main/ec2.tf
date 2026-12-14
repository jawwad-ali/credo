# ---------------------------------------------------------------------------
# Network: the account's default VPC (one public subnet is enough for the MVP).
# ---------------------------------------------------------------------------

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# ---------------------------------------------------------------------------
# Firewall: HTTP from the internet only. No SSH; login is through SSM.
# ---------------------------------------------------------------------------

resource "aws_security_group" "app" {
  name        = "credo-app"
  description = "Credo API: HTTP from the internet, all outbound"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "Outbound (ECR, SSM, Stripe API)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ---------------------------------------------------------------------------
# Server: Amazon Linux 2023, latest AMI looked up from the public SSM parameter.
# ---------------------------------------------------------------------------

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

variable "instance_type" {
  description = "t3.small (2 GB) fits the stack better than t3.micro (1 GB)."
  type        = string
  default     = "t3.small"
}

variable "image_tag" {
  description = "ECR image tag to run: the git commit SHA of the build."
  type        = string
}

resource "aws_instance" "app" {
  ami                         = data.aws_ssm_parameter.al2023.value
  instance_type               = var.instance_type
  subnet_id                   = data.aws_subnets.default.ids[0]
  vpc_security_group_ids      = [aws_security_group.app.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2_app.name
  associate_public_ip_address = true

  # IMDSv2 only: stops SSRF-style attacks from reading role credentials.
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  user_data = templatefile("${path.module}/user-data.sh.tftpl", {
    region     = var.region
    account_id = local.account_id
    image_tag  = var.image_tag
  })

  # Replace the instance (not edit it) when the boot script changes.
  user_data_replace_on_change = true

  tags = {
    Name = "credo-app"
  }
}

output "app_public_ip" {
  description = "Use this address for the smoke test (changes if the instance is recreated)."
  value       = aws_instance.app.public_ip
}
