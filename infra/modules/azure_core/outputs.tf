# Rama de adaptación: la entrada es la Function «ingesta» (sin API Management).
# Se conservan los nombres de salida para no cambiar los workflows.
output "function_app_name" {
  value = azurerm_function_app_flex_consumption.fn.name
}

output "apim_gateway_url" {
  description = "URL base de la ingesta HTTP (reemplaza a API Management)"
  value       = "https://${azurerm_function_app_flex_consumption.fn.default_hostname}/api"
}

output "apim_subscription_key" {
  description = "Clave de función de la ingesta"
  value       = data.azurerm_function_app_host_keys.keys.default_function_key
  sensitive   = true
}

output "appinsights_portal_url" {
  description = "Application Insights en el portal de Azure"
  value       = "https://portal.azure.com/#resource${azurerm_application_insights.ai.id}/overview"
}
