# P-026 · Design and version a Terraform module other teams can trust

> “Five teams copy-paste the same bucket, logging and alarm setup in Terraform, and they've drifted apart. You're asked to turn it into a shared module. What goes in the module, what stays out, and how do teams upgrade without surprises?”

**ID:** P-026 · **Band:** Practitioner · **Technology:** Terraform · **Style:** Concept · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- The module **raises the level of abstraction.** It describes a concept, like “a compliant log bucket with alarms”, not a thin wrapper around one resource.
- A **small, typed interface:**
  - required inputs only where needed;
  - safe defaults, such as encryption and public access blocked;
  - validation;
  - useful outputs;
  - a README.
- **Callers configure providers and backends;** the module doesn't.
- **Versioning with semantic versioning (semver):**
  - releases are tagged;
  - callers pin a version (`?ref=v1.2.0` for Git, or `version = "~> 1.2"` for registry modules);
  - behaviour changes are major versions with upgrade notes;
  - examples and tests ship in CI.
- You know that **changing a default is a behaviour change** for every caller who didn't set it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd make the module represent the thing teams actually need: a log bucket with encryption, public access blocked, lifecycle rules, and the alarms. Not a wrapper around one `aws_s3_bucket`; HashiCorp's guidance says thin wrappers around a single resource type usually aren't worth it.

**The interface.** A few typed variables: `name`, `retention_days` with validation, optional tags. Secure settings are fixed, not exposed as toggles, so nobody can turn encryption off. Outputs give callers what they need, like the bucket name and ARN. The module has no provider or backend blocks; the caller owns those.

**Structure.** The standard layout: `main.tf`, `variables.tf`, `outputs.tf`, a README, and an `examples/` folder that CI plans or tests on every change.

**Versioning.** Releases are Git tags following semver. Callers pin `?ref=v1.2.0`, or `version = "~> 1.2"` from a private registry. Patch is a fix, minor adds optional features, major is anything that changes existing behaviour. That includes changing a default, renaming an input, or anything that would replace resources. Major releases come with upgrade notes and `moved` blocks where addresses change.

Teams upgrade by bumping the pin in a pull request and reading the plan. Bumping a ref needs `terraform init` before the plan will run.”

</details>

## How it works and why

**What makes a good module.** HashiCorp's module guidance:
- A good module raises the level of abstraction by describing a new concept built from provider resources.
- It recommends against modules that are just thin wrappers around single other resource types.
- Over-using modules makes configuration harder to understand. Keep the tree relatively flat, and compose modules in the root rather than nesting deeply.

**Standard structure.**

| File | Purpose |
| --- | --- |
| `main.tf` | Resources |
| `variables.tf` | Inputs with `type`, `description`, `validation` |
| `outputs.tf` | What callers can use |
| `versions.tf` | `required_providers` with minimum versions (not provider configuration) |
| `README.md` | Purpose, inputs, outputs, examples |
| `examples/` | Working callers, used by CI |

**Interface rules.**
- **Secure by default, not by option.** Don't add a `encrypt = false` toggle you'd never approve.
- **Validate inputs** so mistakes fail at plan time.
- **Don't configure providers inside shared modules.** The caller passes provider configuration, which keeps modules reusable across accounts and regions.
- **Outputs are part of the contract.** Removing one breaks callers, so it's a major change.

**Pinning versions.**
- **Git source:** `source = "git::https://example.com/vpc.git?ref=v1.2.0"`, or a commit SHA for immutability.
- **Registry source:** `version = "~> 1.2"`. The `~>` operator lets only the right-most component increase, so `~> 1.2` allows 1.3 and 1.10 but not 2.0. The `version` argument works only for modules from a registry.
- **Never `ref=main`** in production. Every `init` could pull different code.

**What counts as a major version.**
- removing or renaming an input or output;
- changing a default value;
- a change that forces replacement of existing resources;
- raising the minimum provider version past what callers can use.

The diagram shows a release from the module repository (purple) to callers (blue). Each caller upgrades on its own schedule by bumping its pin and reviewing the plan (green).

