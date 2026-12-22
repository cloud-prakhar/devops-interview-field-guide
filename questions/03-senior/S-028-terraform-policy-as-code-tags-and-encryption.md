# S-028 · Enforce tagging and encryption on Terraform plans with policy as code

> “Finance can't allocate 30% of our cloud bill because resources are missing owner tags, and an audit found two unencrypted volumes. Every team uses Terraform. Build me a check that stops these in the pipeline, and tell me where else you'd enforce it.”

**ID:** S-028 · **Band:** Senior · **Technology:** Terraform · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps · **Domains:** Security, Cost · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **The check evaluates the plan JSON**, not the HCL. Only the plan shows final values: defaults, modules and provider `default_tags` applied.
- You know the **gotchas:**
  - values unknown until apply (for example `tags_all`);
  - tags from provider `default_tags`;
  - encryption that lives in a separate resource, such as `aws_s3_bucket_server_side_encryption_configuration`.
- **CI wiring:** the policy runs after `plan`, fails the job with clear messages, and its exceptions are reviewed and expire.
- **Defence in depth beyond Terraform:**
  - `default_tags` to make the right thing easy;
  - cloud-side controls such as EBS encryption by default, organisation tag policies and service control policies;
  - detective checks for resources created outside Terraform.
- **Rollout:** start in warn mode, measure, then enforce.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd write the rules once, in Open Policy Agent's Rego, and run them on the plan JSON in every Terraform pipeline.

Plan JSON, because that's where the truth is. A module might set tags, or the provider's `default_tags` might, or a variable default might. Only the plan shows the final values. The pipeline runs `terraform plan -out=tfplan`, `terraform show -json tfplan > plan.json`, then `opa eval --fail-defined` on a `deny` rule. Any message fails the job and is printed in the pull request.

Rules to start with:
- every taggable resource has non-empty `owner` and `cost_center`;
- EBS volumes are encrypted;
- every new S3 bucket has an explicit KMS encryption configuration. S3 already encrypts new objects with SSE-S3 by default, but our standard is KMS.

Two gotchas I'd test for:
- **`tags_all` can be unknown at plan time**, so the policy computes effective tags itself: the provider's `default_tags` merged with the resource's own `tags`.
- **S3 encryption is a separate resource,** so the rule has to look for it, not an attribute on the bucket.

Rollout: run in warn-only mode for two weeks, publish the violations per team, then make it blocking. Exceptions go in a reviewed file with an owner and an expiry date.

Terraform isn't the only way resources get created, so I'd also turn on EBS encryption by default in every Region and use organisation tag policies. A detective rule, for example an AWS Config rule, catches anything created outside Terraform. And `default_tags` in our provider template makes compliance the default.”

</details>

## How it works and why

**Why the plan, not the code.** HCL shows intent spread across modules, variables and provider blocks. `terraform show -json` gives:
- `resource_changes`: each resource's `actions`, plus `after` and `after_unknown` values;
- `configuration`: provider settings and references between resources.

OPA's Terraform guide uses exactly this: convert the plan to JSON, then evaluate policies against it.

**Gotchas found in a real plan** (AWS provider 6.75.0, details in the worked example):

| Gotcha | What the plan shows | Policy handling |
| --- | --- | --- |
| Provider `default_tags` | `tags_all` includes them when known | Read `default_tags` from `configuration.provider_config` |
| Resource sets its own `tags` | `tags_all` is **unknown** (`after_unknown.tags_all = true`) | Compute effective tags = default tags overridden by resource tags |
| S3 encryption | Separate `aws_s3_bucket_server_side_encryption_configuration` resource | Check that one exists referencing the bucket |
| EBS encryption | `encrypted` attribute on the volume | Require `true` (or rely on account-level encryption by default) |

**CI wiring.** `opa eval --fail-defined` exits non-zero when the query result is defined, meaning there's at least one `deny` message. That's a clean pipeline gate. Sentinel in HCP Terraform, or Conftest, are alternatives with the same idea.

**Defence in depth.**
- **Make it easy.** Provider `default_tags` in a shared template, and modules with secure defaults ([P-026](../02-practitioner/P-026-terraform-module-design-and-versioning.md)).
- **Make it enforced in Terraform.** The plan policy (this article).
- **Make it enforced in the cloud.**
  - **EBS encryption by default** is a per-Region account setting. Once enabled, it can't be disabled for individual volumes or snapshots in that Region.
  - **S3** has encrypted all new object uploads with SSE-S3 since 5 January 2023. Require KMS only if your standard needs it.
  - **Organisation-level tag policies** and service control policies.
