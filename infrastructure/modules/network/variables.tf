variable "name" {
  type = string
}
variable "environment" {
  type = string
}
variable "api_allowed_cidrs" {
  type        = list(string)
  description = "Administrator CIDRs allowed to access Kubernetes API; do not use 0.0.0.0/0 in production"
}
variable "pod_service_cidrs" {
  type        = list(string)
  description = "Pod and service CIDRs used by the cluster"
  default     = ["10.96.0.0/16", "10.112.0.0/12"]
}
variable "subnets" {
  type = map(string)
  default = {
    "ru-central1-a" = "10.10.0.0/24"
    "ru-central1-b" = "10.11.0.0/24"
    "ru-central1-d" = "10.12.0.0/24"

  }
}
