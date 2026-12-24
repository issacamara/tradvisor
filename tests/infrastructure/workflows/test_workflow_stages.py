from __future__ import annotations

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
FUNCTIONS = (ROOT / "terraform" / "functions.tf").read_text()
VARIABLES = (ROOT / "terraform" / "variables.tf").read_text()
IAM = (ROOT / "terraform" / "iam.tf").read_text()
RUNTIME = (ROOT / "terraform" / "runtime.tf").read_text()


def _workflows() -> list[tuple[str, list[str], list[str], str]]:
    return [
            (source, re.findall(r'"([a-z_]+)"', functions), re.findall(r'"([a-z.]+)"', targets), writer_key)
            for source, functions, targets, writer_key in re.findall(
            r'\{\s*source\s*=\s*"([a-z]+)"\s*,\s*functions\s*=\s*(\[[^]]+\])\s*,\s*targets\s*=\s*(\[[^]]+\])\s*,\s*writer_key\s*=\s*"([a-z.]+)"\s*\}',
            FUNCTIONS,
        )
    ]


def test_workflow_sources_and_persistence_stages_are_explicit_and_stable() -> None:
    workflows = _workflows()
    assert workflows == [
        ("shares", ["scrape_shares", "insert_shares"], ["stocks.shares"], "stocks.shares"),
        ("dividends", ["scrape_dividends", "insert_dividends"], ["stocks.dividends"], "stocks.dividends"),
        ("ratings", ["scrape_ratings", "insert_ratings"], ["stocks.ratings"], "stocks.ratings"),
    ]
    target_owners = [target for _, _, targets, _ in workflows for target in targets]
    assert len(target_owners) == len(set(target_owners))
    writer_keys = [writer_key for *_, writer_key in workflows]
    assert writer_keys == target_owners
    assert 'resource "google_cloud_tasks_queue" "workflow_writers"' not in FUNCTIONS
    assert 'resource "google_cloud_tasks_queue_iam_member" "workflow_queue_enqueuer"' not in IAM
    assert 'resource "google_project_iam_member" "terraform_deployer_cloudtasks_admin"' not in RUNTIME
    assert 'resource "google_cloud_run_v2_service" "workflow_dispatcher"' not in RUNTIME
    assert 'resource "google_cloud_run_v2_service_iam_member" "workflow_dispatcher_invoker"' not in IAM
    assert "workflow_dispatcher" not in RUNTIME
    assert "workflow_dispatcher" not in IAM


def test_shares_scraper_scaling_and_retry_budget_are_explicitly_bounded() -> None:
    assert 'max_instance_count               = each.key == "scrape_shares" ? var.shares_max_instance_count : 1' in FUNCTIONS
    assert 'max_instance_request_concurrency = each.key == "scrape_shares" ? var.shares_max_request_concurrency : null' in FUNCTIONS
    assert re.search(r'variable "shares_max_instance_count"\s*\{[^}]*default\s*=\s*2', VARIABLES, re.S)
    assert re.search(r'variable "shares_max_request_concurrency"\s*\{[^}]*default\s*=\s*1', VARIABLES, re.S)
    assert re.search(r'variable "shares_workflow_max_retries"\s*\{[^}]*default\s*=\s*3', VARIABLES, re.S)
    assert "predicate: $${retry_transient_http}" in FUNCTIONS
    assert "max_retries: ${var.shares_workflow_max_retries}" in FUNCTIONS
    assert "initial_delay: ${var.shares_workflow_retry_initial_delay_seconds}" in FUNCTIONS
    assert "max_delay: ${var.shares_workflow_retry_max_delay_seconds}" in FUNCTIONS
    assert "e.code == 429 or e.code == 500 or e.code == 502 or e.code == 503 or e.code == 504" in FUNCTIONS


def test_shares_retry_stays_before_insert_and_is_not_applied_to_insert() -> None:
    workflow_block = FUNCTIONS.split(
        'resource "google_workflows_workflow" "retained_workflows"', 1
    )[1].split('resource "google_cloud_scheduler_job" "retained_jobs"', 1)[0]
    scrape_condition = workflow_block.index('%{if function_name == "scrape_shares"}')
    try_block = workflow_block.index('        try:', scrape_condition)
    retry = workflow_block.index('        retry:', try_block)
    loop_end = workflow_block.index('%{endfor}', retry)
    assert scrape_condition < try_block < retry < loop_end
    assert workflow_block.count('predicate: $${retry_transient_http}') == 1


