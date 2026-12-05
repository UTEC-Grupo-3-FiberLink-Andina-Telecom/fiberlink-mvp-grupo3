output "function_app_name" {
  value = azurerm_function_app_flex_consumption.fn.name
}

output "apim_gateway_url" {
  value = "${azurerm_api_management.apim.gateway_url}/alta"
}

output "apim_subscription_key" {
  value     = azurerm_api_management_subscription.demo.primary_key
  sensitive = true
}

output "appinsights_portal_url" {
  description = "Application Insights en el portal de Azure"
  value       = "https://portal.azure.com/#resource${azurerm_application_insights.ai.id}/overview"
}
