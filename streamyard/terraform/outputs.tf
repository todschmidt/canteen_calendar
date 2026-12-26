output "function_name" {
  description = "Lambda function that syncs one StreamYard recording per invoke"
  value       = aws_lambda_function.sync.function_name
}

output "secret_arn" {
  description = "Secrets Manager secret the function reads. Put the JSON value yourself; Terraform does not store it."
  value       = aws_secretsmanager_secret.streamyard.arn
}

output "schedule" {
  description = "EventBridge rule that invokes the function. Disabled until enable_schedule is true."
  value       = "${aws_cloudwatch_event_rule.sync.name} (${aws_cloudwatch_event_rule.sync.state})"
}

output "invoke_example" {
  description = "Run one recording immediately"
  value       = "aws lambda invoke --function-name ${aws_lambda_function.sync.function_name} --cli-binary-format raw-in-base64-out --payload '{}' response.json"
}
