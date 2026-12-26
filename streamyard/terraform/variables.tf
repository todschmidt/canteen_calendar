variable "aws_region" {
  description = "AWS region for the Lambda function"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name used on resource tags"
  type        = string
  default     = "prod"
}

variable "podcast_bucket" {
  description = "Bucket that stores the news videos"
  type        = string
  default     = "cedar-mountain-podcast-dev-podcast-files"
}

variable "podcast_prefix" {
  description = "Key prefix inside podcast_bucket. The Lambda may only write under this prefix."
  type        = string
  default     = "videos-news/"
}

variable "folder_url" {
  description = "StreamYard workspace folder videos URL"
  type        = string
  default     = "https://streamyard.com/workspaces/7JhQFZvrwGcHdMf6ONexOQjO/folder/ibgyy4fhtj/videos"
}

variable "wordpress_url" {
  description = "WordPress site whose post content is rewritten"
  type        = string
  default     = "https://cedarmountaincanteen.com"
}

variable "lambda_timeout" {
  description = "Lambda timeout in seconds. 900 is the account maximum and fits one video."
  type        = number
  default     = 900
}

variable "lambda_memory_size" {
  description = "Lambda memory in MB. More memory also raises network throughput."
  type        = number
  default     = 2048
}

variable "ephemeral_storage_mb" {
  description = "Writable /tmp size in MB. One recording is several hundred MB."
  type        = number
  default     = 4096
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the function"
  type        = number
  default     = 30
}

variable "schedule_expression" {
  description = "EventBridge schedule. Each run handles one missing recording."
  type        = string
  default     = "rate(30 minutes)"
}

variable "enable_schedule" {
  description = "Turn the schedule on. Leave false until the Secrets Manager value is in place."
  type        = bool
  default     = false
}
