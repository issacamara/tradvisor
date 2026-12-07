resource "google_artifact_registry_repository" "tradvisor" {
  count = var.manage_artifact_registry_repository ? 1 : 0

  project       = var.project_id
  location      = var.region
  repository_id = "tradvisor"
  format        = "DOCKER"

  cleanup_policy_dry_run = true

  dynamic "cleanup_policies" {
    for_each = var.environment == "development" ? [1] : []

    content {
      id     = "keep-tagged"
      action = "KEEP"

      condition {
        tag_state = "TAGGED"
      }
    }
  }

  dynamic "cleanup_policies" {
    for_each = var.environment == "development" ? [1] : []

    content {
      id     = "keep-latest-three"
      action = "KEEP"

      most_recent_versions {
        keep_count = 3
      }
    }
  }

  dynamic "cleanup_policies" {
    for_each = var.environment == "development" ? [1] : []

    content {
      id     = "delete-old-untagged"
      action = "DELETE"

      condition {
        tag_state  = "UNTAGGED"
        older_than = "2592000s"
      }
    }
  }

  lifecycle {
    prevent_destroy = true

    precondition {
      condition = (
        var.v1_environment_project_id == var.project_id &&
        ((var.environment == "development" && var.project_id == "dev-tradvisor") ||
        (var.environment == "production" && var.project_id == "prod-tradvisor"))
      )
      error_message = "Artifact Registry management must target its matching Tradvisor environment project."
    }
  }
}
