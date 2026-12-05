output "url" {
  description = "URL de la consola de demo"
  value       = aws_apigatewayv2_stage.default.invoke_url
}

output "dashboard_url" {
  description = "Tablero de CloudWatch del MVP"
  value       = "https://${local.region}.console.aws.amazon.com/cloudwatch/home?region=${local.region}#dashboards/dashboard/${aws_cloudwatch_dashboard.mvp.dashboard_name}"
}
