terraform {
  required_version = ">= 1.10"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.30" }
    time    = { source = "hashicorp/time", version = "~> 0.12" }
  }
}

data "azurerm_client_config" "actual" {}

data "azurerm_resource_group" "rg" {
  name = var.rg_name
}

locals {
  rg  = data.azurerm_resource_group.rg.name
  loc = var.location
}

# ---------- Bus de eventos de negocio (EDA) ----------
resource "azurerm_servicebus_namespace" "sb" {
  name                = "sb-fiberlink-${var.sufijo}"
  resource_group_name = local.rg
  location            = local.loc
  sku                 = "Standard"
  minimum_tls_version = "1.2"
  local_auth_enabled  = false
  tags                = var.tags
}

resource "azurerm_servicebus_topic" "alta" {
  name                                    = "alta-eventos"
  namespace_id                            = azurerm_servicebus_namespace.sb.id
  requires_duplicate_detection            = true
  duplicate_detection_history_time_window = "PT10M"
}

resource "azurerm_servicebus_topic" "estado" {
  name         = "estado-servicio"
  namespace_id = azurerm_servicebus_namespace.sb.id
}

resource "azurerm_servicebus_subscription" "orquestador" {
  name                                 = "orquestador"
  topic_id                             = azurerm_servicebus_topic.alta.id
  max_delivery_count                   = 5
  dead_lettering_on_message_expiration = true
}

resource "azurerm_servicebus_subscription" "auditoria" {
  name               = "auditoria"
  topic_id           = azurerm_servicebus_topic.estado.id
  max_delivery_count = 5
}

# ---------- Estado único (un solo Cosmos DB, serverless) ----------
resource "azurerm_cosmosdb_account" "cos" {
  name                          = "cos-fiberlink-${var.sufijo}"
  resource_group_name           = local.rg
  location                      = local.loc
  offer_type                    = "Standard"
  kind                          = "GlobalDocumentDB"
  local_authentication_disabled = true
  tags                          = var.tags

  capabilities {
    name = "EnableServerless"
  }

  consistency_policy {
    consistency_level = "Session"
  }

  geo_location {
    location          = local.loc
    failover_priority = 0
  }
}

resource "azurerm_cosmosdb_sql_database" "db" {
  name                = "fiberlink"
  resource_group_name = local.rg
  account_name        = azurerm_cosmosdb_account.cos.name
}

resource "azurerm_cosmosdb_sql_container" "estado" {
  name                = "estado"
  resource_group_name = local.rg
  account_name        = azurerm_cosmosdb_account.cos.name
  database_name       = azurerm_cosmosdb_sql_database.db.name
  partition_key_paths = ["/idServicio"]
}

resource "azurerm_cosmosdb_sql_container" "claves" {
  name                = "claves"
  resource_group_name = local.rg
  account_name        = azurerm_cosmosdb_account.cos.name
  database_name       = azurerm_cosmosdb_sql_database.db.name
  partition_key_paths = ["/id"]
  default_ttl         = 604800
}

resource "azurerm_cosmosdb_sql_container" "leases" {
  name                = "leases"
  resource_group_name = local.rg
  account_name        = azurerm_cosmosdb_account.cos.name
  database_name       = azurerm_cosmosdb_sql_database.db.name
  partition_key_paths = ["/id"]
}

# ---------- Almacenamiento (task hub de Durable + paquete de despliegue) ----------
resource "azurerm_storage_account" "st" {
  name                            = "stfl${var.sufijo}"
  resource_group_name             = local.rg
  location                        = local.loc
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  tags                            = var.tags
}

resource "azurerm_storage_container" "deploy" {
  name               = "deploymentpackage"
  storage_account_id = azurerm_storage_account.st.id
}

# ---------- Observabilidad ----------
resource "azurerm_log_analytics_workspace" "law" {
  name                = "law-fiberlink-${var.sufijo}"
  resource_group_name = local.rg
  location            = local.loc
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = var.tags
}

