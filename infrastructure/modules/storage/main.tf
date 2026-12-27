resource "yandex_storage_bucket" "models" {
  bucket        = "${var.bucket_prefix}-models-${var.environment}"
  folder_id     = var.folder_id
  force_destroy = false
  versioning { enabled = true }
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
  lifecycle_rule {
    id      = "retain-old-model-versions"
    enabled = true
    noncurrent_version_expiration { days = 90 }
  }
}

resource "yandex_storage_bucket" "dvc" {
  bucket        = "${var.bucket_prefix}-dvc-${var.environment}"
  folder_id     = var.folder_id
  force_destroy = false
  versioning { enabled = true }
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
}
