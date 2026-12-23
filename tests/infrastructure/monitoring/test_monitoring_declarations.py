from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
TERRAFORM = ROOT / "terraform"
MONITORING_DOC = ROOT / "docs" / "operations" / "monitoring.md"


def test_monitoring_is_opt_in_and_bounded() -> None:
    variables = (TERRAFORM / "variables.tf").read_text(encoding="utf-8")
    monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")
    assert 'variable "configure_v1_monitoring"' in variables
    assert "default     = false" in variables
    assert "retention_days = var.v1_log_retention_days" in monitoring
    assert "local.v1_monitoring_enabled" in monitoring
    assert 'duration        = "0s"' in monitoring
    assert "allUsers" not in monitoring


def test_publication_control_conditions_are_distinct_and_sanitized() -> None:
    monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")
    assert 'resource "google_logging_metric" "publication_control_failures"' in monitoring
    assert 'resource "google_logging_metric" "publication_dispatch_missing"' in monitoring
    assert 'resource "google_logging_metric" "publication_duplicate_not_collapsed"' in monitoring
    assert 'resource "google_logging_metric" "publication_latency_distribution"' in monitoring
    assert 'resource "google_logging_metric" "publication_latency_over_15m"' in monitoring
    assert "tradvisor_v1_publication_freshness_lag_ms" not in monitoring
    assert "analytical_failed" in monitoring
    assert "retry_exhausted" in monitoring
    assert "missing_dispatch_outcome" in monitoring
    assert "duplicate_not_collapsed" in monitoring
    assert "source payload" not in monitoring.lower()
    assert "manual job execution is recovery-only" in monitoring
    assert "jsonPayload.duration_ms > 900000" in monitoring


def test_scheduler_delivery_and_workflow_execution_failures_are_independent() -> None:
    monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")

    assert 'resource "google_logging_metric" "scheduler_delivery_failures"' in monitoring
    assert 'resource "google_logging_metric" "workflow_execution_failures"' in monitoring
    assert 'resource "google_monitoring_alert_policy" "scheduler_delivery_failures"' in monitoring
    assert 'resource "google_monitoring_alert_policy" "workflow_execution_failures"' in monitoring
    assert 'log_id(\\"scheduler.googleapis.com%2Fexecutions\\")' in monitoring
    assert 'resource.type=\\"workflows.googleapis.com/Workflow\\"' in monitoring
    assert "jsonPayload.status >= 200" in monitoring
    assert 'jsonPayload.state = \\"FAILED\\"' in monitoring

    for source in ("shares", "dividends", "financials", "ratings"):
        assert source in monitoring

    assert "user data" not in monitoring.lower()
    assert "service_account_email" not in monitoring
    assert "password" not in monitoring.lower()


def test_monitoring_guidance_distinguishes_acceptance_from_completion() -> None:
    guidance = MONITORING_DOC.read_text(encoding="utf-8")

    assert "a 2xx response means execution accepted, not completed" in guidance
    assert "terminal `FAILED`" in guidance
    assert "Scheduler delivery acceptance" in guidance
    for source in ("shares", "dividends", "financials", "ratings"):
        assert f"`{source}`" in guidance


