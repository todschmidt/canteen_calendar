locals {
  function_name = "streamyard-video-sync"
  prefix        = trimsuffix(var.podcast_prefix, "/")
  s3_uri        = "s3://${var.podcast_bucket}/${local.prefix}/"
  object_arn    = "arn:aws:s3:::${var.podcast_bucket}/${local.prefix}/*"
}

resource "aws_secretsmanager_secret" "streamyard" {
  name        = local.function_name
  description = "STREAMYARD_JWT, WORDPRESS_USER, and WORDPRESS_APP_PASSWORD for the video sync Lambda"
}

resource "aws_iam_role" "sync" {
  name = "${local.function_name}-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_policy" "sync" {
  name        = local.function_name
  description = "S3 videos-news writes and the StreamYard secret read"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListNewsVideos"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = "arn:aws:s3:::${var.podcast_bucket}"
        Condition = {
          StringLike = {
            "s3:prefix" = [
              "${local.prefix}/",
              "${local.prefix}/*",
            ]
          }
        }
      },
      {
        Sid    = "NewsVideoObjects"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:AbortMultipartUpload",
          "s3:ListMultipartUploadParts",
        ]
        Resource = local.object_arn
      },
      {
        Sid      = "ReadSyncSecret"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = aws_secretsmanager_secret.streamyard.arn
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "sync" {
  role       = aws_iam_role.sync.name
  policy_arn = aws_iam_policy.sync.arn
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.sync.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_cloudwatch_log_group" "sync" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

data "archive_file" "lambda_zip" {
  type        = "zip"
  output_path = "${path.module}/lambda.zip"

  source {
    content  = file("${path.module}/../list_videos.py")
    filename = "list_videos.py"
  }

  source {
    content  = file("${path.module}/../lambda_function.py")
    filename = "lambda_function.py"
  }
}

resource "aws_lambda_function" "sync" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = local.function_name
  role             = aws_iam_role.sync.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  runtime          = "python3.12"
  timeout          = var.lambda_timeout
  memory_size      = var.lambda_memory_size

  ephemeral_storage {
    size = var.ephemeral_storage_mb
  }

  environment {
    variables = {
      STREAMYARD_SECRET_ARN = aws_secretsmanager_secret.streamyard.arn
      STREAMYARD_S3_URI     = local.s3_uri
      STREAMYARD_FOLDER_URL = var.folder_url
      WORDPRESS_URL         = var.wordpress_url
      STREAMYARD_TIMEOUT    = "60"
    }
  }

  reserved_concurrent_executions = 1

  depends_on = [
    aws_cloudwatch_log_group.sync,
    aws_iam_role_policy_attachment.sync,
    aws_iam_role_policy_attachment.logs,
  ]
}

resource "aws_cloudwatch_event_rule" "sync" {
  name                = local.function_name
  description         = "Upload the oldest StreamYard recording that is not in S3 yet"
  schedule_expression = var.schedule_expression
  state               = var.enable_schedule ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "sync" {
  rule = aws_cloudwatch_event_rule.sync.name
  arn  = aws_lambda_function.sync.arn
}

resource "aws_lambda_permission" "schedule" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.sync.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.sync.arn
}
