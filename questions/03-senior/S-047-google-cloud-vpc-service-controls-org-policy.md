# S-047 · Guarding a Google Cloud data platform with organization policies and VPC Service Controls

> “Our data platform keeps customer data in BigQuery and Cloud Storage across a few projects. Security's worry is exfiltration: a stolen service account key, or an insider copying a table to a project they own. IAM is already tight. What would you add, and how would you roll it out without breaking the pipelines?”

**ID:** S-047 · **Band:** Senior · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Security, Architecture, Analytics · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Two different tools, used together:**
  - **organization policies** restrict *what can be configured* (no service account keys, no public buckets, approved locations), inherited down the hierarchy;
  - **VPC Service Controls** restrict *where data can flow*. A **service perimeter** around projects blocks API calls that cross its boundary, independent of IAM.
- **Why IAM isn't enough:** a principal with valid permissions can still copy data to a bucket or table *outside* the organization's control, or use stolen credentials from anywhere. A perimeter blocks both.
- **Controlled exceptions:** **access levels** (for example, trusted IP ranges) and **ingress and egress rules** for named identities and services, not broad holes.
- **Safe rollout:**
  - **dry run** first: violations are logged, not blocked;
  - read the logs, add rules for legitimate flows, then enforce;
  - organization policies are tested on a non-production folder first and are usually not retroactive.
- **Knowing the limits:** perimeters protect supported services only; use the restricted virtual IP (VIP) so workloads in the perimeter can't reach unsupported APIs.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“IAM answers *who* can do something. Exfiltration is often someone who *can* read the data copying it somewhere they control, or a stolen credential used from outside. So I'd add two layers.

**Organization policies, at the organization or the data folder.** Disable service account key creation, so there are no long-lived keys to steal. Enforce public access prevention on Cloud Storage. Restrict resource locations to our approved regions. These are preventive, inherited by every project, and they stop the most common mistakes being made at all. Most aren't retroactive, so I'd also inventory existing keys and public buckets.

**A VPC Service Controls perimeter around the data projects,** restricting Cloud Storage and BigQuery. Inside the perimeter, services talk normally. A request that crosses the boundary is denied, even if IAM allows it: copying a table to a project outside, or `gcloud storage cp` to an outside bucket, or someone using a stolen credential from the internet. For the legitimate crossings, say the BI tool's project or an approved partner bucket, I'd write narrow ingress or egress rules for specific identities and services, and an access level for the corporate network if people query from laptops.

**Rollout.** I'd create the perimeter in dry run. Violations are logged but not blocked. I'd leave it through at least one full business cycle, month-end included, then go through the violation logs: each one is either a legitimate flow that needs a rule, or exactly what we want to stop. When the dry-run log is quiet, enforce. Organization policies go to a non-production folder first.

**Limits.** Perimeters cover supported services only, so I'd route workloads through the restricted VIP so they can't call unsupported APIs. And a perimeter doesn't replace IAM or audit logs; it adds an independent layer.”

</details>

## How it works and why

**Organization policies.**
- Each policy enforces one **constraint** on a resource in the hierarchy (organization, folder or project). Descendants inherit it.
- A policy can run in active mode, dry-run mode or both.
- New policies are usually **not retroactive**: they stop new violations. Retroactive constraints are labelled as such. Example: `sql.restrictPublicIp` leaves existing public IP access working.
- Useful constraints here:

| Constraint | Effect |
| --- | --- |
| `iam.disableServiceAccountKeyCreation` | No new service account keys |
| `storage.publicAccessPrevention` | Buckets can't be made public |
| `gcp.resourceLocations` | Resources only in approved locations, such as `in:europe-locations` |
| `iam.allowedPolicyMemberDomains` | IAM grants only to identities from your domains |
| `sql.restrictPublicIp` | No new public IP on Cloud SQL |

