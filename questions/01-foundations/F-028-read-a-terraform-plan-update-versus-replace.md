# F-028 · Read a Terraform plan: update in place versus replace

> “Here's a plan for a small change. Walk me through how you read it before approving. What's the difference between `~`, `-/+` and `+/-`, and which ones make you stop?”

**ID:** F-028 · **Band:** Foundations · **Technology:** Terraform · **Style:** Concept · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Reliability, Databases · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You read the **summary line first** (`Plan: X to add, Y to change, Z to destroy`) and compare it with what you expected the change to do.
- You know the symbols:
  - `+` create;
  - `-` destroy;
  - `~` update in place;
  - `-/+` destroy then create;
  - `+/-` create then destroy.
- You look for **`must be replaced`** and **`# forces replacement`**: a replacement of a stateful resource (database, volume, bucket) means **data loss or downtime** unless handled.
- You know the guard rails:
  - `prevent_destroy`;
  - `create_before_destroy`;
  - `-replace` for deliberate replacements;
  - `plan -out` so that what you reviewed is what gets applied.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I read the summary line and ask whether it matches the change. A one-line tag change should be ‘0 to add, 1 to change, 0 to destroy’. Any destroy in a change that shouldn't destroy anything is a stop sign.

Then I go resource by resource:
- `~` means update in place: the same object is modified, usually safe.
- `-/+` means Terraform must replace it: it destroys the old object first, then creates a new one. That's downtime, and for a database or disk it's data loss.
- `+/-` is also a replacement, but with `create_before_destroy` set: the new object is created before the old one is removed. Less downtime, but you briefly have two, and names must not clash.

Inside a replaced resource I look for the attribute marked `# forces replacement`. That's the change the provider can't make in place, like a database engine or an availability zone.

If a stateful resource is being replaced and that wasn't the intent, I don't approve. We fix the code, or plan a migration with backups. Production databases should have `prevent_destroy`, so Terraform refuses such a plan outright. And I approve a saved plan file, so the apply runs exactly what I read.”

</details>

## How it works and why

**Symbols and what they mean.**

| Symbol | Header text | Meaning | Risk |
| --- | --- | --- | --- |
| `+` | will be created | New object | Low; check cost and names |
| `~` | will be updated in-place | Same object, changed attributes | Usually low; some updates restart things |
| `-/+` | must be replaced | Destroy, then create | High for stateful resources |
| `+/-` | must be replaced (create before destroy) | Create, then destroy | Medium; brief duplicates, name clashes |
| `-` | will be destroyed | Object removed | High; confirm intent |

**Why replacement happens.** Some attributes can't be changed through the provider's API on an existing object, so the provider tells Terraform the object must be replaced. In the plan, that attribute is annotated `# forces replacement`. In JSON plan output, the resource's `action_reason` is `replace_because_cannot_update`. Other reasons include `replace_because_tainted` and `replace_by_request` (from `-replace`).

**Guard rails.**
- **`lifecycle { prevent_destroy = true }`.** Terraform rejects any plan that would destroy the object and returns an error. The docs note it does **not** protect you if you delete the resource block from the code. Then Terraform destroys the object anyway.
- **`lifecycle { create_before_destroy = true }`.** Changes the replacement order to create first (`+/-`). Useful for things referenced by others, such as launch templates or certificates.
- **`terraform plan -replace=ADDRESS`.** Deliberately replace one degraded object, visible in review as “will be replaced, as requested”.
- **`terraform plan -detailed-exitcode`.** Exits 0 for no changes, 1 for an error, 2 for changes present. Useful to gate pipelines.
- **`plan -out` then `apply PLANFILE`.** Applies exactly what was reviewed ([F-003](F-003-terraform-from-clone-to-proof.md)).

**Reading order checklist.**
1. Summary line: does it match the intent?
2. Any `-` or replacement on stateful resources (databases, volumes, buckets, DNS zones, key vaults)?
3. For each `-/+`, which attribute forces it, and is that intended?
4. `(known after apply)` values that other resources depend on, such as new IDs that trigger more changes.
5. Unexpected changes you didn't make. These signal drift or a provider upgrade.

```mermaid
flowchart TD
  S["Read summary line"] -->|"matches intent?"| Q{"Any destroy or replace?"}
  Q -->|"no"| OK["Approve saved plan"]
  Q -->|"yes"| R{"Stateful resource?<br/>DB, volume, bucket"}
  R -->|"no, and intended"| OK
  R -->|"yes"| F["Find '# forces replacement'<br/>attribute"]
  F -->|"unintended"| X["Stop: fix code"]
  F -->|"intended"| M["Plan migration:<br/>backup, window, rollback"]
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class S,Q,R,F step
  class OK ok
  class X stop
  class M warn
```

The diagram is the review path: blue questions lead either to approval (green), a stop (red), or a planned migration (amber) when replacing a stateful resource is truly intended.

## Worked example

**All three change types in one real plan** (Terraform 1.15.6; `terraform_data` stands in for real resources, so no cloud account is needed):
- changing `input` is updatable in place;
- changing `triggers_replace` forces replacement.

