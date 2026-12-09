terraform {
  required_version = ">= 1.5.0"

  # Remote state in S3 with locking. bucket, region, and dynamodb_table are
  # passed at init time (see backend.hcl.example) so nothing account specific
  # is hard coded here.
  backend "s3" {
    key     = "cloud-notes/terraform.tfstate"
    encrypt = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
    }
  }
}
