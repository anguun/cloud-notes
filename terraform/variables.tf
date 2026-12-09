variable "region" {
  description = "AWS region for all resources"
  type        = string
  default     = "us-west-2"
}

variable "project_name" {
  description = "Prefix used to name resources"
  type        = string
  default     = "cloud-notes"
}
