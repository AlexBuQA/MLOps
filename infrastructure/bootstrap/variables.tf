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
variable "state_bucket" {
  type    = string
  default = "credit-scoring-terraform-state-change-me"
}
