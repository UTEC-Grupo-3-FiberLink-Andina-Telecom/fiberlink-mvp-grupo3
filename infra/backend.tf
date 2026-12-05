# Configuración parcial: los valores llegan con -backend-config desde el pipeline (variables del repo).
terraform {
  backend "azurerm" {
    use_oidc         = true
    use_azuread_auth = true
  }
}
