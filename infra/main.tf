# The whole backend: 1 table, 1 bucket, 2 functions with their own URLs.
# Everything is billed per use. Nothing here is billed by the hour.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.0" }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = var.name }
  }
}

data "aws_caller_identity" "me" {}

# ---------------------------------------------------------------- storage

resource "aws_dynamodb_table" "twin" {
  name         = var.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "hall"
  range_key    = "key"

  attribute {
    name = "hall"
    type = "S"
  }
  attribute {
    name = "key"
    type = "S"
  }
  ttl {
    attribute_name = "expires" # old summaries delete themselves after 7 days
    enabled        = true
  }
}

resource "aws_s3_bucket" "raw" {
  bucket        = "${var.name}-raw-${data.aws_caller_identity.me.account_id}-${var.region}"
  force_destroy = true # lets teardown remove the bucket even when it holds files
}

resource "aws_s3_bucket_public_access_block" "raw" {
  bucket                  = aws_s3_bucket.raw.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id
  rule {
    id     = "delete-after-30-days"
    status = "Enabled"
    filter {}
    expiration {
      days = 30
    }
  }
}

# ---------------------------------------------------------------- functions

data "archive_file" "code" {
  type        = "zip"
  output_path = "${path.module}/build/backend.zip"
  dynamic "source" {
    for_each = toset([
      "config.py", "backend/__init__.py", "backend/app.py",
      "backend/handlers.py", "backend/rules.py", "backend/storage.py",
    ])
    content {
      filename = source.value
      content  = file("${path.module}/../${source.value}")
    }
  }
}

locals {
  functions = {
    # Gateways send readings here. It can add data and read what it needs for the trend.
    ingest = {
      handler = "backend.handlers.ingest_handler"
      actions = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:Query"]
      raw     = true
    }
    # The web page asks here. It cannot touch the raw readings at all.
    api = {
      handler = "backend.handlers.api_handler"
      actions = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:Query"]
      raw     = false
    }
  }
}

resource "aws_cloudwatch_log_group" "logs" {
  for_each          = local.functions
  name              = "/aws/lambda/${var.name}-${each.key}"
  retention_in_days = 7
}

resource "aws_iam_role" "function" {
  for_each = local.functions
  name     = "${var.name}-${each.key}-${var.region}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "function" {
  for_each = local.functions
  role     = aws_iam_role.function[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        { Effect = "Allow", Action = each.value.actions, Resource = aws_dynamodb_table.twin.arn },
        {
          Effect   = "Allow"
          Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
          Resource = "${aws_cloudwatch_log_group.logs[each.key].arn}:*"
        },
      ],
      each.value.raw ? [
        { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.raw.arn}/raw/*" },
      ] : []
    )
  })
}

resource "aws_lambda_function" "function" {
  for_each         = local.functions
  function_name    = "${var.name}-${each.key}"
  role             = aws_iam_role.function[each.key].arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = each.value.handler
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  memory_size      = 256
  timeout          = 8 # shorter than the gateway's 10-second wait

  environment {
    variables = merge(
      { TABLE = aws_dynamodb_table.twin.name, BUCKET = aws_s3_bucket.raw.id },
      each.key == "ingest" ? { HALL_HASHES = jsonencode(var.hall_hashes) } : { PASSCODE_HASH = var.passcode_hash }
    )
  }
  depends_on = [aws_cloudwatch_log_group.logs, aws_iam_role_policy.function]
}

# ---------------------------------------------------------------- web addresses

# The addresses are public, so the code checks a secret on every request.
resource "aws_lambda_function_url" "function" {
  for_each           = local.functions
  function_name      = aws_lambda_function.function[each.key].function_name
  authorization_type = "NONE"

  dynamic "cors" {
    for_each = each.key == "api" ? [1] : []
    content {
      allow_origins = var.web_origins
      allow_methods = ["GET", "POST"]
      allow_headers = ["content-type", "x-passcode"]
      max_age       = 3600
    }
  }
}

# Since October 2025 a public function URL needs BOTH permissions below.
resource "aws_lambda_permission" "url" {
  for_each               = local.functions
  statement_id           = "PublicUrl"
  function_name          = aws_lambda_function.function[each.key].function_name
  action                 = "lambda:InvokeFunctionUrl"
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "invoke_through_url" {
  for_each                 = local.functions
  statement_id             = "PublicInvokeThroughUrlOnly"
  function_name            = aws_lambda_function.function[each.key].function_name
  action                   = "lambda:InvokeFunction"
  principal                = "*"
  invoked_via_function_url = true
}
