locals {
  v1_monitoring_enabled                = var.configure_v1_monitoring && contains(["development", "production"], var.environment)
  scheduled_ingestion_workflow_sources = ["shares", "dividends", "financials", "ratings"]
  scheduled_ingestion_workflow_regex   = "(${join("|", local.scheduled_ingestion_workflow_sources)})"
}

resource "google_logging_project_bucket_config" "v1_application" {
  count          = local.v1_monitoring_enabled ? 1 : 0
  project        = var.project_id
  location       = "global"
  bucket_id      = "tradvisor-v1-application"
  retention_days = var.v1_log_retention_days
  description    = "Bounded sanitized Tradvisor V1 application events"

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_logging_metric" "v1_failures" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_operational_failures"
  filter = "jsonPayload.event != \"\" AND (jsonPayload.outcome = \"failed\" OR jsonPayload.outcome = \"failure\")"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_logging_metric" "scheduler_delivery_failures" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_scheduler_delivery_failures"
  filter = "resource.type=\"cloud_scheduler_job\" AND log_id(\"scheduler.googleapis.com%2Fexecutions\") AND jsonPayload.jobName =~ \".*/${local.scheduled_ingestion_workflow_regex}-job\" AND NOT (jsonPayload.status >= 200 AND jsonPayload.status < 300)"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_logging_metric" "workflow_execution_failures" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_workflow_execution_failures"
  filter = "resource.type=\"workflows.googleapis.com/Workflow\" AND labels.workflow_id =~ \"${local.scheduled_ingestion_workflow_regex}-wf\" AND jsonPayload.state = \"FAILED\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_monitoring_alert_policy" "v1_failures" {
  count        = local.v1_monitoring_enabled ? 1 : 0
  display_name = "Tradvisor V1 operational failures"
  combiner     = "OR"

  conditions {
    display_name = "Sanitized operational failures"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/tradvisor_v1_operational_failures\" resource.type=\"global\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "${var.v1_monitoring_check_interval_seconds}s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  documentation {
    content   = "Inspect sanitized event codes and freshness evidence. Do not include credentials or personal data."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "scheduler_delivery_failures" {
  count        = local.v1_monitoring_enabled ? 1 : 0
  display_name = "Tradvisor V1 Scheduler delivery failures"
  combiner     = "OR"

  conditions {
    display_name = "Scheduler did not accept a Workflow execution"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/tradvisor_v1_scheduler_delivery_failures\" resource.type=\"global\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "${var.v1_monitoring_check_interval_seconds}s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  documentation {
    content   = "Scheduler delivery failed before an execution was accepted. Inspect only the sanitized job identity and status; Workflow execution outcome is monitored separately."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "workflow_execution_failures" {
  count        = local.v1_monitoring_enabled ? 1 : 0
  display_name = "Tradvisor V1 Workflow execution terminal failures"
  combiner     = "OR"

  conditions {
    display_name = "Workflow execution reached terminal failure"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/tradvisor_v1_workflow_execution_failures\" resource.type=\"global\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "${var.v1_monitoring_check_interval_seconds}s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  documentation {
    content   = "A named ingestion Workflow execution reached terminal failure after Scheduler delivery acceptance. Inspect sanitized workflow identity and outcome only; do not use raw payloads or credentials."
    mime_type = "text/markdown"
  }
}

# Publication-control events are deliberately bounded in backend.observability.events.
resource "google_logging_metric" "publication_control_failures" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_publication_control_failures"
  filter = "jsonPayload.event = \"publication.control\" AND (jsonPayload.control_outcome = \"analytical_failed\" OR jsonPayload.control_outcome = \"retry_exhausted\")"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_logging_metric" "publication_dispatch_missing" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_publication_dispatch_missing"
  filter = "jsonPayload.event = \"publication.control\" AND jsonPayload.control_outcome = \"missing_dispatch_outcome\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_logging_metric" "publication_duplicate_not_collapsed" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_publication_duplicate_not_collapsed"
  filter = "jsonPayload.event = \"publication.control\" AND jsonPayload.control_outcome = \"duplicate_not_collapsed\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_logging_metric" "publication_latency_distribution" {
  count           = local.v1_monitoring_enabled ? 1 : 0
  name            = "tradvisor_v1_publication_latency_distribution_ms"
  filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.v1_api_service_name}-publication-control\" AND jsonPayload.event = \"publication.control\" AND jsonPayload.control_outcome = \"published\""
  value_extractor = "EXTRACT(jsonPayload.duration_ms)"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "ms"
  }

  bucket_options {
    linear_buckets {
      num_finite_buckets = 15
      width              = 60000
      offset             = 0
    }
  }
}

resource "google_logging_metric" "publication_latency_over_15m" {
  count  = local.v1_monitoring_enabled ? 1 : 0
  name   = "tradvisor_v1_publication_latency_over_15m"
  filter = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.v1_api_service_name}-publication-control\" AND jsonPayload.event = \"publication.control\" AND jsonPayload.control_outcome = \"published\" AND jsonPayload.duration_ms > 900000"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    unit        = "1"
  }
}

resource "google_monitoring_alert_policy" "publication_control" {
  count        = local.v1_monitoring_enabled ? 1 : 0
  display_name = "Tradvisor V1 publication control failures"
  combiner     = "OR"

  dynamic "conditions" {
    for_each = {
      failed    = "logging.googleapis.com/user/tradvisor_v1_publication_control_failures"
      missing   = "logging.googleapis.com/user/tradvisor_v1_publication_dispatch_missing"
      duplicate = "logging.googleapis.com/user/tradvisor_v1_publication_duplicate_not_collapsed"
    }
    content {
      display_name = "Publication control ${conditions.key}"
      condition_threshold {
        filter          = "metric.type=\"${conditions.value}\" resource.type=\"global\""
        comparison      = "COMPARISON_GT"
        threshold_value = 0
        duration        = "0s"
        aggregations {
          alignment_period   = "${var.v1_monitoring_check_interval_seconds}s"
          per_series_aligner = "ALIGN_SUM"
        }
      }
    }
  }

  documentation {
    content   = "Inspect only sanitized completion/control events. Preserve the previous complete batch; manual job execution is recovery-only and needs separate owner approval."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "publication_freshness" {
  count        = local.v1_monitoring_enabled ? 1 : 0
  display_name = "Tradvisor V1 publication latency exceeds 15 minutes"
  combiner     = "OR"
  depends_on   = [google_logging_metric.publication_latency_over_15m]

  conditions {
    display_name = "Callback receipt to active publication"
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/tradvisor_v1_publication_latency_over_15m\" resource.type=\"cloud_run_revision\" resource.labels.service_name=\"${var.v1_api_service_name}-publication-control\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "${var.v1_monitoring_check_interval_seconds}s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  documentation {
    content   = "A completed publication took more than 15 minutes from first accepted completion callback to active publication. Inspect the sanitized publication-control outcome and active input identity. This alert does not detect requests without a successful terminal publication event. Manual job execution is recovery-only and needs separate owner approval."
    mime_type = "text/markdown"
  }
}
