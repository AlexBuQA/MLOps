output "cluster_id" { value = module.kubernetes.cluster_id }
output "cluster_endpoint" { value = module.kubernetes.external_endpoint }
output "models_bucket" { value = module.storage.models_bucket }
output "dvc_bucket" { value = module.storage.dvc_bucket }
output "network_id" { value = module.network.network_id }
