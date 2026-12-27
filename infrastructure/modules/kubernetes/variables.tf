variable "cluster_name" {
  type = string
}
variable "environment" {
  type = string
}
variable "folder_id" {
  type = string
}
variable "network_id" {
  type = string
}
variable "security_group_id" {
  type = string
}
variable "subnet_ids" {
  type = map(string)
}
variable "primary_zone" {
  type    = string
  default = "ru-central1-a"
}
variable "kubernetes_version" {
  type    = string
  default = "1.35"
}
variable "cpu_cores" {
  type    = number
  default = 4
}
variable "cpu_memory" {
  type    = number
  default = 8
}
variable "cpu_disk_type" {
  type        = string
  default     = "network-ssd"
  description = "CPU node boot disk type; override when a zone-specific SSD quota is exhausted"
}
variable "cpu_min_nodes" {
  type    = number
  default = 2
}
variable "cpu_max_nodes" {
  type    = number
  default = 6
}
variable "gpu_enabled" {
  type    = bool
  default = false
}
variable "gpu_node_count" {
  type    = number
  default = 1
}

variable "node_group_zone" {
  type        = string
  default     = null
  description = "Optional independent zone for CPU/GPU node groups when the master zone quota is exhausted"
}
