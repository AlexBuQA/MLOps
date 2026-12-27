resource "yandex_iam_service_account" "cluster" {
  name = "${var.cluster_name}-master"
}

resource "yandex_iam_service_account" "nodes" {
  name = "${var.cluster_name}-nodes"
}

resource "yandex_resourcemanager_folder_iam_member" "cluster_roles" {
  for_each  = toset(["k8s.clusters.agent", "vpc.publicAdmin"])
  folder_id = var.folder_id
  role      = each.value
  member    = "serviceAccount:${yandex_iam_service_account.cluster.id}"
}

resource "yandex_resourcemanager_folder_iam_member" "nodes_roles" {
  for_each  = toset(["k8s.tunnelClusters.agent", "container-registry.images.puller"])
  folder_id = var.folder_id
  role      = each.value
  member    = "serviceAccount:${yandex_iam_service_account.nodes.id}"
}

resource "yandex_kms_symmetric_key" "cluster" {
  name              = "${var.cluster_name}-secrets"
  default_algorithm = "AES_256"
}

resource "yandex_kms_symmetric_key_iam_binding" "cluster" {
  symmetric_key_id = yandex_kms_symmetric_key.cluster.id
  role             = "kms.keys.encrypterDecrypter"
  members          = ["serviceAccount:${yandex_iam_service_account.cluster.id}"]
}

resource "yandex_kubernetes_cluster" "this" {
  name                    = var.cluster_name
  network_id              = var.network_id
  folder_id               = var.folder_id
  service_account_id      = yandex_iam_service_account.cluster.id
  node_service_account_id = yandex_iam_service_account.nodes.id
  release_channel         = "REGULAR"
  network_policy_provider = "CALICO"

  master {
    version            = var.kubernetes_version
    public_ip          = true
    security_group_ids = [var.security_group_id]
    zonal {
      zone      = var.primary_zone
      subnet_id = var.subnet_ids[var.primary_zone]
    }
    maintenance_policy {
      auto_upgrade = true
      maintenance_window {
        day        = "sunday"
        start_time = "03:00"
        duration   = "3h"
      }
    }
  }

  kms_provider {
    key_id = yandex_kms_symmetric_key.cluster.id
  }

  depends_on = [
    yandex_resourcemanager_folder_iam_member.cluster_roles,
    yandex_resourcemanager_folder_iam_member.nodes_roles,
    yandex_kms_symmetric_key_iam_binding.cluster
  ]
}

resource "yandex_kubernetes_node_group" "cpu" {
  cluster_id = yandex_kubernetes_cluster.this.id
  name       = "cpu-${var.environment}"
  labels     = { workload = "cpu", environment = var.environment }

  instance_template {
    platform_id = "standard-v3"
    network_interface {
      nat                = true
      subnet_ids         = [var.subnet_ids[var.primary_zone]]
      security_group_ids = [var.security_group_id]
    }
    resources {
      cores  = var.cpu_cores
      memory = var.cpu_memory
    }
    boot_disk {
      type = "network-ssd"
      size = 64
    }
    scheduling_policy {
      preemptible = var.environment != "production"
    }
    container_runtime {
      type = "containerd"
    }
  }

  scale_policy {
    auto_scale {
      min     = var.cpu_min_nodes
      max     = var.cpu_max_nodes
      initial = var.cpu_min_nodes
    }
  }

  allocation_policy {
    location {
      zone      = var.primary_zone
      subnet_id = var.subnet_ids[var.primary_zone]
    }
  }

  maintenance_policy {
    auto_upgrade = true
    auto_repair  = true
    maintenance_window {
      day        = "sunday"
      start_time = "04:00"
      duration   = "3h"
    }
  }
}

resource "yandex_kubernetes_node_group" "gpu" {
  count       = var.gpu_enabled ? 1 : 0
  cluster_id  = yandex_kubernetes_cluster.this.id
  name        = "gpu-${var.environment}"
  labels      = { workload = "gpu", environment = var.environment }
  node_labels = { "nvidia.com/gpu" = "true" }
  node_taints = ["nvidia.com/gpu=true:NoSchedule"]

  instance_template {
    platform_id = "gpu-standard-v3"
    network_interface {
      nat                = true
      subnet_ids         = [var.subnet_ids[var.primary_zone]]
      security_group_ids = [var.security_group_id]
    }
    resources {
      cores  = 8
      memory = 96
      gpus   = 1
    }
    boot_disk {
      type = "network-ssd"
      size = 100
    }
    scheduling_policy {
      preemptible = false
    }
    container_runtime {
      type = "containerd"
    }
  }

  scale_policy {
    fixed_scale {
      size = var.gpu_node_count
    }
  }

  allocation_policy {
    location {
      zone      = var.primary_zone
      subnet_id = var.subnet_ids[var.primary_zone]
    }
  }
}
