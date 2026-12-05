output "api_url" {
  value = aws_api_gateway_stage.mvp.invoke_url
}

output "api_key" {
  value     = aws_api_gateway_api_key.azure.value
  sensitive = true
}