def test_metric_payload_fields_exist_in_emitted_operational_records() -> None:
    import io
    import json
    import logging
    import re

    from backend.observability import OPERATIONAL_EVENT, configure_json_stdout

    monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")
    samples = {
        "v1_failures": {"event": "api.request", "outcome": "failed"},
        "publication_control_failures": {"control_outcome": "retry_exhausted"},
        "publication_dispatch_missing": {"control_outcome": "missing_dispatch_outcome"},
        "publication_duplicate_not_collapsed": {"control_outcome": "duplicate_not_collapsed"},
        "publication_latency_distribution": {"control_outcome": "published", "duration_ms": 12345},
        "publication_latency_over_15m": {"control_outcome": "published", "duration_ms": 12345},
    }
    for metric, sample in samples.items():
        stream = io.StringIO()
        logger = logging.Logger("test-monitoring")
        configure_json_stdout(logger, stream=stream)
        fields = sample
        if "control_outcome" in sample:
            fields = {"event": "publication.control", "outcome": sample["control_outcome"], **sample}
        logger.info(OPERATIONAL_EVENT, extra={"tradvisor": fields})
        payload = json.loads(stream.getvalue())
        assert payload["event"] == fields["event"]

        declaration = monitoring.split(f'resource "google_logging_metric" "{metric}"', 1)[1]
        metric_inputs = declaration.split("metric_descriptor", 1)[0]
        assert set(re.findall(r"jsonPayload\.([\w.]+)", metric_inputs)) <= payload.keys()
        assert f'\\"{fields.get("control_outcome", fields["outcome"])}\\"' in metric_inputs
        if metric.startswith("publication_latency_"):
            assert 'resource.type=\\"cloud_run_revision\\"' in metric_inputs
            assert 'resource.labels.service_name=\\"${var.v1_api_service_name}-publication-control\\"' in metric_inputs
        if metric == "publication_latency_distribution":
            assert "EXTRACT(jsonPayload.duration_ms)" in metric_inputs
            descriptor, bucket_options = declaration.split("bucket_options", 1)
            descriptor = descriptor.split("metric_descriptor", 1)[1]
            assert 'value_type  = "DISTRIBUTION"' in descriptor
            assert "linear_buckets" in bucket_options
            assert payload["duration_ms"] == 12345
        if metric == "publication_latency_over_15m":
            assert "jsonPayload.duration_ms > 900000" in metric_inputs
            descriptor = declaration.split("metric_descriptor", 1)[1]
            assert 'value_type  = "INT64"' in descriptor


def test_publication_latency_threshold_is_strict_and_service_scoped() -> None:
    monitoring = (TERRAFORM / "monitoring.tf").read_text(encoding="utf-8")
    variables = (TERRAFORM / "variables.tf").read_text(encoding="utf-8")
    threshold_filter = monitoring.split(
        'resource "google_logging_metric" "publication_latency_over_15m"', 1
    )[1].split("metric_descriptor", 1)[0]
    alert_policy = monitoring.split(
        'resource "google_monitoring_alert_policy" "publication_freshness"', 1
    )[1]

    assert 'resource.type=\\"cloud_run_revision\\"' in threshold_filter
    assert 'resource.labels.service_name=\\"${var.v1_api_service_name}-publication-control\\"' in threshold_filter
    assert 'resource.labels.service_name=\\"${var.v1_api_service_name}-publication-control\\"' in alert_policy
    assert 'metric.type=\\"logging.googleapis.com/user/tradvisor_v1_publication_latency_over_15m\\"' in alert_policy
    assert 'threshold_value = 0' in alert_policy
    assert 'per_series_aligner = "ALIGN_SUM"' in alert_policy
    assert 'depends_on   = [google_logging_metric.publication_latency_over_15m]' in alert_policy
    assert 'display_name = "Callback receipt to active publication"' in alert_policy
    assert "first accepted completion callback to active publication" in alert_policy
    assert "does not detect requests without a successful terminal publication event" in alert_policy
    assert 'default     = "tradvisor-v1-api"' in variables

    duration_match = re.search(r"jsonPayload\.duration_ms\s*([><=]+)\s*(\d+)", threshold_filter)
    outcome_match = re.search(r'jsonPayload\.control_outcome\s*=\s*\\"([^\\"]+)\\"', threshold_filter)
    service_match = re.search(r'resource\.labels\.service_name=\\"([^\\"]+)\\"', threshold_filter)
    assert duration_match is not None
    assert outcome_match is not None
    assert service_match is not None
    operator, threshold_text = duration_match.groups()
    threshold = int(threshold_text)
    configured_service = service_match.group(1).replace(
        "${var.v1_api_service_name}", "tradvisor-v1-api"
    )

    def counted(duration_ms: int, outcome: str, service: str) -> bool:
        exceeds = duration_ms > threshold if operator == ">" else duration_ms >= threshold
        return exceeds and outcome == outcome_match.group(1) and service == configured_service

    assert not counted(899999, "published", "tradvisor-v1-api-publication-control")
    assert not counted(900000, "published", "tradvisor-v1-api-publication-control")
    assert counted(900001, "published", "tradvisor-v1-api-publication-control")
    assert not counted(900001, "analytical_failed", "tradvisor-v1-api-publication-control")
    assert not counted(900001, "published", "other-service")
