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
