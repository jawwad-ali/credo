# ---------------------------------------------------------------------------
# The public door: HTTPS on CloudFront's own address (no domain needed), reaching
# the web server privately through a VPC origin.
# ---------------------------------------------------------------------------

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

# Forward every header, cookie and query string: sign-in cookies, Server Action
# headers and Stripe's signature all have to arrive.
data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer"
}

resource "aws_cloudfront_response_headers_policy" "hsts" {
  name = "credo-hsts"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 31536000
      include_subdomains         = false
      preload                    = false
      override                   = true
    }
  }
}

resource "aws_cloudfront_vpc_origin" "web" {
  count = var.run_servers ? 1 : 0

  vpc_origin_endpoint_config {
    name       = "credo-web"
    arn        = aws_instance.web[0].arn
    http_port  = 80
    https_port = 443
    # HTTP inside AWS's private network; there is no certificate on the server.
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  depends_on = [aws_internet_gateway.credo]
}

resource "aws_cloudfront_distribution" "credo" {
  count = var.run_servers ? 1 : 0

  enabled      = true
  comment      = "Credo dashboard"
  price_class  = "PriceClass_200" # includes the Middle East and India
  http_version = "http2and3"

  origin {
    origin_id   = "web"
    domain_name = aws_instance.web[0].private_dns

    vpc_origin_config {
      vpc_origin_id = aws_cloudfront_vpc_origin.web[0].id
    }
  }

  # Pages and API calls: never cached. A cached page could show one visitor another's data.
  default_cache_behavior {
    target_origin_id           = "web"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_viewer.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.hsts.id
    compress                   = true
  }

  # Built files with a hash in their name: safe to cache for everybody.
  ordered_cache_behavior {
    path_pattern               = "/_next/static/*"
    target_origin_id           = "web"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.hsts.id
    compress                   = true
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

output "site_url" {
  description = "The public address of the dashboard."
  value       = var.run_servers ? "https://${aws_cloudfront_distribution.credo[0].domain_name}" : null
}
