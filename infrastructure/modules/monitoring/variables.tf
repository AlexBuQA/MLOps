variable "namespace" {
  type    = string
  default = "monitoring"
}
variable "grafana_admin_password" {
  type      = string
  sensitive = true
  validation {
    condition     = length(var.grafana_admin_password) >= 16
    error_message = "Grafana admin password must contain at least 16 characters."
  }
}
variable "alert_webhook_url" {
  type        = string
  sensitive   = true
  nullable    = true
  default     = null
  description = "Optional HTTPS webhook for externally verifiable Alertmanager delivery"
  validation {
    condition     = var.alert_webhook_url == null || can(regex("^https://", var.alert_webhook_url))
    error_message = "Alert webhook URL must use HTTPS."
  }
}
variable "prometheus_chart_version" {
  type    = string
  default = "65.8.1"
}
variable "loki_chart_version" {
  type    = string
  default = "6.24.0"
}
variable "promtail_chart_version" {
  type    = string
  default = "6.16.6"
}
