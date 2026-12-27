resource "yandex_vpc_network" "this" {
  name = "${var.name}-${var.environment}"
}

resource "yandex_vpc_subnet" "this" {
  for_each       = var.subnets
  name           = "${var.name}-${var.environment}-${each.key}"
  zone           = each.key
  network_id     = yandex_vpc_network.this.id
  v4_cidr_blocks = [each.value]
}

resource "yandex_vpc_security_group" "cluster" {
  name       = "${var.name}-${var.environment}-sg"
  network_id = yandex_vpc_network.this.id

  ingress {
    description    = "Kubernetes API only from administrator CIDRs"
    protocol       = "TCP"
    port           = 443
    v4_cidr_blocks = var.api_allowed_cidrs
  }

  ingress {
    description    = "Kubernetes API alternate port from administrator CIDRs"
    protocol       = "TCP"
    port           = 6443
    v4_cidr_blocks = var.api_allowed_cidrs
  }

  ingress {
    description       = "Load balancer health checks required by Managed Kubernetes"
    protocol          = "TCP"
    predefined_target = "loadbalancer_healthchecks"
    from_port         = 0
    to_port           = 65535
  }

  ingress {
    description       = "Cluster internal traffic"
    protocol          = "ANY"
    predefined_target = "self_security_group"
  }

  ingress {
    description    = "Pod and service subnet traffic"
    protocol       = "ANY"
    v4_cidr_blocks = concat(values(var.subnets), var.pod_service_cidrs)
  }

  ingress {
    description    = "ICMP diagnostics from administrator CIDRs"
    protocol       = "ICMP"
    v4_cidr_blocks = var.api_allowed_cidrs
  }

  egress {
    description    = "Required outbound traffic"
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
}
