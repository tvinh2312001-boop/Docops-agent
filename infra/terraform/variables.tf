variable "project_id" {
  description = "GCP Project ID"
  type        = string
}

variable "region" {
  description = "GCP deployment region"
  type        = string
  default     = "asia-southeast1"
}

variable "service_name" {
  description = "Cloud Run service name"
  type        = string
  default     = "docops-agent-api"
}

variable "image_tag" {
  description = "Container image tag deployed to Cloud Run"
  type        = string
  default     = "latest"
}

variable "database_url" {
  description = "Managed PostgreSQL async connection string (e.g., Neon Free Tier)"
  type        = string
  sensitive   = true
}

variable "database_readonly_url" {
  description = "Managed PostgreSQL read-only connection string"
  type        = string
  sensitive   = true
}

variable "redis_url" {
  description = "Managed Redis connection URL (e.g., Upstash Redis Free Tier)"
  type        = string
  sensitive   = true
}

variable "qdrant_url" {
  description = "Qdrant Cloud Free Tier URL"
  type        = string
}

variable "qdrant_api_key" {
  description = "Qdrant Cloud API Key"
  type        = string
  sensitive   = true
  default     = ""
}

variable "gemini_api_key" {
  description = "Google Gemini API Key (Primary LLM + Cloud Embeddings)"
  type        = string
  sensitive   = true
}

variable "groq_api_key" {
  description = "Groq API Key (Fallback LLM)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "langfuse_public_key" {
  description = "Langfuse Cloud Public Key"
  type        = string
  sensitive   = true
  default     = ""
}

variable "langfuse_secret_key" {
  description = "Langfuse Cloud Secret Key"
  type        = string
  sensitive   = true
  default     = ""
}