**VPC Service Controls.**
- A **service perimeter** protects the resources of chosen Google Cloud services (for example Cloud Storage and BigQuery) in the projects inside it. It controls access based on context such as identity and network origin, independently of IAM.
- It blocks reading from or copying to resources outside the perimeter. The docs' examples: `gcloud storage cp` to a public bucket, or `bq mk` creating a permanent external BigQuery table.
- It helps against stolen credentials, because access can be limited to authorised networks.
- **Exceptions:**
  - **access levels** describe trusted contexts, such as IP ranges;
  - **ingress and egress rules** allow specific identities to call specific services and methods across the boundary;
  - **perimeter bridges** connect perimeters.
- **Dry run:** a dry-run configuration logs requests it *would* deny without blocking them. Only requests allowed by the enforced configuration but denied by the dry run are logged.
- **Restricted VIP:** routing Google API traffic through `restricted.googleapis.com` stops workloads inside the perimeter calling APIs that VPC Service Controls doesn't support.
- **Denials** show in audit logs with the message `Request is prohibited by organization's policy` and a `vpcServiceControlsUniqueIdentifier`, which you use to diagnose them.

The diagram shows what the perimeter allows and blocks.

```mermaid
flowchart LR
  subgraph PER["Service perimeter: data_platform"]
    ING["ingest project<br/>Cloud Storage"] -->|"allowed: inside"| WH["warehouse project<br/>BigQuery"]
  end
  BI["BI project<br/>(outside)"] -->|"allowed by ingress rule:<br/>named identity, BigQuery only"| WH
  WH -.->|"blocked: copy to<br/>outside bucket"| EXT["attacker-owned<br/>project"]
  STOLEN["stolen credential<br/>from the internet"] -.->|"blocked: no access level"| ING
  ORG["Organization policies<br/>no keys, no public buckets,<br/>approved locations"] -->|"inherited by"| PER
  classDef in fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ok fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef pol fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  class ING,WH in
  class BI ok
  class EXT,STOLEN bad
  class ORG pol
```

## Worked example

**The guardrails as Terraform** (google provider 7.46.2). Validated and planned locally with placeholder IDs and a fake token; nothing was applied:

```hcl
# Organization policies: preventive guardrails, inherited by every folder and project
resource "google_org_policy_policy" "no_sa_keys" {
  name   = "organizations/${var.org_id}/policies/iam.disableServiceAccountKeyCreation"
  parent = "organizations/${var.org_id}"
  spec {
    rules { enforce = "TRUE" }
  }
}

resource "google_org_policy_policy" "public_access_prevention" {
  name   = "organizations/${var.org_id}/policies/storage.publicAccessPrevention"
  parent = "organizations/${var.org_id}"
  spec {
    rules { enforce = "TRUE" }
  }
}

resource "google_org_policy_policy" "locations" {
  name   = "organizations/${var.org_id}/policies/gcp.resourceLocations"
  parent = "organizations/${var.org_id}"
  spec {
    rules {
      values { allowed_values = ["in:europe-locations"] }
    }
  }
}

# VPC Service Controls: a perimeter around the data projects, first in dry run
resource "google_access_context_manager_service_perimeter" "data" {
  parent = "accessPolicies/${var.access_policy}"
  name   = "accessPolicies/${var.access_policy}/servicePerimeters/data_platform"
  title  = "data_platform"

  use_explicit_dry_run_spec = true
  spec {
    resources           = [for n in var.data_project_numbers : "projects/${n}"]
    restricted_services = ["storage.googleapis.com", "bigquery.googleapis.com"]
  }
  # no status block yet: nothing is enforced until the dry-run logs are clean
}
```

Real output (filtered):

```text
$ terraform validate
Success! The configuration is valid.
$ terraform plan -refresh=false -var-file=t.tfvars
  # google_access_context_manager_service_perimeter.data will be created
      + use_explicit_dry_run_spec = true
  # google_org_policy_policy.locations will be created
  # google_org_policy_policy.no_sa_keys will be created
  # google_org_policy_policy.public_access_prevention will be created
Plan: 4 to add, 0 to change, 0 to destroy.
```

My first attempt had an empty `status {}` block meaning “enforce nothing yet”. `validate` rejected it: an enforced configuration must name at least one of resources, restricted services or access levels. Leaving the block out is how you say “dry run only”.

**Rollout plan:**