def test_workflow_addresses_are_stable_by_source_and_failures_stop_the_chain() -> None:
    assert re.search(
        r'resource "google_workflows_workflow" "retained_workflows"\s*\{[^}]*'
        r'for_each\s+= var\.manage_legacy_workflows \? \{ for stage in local\.workflow_stages : stage\.source => stage \} : \{\}',
        FUNCTIONS,
        re.S,
    )
    workflow_block = FUNCTIONS.split(
        'resource "google_workflows_workflow" "retained_workflows"', 1
    )[1].split('resource "google_cloud_scheduler_job" "retained_jobs"', 1)[0]
    assert re.search(r"(?m)^\s*count\s*=", workflow_block) is None
    assert re.search(r"(?m)^\s+- try:\s*$", FUNCTIONS) is None
    assert "except:" not in FUNCTIONS
    assert 'from = google_workflows_workflow.workflows[0]' in FUNCTIONS
    assert 'to   = google_workflows_workflow.retained_workflows["shares"]' in FUNCTIONS
    assert 'from = google_workflows_workflow.workflows[1]' in FUNCTIONS
    assert 'to   = google_workflows_workflow.retained_workflows["dividends"]' in FUNCTIONS
    assert 'from = google_workflows_workflow.workflows[3]' in FUNCTIONS
    assert 'to   = google_workflows_workflow.retained_workflows["ratings"]' in FUNCTIONS


def test_configured_source_schedules_are_enabled_and_managed() -> None:
    assert 'job6 = { name = "ratings", schedule = "0 20 1 * *" }' in VARIABLES
    assert "paused_schedule_keys = toset([])" in FUNCTIONS
    assert "paused = contains(local.paused_schedule_keys, each.key)" in FUNCTIONS
    assert 'name = "financials"' not in VARIABLES
    assert 'from = google_cloud_scheduler_job.jobs\n  lifecycle { destroy = true }' in FUNCTIONS
    assert 'google_cloud_scheduler_job.jobs["job5"]' not in FUNCTIONS
    assert "ignore_changes  = [description, schedule, time_zone, http_target, paused]" not in FUNCTIONS


def test_scheduler_creates_workflow_execution_with_oauth_and_json_argument() -> None:
    scheduler = FUNCTIONS.split('resource "google_cloud_scheduler_job" "retained_jobs"', 1)[1]

    assert "body = base64encode(jsonencode({" in scheduler
    assert (
        'uri         = "https://workflowexecutions.googleapis.com/v1/projects/${var.project_id}'
        '/locations/${var.region}/workflows/${each.value.name}-wf/executions"'
    ) in scheduler
    assert "argument = jsonencode({})" in scheduler
    assert "oauth_token {" in scheduler
    assert "service_account_email = google_service_account.tradvisor_sa.email" in scheduler
    assert "cloudtasks.googleapis.com/v2/projects/${var.project_id}" not in scheduler
    assert "workflow_dispatcher[0].uri}/internal/workflows" not in scheduler


def test_shares_workflow_runs_the_batch_job_only_after_changed_rows() -> None:
    workflow_block = FUNCTIONS.split(
        'resource "google_workflows_workflow" "retained_workflows"', 1
    )[1].split('resource "google_cloud_scheduler_job" "retained_jobs"', 1)[0]
    gate = workflow_block.index('%{if local.v1_runtime_enabled && each.value.source == "shares"}')
    changed = workflow_block.index('condition: $${get_type(insert_shares_response.body) == "map"}')
    run = workflow_block.index("call: googleapis.run.v2.projects.locations.jobs.run")
    assert workflow_block.index("%{endfor}") < gate < changed < run
    assert "jobs/${google_cloud_run_v2_job.v1_batch[0].name}" in workflow_block
    assert "body: {}" in workflow_block[run:]
    assert "timeout: ${(var.v1_batch_max_retries + 1) * var.v1_batch_timeout_seconds + 300}" in workflow_block
    assert RUNTIME.count('resource "google_cloud_run_v2_job" "v1_batch"') == 1
    assert "daily_publication" not in FUNCTIONS


def test_retired_control_plane_is_forgotten_without_deleting_cloud_resources() -> None:
    retired = (ROOT / "terraform" / "publication_control.tf").read_text()
    assert "resource " not in retired
    assert retired.count("removed {") == retired.count("lifecycle { destroy = false }") == 4
