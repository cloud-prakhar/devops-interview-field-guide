# F-048 · A Google Cloud VPC for a VM and a private Cloud SQL database

> “Design the network for a small app on Google Cloud: one Compute Engine VM running the app and a Cloud SQL for PostgreSQL database. Neither should be reachable from the internet, engineers still need SSH, and the VM must download packages. Walk me through it.”

**ID:** F-048 · **Band:** Foundations · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Networking, Security, Databases · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **VPC basics:** a VPC network (with its routes and firewall rules) is global; subnets are regional. Use a custom-mode network so you choose every range.
- **Cloud SQL with a private IP only,** connected through **private services access**: you allocate an internal range for Google-managed services, and a VPC Network Peering connection links your network to the service producer's network. (Private Service Connect is the other option.)
- **Firewall defaults:** every network has an implied deny for ingress and an implied allow for egress. You add narrow allow rules.
- **No external IPs, but still working:** SSH through Identity-Aware Proxy (IAP) TCP forwarding, which needs ingress from `35.235.240.0/20`; outbound internet through **Cloud NAT**; Google APIs through **Private Google Access**.
- **Plan IP ranges** so the allocated range doesn't overlap subnets, on-premises networks or future peers.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd create a custom-mode VPC, because the default network's automatic subnets and permissive rules aren't what I want in production. VPCs are global, subnets are regional, so I'd add one subnet in the app's region, say `10.10.0.0/24`, with Private Google Access turned on so the VM can reach Google APIs without an external IP.

For the database, I'd use Cloud SQL with a private IP and no public IP. Private IP here works through private services access: I reserve an internal range in my VPC, for example `10.20.0.0/16`, for Google-managed services, and create the private connection, which is a VPC peering with Google's service network. Cloud SQL gets an address from that range. That range must not overlap anything else I use.

The VM gets no external IP either. For SSH, engineers use IAP TCP forwarding: I add one firewall rule allowing TCP 22 from IAP's range, `35.235.240.0/20`, to VMs with an `app` tag, and grant the engineers the IAP permission. Access is then controlled by IAM and logged, not by who knows an IP.

For package downloads, a Cloud Router with Cloud NAT gives the VM outbound internet access without an inbound path.

Firewalls start from implied deny for ingress and allow for egress, so the only ingress rule is the IAP one. The app connects to the database's private IP, ideally through the Cloud SQL Auth Proxy or connectors for IAM-based, encrypted connections.

I'd write it all in Terraform.”

</details>

## How it works and why

**The network.**
- VPC networks, including their routes and firewall rules, are **global** resources. **Subnets are regional.**
- Every network has an **implied deny ingress** rule and an **implied allow egress** rule. Only the *default* network comes with extra permissive rules (such as allowing internal traffic and SSH); a custom network has none.

**Private services access (for Cloud SQL private IP).**
- Google-managed services run in a network that Google owns. Your network and that network are connected through **VPC Network Peering**, so the two must use distinct ranges.
- You create one or more **allocated ranges** in your network for this. An allocated range can't be used for subnets or custom static routes. The service producer typically carves a /29 to /24 subnet out of it for your instances.
- Peering isn't transitive, so a private connection isn't available to networks peered with yours.
- Cloud SQL also supports **Private Service Connect** as an alternative.

**Reaching the VM and the internet without external IPs.**
- **IAP TCP forwarding:** create a firewall rule allowing ingress from `35.235.240.0/20`, the range that contains all IP addresses IAP uses for TCP forwarding.
- **Cloud NAT (Public NAT):** lets resources without external IPv4 addresses reach the internet, using shared external addresses, subject to egress firewall rules.
- **Private Google Access:** VMs with only internal IPs can reach Google APIs and services.

The diagram shows the design.

```mermaid
flowchart LR
  ENG["Engineer"] -->|"gcloud ssh via IAP<br/>(IAM checked)"| IAP["IAP<br/>35.235.240.0/20"]
  IAP -->|"TCP 22, firewall<br/>allow-iap-ssh"| VM["VM in subnet<br/>10.10.0.0/24<br/>no external IP"]
  VM -->|"private IP"| SQL["Cloud SQL<br/>private IP from 10.20.0.0/16<br/>ipv4_enabled=false"]
  VM -->|"outbound only"| NAT["Cloud NAT"]
  NAT --> NET["Internet<br/>package mirrors"]
  VM -->|"Private Google Access"| API["Google APIs"]
  classDef user fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef edge fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef core fill:#dcfce7,stroke:#15803d,color:#14532d
  class ENG,NET,API user
  class IAP,NAT edge
  class VM,SQL core
```

## Worked example

**The design in Terraform** (`hashicorp/google` provider 7.46.2):

