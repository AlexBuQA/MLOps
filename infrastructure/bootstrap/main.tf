# Одноразовый bootstrap с локальным state. Замените имя bucket на глобально уникальное
# и синхронизируйте его с backend-блоками environments/*/versions.tf.
resource "yandex_storage_bucket" "terraform_state" {
  bucket        = var.state_bucket
  folder_id     = var.folder_id
  force_destroy = false
  versioning { enabled = true }
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
}
