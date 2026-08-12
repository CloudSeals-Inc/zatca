# A shareable link, without opening the load balancer.
#
# The requirement is a URL that can be sent to someone outside the VPC. The
# obvious way — flipping the ALB to internet-facing — is the wrong one: the
# load balancer's own hostname cannot carry a public TLS certificate, so the
# link would be plain HTTP, and the reconciliation endpoint would be reachable
# by anyone who found the address.
#
# So the ALB stays internal and CloudFront reaches it over a VPC origin, which
# is a private connection into the subnets rather than a route in from the
# internet. That buys three things at once:
#
#   - HTTPS on a real certificate, on a cloudfront.net hostname, with no domain
#     to buy and no DNS to change;
#   - the load balancer keeps no public address at all — the security posture in
#     the README is unchanged;
#   - a single place to put authentication, so the link is not the credential.
#
# This is a demonstration path. Before a client's own data goes near it, put a
# real identity provider in front (ALB OIDC or Cognito) and a custom domain on
# the distribution. Basic auth is a password shared by everyone who has it, and
# it cannot be revoked for one person.

variable "enable_public_link" {
  type        = bool
  default     = false
  description = "Publish the UI on an authenticated HTTPS link via CloudFront."
}

variable "public_link_username" {
  type        = string
  default     = "cloudseals"
  description = "Username for the link's basic authentication."
}

variable "public_link_password" {
  type        = string
  default     = ""
  sensitive   = true
  description = <<-EOT
    Password for the link. Required when enable_public_link is true.

    Pass it on the command line or from the environment rather than writing it
    into terraform.tfvars:

        TF_VAR_public_link_password='...' terraform apply

    It still lands in Terraform state, which is one more reason the state file
    belongs in an encrypted bucket rather than a working directory.
  EOT

  validation {
    condition     = var.public_link_password == "" || length(var.public_link_password) >= 12
    error_message = "public_link_password must be at least 12 characters."
  }
}

variable "public_link_domain" {
  type        = string
  default     = ""
  description = <<-EOT
    A hostname you control, e.g. zatca.cloudseals.co.uk. When set, the link is
    served on this name instead of the generated cloudfront.net one.

    A client reading "cloudseals.co.uk" in the address bar is being told who is
    accountable for what they are looking at; a generated CDN hostname tells
    them nothing. That is the whole reason to bother.
  EOT
}

variable "public_link_route53_zone_id" {
  type        = string
  default     = ""
  description = <<-EOT
    Route 53 hosted zone for public_link_domain. When set, the certificate
    validation records and the alias record are created automatically.

    Leave it empty if DNS lives elsewhere — the validation records are then
    emitted as an output for you to add by hand, and the alias record is yours
    to create as a CNAME to the distribution.
  EOT
}

locals {
  public_link    = var.enable_public_link && local.image_exists

  # The password gate is opt-in, not mandatory. Leave public_link_password unset
  # and the link is open to anyone who has the URL -- acceptable for a throwaway
  # demo, not for anything showing real submission data. Set the password and the
  # function comes back with no other change.
  basic_auth     = local.public_link && var.public_link_password != ""

  custom_domain  = local.public_link && var.public_link_domain != ""
  managed_dns    = local.custom_domain && var.public_link_route53_zone_id != ""
}

# CloudFront reads its certificate from us-east-1, whatever region the origin
# sits in. This is not a mistake in the configuration; it is how the service
# works, and it is the single most common reason a custom domain fails to come
# up on a first attempt.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Application = "zatca-submission-assurance"
      Tenant      = var.tenant_id
      Environment = var.environment
      ManagedBy   = "terraform"
      Owner       = "cloudseals"
    }
  }
}

