output "ingest_url" {
  value = aws_lambda_function_url.function["ingest"].function_url
}

output "api_url" {
  value = aws_lambda_function_url.function["api"].function_url
}