| Week | Step | Exit check |
| --- | --- | --- |
| 1 | Org policies on a non-production folder; inventory existing keys and public buckets | No broken pipelines; inventory list owned |
| 2 | Org policies at the organization; perimeter in **dry run** | Policies active; dry-run violations flowing to logs |
| 3–6 | Triage each violation: add an ingress or egress rule, or mark it as “should be blocked” | A full month-end with no unexplained violations |
| 7 | Copy the dry-run spec to the enforced configuration | Pipeline success rates unchanged; denials only for expected cases |

## What changes if…

**Follow-up:** “Two days after enforcing, a nightly job fails with `Request is prohibited by organization's policy`. The on-call engineer wants to remove BigQuery from the perimeter's restricted services to get it running. What do you do?”

<details>
<summary>Answer</summary>

Fix the specific flow, not the perimeter:
- **Diagnose:** take the `vpcServiceControlsUniqueIdentifier` from the error and find the audit log entry. It shows the identity, the service, the method, and which side of the boundary each resource is on.
- **Decide:**
  - if the flow is legitimate (say the job writes results to a reporting project outside the perimeter), add a narrow **egress rule** for that service account, that service and that target project;
  - if it isn't, the perimeter did its job: escalate to security.
- **Test** the new rule in the dry-run configuration first if time allows.
- **Why not remove BigQuery:** that switches the protection off for every table, for everyone.

Afterwards, ask why dry run didn't catch it. Usually the job didn't run during the dry-run window (a monthly or quarterly job), which argues for a longer dry run.

**Common mistake:** treating a perimeter denial as an outage to be cleared, rather than a decision to be made about one data flow.

</details>

## Practice and references

**Exercise:** A data scientist says the perimeter blocks them from querying BigQuery from their laptop at home, although they have `roles/bigquery.dataViewer`. Explain why IAM allows it but the request fails, and give two acceptable fixes.

<details>
<summary>Answer key</summary>

- **Why:** IAM says *who*; the perimeter also checks *context*. The request comes from outside the perimeter, from an unapproved network, so it is denied regardless of the IAM role. That is the stolen-credential protection working.
- **Acceptable fixes:**
  - an **access level** for the corporate network or VPN ranges, attached to the perimeter, so requests from there are allowed;
  - an **ingress rule** for a specific group of identities, for BigQuery only, combined with an access level;
  - or have people work through an approved environment inside the perimeter, such as a managed notebook in a perimeter project.
- **Not acceptable:** an ingress rule for any identity from any source, which removes the protection.

</details>

**References**

- Official: [Overview of VPC Service Controls](https://cloud.google.com/vpc-service-controls/docs/overview) — Reading goal: learn what perimeters protect against and the restricted VIP.
- Official: [Dry run mode for service perimeters](https://cloud.google.com/vpc-service-controls/docs/dry-run-mode) — Reading goal: learn what is logged in dry run and how to enforce.
- Official: [Ingress and egress rules](https://cloud.google.com/vpc-service-controls/docs/ingress-egress-rules) — Reading goal: write narrow exceptions for identities and services.
- Official: [Introduction to the Organization Policy Service](https://cloud.google.com/resource-manager/docs/organization-policy/overview) — Reading goal: understand inheritance, dry run and why policies are usually not retroactive.
- Official: [Organization policy constraints](https://cloud.google.com/resource-manager/docs/organization-policy/org-policy-constraints) — Reading goal: look up the constraints used here.
- Official: [Restricting resource locations](https://cloud.google.com/resource-manager/docs/organization-policy/defining-locations) — Reading goal: use value groups such as `in:europe-locations` and their limits for global resources.
- Study: [Troubleshoot common issues with VPC Service Controls](https://cloud.google.com/vpc-service-controls/docs/troubleshooting) — Reading goal: trace a denial from its unique identifier.

**Related:** [S-043 Azure landing zone policy guardrails](S-043-azure-landing-zone-policy-guardrails.md) · [F-047 Google Cloud resource hierarchy and IAM roles](../01-foundations/F-047-google-cloud-resource-hierarchy-iam-roles.md) · [P-048 GKE Workload Identity Federation](../02-practitioner/P-048-google-cloud-gke-workload-identity-to-gcs.md)