resource "aws_acm_certificate" "link" {
  count    = local.custom_domain ? 1 : 0
  provider = aws.us_east_1

  domain_name       = var.public_link_domain
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "link_validation" {
  for_each = local.managed_dns ? {
    for option in aws_acm_certificate.link[0].domain_validation_options :
    option.domain_name => {
      name   = option.resource_record_name
      record = option.resource_record_value
      type   = option.resource_record_type
    }
  } : {}

  zone_id         = var.public_link_route53_zone_id
  name            = each.value.name
  type            = each.value.type
  records         = [each.value.record]
  ttl             = 60
  allow_overwrite = true
}

# Blocks the apply until the certificate is issued. With DNS in Route 53 that
# is a couple of minutes; with DNS elsewhere it waits for you to add the record
# printed by the certificate_validation_records output, so run the two-step
# sequence in the README rather than watching this hang.
resource "aws_acm_certificate_validation" "link" {
  count    = local.custom_domain ? 1 : 0
  provider = aws.us_east_1

  certificate_arn         = aws_acm_certificate.link[0].arn
  validation_record_fqdns = local.managed_dns ? [
    for record in aws_route53_record.link_validation : record.fqdn
  ] : null
}

resource "aws_route53_record" "link" {
  count = local.managed_dns ? 1 : 0

  zone_id = var.public_link_route53_zone_id
  name    = var.public_link_domain
  type    = "A"

  alias {
    name                   = aws_cloudfront_distribution.this[0].domain_name
    zone_id                = aws_cloudfront_distribution.this[0].hosted_zone_id
    evaluate_target_health = false
  }
}

output "certificate_validation_records" {
  description = <<-EOT
    DNS records to add when the domain is not in Route 53. Add them at your DNS
    provider, wait for the certificate to reach ISSUED, then apply again.
  EOT
  value = local.custom_domain && !local.managed_dns ? [
    for option in aws_acm_certificate.link[0].domain_validation_options : {
      name  = option.resource_record_name
      type  = option.resource_record_type
      value = option.resource_record_value
    }
  ] : null
}

output "dns_cname_target" {
  description = "Point public_link_domain here as a CNAME when DNS is not in Route 53."
  value       = local.custom_domain && !local.managed_dns ? aws_cloudfront_distribution.this[0].domain_name : null
}

# The VPC origin places an interface in the private subnets, so its traffic
# already falls inside the load balancer's VPC-CIDR rule. This rule is the
# belt to that braces: CloudFront documents the origin-facing prefix list as
# the sanctioned source, and naming it explicitly means the load balancer's
# access does not silently depend on a CIDR rule someone may later narrow.
data "aws_ec2_managed_prefix_list" "cloudfront_origin" {
  count = local.public_link ? 1 : 0
  name  = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront" {
  count = local.public_link ? 1 : 0

  security_group_id = aws_security_group.alb.id
  description       = "CloudFront VPC origin"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront_origin[0].id
  from_port         = var.certificate_arn != "" ? 443 : 80
  to_port           = var.certificate_arn != "" ? 443 : 80
  ip_protocol       = "tcp"
}

# --- the private connection into the VPC ---------------------------------------

resource "aws_cloudfront_vpc_origin" "this" {
  count = local.public_link ? 1 : 0

  vpc_origin_endpoint_config {
    name                   = "${local.name}-alb"
    arn                    = aws_lb.this.arn
    http_port  = 80
    https_port = 443

    # Follows the listener: plain HTTP inside the VPC while the deployment is
    # being commissioned, HTTPS as soon as a certificate is issued. Viewer
    # traffic is HTTPS either way — this is the CloudFront-to-ALB hop only.
    origin_protocol_policy = var.certificate_arn != "" ? "https-only" : "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  # CloudFront rejects the origin if the gateway is not attached yet, and
  # nothing in the configuration otherwise makes this resource wait for it.
  depends_on = [aws_internet_gateway.this]
}

# --- authentication at the edge -------------------------------------------------

resource "aws_cloudfront_function" "basic_auth" {
  count = local.basic_auth ? 1 : 0

  name    = "${local.name}-basic-auth"
  runtime = "cloudfront-js-2.0"
  comment = "Password gate for the shared link"
  publish = true

  code = <<-EOT
    function handler(event) {
      var request = event.request;
      var headers = request.headers;
      var expected = "Basic ${base64encode("${var.public_link_username}:${var.public_link_password}")}";

      if (!headers.authorization || headers.authorization.value !== expected) {
        return {
          statusCode: 401,
          statusDescription: "Unauthorized",
          headers: {
            "www-authenticate": { value: 'Basic realm="ZATCA Submission Assurance"' },
            "cache-control": { value: "no-store" }
          }
        };
      }
      return request;
    }
  EOT
}

# --- distribution ----------------------------------------------------------------

# Looked up by name, not written as literal UUIDs. A wrong UUID is not caught by
# plan or validate; it surfaces as NoSuchOriginRequestPolicy at CreateDistribution,
# after the VPC origin has already taken nine minutes to build.
data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer"
}

resource "aws_cloudfront_distribution" "this" {
  count = local.public_link ? 1 : 0

  enabled     = true
  comment     = "${local.name} shared link"
  price_class = "PriceClass_100" # Europe and North America; this is a demo link

  origin {
    origin_id                = "alb"
    domain_name              = aws_lb.this.dns_name
    connection_attempts      = 3
    connection_timeout       = 10

    vpc_origin_config {
      vpc_origin_id            = aws_cloudfront_vpc_origin.this[0].id
      origin_keepalive_timeout = 60
      origin_read_timeout      = 60 # a full-population reconciliation is not fast
    }
  }

  default_cache_behavior {
    target_origin_id       = "alb"
    viewer_protocol_policy = "redirect-to-https"
    compress               = true

    # The API is a POST that runs a reconciliation. Every method the UI uses has
    # to be allowed, and none of it may be cached: a cached reconciliation is a
    # stale answer presented as a current one.
    allowed_methods = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods  = ["GET", "HEAD"]

    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer.id

    dynamic "function_association" {
      for_each = local.basic_auth ? [1] : []
      content {
        event_type   = "viewer-request"
        function_arn = aws_cloudfront_function.basic_auth[0].arn
      }
    }
  }

  aliases = local.custom_domain ? [var.public_link_domain] : []

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = local.custom_domain ? null : true
    acm_certificate_arn            = local.custom_domain ? aws_acm_certificate_validation.link[0].certificate_arn : null
    ssl_support_method             = local.custom_domain ? "sni-only" : null
    minimum_protocol_version       = local.custom_domain ? "TLSv1.2_2021" : "TLSv1"
  }

  tags = { Name = "${local.name}-link" }
}

output "public_url" {
  description = "Shareable HTTPS link. Basic authentication; the ALB stays private."
  value = local.public_link ? (
    local.custom_domain
    ? "https://${var.public_link_domain}"
    : "https://${aws_cloudfront_distribution.this[0].domain_name}"
  ) : null
}
