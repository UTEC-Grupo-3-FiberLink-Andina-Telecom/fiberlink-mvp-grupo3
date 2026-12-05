output "function_app_name" {
  value = module.azure_core.function_app_name
}

output "apim_gateway_url" {
  value = module.azure_core.apim_gateway_url
}

output "apim_subscription_key" {
  value     = module.azure_core.apim_subscription_key
  sensitive = true
}

output "aws_api_url" {
  value = module.aws_mocks.api_url
}

output "aws_api_key" {
  value     = module.aws_mocks.api_key
  sensitive = true
}

output "consola_demo_url" {
  description = "URL de la consola de demo del MVP"
  value       = module.aws_portal.url
}

output "cloudwatch_dashboard_url" {
  value = module.aws_portal.dashboard_url
}

output "appinsights_url" {
  value = module.azure_core.appinsights_portal_url
}
