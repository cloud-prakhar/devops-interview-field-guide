# S-026 · The CI plan says it will destroy the production database

> “A pull request that only changes an alarm threshold shows, in the production plan job, `2 to destroy`: both production databases. The approver almost clicked apply. Walk me through how you investigate it, and what you change so this can't reach an apply again.”

**ID:** S-026 · **Band:** Senior · **Technology:** Terraform · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Databases, Security · **Also:** AWS, GitHub Actions · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Contain first.** Block the apply and freeze applies to that state. Treat it as a near miss and record it.
- **Evidence-driven diagnosis.** You use the plan's reason lines (`because key ... is not in for_each map`, `# forces replacement`, `has moved`), the exact CI command, the state used, and the provider versions.
- You know the **usual causes:**
  - the wrong or missing variable file (a `for_each` map comes out empty);
  - the wrong backend key or workspace;
  - a resource renamed without `moved`;
  - a provider upgrade changing an attribute that forces replacement;
  - a data source returning nothing.
- **Layered prevention:**
  - fail fast on missing inputs;
  - `prevent_destroy` and cloud-side deletion protection;
  - an automated **plan guard** that blocks deletes of protected types;
  - a human approval for any destroy.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, contain it. Mark the pull request blocked, pause applies to that state, and tell the team. Nothing has happened yet, but it's a near miss, so I'd open a ticket and record the timeline.

Then I read the plan carefully, not just the summary. Terraform tells you why. If the lines say ‘because key ["orders"] is not in for_each map’, the databases come from a map that's now empty. That usually means the job didn't load the production variables. If it says ‘must be replaced’ with an attribute marked `# forces replacement`, it's a real attribute difference, often from a provider upgrade.

So I'd check, in order:
1. The exact command the CI job ran: was `-var-file=prod.tfvars` passed, and was the right backend key used?
2. Whether the pull request touched the workflow, provider versions or the lock file.
3. Whether any resource was renamed without `moved`.

Say we find a refactor of the workflow dropped `-var-file`. The databases variable then fell back to its default, an empty map, and `for_each` planned to destroy both.

Fixes, in layers:
- The variable gets no default, plus a validation that it isn't empty, so a missing file fails the plan.
- Databases get `prevent_destroy`, and RDS deletion protection, so even a bad apply fails at the API.
- CI runs a plan guard on the JSON plan that blocks any delete of protected types, unless a separate, named approval is given.
- The approval page shows the summary line prominently.”

</details>

## How it works and why

**Read the reason lines.** Terraform annotates why each destroy or replace is planned. These map to causes:

| Plan line | Likely cause |
| --- | --- |
| `(because key ["x"] is not in for_each map)` | `for_each` input changed or empty: missing tfvars, failed data source, wrong workspace |
| `(because index [n] is out of range for count)` | `count` shrank ([F-029](../01-foundations/F-029-terraform-count-versus-for-each.md)) |
| `must be replaced` + `# forces replacement` | Real attribute difference, often after a provider upgrade or default change |
| `will be destroyed` with no new address | Resource block removed or renamed without `moved` ([P-028](../02-practitioner/P-028-terraform-moved-blocks-refactor.md)) |
| Everything is created, nothing exists | Wrong backend key or an empty state |

**The missing-variable trap.** If a collection variable defaults to empty (`default = {}`) and the per-environment file isn't passed, `for_each` iterates over nothing. Every existing instance then plans for destruction. Remove the default so the variable is required, and validate that it isn't empty. A missing input then fails the plan instead of producing a destructive one.

**Defence in depth.**
- **Code:** a required input with validation; `lifecycle { prevent_destroy = true }` on stateful resources. That rejects any plan destroying them, but it doesn't help if the block itself is deleted.
- **Cloud:** RDS deletion protection; the RDS docs say it must be turned off before deleting an instance. Take a final snapshot on deletion, and keep backups.
- **Pipeline:** a plan guard reads `terraform show -json` and fails on `delete` actions for protected types. It runs before any human sees an approve button.
- **Process:** destroys of protected types need a separate, named approval with a ticket. The person approving sees the summary line and the reason lines.

The diagram shows the layers a destructive change must get past. Any one of them stops it (red); only a plan that passes every layer reaches the approval and apply (green).

```mermaid
flowchart LR
  PR["PR: alarm threshold"] -->|"CI: terraform plan"| V{"Required vars<br/>+ validation"}
  V -->|"missing tfvars"| X1["Plan fails"]
  V -->|"ok"| PD{"prevent_destroy"}
  PD -->|"DB destroy planned"| X2["Plan rejected"]
  PD -->|"ok"| G{"Plan guard on JSON"}
  G -->|"protected delete"| X3["Pipeline blocked"]
  G -->|"clean"| A["Approval → apply"]
  A -->|"API still checks"| DP["RDS deletion protection"]
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef neutral fill:#dbeafe,stroke:#2563eb,color:#172554
  class X1,X2,X3 stop
  class V,PD,G gate
  class A,DP ok
  class PR neutral
```

## Worked example

**Reproducing the near miss** (real run, Terraform 1.15.6; `terraform_data` stands in for `aws_db_instance`).

