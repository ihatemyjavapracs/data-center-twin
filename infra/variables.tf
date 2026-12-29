variable "name" {
  description = "Prefix for everything we create."
  type        = string
  default     = "dc-twin"
}

variable "region" {
  description = "AWS region. Changing this builds a separate copy elsewhere."
  type        = string
  default     = "ap-south-1"
}

variable "hall_hashes" {
  description = "SHA-256 hash of each hall's secret. The secrets stay on the laptop."
  type        = map(string)
}

variable "passcode_hash" {
  description = "SHA-256 hash of the web page passcode."
  type        = string
}

variable "web_origins" {
  description = "Web pages allowed to call the API."
  type        = list(string)
  default     = ["http://127.0.0.1:8000"]
}
