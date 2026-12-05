terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 5.80" }
    archive = { source = "hashicorp/archive", version = "~> 2.6" }
  }
}

locals {
  sistemas = ["inventario", "oss", "facturacion", "notificaciones"]
}

# Libro de cargos: prueba que cada alta se cobra una sola vez
resource "aws_dynamodb_table" "cargos" {
  name         = "${var.prefijo}-cargos"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "idServicio"
  range_key    = "registro"

  attribute {
    name = "idServicio"
    type = "S"
  }

  attribute {
    name = "registro"
    type = "S"
  }
}

resource "aws_sns_topic" "avisos" {
  name = "${var.prefijo}-avisos"
}

locals {
  correos = [for c in split(",", var.alert_email) : trimspace(c) if trimspace(c) != ""]
}

# Cada integrante recibe un correo de AWS y debe confirmar la suscripción.
resource "aws_sns_topic_subscription" "correo" {
  for_each  = toset(local.correos)
  topic_arn = aws_sns_topic.avisos.arn
  protocol  = "email"
  endpoint  = each.value
}

data "aws_iam_policy_document" "asumir" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.prefijo}-lambda"
  assume_role_policy = data.aws_iam_policy_document.asumir.json
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "datos" {
  statement {
    actions   = ["dynamodb:PutItem", "dynamodb:Query"]
    resources = [aws_dynamodb_table.cargos.arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.avisos.arn]
  }
}

resource "aws_iam_role_policy" "datos" {
  name   = "datos-minimos"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.datos.json
}

data "archive_file" "zip" {
  for_each    = toset(local.sistemas)
  type        = "zip"
  source_dir  = "${var.src_root}/${each.key}"
  output_path = "${path.root}/.build/${each.key}.zip"
}

resource "aws_cloudwatch_log_group" "lg" {
  for_each          = toset(local.sistemas)
  name              = "/aws/lambda/${var.prefijo}-${each.key}"
  retention_in_days = 7
}

resource "aws_lambda_function" "fn" {
  for_each         = toset(local.sistemas)
  function_name    = "${var.prefijo}-${each.key}"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.zip[each.key].output_path
  source_code_hash = data.archive_file.zip[each.key].output_base64sha256
  timeout          = 15
  memory_size      = 128

  environment {
    variables = {
      TABLA_CARGOS = aws_dynamodb_table.cargos.name
      TOPIC_ARN    = aws_sns_topic.avisos.arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.lg]
}

# API Gateway REST: simula el borde del DC; API key obligatoria y plan de uso
resource "aws_api_gateway_rest_api" "api" {
  name = "${var.prefijo}-dc-simulado"
  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_resource" "sistema" {
  for_each    = toset(local.sistemas)
  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_rest_api.api.root_resource_id
  path_part   = each.key
}

resource "aws_api_gateway_resource" "proxy" {
  for_each    = toset(local.sistemas)
  rest_api_id = aws_api_gateway_rest_api.api.id
  parent_id   = aws_api_gateway_resource.sistema[each.key].id
  path_part   = "{proxy+}"
}

resource "aws_api_gateway_method" "any" {
  for_each         = toset(local.sistemas)
  rest_api_id      = aws_api_gateway_rest_api.api.id
  resource_id      = aws_api_gateway_resource.proxy[each.key].id
  http_method      = "ANY"
  authorization    = "NONE"
  api_key_required = true
}

resource "aws_api_gateway_integration" "lambda" {
  for_each                = toset(local.sistemas)
  rest_api_id             = aws_api_gateway_rest_api.api.id
  resource_id             = aws_api_gateway_resource.proxy[each.key].id
  http_method             = aws_api_gateway_method.any[each.key].http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.fn[each.key].invoke_arn
}

resource "aws_lambda_permission" "apigw" {
  for_each      = toset(local.sistemas)
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.api.execution_arn}/*/*"
}

resource "aws_api_gateway_deployment" "dep" {
  rest_api_id = aws_api_gateway_rest_api.api.id
  triggers = {
    redeploy = sha1(jsonencode([
      [for k in local.sistemas : aws_api_gateway_method.any[k].id],
      [for k in local.sistemas : aws_api_gateway_integration.lambda[k].id],
    ]))
  }
  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "mvp" {
  rest_api_id   = aws_api_gateway_rest_api.api.id
  deployment_id = aws_api_gateway_deployment.dep.id
  stage_name    = "mvp"
}

resource "aws_api_gateway_usage_plan" "plan" {
  name = "${var.prefijo}-plan"
  api_stages {
    api_id = aws_api_gateway_rest_api.api.id
    stage  = aws_api_gateway_stage.mvp.stage_name
  }
  throttle_settings {
    rate_limit  = 20
    burst_limit = 40
  }
  quota_settings {
    limit  = 10000
    period = "DAY"
  }
}

resource "aws_api_gateway_api_key" "azure" {
  name = "${var.prefijo}-azure"
}

resource "aws_api_gateway_usage_plan_key" "k" {
  key_id        = aws_api_gateway_api_key.azure.id
  key_type      = "API_KEY"
  usage_plan_id = aws_api_gateway_usage_plan.plan.id
}

# FinOps: presupuesto mensual con alerta al 80 %
resource "aws_budgets_budget" "mvp" {
  name         = "${var.prefijo}-presupuesto"
  budget_type  = "COST"
  limit_amount = "20"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = local.correos
  }
}
