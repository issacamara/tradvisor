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