resource "azurerm_application_insights" "ai" {
  name                = "appi-fiberlink-${var.sufijo}"
  resource_group_name = local.rg
  location            = local.loc
  workspace_id        = azurerm_log_analytics_workspace.law.id
  application_type    = "web"
  tags                = var.tags
}

# ---------- Secretos ----------
resource "azurerm_key_vault" "kv" {
  name                       = "kv-fl-${var.sufijo}"
  resource_group_name        = local.rg
  location                   = local.loc
  tenant_id                  = data.azurerm_client_config.actual.tenant_id
  sku_name                   = "standard"
  enable_rbac_authorization  = true
  purge_protection_enabled   = false
  soft_delete_retention_days = 7
  tags                       = var.tags
}

resource "azurerm_role_assignment" "kv_pipeline" {
  scope                = azurerm_key_vault.kv.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.actual.object_id
}

resource "time_sleep" "rbac" {
  depends_on      = [azurerm_role_assignment.kv_pipeline]
  create_duration = "60s"
}

resource "azurerm_key_vault_secret" "aws_key" {
  name         = "aws-api-key"
  value        = var.aws_api_key
  key_vault_id = azurerm_key_vault.kv.id
  depends_on   = [time_sleep.rbac]
}

# ---------- Function App «orquestador» (Flex Consumption) ----------
resource "azurerm_service_plan" "plan" {
  name                = "asp-fiberlink-${var.sufijo}"
  resource_group_name = local.rg
  location            = local.loc
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = var.tags
}

resource "azurerm_function_app_flex_consumption" "fn" {
  name                        = "func-fiberlink-${var.sufijo}"
  resource_group_name         = local.rg
  location                    = local.loc
  service_plan_id             = azurerm_service_plan.plan.id
  storage_container_type      = "blobContainer"
  storage_container_endpoint  = "${azurerm_storage_account.st.primary_blob_endpoint}${azurerm_storage_container.deploy.name}"
  storage_authentication_type = "StorageAccountConnectionString"
  storage_access_key          = azurerm_storage_account.st.primary_access_key
  runtime_name                = "python"
  runtime_version             = "3.11"
  maximum_instance_count      = 40
  instance_memory_in_mb       = 2048
  tags                        = var.tags

  identity {
    type = "SystemAssigned"
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.ai.connection_string
  }

  app_settings = {
    SB__fullyQualifiedNamespace = "${azurerm_servicebus_namespace.sb.name}.servicebus.windows.net"
    COSMOS__accountEndpoint     = azurerm_cosmosdb_account.cos.endpoint
    COSMOS_ENDPOINT             = azurerm_cosmosdb_account.cos.endpoint
    COSMOS_DB                   = azurerm_cosmosdb_sql_database.db.name
    AWS_API_URL                 = var.aws_api_url
    AWS_API_KEY                 = "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault_secret.aws_key.versionless_id})"
    PLAZO_INSTALACION_SEG       = tostring(var.plazo_instalacion)
    CB_UMBRAL_FALLAS            = "1"
    CB_ABIERTO_SEG              = "60"
  }
}

locals {
  fn_principal = azurerm_function_app_flex_consumption.fn.identity[0].principal_id
}

resource "azurerm_role_assignment" "fn_sb_recv" {
  scope                = azurerm_servicebus_namespace.sb.id
  role_definition_name = "Azure Service Bus Data Receiver"
  principal_id         = local.fn_principal
}

resource "azurerm_role_assignment" "fn_sb_send" {
  scope                = azurerm_servicebus_namespace.sb.id
  role_definition_name = "Azure Service Bus Data Sender"
  principal_id         = local.fn_principal
}

resource "azurerm_role_assignment" "fn_kv" {
  scope                = azurerm_key_vault.kv.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = local.fn_principal
}

resource "azurerm_role_assignment" "fn_st" {
  scope                = azurerm_storage_account.st.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = local.fn_principal
}

resource "azurerm_cosmosdb_sql_role_assignment" "fn_cos" {
  resource_group_name = local.rg
  account_name        = azurerm_cosmosdb_account.cos.name
  role_definition_id  = "${azurerm_cosmosdb_account.cos.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002"
  principal_id        = local.fn_principal
  scope               = azurerm_cosmosdb_account.cos.id
}

