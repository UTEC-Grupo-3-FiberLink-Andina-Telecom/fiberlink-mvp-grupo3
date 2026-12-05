locals {
  tags = { proyecto = "fiberlink", entorno = "mvp", owner = "grupo3" }
}

resource "random_string" "suf" {
  length  = 4
  special = false
  upper   = false
}

module "aws_mocks" {
  source      = "./modules/aws_mocks"
  prefijo     = "fiberlink-${random_string.suf.result}"
  src_root    = "${path.root}/../src/aws"
  alert_email = var.alert_email
}

module "azure_core" {
  source            = "./modules/azure_core"
  rg_name           = var.resource_group_name
  location          = var.location
  sufijo            = "spvh${random_string.suf.result}"
  aws_api_url       = module.aws_mocks.api_url
  aws_api_key       = module.aws_mocks.api_key
  alert_email       = var.alert_email
  plazo_instalacion = var.plazo_instalacion_seg
  fn_identity_name  = var.fn_identity_name
  tags              = local.tags
}

# Canal web de la demo en AWS: consola que llama a la ingesta de Azure (+ tablero de CloudWatch)
module "aws_portal" {
  source    = "./modules/aws_portal"
  prefijo   = "fiberlink-${random_string.suf.result}"
  src_root  = "${path.root}/../src/aws"
  azure_url = module.azure_core.apim_gateway_url
  azure_key = module.azure_core.apim_subscription_key
  mocks_url = module.aws_mocks.api_url
  mocks_key = module.aws_mocks.api_key
  appi_url  = module.azure_core.appinsights_portal_url
}
