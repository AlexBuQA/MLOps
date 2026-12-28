module "network" {
  source            = "../../modules/network"
  name              = "credit-scoring"
  environment       = var.environment
  api_allowed_cidrs = var.api_allowed_cidrs
}

module "kubernetes" {
  source            = "../../modules/kubernetes"
  cluster_name      = "credit-scoring-${var.environment}"
  environment       = var.environment
  folder_id         = var.folder_id
  network_id        = module.network.network_id
  subnet_ids        = module.network.subnet_ids
  security_group_id = module.network.security_group_id
  primary_zone      = var.primary_zone
  node_group_zone   = var.node_group_zone
  cpu_min_nodes     = var.cpu_min_nodes
  cpu_max_nodes     = var.cpu_max_nodes
  cpu_cores         = var.cpu_cores
  cpu_memory        = var.cpu_memory
  cpu_disk_type     = var.cpu_disk_type
  gpu_enabled       = var.gpu_enabled
  gpu_node_count    = var.gpu_node_count
}

module "storage" {
  source        = "../../modules/storage"
  bucket_prefix = var.bucket_prefix
  environment   = var.environment
  folder_id     = var.folder_id
}

# Включайте только после получения kubeconfig для созданного кластера.
module "monitoring" {
  count                  = var.enable_monitoring ? 1 : 0
  source                 = "../../modules/monitoring"
  grafana_admin_password = var.grafana_admin_password
  alert_webhook_url      = var.alert_webhook_url
  depends_on             = [module.kubernetes]
}