data "azurerm_function_app_host_keys" "keys" {
  name                = azurerm_function_app_flex_consumption.fn.name
  resource_group_name = local.rg
}

# ---------- API Management (API Gateway del alta) ----------
resource "azurerm_api_management" "apim" {
  name                = "apim-fl-${var.sufijo}"
  resource_group_name = local.rg
  location            = local.loc
  publisher_name      = "FiberLink Grupo 3"
  publisher_email     = var.alert_email
  sku_name            = "Consumption_0"
  tags                = var.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "apim_sb" {
  scope                = azurerm_servicebus_namespace.sb.id
  role_definition_name = "Azure Service Bus Data Sender"
  principal_id         = azurerm_api_management.apim.identity[0].principal_id
}

resource "azurerm_api_management_named_value" "fnkey" {
  name                = "fn-key"
  resource_group_name = local.rg
  api_management_name = azurerm_api_management.apim.name
  display_name        = "fn-key"
  value               = data.azurerm_function_app_host_keys.keys.default_function_key
  secret              = true
}

resource "azurerm_api_management_api" "alta" {
  name                  = "alta"
  resource_group_name   = local.rg
  api_management_name   = azurerm_api_management.apim.name
  revision              = "1"
  display_name          = "Alta del servicio"
  path                  = "alta"
  protocols             = ["https"]
  subscription_required = true
}

resource "azurerm_api_management_api_operation" "op" {
  for_each            = { contratos = "POST", instalaciones = "POST" }
  operation_id        = each.key
  api_name            = azurerm_api_management_api.alta.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = local.rg
  display_name        = each.key
  method              = each.value
  url_template        = "/${each.key}"
}

resource "azurerm_api_management_api_operation_policy" "publica" {
  for_each            = { contratos = "ContratoFirmado", instalaciones = "InstalacionCompletada" }
  api_name            = azurerm_api_management_api.alta.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = local.rg
  operation_id        = azurerm_api_management_api_operation.op[each.key].operation_id
  xml_content = templatefile("${path.module}/politica_publica.xml", {
    namespace = azurerm_servicebus_namespace.sb.name
    etiqueta  = each.value
  })
}

resource "azurerm_api_management_api_operation" "estado" {
  operation_id        = "estado"
  api_name            = azurerm_api_management_api.alta.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = local.rg
  display_name        = "Estado del servicio"
  method              = "GET"
  url_template        = "/estado/{idServicio}"

  template_parameter {
    name     = "idServicio"
    type     = "string"
    required = true
  }
}

resource "azurerm_api_management_api_operation_policy" "estado" {
  api_name            = azurerm_api_management_api.alta.name
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = local.rg
  operation_id        = azurerm_api_management_api_operation.estado.operation_id
  xml_content         = <<-XML
    <policies>
      <inbound>
        <base />
        <set-backend-service base-url="https://${azurerm_function_app_flex_consumption.fn.default_hostname}/api" />
        <set-header name="x-functions-key" exists-action="override"><value>{{fn-key}}</value></set-header>
      </inbound>
      <backend><base /></backend>
      <outbound><base /></outbound>
      <on-error><base /></on-error>
    </policies>
  XML
  depends_on          = [azurerm_api_management_named_value.fnkey]
}

resource "azurerm_api_management_subscription" "demo" {
  display_name        = "demo-e2e"
  api_management_name = azurerm_api_management.apim.name
  resource_group_name = local.rg
  api_id              = replace(azurerm_api_management_api.alta.id, "/;rev=.*/", "")
  state               = "active"
}

# ---------- FinOps: presupuesto del resource group ----------
resource "azurerm_consumption_budget_resource_group" "mvp" {
  name              = "presupuesto-fiberlink-mvp"
  resource_group_id = data.azurerm_resource_group.rg.id
  amount            = 20
  time_grain        = "Monthly"

  time_period {
    start_date = "2026-12-01T00:00:00Z"
  }

  notification {
    enabled        = true
    threshold      = 80
    operator       = "GreaterThan"
    contact_emails = [var.alert_email]
  }
}
