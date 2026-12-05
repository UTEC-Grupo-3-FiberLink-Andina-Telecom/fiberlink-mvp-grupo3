variable "rg_name" {
  description = "Resource group del MVP"
  type        = string
}

variable "location" {
  description = "Región"
  type        = string
}

variable "sufijo" {
  description = "Sufijo único de nombres"
  type        = string
}

variable "aws_api_url" {
  description = "URL del API Gateway de los sistemas simulados"
  type        = string
}

variable "aws_api_key" {
  description = "API key de los sistemas simulados (se guarda en Key Vault)"
  type        = string
  sensitive   = true
}

variable "alert_email" {
  description = "Correos de alertas separados por coma"
  type        = string
}

variable "plazo_instalacion" {
  description = "Temporizador de la demo en segundos"
  type        = number
}

variable "tags" {
  description = "Etiquetas obligatorias (FinOps)"
  type        = map(string)
}

variable "fn_identity_name" {
  description = "Identidad administrada (creada en el bootstrap) que usan la Function y APIM"
  type        = string
}
