variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "project_name" {
  description = "Must match the project_name used by the app stack"
  type        = string
  default     = "cloud-notes"
}

variable "github_repo" {
  description = "GitHub repo allowed to deploy, as owner/name"
  type        = string
  default     = "anguun/cloud-notes"
}
