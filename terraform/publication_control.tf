# The publication control plane is retired. Forget its destroy-protected
# resources without deleting them; the owner removes the leftovers by hand.
removed {
  from = google_cloud_run_v2_service.publication_control
  lifecycle { destroy = false }
}

removed {
  from = google_storage_bucket.publication_control
  lifecycle { destroy = false }
}

removed {
  from = google_cloud_tasks_queue.publication_control_dispatch
  lifecycle { destroy = false }
}

removed {
  from = google_service_account.publication_control
  lifecycle { destroy = false }
}
