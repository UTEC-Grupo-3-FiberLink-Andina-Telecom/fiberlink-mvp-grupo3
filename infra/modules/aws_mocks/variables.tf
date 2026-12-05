variable "prefijo" {
  description = "Prefijo de nombres (fiberlink-xxxx)"
  type        = string
}

variable "src_root" {
  description = "Carpeta con el código de las Lambdas"
  type        = string
}

variable "alert_email" {
  description = "Correo para avisos SNS y presupuesto"
  type        = string
}
