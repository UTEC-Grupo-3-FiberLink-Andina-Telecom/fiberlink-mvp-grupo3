terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.80" }
    archive = { source = "hashicorp/archive", version = "~> 2.6" }
  }
}

# Consola de demo (canal web en AWS): una Lambda sirve la página y hace de backend-for-frontend.
# Las claves de Azure y de los sistemas simulados quedan en la Lambda; el navegador no las recibe.
data "aws_region" "actual" {}

data "aws_iam_policy_document" "asumir" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "portal" {
  name               = "${var.prefijo}-portal"
  assume_role_policy = data.aws_iam_policy_document.asumir.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.portal.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# La consola muestra invocaciones y errores de las Lambdas sin que el jurado inicie sesión en AWS
data "aws_iam_policy_document" "metricas" {
  statement {
    actions   = ["cloudwatch:GetMetricData"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "metricas" {
  name   = "leer-metricas"
  role   = aws_iam_role.portal.id
  policy = data.aws_iam_policy_document.metricas.json
}

data "archive_file" "zip" {
  type        = "zip"
  source_dir  = "${var.src_root}/portal"
  output_path = "${path.root}/.build/portal.zip"
}

resource "aws_cloudwatch_log_group" "lg" {
  name              = "/aws/lambda/${var.prefijo}-portal"
  retention_in_days = 7
}

resource "aws_lambda_function" "portal" {
  function_name    = "${var.prefijo}-portal"
  role             = aws_iam_role.portal.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.zip.output_path
  source_code_hash = data.archive_file.zip.output_base64sha256
  timeout          = 20
  memory_size      = 128

  environment {
    variables = {
      AZURE_URL = var.azure_url
      AZURE_KEY = var.azure_key
      MOCKS_URL = var.mocks_url
      MOCKS_KEY = var.mocks_key
      APPI_URL  = var.appi_url
      PREFIJO   = var.prefijo
      CW_URL    = "https://${data.aws_region.actual.name}.console.aws.amazon.com/cloudwatch/home?region=${data.aws_region.actual.name}#dashboards/dashboard/${var.prefijo}-mvp"
    }
  }

  depends_on = [aws_cloudwatch_log_group.lg]
}

# API Gateway HTTP: pública para la demo, con límite de tráfico (la consola solo acepta idServicio DEMO-*)
resource "aws_apigatewayv2_api" "portal" {
  name          = "${var.prefijo}-consola-demo"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "portal" {
  api_id                 = aws_apigatewayv2_api.portal.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.portal.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "todo" {
  api_id    = aws_apigatewayv2_api.portal.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.portal.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.portal.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = 5
    throttling_burst_limit = 10
  }
}

resource "aws_lambda_permission" "api" {
  statement_id  = "api-consola"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.portal.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.portal.execution_arn}/*/*"
}

# Observabilidad en AWS: tablero con invocaciones, errores y duración de cada Lambda y del API simulado
locals {
  lambdas = concat([for s in ["inventario", "oss", "facturacion", "notificaciones"] : "${var.prefijo}-${s}"], ["${var.prefijo}-portal"])
  region  = data.aws_region.actual.name
}

resource "aws_cloudwatch_dashboard" "mvp" {
  dashboard_name = "${var.prefijo}-mvp"
  dashboard_body = jsonencode({
    widgets = [
      {
        type = "metric", x = 0, y = 0, width = 12, height = 6
        properties = {
          title   = "Invocaciones por Lambda", region = local.region, stat = "Sum", period = 60, view = "timeSeries"
          metrics = [for f in local.lambdas : ["AWS/Lambda", "Invocations", "FunctionName", f]]
        }
      },
      {
        type = "metric", x = 12, y = 0, width = 12, height = 6
        properties = {
          title   = "Errores por Lambda", region = local.region, stat = "Sum", period = 60, view = "timeSeries"
          metrics = [for f in local.lambdas : ["AWS/Lambda", "Errors", "FunctionName", f]]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 12, height = 6
        properties = {
          title   = "Duración p95 (ms)", region = local.region, stat = "p95", period = 60, view = "timeSeries"
          metrics = [for f in local.lambdas : ["AWS/Lambda", "Duration", "FunctionName", f]]
        }
      },
      {
        type = "metric", x = 12, y = 6, width = 12, height = 6
        properties = {
          title = "API de sistemas simulados: 4XX / 5XX", region = local.region, stat = "Sum", period = 60, view = "timeSeries"
          metrics = [
            ["AWS/ApiGateway", "4XXError", "ApiName", "${var.prefijo}-dc-simulado"],
            ["AWS/ApiGateway", "5XXError", "ApiName", "${var.prefijo}-dc-simulado"],
            ["AWS/ApiGateway", "Count", "ApiName", "${var.prefijo}-dc-simulado"]
          ]
        }
      },
      {
        type = "log", x = 0, y = 12, width = 24, height = 6
        properties = {
          title  = "Cobros repetidos rechazados por Idempotency-Key"
          region = local.region
          query  = "SOURCE '/aws/lambda/${var.prefijo}-facturacion' | fields @timestamp, @message | filter @message like /cargo_repetido/ | sort @timestamp desc | limit 20"
        }
      }
    ]
  })
}
