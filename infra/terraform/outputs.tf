output "ecr_repository_url" { value = aws_ecr_repository.api.repository_url }
output "artifact_bucket" { value = aws_s3_bucket.artifacts.bucket }
output "alb_url" { value = "http://${aws_lb.api.dns_name}" }
output "api_url" { value = aws_api_gateway_stage.v1.invoke_url }
output "log_group" { value = aws_cloudwatch_log_group.api.name }
output "api_key_id" {
  value       = aws_api_gateway_api_key.demo.id
  description = "Retrieve the value with: aws apigateway get-api-key --api-key <id> --include-value"
}
