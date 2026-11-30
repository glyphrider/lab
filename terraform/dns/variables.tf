variable "domain" {
  description = "Registered domain, e.g. example.net"
  type        = string
}

variable "lab_subdomain" {
  description = "Label under var.domain for internal hosts. Names under it resolve only in the lab's split-horizon unbound; public DNS holds just ACME challenge records."
  type        = string
  default     = "home"
}
