variable "region" {
  type    = string
  default = "ap-southeast-2"
}

variable "image_tag" {
  type        = string
  description = "Immutable image tag pushed by CI (git SHA)"
}

variable "task_cpu" {
  type    = number
  default = 2048 # 2 vCPU
}

variable "task_memory" {
  type    = number
  default = 8192 # 8 GB: 5.1 GB model and index plus headroom
}

variable "desired_count" {
  type    = number
  default = 1 # set to 0 between test sessions to stop Fargate charges
}

variable "llm_backend" {
  type    = string
  default = "llama_cpp" # "bedrock" for the hybrid architecture
}

variable "bedrock_model_id" {
  type    = string
  default = "meta.llama3-8b-instruct-v1:0"
}

variable "bedrock_region" {
  type        = string
  default     = "ap-southeast-2"
  description = "If the model is only offered offshore, update the PIA for APP 8 before changing this"
}

variable "budget_usd" {
  type    = string
  default = "120"
}

variable "alert_email" {
  type = string
}

variable "use_nat" {
  type        = bool
  default     = false
  description = "true = task in private subnets behind a NAT gateway (adds about AU$70 a month)"
}

variable "container_insights" {
  type        = bool
  default     = false
  description = "Container Insights publishes billed CloudWatch metrics; enable only for load-test sessions"
}