- **Detect the rest.** Use config rules or scheduled scans for resources created outside pipelines.

```mermaid
flowchart LR
  C["PR: Terraform change"] -->|"plan -out"| P["plan.json<br/>(terraform show -json)"]
  P -->|"opa eval --fail-defined"| O{"deny messages?"}
  O -->|"yes"| F["Job fails;<br/>messages in PR"]
  O -->|"no"| A["Approval → apply"]
  A -->|"API call"| CL["Cloud guardrails:<br/>EBS encryption by default,<br/>tag policies, SCPs"]
  CL -->|"scan"| D["Detective rules for<br/>non-Terraform resources"]
  classDef code fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class C,P code
  class O gate
  class F bad
  class A,CL,D ok
```

The diagram shows the layers. Code and plan (blue) pass a policy gate (purple). Failures (red) return to the author; passes (green) still meet cloud-side guardrails and detective checks.

## Worked example

**A real offline plan and policy run.** This used Terraform 1.15.6, `hashicorp/aws` 6.75.0 and OPA 1.23.3. The AWS provider was given fake lab credentials with validation skipped; planning new resources made no AWS API calls, and nothing was applied.

```hcl
provider "aws" {
  region                      = "eu-west-1"
  access_key                  = "AKIAIOSFODNN7EXAMPLE"   # AWS documentation example key; lab only
  secret_key                  = "lab-only-not-a-real-key"
  skip_credentials_validation = true
  skip_requesting_account_id  = true
  skip_metadata_api_check     = true
  default_tags {
    tags = { owner = "team-payments", cost_center = "cc-1234" }
  }
}

resource "aws_s3_bucket" "good" { bucket = "payments-reports-123456789012" }
resource "aws_s3_bucket_server_side_encryption_configuration" "good" {
  bucket = aws_s3_bucket.good.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
  }
}

resource "aws_s3_bucket" "bad" {
  bucket = "scratch-exports-123456789012"
  tags   = { owner = "" }
}

resource "aws_ebs_volume" "data" {
  availability_zone = "eu-west-1a"
  size              = 50
  encrypted         = false
}
```

What the plan JSON contained (trimmed):

```text
aws_ebs_volume.data   tags_all={'cost_center': 'cc-1234', 'owner': 'team-payments'}  encrypted=False
aws_s3_bucket.good    tags_all={'cost_center': 'cc-1234', 'owner': 'team-payments'}
aws_s3_bucket.bad     after.tags={'owner': ''}   after_unknown.tags_all=True
```

**The policy** (`policy.rego`, Rego v1 syntax):

```rego
package terraform.guardrails

import rego.v1

required_tags := {"owner", "cost_center"}

taggable := {"aws_s3_bucket", "aws_ebs_volume"}

default_tags := object.get(
	input.configuration.provider_config.aws.expressions,
	["default_tags", 0, "tags", "constant_value"],
	{},
)

# Resources being created or updated.
changes contains rc if {
	some rc in input.resource_changes
	some action in rc.change.actions
	action in {"create", "update"}
}

resource_tags(rc) := t if {
	t := rc.change.after.tags
	t != null
} else := {}

# Effective tags = provider default_tags, overridden by the resource's own tags.
effective_tags(rc) := object.union(default_tags, resource_tags(rc))

deny contains msg if {
	some rc in changes
	rc.type in taggable
	some tag in required_tags
	object.get(effective_tags(rc), tag, "") == ""
	msg := sprintf("%s: required tag %q is missing or empty", [rc.address, tag])
}

deny contains msg if {
	some rc in changes
	rc.type == "aws_ebs_volume"
	rc.change.after.encrypted != true
	msg := sprintf("%s: EBS volumes must be encrypted", [rc.address])
}

# Every bucket created in this plan needs an encryption configuration in the same plan.
deny contains msg if {
	some rc in changes
	rc.type == "aws_s3_bucket"
	not has_sse_config(rc.name)
	msg := sprintf("%s: no aws_s3_bucket_server_side_encryption_configuration for this bucket", [rc.address])
}

has_sse_config(name) if {
	some r in input.configuration.root_module.resources
	r.type == "aws_s3_bucket_server_side_encryption_configuration"
	some ref in r.expressions.bucket.references
	ref == sprintf("aws_s3_bucket.%s", [name])
}
```

