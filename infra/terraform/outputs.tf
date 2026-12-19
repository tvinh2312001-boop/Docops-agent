output "service_url" {
  description = "Live HTTPS URL of the deployed DocOps-Agent Cloud Run service"
  value       = google_cloud_run_v2_service.api.uri
}

output "artifact_registry_repo" {
  description = "Docker image repository path in Google Artifact Registry"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.app.repository_id}"
}

output "documents_bucket" {
  description = "GCS bucket storing uploaded enterprise PDFs"
  value       = google_storage_bucket.documents.name
}
