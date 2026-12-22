# ---------------------------------------------------------------------------
# The two servers: Amazon Linux 2023, latest AMI from the public SSM parameter.
# ---------------------------------------------------------------------------

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# Container logs (Docker's awslogs driver). Kept between sessions; old lines are
# deleted after a week so storage stays near zero.
resource "aws_cloudwatch_log_group" "app" {
  name              = "/credo/app"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "web" {
  name              = "/credo/web"
  retention_in_days = 7
}

locals {
  registry = "${local.account_id}.dkr.ecr.${var.region}.amazonaws.com"

  # Everything a server needs to start, rendered into one boot script. Compressed
  # because EC2 allows only 16 KB; cloud-init unpacks it on the server.
  boot_common = {
    compose_version = var.compose_version
    image_tag       = var.image_tag
    render_env      = file("${path.module}/server/render_env.py")
    deploy_script   = file("${path.module}/server/credo-deploy.sh")
  }
}

resource "aws_instance" "app" {
  count = var.run_servers ? 1 : 0

  ami                         = data.aws_ssm_parameter.al2023.value
  instance_type               = var.app_instance_type
  subnet_id                   = aws_subnet.this["app"].id
  private_ip                  = local.app_private_ip
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.app.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2_app.name

  # IMDSv2 only, and one network hop: the host can use the role, containers cannot.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  # The DB values make Terraform create RDS before this server.
  user_data_base64 = base64gzip(templatefile("${path.module}/user-data.sh.tftpl", merge(local.boot_common, {
    instance_conf = join("\n", [
      "ROLE=app",
      "AWS_REGION=${var.region}",
      "REGISTRY=${local.registry}",
      "LOG_GROUP=${aws_cloudwatch_log_group.app.name}",
      "DB_HOST=${aws_db_instance.credo[0].address}",
      "DB_NAME=${aws_db_instance.credo[0].db_name}",
      "DB_SECRET_ARN=${aws_db_instance.credo[0].master_user_secret[0].secret_arn}",
    ])
    compose_file = file("${path.module}/server/compose.yml")
    nginx_conf   = file("${path.module}/server/nginx.conf")
  })))
  user_data_replace_on_change = true # replace the server when its boot script changes

  tags = { Name = "credo-app" }

  # The boot script downloads things, so the way out must exist first.
  depends_on = [aws_route.private_internet, aws_route_table_association.this]
}

resource "aws_instance" "web" {
  count = var.run_servers ? 1 : 0

  ami                         = data.aws_ssm_parameter.al2023.value
  instance_type               = var.web_instance_type
  subnet_id                   = aws_subnet.this["web"].id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.web.id]
  iam_instance_profile        = aws_iam_instance_profile.ec2_web.name

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  user_data_base64 = base64gzip(templatefile("${path.module}/user-data.sh.tftpl", merge(local.boot_common, {
    instance_conf = join("\n", [
      "ROLE=web",
      "AWS_REGION=${var.region}",
      "REGISTRY=${local.registry}",
      "LOG_GROUP=${aws_cloudwatch_log_group.web.name}",
      "APP_ORIGIN=http://${local.app_private_ip}",
    ])
    compose_file = file("${path.module}/server/web.compose.yml")
    nginx_conf   = file("${path.module}/server/web.nginx.conf")
  })))
  user_data_replace_on_change = true

  tags = { Name = "credo-web" }

  depends_on = [aws_route.private_internet, aws_route_table_association.this]
}
