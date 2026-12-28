variable "environment" {
  type    = string
  default = "staging"
}
variable "yc_token" {
  type      = string
  sensitive = true
  default   = ""
}
variable "cloud_id" {
  type = string
}
variable "folder_id" {
  type = string
}
variable "api_allowed_cidrs" {
  type        = list(string)
  description = "Administrator CIDRs for Kubernetes API; set your office/VPN IP /32"
}
variable "primary_zone" {
  type    = string
  default = "ru-central1-a"
}
variable "node_group_zone" {
  type        = string
  default     = "ru-central1-d"
  description = "Node group zone; kept separate from the master zone for quota isolation"
}
variable "bucket_prefix" {
  type    = string
  default = "credit-scoring-change-me"
}
variable "kubeconfig_path" {
  type    = string
  default = "~/.kube/config"
}
variable "enable_monitoring" {
  type    = bool
  default = false
}
variable "grafana_admin_password" {
  type        = string
  sensitive   = true
  nullable    = true
  default     = null
  description = "Required with at least 16 characters when monitoring is enabled"
  validation {
    condition     = !var.enable_monitoring || try(length(var.grafana_admin_password) >= 16, false)
    error_message = "Set TF_VAR_grafana_admin_password to a secret with at least 16 characters when monitoring is enabled."
  }
}
variable "alert_webhook_url" {
  type        = string
  sensitive   = true
  nullable    = true
  default     = null
  description = "Optional HTTPS webhook for Alertmanager; supplied via TF_VAR_alert_webhook_url"
}
variable "cpu_min_nodes" {
  type    = number
  default = 1
}
variable "cpu_max_nodes" {
  type    = number
  default = 3
}
variable "cpu_cores" {
  type    = number
  default = 2
}
variable "cpu_memory" {
  type    = number
  default = 4
}
variable "cpu_disk_type" {
  type        = string
  default     = "network-hdd"
  description = "CPU boot disk type; HDD avoids exhausted network-ssd quotas in staging"
}
variable "gpu_enabled" {
  type    = bool
  default = false
}
variable "gpu_node_count" {
  type    = number
  default = 1
}
