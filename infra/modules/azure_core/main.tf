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

resource "azurerm_storage_table" "estado" {
  name                 = "estado"
  storage_account_name = azurerm_storage_account.st.name
}

resource "azurerm_storage_table" "claves" {
  name                 = "claves"
  storage_account_name = azurerm_storage_account.st.name
}

# Traza del recorrido de cada alta (la lee la consola de demo)
resource "azurerm_storage_table" "traza" {
  name                 = "traza"
  storage_account_name = azurerm_storage_account.st.name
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

locals {
  correos = [for c in split(",", var.alert_email) : trimspace(c) if trimspace(c) != ""]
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

# Los roles de datos se asignan una vez en el bootstrap (scripts/bootstrap_azure.sh):
# la cuenta del curso no puede delegar «RBAC Administrator» al pipeline (condición ABAC).
# Pipeline: Key Vault Secrets Officer en el RG. Function: identidad id-fn-fiberlink-mvp
# con SB Sender/Receiver, KV Secrets User y Storage Blob/Queue/Table.
data "azurerm_user_assigned_identity" "fn" {
  name                = var.fn_identity_name
  resource_group_name = local.rg
}

resource "time_sleep" "rbac" {
  depends_on      = [azurerm_key_vault.kv]
  create_duration = "30s"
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
    type         = "UserAssigned"
    identity_ids = [data.azurerm_user_assigned_identity.fn.id]
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.ai.connection_string
  }

  app_settings = {
    SB__fullyQualifiedNamespace = "${azurerm_servicebus_namespace.sb.name}.servicebus.windows.net"
    SB__credential              = "managedidentity"
    SB__clientId                = data.azurerm_user_assigned_identity.fn.client_id
    AZURE_CLIENT_ID             = data.azurerm_user_assigned_identity.fn.client_id
    TABLE_ENDPOINT              = azurerm_storage_account.st.primary_table_endpoint
    AWS_API_URL                 = var.aws_api_url
    KV_URI                      = azurerm_key_vault.kv.vault_uri
    AWS_API_KEY_SECRET          = azurerm_key_vault_secret.aws_key.name
    PLAZO_INSTALACION_SEG       = tostring(var.plazo_instalacion)
    CB_UMBRAL_FALLAS            = "1"
    CB_ABIERTO_SEG              = "60"
  }
}

data "azurerm_function_app_host_keys" "keys" {
  name                = azurerm_function_app_flex_consumption.fn.name
  resource_group_name = local.rg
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
    contact_emails = local.correos
  }
}
