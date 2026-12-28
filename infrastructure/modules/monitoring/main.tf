resource "kubernetes_namespace" "monitoring" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/part-of"          = "credit-scoring"
      "pod-security.kubernetes.io/enforce" = "privileged"
    }
  }
}

resource "helm_release" "prometheus" {
  name       = "kube-prometheus-stack"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = var.prometheus_chart_version
  namespace  = kubernetes_namespace.monitoring.metadata[0].name
  timeout    = 900
  values = [yamlencode({
    grafana = {
      adminPassword            = var.grafana_admin_password
      defaultDashboardsEnabled = true
    }
    prometheus = {
      prometheusSpec = {
        retention                               = "7d"
        serviceMonitorSelectorNilUsesHelmValues = false
        podMonitorSelectorNilUsesHelmValues     = false
      }
    }
    alertmanager = merge(
      { enabled = true },
      var.alert_webhook_url == null ? {} : {
        alertmanagerSpec = {
          configSecret = "alertmanager-kube-prometheus-stack-alertmanager"
        }
      },
      var.alert_webhook_url == null ? {} : {
        config = {
          route = {
            receiver        = "team-webhook"
            group_by        = ["alertname", "severity"]
            group_wait      = "10s"
            group_interval  = "1m"
            repeat_interval = "1h"
          }
          receivers = [
            { name = "null" },
            {
              name = "team-webhook"
              webhook_configs = [{
                url           = var.alert_webhook_url
                send_resolved = true
                max_alerts    = 10
              }]
            }
          ]
        }
      }
    )
  })]
}

resource "helm_release" "loki" {
  name       = "loki"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "loki"
  version    = var.loki_chart_version
  namespace  = kubernetes_namespace.monitoring.metadata[0].name
  timeout    = 600
  values = [yamlencode({
    deploymentMode = "SingleBinary"
    singleBinary = {
      replicas = 1
      resources = {
        requests = { cpu = "100m", memory = "256Mi" }
        limits   = { cpu = "500m", memory = "1Gi" }
      }
    }
    read         = { replicas = 0 }
    write        = { replicas = 0 }
    backend      = { replicas = 0 }
    lokiCanary   = { enabled = false }
    test         = { enabled = false }
    resultsCache = { enabled = false }
    chunksCache  = { enabled = false }
    sidecar = {
      resources = {
        requests = { cpu = "50m", memory = "64Mi" }
        limits   = { cpu = "100m", memory = "128Mi" }
      }
    }
    loki = {
      auth_enabled = false
      commonConfig = { replication_factor = 1 }
      storage      = { type = "filesystem" }
      rulerConfig = {
        enable_alertmanager_v2 = true
        alertmanager_url       = "http://kube-prometheus-stack-alertmanager.${var.namespace}.svc.cluster.local:9093"
        storage                = { type = "local", local = { directory = "/var/loki/rules" } }
      }
      schemaConfig = {
        configs = [{
          from         = "2024-01-01"
          store        = "tsdb"
          object_store = "filesystem"
          schema       = "v13"
          index        = { prefix = "index_", period = "24h" }
        }]
      }
    }
    extraObjects = [{
      apiVersion = "v1"
      kind       = "ConfigMap"
      metadata = {
        name   = "credit-scoring-loki-rules"
        labels = { loki_rule = "1" }
      }
      data = {
        "credit-scoring.yml" = <<-EOT
          groups:
            - name: credit-scoring-log-alerts
              interval: 1m
              rules:
                - alert: CreditScoringErrorLogs
                  expr: sum(count_over_time({job=~".*credit.*"} | json | level=~"ERROR|CRITICAL" [5m])) > 5
                  for: 5m
                  labels: { severity: "critical", source: "loki" }
        EOT
      }
    }]
  })]
}

resource "helm_release" "promtail" {
  name       = "promtail"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "promtail"
  version    = var.promtail_chart_version
  namespace  = kubernetes_namespace.monitoring.metadata[0].name
  values = [yamlencode({
    config = {
      clients = [{ url = "http://loki-gateway.${var.namespace}.svc.cluster.local/loki/api/v1/push" }]
      snippets = {
        pipelineStages = [
          { cri = {} },
          { json = { expressions = { level = "level", request_id = "request_id" } } },
          { labels = { level = "" } }
        ]
      }
    }
  })]
  depends_on = [helm_release.loki]
}