```hcl
resource "google_compute_network" "shop" {
  project                 = var.project_id
  name                    = "shop-vpc"
  auto_create_subnetworks = false # custom mode: we choose every range
}

resource "google_compute_subnetwork" "app" {
  project                  = var.project_id
  name                     = "app-${var.region}"
  region                   = var.region
  network                  = google_compute_network.shop.id
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true # reach Google APIs without external IPs
}

# Range reserved for Google-managed services (Cloud SQL) via private services access
resource "google_compute_global_address" "psa" {
  project       = var.project_id
  name          = "psa-range"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  address       = "10.20.0.0"
  prefix_length = 16
  network       = google_compute_network.shop.id
}

resource "google_service_networking_connection" "psa" {
  network                 = google_compute_network.shop.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.psa.name]
}

resource "google_sql_database_instance" "orders" {
  project          = var.project_id
  name             = "orders-db"
  region           = var.region
  database_version = "POSTGRES_17"
  depends_on       = [google_service_networking_connection.psa]

  settings {
    tier = "db-custom-2-7680"
    ip_configuration {
      ipv4_enabled    = false # no public IP
      private_network = google_compute_network.shop.id
    }
  }
}

# Only IAP's range may reach SSH, and only on VMs tagged "app"
resource "google_compute_firewall" "iap_ssh" {
  project       = var.project_id
  name          = "allow-iap-ssh"
  network       = google_compute_network.shop.id
  direction     = "INGRESS"
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["app"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
```

(The full file also has a `google_compute_router` and `google_compute_router_nat` for Cloud NAT, plus the provider block and variables.)

**Checking it without a cloud account.** `terraform validate` and `terraform fmt -check` passed with Terraform 1.15.6. I also ran `terraform plan -refresh=false` with a placeholder project and a fake access token, which plans new resources without calling Google Cloud. Nothing was applied. Real output, filtered:

```text
  # google_compute_firewall.iap_ssh will be created
  # google_compute_global_address.psa will be created
  # google_compute_network.shop will be created
  # google_compute_router.nat will be created
  # google_compute_router_nat.nat will be created
  # google_compute_subnetwork.app will be created
  # google_service_networking_connection.psa will be created
  # google_sql_database_instance.orders will be created
              + ipv4_enabled    = false
              + private_network = (known after apply)
Plan: 8 to add, 0 to change, 0 to destroy.
```

**Choices worth explaining:**
- `depends_on` on the SQL instance: the private connection must exist before Cloud SQL can take an address from the allocated range.
- `10.20.0.0/16` for services is generous on purpose; other managed services can use private services access too, and the range can't hold subnets.
- There's no rule for port 5432 from the internet, because the database has no public IP at all.

## What changes if…

**Follow-up:** “A second VPC, peered with this one, needs to reach the Cloud SQL instance. It can't. Why?”

<details>
<summary>Answer</summary>

- **Peering isn't transitive.** Cloud SQL's private IP is reached through a peering between your VPC and Google's service network. A network peered with *your* VPC can't use that second peering to reach the service network.
- **Options:**
  - use **Private Service Connect** for Cloud SQL, which gives an endpoint in each consumer network instead of relying on peering;
  - put the consumer in the same VPC, or use Shared VPC so both projects use one network;
  - run a proxy (such as the Cloud SQL Auth Proxy) in the first VPC for the second to connect through.
- **Check ranges too:** whichever you choose, the allocated range must not overlap the other network.

**Common mistake:** giving the database a public IP with an authorized network "temporarily" to make the second VPC work. It exposes the database to the internet and tends to outlive the reason.

</details>

## Practice and references

**Exercise:** The team later adds an internal HTTP load balancer and a GKE cluster in the same region. List the IP ranges you now need, suggest values that don't overlap the design above, and say which ones can't be changed later without recreating resources.

<details>
<summary>Answer key</summary>

- **GKE (VPC-native):** a node subnet, plus secondary ranges for Pods and Services, for example nodes `10.10.1.0/24` (a new subnet), Pods `10.30.0.0/16`, Services `10.31.0.0/20`.
- **Internal Application Load Balancer:** a proxy-only subnet in the region, for example `10.10.255.0/24`.
- **Keep clear of:** `10.10.0.0/24` (app subnet) and `10.20.0.0/16` (private services access).
- **Hard to change later:** a subnet's primary range can be expanded but never shrunk, and expansion can't be undone. A GKE cluster's original Pod range stays; you can add more Pod ranges later, but it's simpler to size them properly at the start.

</details>

**References**

- Official: [VPC networks](https://cloud.google.com/vpc/docs/vpc) — Reading goal: learn that networks are global, subnets regional, and the implied firewall rules.
- Official: [Private services access](https://cloud.google.com/vpc/docs/private-services-access) — Reading goal: understand allocated ranges, peering and the non-transitive limitation.
- Official: [Cloud SQL private IP](https://cloud.google.com/sql/docs/mysql/private-ip) — Reading goal: compare private services access and Private Service Connect for Cloud SQL.
- Official: [Using IAP for TCP forwarding](https://cloud.google.com/iap/docs/using-tcp-forwarding) — Reading goal: learn the firewall rule and IAM needed for SSH through IAP.
- Official: [Cloud NAT overview](https://cloud.google.com/nat/docs/overview) — Reading goal: see how VMs without external IPs reach the internet.
- Official: [Adding Pod IPv4 address ranges](https://cloud.google.com/kubernetes-engine/docs/how-to/multi-pod-cidr) — Reading goal: see how GKE clusters gain more Pod ranges after creation.
- Study: [VPC firewall rules](https://cloud.google.com/firewall/docs/firewalls) — Reading goal: learn the implied rules and the default network's rules.

**Related:** [F-004 What makes a subnet public](F-004-what-makes-a-subnet-public.md) · [F-044 Can't SSH to an Azure VM](F-044-azure-cannot-ssh-to-vm-nsg.md)
