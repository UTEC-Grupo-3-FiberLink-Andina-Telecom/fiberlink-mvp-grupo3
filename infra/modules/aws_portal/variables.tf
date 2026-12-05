variable "prefijo" {
  description = "Prefijo de nombres en AWS"
  type        = string
}

variable "src_root" {
  description = "Carpeta del código de las Lambdas"
  type        = string
}

variable "azure_url" {
  description = "URL base de la ingesta HTTP en Azure"
  type        = string
}

variable "azure_key" {
  description = "Clave de función de la ingesta (queda solo en la Lambda)"
  type        = string
  sensitive   = true
}

variable "mocks_url" {
  description = "URL del API de sistemas simulados"
  type        = string
}

variable "mocks_key" {
  description = "API key de los sistemas simulados (queda solo en la Lambda)"
  type        = string
  sensitive   = true
}

variable "appi_url" {
  description = "Enlace a Application Insights en el portal de Azure"
  type        = string
}
