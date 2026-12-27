terraform {
  required_version = ">= 1.9.0, < 2.0.0"
  required_providers {
    yandex = { source = "yandex-cloud/yandex", version = "~> 0.135" }
  }
}

provider "yandex" {
  token     = var.yc_token
  cloud_id  = var.cloud_id
  folder_id = var.folder_id
  zone      = "ru-central1-a"
}
