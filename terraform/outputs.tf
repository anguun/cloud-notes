output "site_url" {
  description = "Open this in a browser"
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "api_url" {
  description = "HTTP API base URL"
  value       = aws_apigatewayv2_api.notes.api_endpoint
}

output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "lambda_log_group" {
  value = aws_cloudwatch_log_group.lambda.name
}