**Results:**

```text
$ terraform plan -out=tfplan && terraform show -json tfplan > plan.json
$ opa eval -f pretty -d policy.rego -i plan.json "data.terraform.guardrails.deny"
[
  "aws_ebs_volume.data: EBS volumes must be encrypted",
  "aws_s3_bucket.bad: no aws_s3_bucket_server_side_encryption_configuration for this bucket",
  "aws_s3_bucket.bad: required tag \"owner\" is missing or empty"
]
$ opa eval --fail-defined -f raw -d policy.rego -i plan.json "data.terraform.guardrails.deny[_]"
opa exit (violations)=1

# after setting owner = "team-data", adding the encryption configuration and encrypted = true:
Plan: 5 to add, 0 to change, 0 to destroy.
undefined
opa exit (fixed)=0
```

The empty `owner = ""` on the resource overrode the good default tag. Effective-tag logic caught it even though `tags_all` was unknown.

**Limit of this example:** the policy reads only the root module's configuration for the S3 encryption check. For modules, walk `configuration.root_module.module_calls` recursively, or check `planned_values` instead.

## What changes if…

**Follow-up:** “A team has a legitimate need for an unencrypted volume: a vendor appliance that won't boot otherwise. How do exceptions work?”

<details>
<summary>Answer</summary>

Exceptions are data, reviewed like code, and they expire.

Keep an `exceptions.json`, owned by the security team through CODEOWNERS. Each entry holds:
- the exact resource address and the rule it's exempt from;
- the reason and the approver;
- a ticket link and an expiry date.

The policy skips a violation only if a matching, unexpired exception exists. Expired exceptions fail the pipeline, which forces a conversation.

Pair the exception with a compensating control, for example the appliance in an isolated subnet with no sensitive data. Report open exceptions monthly.

**Common mistake:** letting teams disable the check in their pipeline, or adding a blanket `skip_policy = true` variable. Exceptions should be narrow (one resource, one rule), visible and temporary.

</details>

## Practice and references

**Exercise:** Reproduce the offline plan with the AWS provider and fake credentials (no account needed), then extend the policy to deny any `aws_security_group` ingress rule with `cidr_blocks` containing `0.0.0.0/0` on port 22. Test with one compliant and one non-compliant group.

<details>
<summary>Answer key</summary>

Iterate over `rc.change.after.ingress` for `aws_security_group` changes. Deny when `"0.0.0.0/0"` is in `rule.cidr_blocks` and `rule.from_port <= 22` and `rule.to_port >= 22`. Also handle `aws_vpc_security_group_ingress_rule` resources, which use `cidr_ipv4` and separate port attributes. Teams use either style.

The non-compliant group should produce one deny message and `--fail-defined` should exit 1. The compliant one should produce none.

Initialising the AWS provider downloads several hundred megabytes. Planning creates nothing and makes no AWS API calls for new resources with validation skipped. Delete the folder afterwards.

</details>

**References**

- Official: [OPA: Terraform](https://www.openpolicyagent.org/docs/terraform) — Reading goal: follow the plan-to-JSON workflow and policy structure.
- Official: [OPA CLI reference](https://www.openpolicyagent.org/docs/cli) — Reading goal: use `--fail-defined` as a CI gate.
- Official: [Amazon S3 default encryption FAQ](https://docs.aws.amazon.com/AmazonS3/latest/userguide/default-encryption-faq.html) — Reading goal: know what S3 encrypts by default since January 2023.
- Official: [EBS encryption by default](https://docs.aws.amazon.com/ebs/latest/userguide/encryption-by-default.html) — Reading goal: enable the Region-level setting as a cloud-side guardrail.
- Official: [JSON output format](https://developer.hashicorp.com/terraform/internals/json-format) — Reading goal: understand `after`, `after_unknown` and `configuration` in plan JSON.
- Study: [Policy enforcement in HCP Terraform](https://developer.hashicorp.com/terraform/cloud-docs/policy-enforcement) — Reading goal: compare managed policy runs with a pipeline-based OPA check.

**Related:** [S-026 CI plan wants to destroy the prod database](S-026-ci-plan-wants-to-destroy-prod-database.md) · [P-026 module design and versioning](../02-practitioner/P-026-terraform-module-design-and-versioning.md)