```hcl
variable "size" {
  type    = string
  default = "small"
}
variable "engine" {
  type    = string
  default = "postgres-16"
}

# "input" changes update in place; "triggers_replace" changes force replacement.
resource "terraform_data" "web" {
  input = var.size
}

resource "terraform_data" "db" {
  input            = var.size
  triggers_replace = var.engine
}

resource "terraform_data" "cache" {
  triggers_replace = var.engine
  lifecycle {
    create_before_destroy = true
  }
}
```

After applying the defaults, plan a change of both variables:

```text
$ terraform plan -var size=large -var engine=postgres-17 -out=tfplan

  # terraform_data.cache must be replaced
+/- resource "terraform_data" "cache" {
      ~ id               = "ea9b8f6e-..." -> (known after apply)
      ~ triggers_replace = "postgres-16" -> "postgres-17"
    }

  # terraform_data.db must be replaced
-/+ resource "terraform_data" "db" {
      ~ id               = "fca90032-..." -> (known after apply)
      ~ input            = "small" -> "large"
      ~ output           = "small" -> (known after apply)
      ~ triggers_replace = "postgres-16" -> "postgres-17"
    }

  # terraform_data.web will be updated in-place
  ~ resource "terraform_data" "web" {
        id     = "a1860d83-..."
      ~ input  = "small" -> "large"
      ~ output = "small" -> (known after apply)
    }

Plan: 2 to add, 1 to change, 2 to destroy.
```

The same plan as JSON, which is what automated checks should read:

```text
$ terraform show -json tfplan | python3 -c '...print address, actions, action_reason...'
terraform_data.cache ['create', 'delete'] replace_because_cannot_update
terraform_data.db ['delete', 'create'] replace_because_cannot_update
terraform_data.web ['update']
```

With a real provider, the attribute that caused the replacement carries `# forces replacement`, as in HashiCorp's plan tutorial.

**Guard rails in action:**

```text
$ terraform plan -replace=terraform_data.web
  # terraform_data.web will be replaced, as requested
Plan: 1 to add, 0 to change, 1 to destroy.

# after adding prevent_destroy = true to "cache":
$ terraform plan -var engine=postgres-17
Error: Instance cannot be destroyed
Resource terraform_data.cache has lifecycle.prevent_destroy set, but the plan
...
```

## What changes if…

**Follow-up:** “A teammate renamed a resource block from `aws_db_instance.main` to `aws_db_instance.primary`. The plan shows the database will be destroyed and created. They say it's just a rename. What do you tell them?”

<details>
<summary>Answer</summary>

To Terraform it isn't a rename. State tracks objects by address. `aws_db_instance.main` disappeared from the code, so Terraform plans to destroy that object, and `aws_db_instance.primary` is new, so it plans to create one. The plan shows them as a separate destroy and create, and applying it would delete the production database.

The fix is a `moved` block:

```hcl
moved {
  from = aws_db_instance.main
  to   = aws_db_instance.primary
}
```

The plan then shows the object moving to its new address with no destroy.

**Common mistake:** relying on `prevent_destroy` alone here. It does block this plan, because the old object would be destroyed, but the real fix is to tell Terraform about the rename. Remember also that deleting a resource block together with its `prevent_destroy` setting removes the protection.

</details>

## Practice and references

**Exercise:** Using the configuration above, apply the defaults, then rename `terraform_data.web` to `terraform_data.frontend` and run `plan`. Then add a `moved` block and plan again. Compare the summary lines.

<details>
<summary>Answer key</summary>

Without `moved`, the plan reads `Plan: 1 to add, 0 to change, 1 to destroy.` It destroys `web` and creates `frontend`.

With:

```hcl
moved {
  from = terraform_data.web
  to   = terraform_data.frontend
}
```

the plan says `terraform_data.web has moved to terraform_data.frontend` and `Plan: 0 to add, 0 to change, 0 to destroy.` That matches what the rename really is.

It runs locally with no cost.

</details>

**References**

- Official: [terraform plan command](https://developer.hashicorp.com/terraform/cli/commands/plan) — Reading goal: learn `-replace`, `-out` and the `-detailed-exitcode` values.
- Official: [lifecycle meta-argument](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle) — Reading goal: understand `create_before_destroy`, `prevent_destroy` and its limits.
- Official: [JSON output format](https://developer.hashicorp.com/terraform/internals/json-format) — Reading goal: read `actions` and `action_reason` for automated plan checks.
- Official: [Create a Terraform plan (tutorial)](https://developer.hashicorp.com/terraform/tutorials/cli/plan) — Reading goal: see `# forces replacement` in a real plan.
- Study: [Refactor modules with moved blocks](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring) — Reading goal: rename resources without destroying them.

**Related:** [F-003 from Terraform clone to proven infrastructure](F-003-terraform-from-clone-to-proof.md) · [F-027 variables, locals and outputs](F-027-terraform-variables-locals-outputs-and-precedence.md)