```hcl
variable "databases" {
  type    = map(string)
  default = {}
}
# stands in for aws_db_instance: one per entry in the env's tfvars
resource "terraform_data" "db" {
  for_each = var.databases
  input    = each.value
}
```

```hcl
# prod.tfvars
databases = { orders = "postgres-16", ledger = "postgres-16" }
```

Applied once with `-var-file=prod.tfvars`. Then the CI job, after a workflow refactor, runs without it:

```text
$ terraform plan -out=tfplan
  # terraform_data.db["ledger"] will be destroyed
  # terraform_data.db["orders"] will be destroyed
Plan: 0 to add, 0 to change, 2 to destroy.
```

**A plan guard** that runs right after `plan` in CI:

```python
"""Fail a pipeline if a plan deletes or replaces protected resources.
Usage: terraform show -json tfplan | python3 plan_guard.py"""
import json, sys

PROTECTED_TYPES = {"aws_db_instance", "aws_rds_cluster", "aws_s3_bucket", "terraform_data"}
plan = json.load(sys.stdin)
bad = [rc["address"] for rc in plan.get("resource_changes", [])
       if rc["type"] in PROTECTED_TYPES and "delete" in rc["change"]["actions"]]
if bad:
    print("BLOCKED: plan deletes or replaces protected resources:")
    for a in bad:
        print("  -", a)
    sys.exit(1)
print("OK: no protected deletions")
```

```text
$ terraform show -json tfplan | python3 plan_guard.py
BLOCKED: plan deletes or replaces protected resources:
  - terraform_data.db["ledger"]
  - terraform_data.db["orders"]
guard exit=1

# with -var-file=prod.tfvars restored:
No changes. Your infrastructure matches the configuration.
OK: no protected deletions
guard exit=0
```

(`terraform_data` is in the protected list only for this lab.) Replacements show `delete` among the actions too, so the guard catches both destroy and replace.

**Making the missing input fail fast:**

```hcl
variable "databases" {
  type = map(string)
  validation {
    condition     = length(var.databases) > 0
    error_message = "databases is empty: did you forget -var-file for this environment?"
  }
}
```

```text
$ terraform plan
Error: No value for required variable
$ terraform plan -var 'databases={}'
Error: Invalid value for variable
databases is empty: did you forget -var-file for this environment?
```

## What changes if…

**Follow-up:** “This time the reason line says `# forces replacement` on `engine_version`, after Dependabot bumped the AWS provider. Nobody changed the database code. What now?”

<details>
<summary>Answer</summary>

That's a real attribute difference introduced by the provider change, not by your code.

1. **Read the provider's changelog and upgrade guide** for the versions in the bump. Look for changes to how that attribute is read, normalised or defaulted.
2. **Compare the plan's before and after values.** Often it's normalisation, for example `16` versus `16.4`.
3. **Fix it in the safest way that applies:**
   - pin the provider back in the lock file until it's understood;
   - set the attribute to the exact value the provider now expects, so the plan becomes in-place or no-op;
   - or use the provider's documented setting for that case.

Only accept a replacement of a database through a planned migration, never through a dependency bump. Provider upgrades go through a dedicated pull request with plans for every environment ([S-027](S-027-terraform-provider-major-upgrade.md)), not mixed into feature changes.

**Common mistake:** “fixing” the plan by adding `ignore_changes = [engine_version]`. That hides the issue and blocks real engine upgrades later. Understand the difference, then make the code state the truth.

</details>

## Practice and references

**Exercise:** Reproduce the lab, then extend `plan_guard.py`:
1. Allow a protected delete only when an environment variable `ALLOW_DESTROY` lists that exact address.
2. Print the plan's `action_reason`, if present, for each blocked address.

<details>
<summary>Answer key</summary>

Build an allow-list from `os.environ.get("ALLOW_DESTROY", "").split(",")` and skip blocked addresses that appear in it. Print `rc.get("action_reason", "")` next to each address.

For the missing-tfvars case, a real run printed `terraform_data.db["ledger"] delete_because_each_key` and the same for `orders`. The JSON output format docs define it as the instance key not matching any key in the current `for_each` value.

The allow-list should come from a separate, protected approval step (for example a GitHub environment with required reviewers), not from the pull request author.

Runs locally with no cost.

</details>

**References**

- Official: [lifecycle meta-argument](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle) — Reading goal: understand `prevent_destroy` and its limit when a block is removed.
- Official: [JSON output format](https://developer.hashicorp.com/terraform/internals/json-format) — Reading goal: read `actions` and `action_reason` for automated guards.
- Official: [Input variables: validation](https://developer.hashicorp.com/terraform/language/values/variables) — Reading goal: make missing or empty inputs fail the plan.
- Official: [Deleting an RDS DB instance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_DeleteInstance.html) — Reading goal: see deletion protection and final snapshot options.
- Study: [terraform plan command](https://developer.hashicorp.com/terraform/cli/commands/plan) — Reading goal: use `-out` and `-detailed-exitcode` in pipelines.

**Related:** [F-028 read a Terraform plan](../01-foundations/F-028-read-a-terraform-plan-update-versus-replace.md) · [P-025 Terraform drift](../02-practitioner/P-025-terraform-drift-from-console-change.md) · [S-025 state boundaries](S-025-terraform-state-boundaries-split.md)
