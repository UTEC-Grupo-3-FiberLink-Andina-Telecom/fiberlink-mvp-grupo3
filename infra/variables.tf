variable "subscription_id" {
  description = "Suscripción de Azure del curso"
  type        = string
}

variable "resource_group_name" {
  description = "Resource group asignado por el curso (los permisos de OIDC se limitan a él)"
  type        = string
  default     = "rg-prg-arq-multinube"
}

variable "location" {
  description = "Región de Azure"
  type        = string
  default     = "eastus2"
}

variable "aws_region" {
  description = "Región de AWS"
  type        = string
  default     = "us-east-1"
}

variable "alert_email" {
  description = "Correos para presupuestos y avisos de la demo, separados por coma (los 6 integrantes del Grupo 3)"
  type        = string
}

variable "plazo_instalacion_seg" {
  description = "Temporizador de la demo (en producción: 24 h alerta, 72 h escala)"
  type        = number
  default     = 120
}

variable "fn_identity_name" {
  description = "Identidad administrada de la Function y APIM (la crea scripts/bootstrap_azure.sh)"
  type        = string
  default     = "id-fn-fiberlink-mvp"
}