```mermaid
flowchart LR
  M["Module repo<br/>main.tf, variables.tf,<br/>outputs.tf, examples/"] -->|"CI: fmt, validate,<br/>plan/test examples"| T["Tag release<br/>v1.3.0 (minor) / v2.0.0 (major)"]
  T -->|"release notes"| A["Team A pins ?ref=v1.3.0"]
  T -->|"upgrade notes + moved blocks"| B["Team B bumps to v2.0.0"]
  A -->|"init + plan reviewed"| PA["Apply"]
  B -->|"init + plan reviewed"| PB["Apply"]
  classDef src fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef caller fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class M,T src
  class A,B caller
  class PA,PB ok
```

## Worked example

**A default change is a breaking change.** This is a real run with Terraform 1.15.6 and a local Git repository as the module source.

The module, tagged `v1.0.0`:

```hcl
variable "name" {
  type        = string
  description = "Bucket-like name prefix"
}
variable "retention_days" {
  type    = number
  default = 30
}
resource "terraform_data" "store" {
  input = { name = var.name, retention_days = var.retention_days }
}
output "name" { value = var.name }
```

Then the default changed from 30 to 90 and the module was tagged `v2.0.0`. The caller only sets `name`:

```hcl
module "logs" {
  source = "git::file:///path/to/modrepo?ref=v1.0.0"
  name   = "logs"
}
```

Bumping the ref and planning straight away:

```text
$ sed -i 's/ref=v1.0.0/ref=v2.0.0/' main.tf
$ terraform plan
Error: Module source has changed
... "terraform init" to install all modules required by this configuration.

$ terraform init
Downloading git::file:///.../modrepo?ref=v2.0.0 for logs...
$ terraform plan
          ~ retention_days = 30 -> 90
Plan: 0 to add, 1 to change, 0 to destroy.
```

The caller changed nothing about retention, but its infrastructure changes. That's why changing a default is a major version, with a release note saying “set `retention_days = 30` to keep the old behaviour”.

**A caller using a private registry** (illustrative):

```hcl
module "logs" {
  source  = "app.terraform.io/<your-org>/log-bucket/aws"
  version = "~> 1.3"     # accepts 1.3.x, 1.4, ... but never 2.0
  name    = "payments-logs"
}
```

## What changes if…

**Follow-up:** “One team needs public read on their bucket for a static website. They ask you to add `public = true` to the module. What do you do?”

<details>
<summary>Answer</summary>

Don't add a toggle that turns off a security control for everyone's module.

A public website bucket is a different concept with different controls: website hosting, a CDN in front, read-only access through the CDN instead of public bucket access. That deserves its own module, such as `static-site`, reviewed by security, or a standard pattern the team uses directly.

The log bucket module stays simple and safe. Its guarantee is “never public”, which is exactly what auditors want to rely on.

**Common mistake:** growing a module into a pile of boolean flags to please every caller. Each flag doubles the combinations to test, and security-relevant flags make the module's guarantees meaningless. Split by concept instead.

</details>

## Practice and references

**Exercise:** Reproduce the experiment above with a local Git repository. Tag `v1.0.0`, change a default and tag `v2.0.0`, then bump the caller's `ref`. Afterwards, set `retention_days = 30` explicitly in the caller and plan again.

<details>
<summary>Answer key</summary>

After bumping the `ref`, `plan` fails with `Module source has changed` until you run `terraform init`. The plan then shows `retention_days = 30 -> 90`.

Setting `retention_days = 30` explicitly in the caller makes the plan show no changes. An explicit input overrides the module's default. That's the upgrade note you'd publish with a default change.

Runs locally with no cost.

</details>

**References**

- Official: [Creating modules](https://developer.hashicorp.com/terraform/language/modules/develop) — Reading goal: learn when to write a module and why thin wrappers are discouraged.
- Official: [Standard module structure](https://developer.hashicorp.com/terraform/language/modules/develop/structure) — Reading goal: use the expected files and README.
- Official: [Use modules in your configuration](https://developer.hashicorp.com/terraform/language/modules/configuration) — Reading goal: pin Git sources with `ref` and registry modules with `version`.
- Official: [Version constraints](https://developer.hashicorp.com/terraform/language/expressions/version-constraints) — Reading goal: understand exactly what `~>` allows.
- Study: [Module composition](https://developer.hashicorp.com/terraform/language/modules/develop/composition) — Reading goal: keep module trees flat and compose in the root module.

**Related:** [F-029 count versus for_each](../01-foundations/F-029-terraform-count-versus-for-each.md) · [P-025 Terraform drift from a console change](P-025-terraform-drift-from-console-change.md)
