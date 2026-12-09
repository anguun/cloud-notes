output "state_bucket" {
  description = "Put this in terraform/backend.hcl and the TF_STATE_BUCKET GitHub secret"
  value       = aws_s3_bucket.state.id
}

output "lock_table" {
  value = aws_dynamodb_table.lock.name
}

output "github_actions_role_arn" {
  description = "Put this in the AWS_ROLE_ARN GitHub secret"
  value       = aws_iam_role.github_deploy.arn
}
