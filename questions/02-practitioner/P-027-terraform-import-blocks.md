# P-027 · Bring an existing resource under Terraform with an import block

> “A production resource was created by hand two years ago. We want Terraform to manage it from now on, without restarting or recreating it. Show me how you'd do it and how you'd prove nothing will change.”

**ID:** P-027 · **Band:** Practitioner · **Technology:** Terraform · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Reliability, Architecture · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You use an **`import` block**, which is reviewed in a pull request and shown in the plan, rather than an ad-hoc command against shared state.
- You **write or generate configuration** that matches the real object. `-generate-config-out` is a starting point to review, not a finished file; it's marked experimental.
- The acceptance test is a plan saying **“1 to import, 0 to add, 0 to destroy”**. Any replacement on import is a stop sign.
- You can explain and fix a **replacement caused by an attribute the provider can't read back.** You use a narrow `ignore_changes` with a comment, not `ignore_changes = all`.
- After import, the next plan shows **“No changes”**, and the import block can be removed later.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd do it in a pull request with an `import` block: the target address and the real object's ID, for example the bucket name or the instance ID.

For the resource configuration, I'd either write it by hand from the console settings, or run `terraform plan -generate-config-out=generated.tf` to get a draft. Generated config is experimental and often includes noise or misses things, so I review it like any other code: remove defaults that don't matter, and put names and tags into variables.

Then the key check is the plan. It must say ‘1 to import’ with zero destroys. In-place updates are acceptable only if I understand each one; some are provider-only settings that don't touch the real object. If the plan says the resource ‘must be replaced’, I stop. I find the attribute marked `# forces replacement` and fix the config to match reality.

Sometimes the provider can't read an attribute back at all, so the config can never match. Then a narrow `ignore_changes` on that one attribute, with a comment explaining why, is the honest fix.

After apply, I run plan again; it should say ‘No changes’. I'd also check that the real object wasn't restarted, for example its start time or uptime. The import block can be removed in a later pull request once every environment has applied it.”

</details>

## How it works and why

**Two pieces are needed.** The import docs say importing needs an `import` block, with the resource's unique ID and the address it will have in state, plus a destination `resource` block in your configuration.

```hcl
import {
  to = aws_s3_bucket.logs
  id = "legacy-logs-123456789012"     # placeholder: the real bucket name
}

resource "aws_s3_bucket" "logs" {
  bucket = "legacy-logs-123456789012"
}
```

The import block also accepts `for_each`, to import several objects of the same kind, and `identity` as an alternative to `id` for providers that support resource identity.

**Why import blocks rather than the old command.** An import block is part of a normal plan: reviewed, applied by CI with locking, and visible in the plan output (“will be imported”). The older `terraform import` command writes to state immediately from someone's terminal, with no plan to review.

**Generating configuration.** `terraform plan -generate-config-out=FILE` writes resource blocks for import targets that have no configuration. HashiCorp marks configuration generation as experimental, and the format may change. Review and edit what it produces before applying.

**The acceptance test.**

| Plan says | Meaning | Action |
| --- | --- | --- |
| `1 to import, 0 to add, 0 to change, 0 to destroy` | Config matches reality | Apply |
| `1 to import ... 1 to change` | Some attributes differ | Read each one: provider-only settings are fine, real changes need a decision |
| `must be replaced` / `1 to destroy` | Config can't match without recreating | **Stop.** Fix the `# forces replacement` attribute |

**Why replacement can appear on import.** Some attributes are set on creation but not returned by the provider's read, or are returned in a different form. The plan then sees a difference on a create-only attribute and proposes replacement. Fix it in this order:
1. Match the real value in config.
2. If the provider can't read the attribute at all, use `lifecycle { ignore_changes = [that_attribute] }` with a comment explaining why.
3. Check the provider's issue tracker.

The diagram shows the import loop. Code changes (blue) repeat until the plan gate (purple) shows no replacement; only then does the apply (green) run.

```mermaid
flowchart TD
  A["import block + resource<br/>(written or generated)"] -->|"terraform plan"| P{"Plan result"}
  P -->|"must be replaced"| F["Find '# forces replacement';<br/>match value or narrow ignore_changes"]
  F -->|"replan"| P
  P -->|"1 to import, 0 to destroy"| AP["Apply in reviewed PR"]
  AP -->|"plan again"| N["No changes;<br/>check object not restarted"]
  classDef code fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,F code
  class P gate
  class AP,N ok
```

## Worked example

**Importing a hand-made container** (real run: Terraform 1.15.6, `kreuzwerker/docker` v3.9.0). The container stands in for a production resource created by hand.

```text
$ docker run -d --name p027-legacy --restart unless-stopped --memory 128m alpine:3.20 sleep 3600
```

```hcl
terraform {
  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.0" }
  }
}
provider "docker" {}

import {
  to = docker_container.legacy
  id = "<full container ID from docker inspect>"
}
```

**Step 1: generate a draft.**

```text
$ terraform plan -generate-config-out=generated.tf
Warning: Config generation is experimental
  # Warning: this will destroy the imported resource
Plan: 1 to import, 1 to add, 0 to change, 1 to destroy.
```

The 60-line draft had the right `name`, `image`, `command`, `restart` and `memory`, but the plan wanted to **replace** the container. Applying that would have deleted and recreated it.

**Step 2: find why.**

```text
  # docker_container.legacy must be replaced
      + env = (known after apply) # forces replacement
```

The container's environment wasn't captured on import. Even setting `env` explicitly to the container's real value still planned `+ env = [ # forces replacement`. This provider doesn't read that attribute back on import.

**Step 3: narrow fix, with a reason.**

```hcl
  lifecycle {
    # Provider does not read env back on import; changing env requires a new container anyway.
    ignore_changes = [env]
  }
```

```text
$ terraform plan
  # docker_container.legacy will be updated in-place
Plan: 1 to import, 0 to add, 1 to change, 0 to destroy.
```

The in-place update only adds provider-side settings (`must_run`, `wait_timeout`, `start` and similar) to state. None of them change the running container.

**Step 4: apply and prove nothing happened to the object.**

```text
$ terraform apply
docker_container.legacy: Importing... [id=0f801fb2e84a...]
docker_container.legacy: Import complete [id=0f801fb2e84a...]
Apply complete! Resources: 1 imported, 0 added, 1 changed, 0 destroyed.

started before: 2026-12-22T13:47:13.555145455Z
after:          2026-12-22T13:47:13.555145455Z   (same ID, same start time: not restarted)

$ terraform plan
No changes. Your infrastructure matches the configuration.
```

Cleaned up afterwards with `terraform destroy`.

## What changes if…

**Follow-up:** “There are 300 hand-made security groups across three accounts. Do you write 300 import blocks by hand?”

<details>
<summary>Answer</summary>

No. Generate them, then review in small groups.

1. **Inventory.** List the IDs with the cloud CLI, read-only, for example `aws ec2 describe-security-groups`. Decide which ones should be managed at all; some will be dead and should be deleted instead.
2. **Import blocks with `for_each`.** Write one import block with `for_each` over a map of name → ID, plus a matching `resource` block with `for_each`. Or generate one block per group with a script.
3. **Configuration.** Use `-generate-config-out` for a draft, then normalise the rules into variables or a module.
4. **Batch the imports.** Import in batches of 20–30 per pull request, each with a plan showing zero destroys. Split them per account and state, to keep state boundaries sensible.

HashiCorp also documents a bulk-import workflow that searches for existing resources and generates import configuration. Check whether your Terraform and provider versions support it before building scripts.

**Common mistake:** one giant import pull request. The plan is too big to review, and one replacement hidden among 300 resources gets applied.

</details>

## Practice and references

**Exercise:** Run a container by hand, write an `import` block for it, generate configuration, and plan. If you see `must be replaced`, find the forcing attribute and fix it. Apply only when the plan shows `0 to destroy`, then confirm the container's start time didn't change.

<details>
<summary>Answer key</summary>

With `kreuzwerker/docker` v3.9.0 you'll likely see `env` forcing replacement. Neither the generated config nor an explicit `env` value fixes it, so add `ignore_changes = [env]` with a comment.

The final plan should show `1 to import, 0 to add, 1 to change, 0 to destroy`. The change is provider-side settings only. After apply, `docker inspect -f '{{.State.StartedAt}}'` shows the same time as before, and the next plan says `No changes`.

Runs locally; `terraform destroy` removes the container. No cloud cost.

</details>

**References**

- Official: [Import resources overview](https://developer.hashicorp.com/terraform/language/import) — Reading goal: understand the import block plus destination resource workflow.
- Official: [import block reference](https://developer.hashicorp.com/terraform/language/block/import) — Reading goal: learn `to`, `id`, `identity`, `for_each` and `provider`.
- Official: [Generating configuration](https://developer.hashicorp.com/terraform/language/import/generating-configuration) — Reading goal: use `-generate-config-out` and note its experimental status.
- Official: [lifecycle: ignore_changes](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle) — Reading goal: scope `ignore_changes` to specific attributes.
- Study: [Docker provider docker_container resource](https://registry.terraform.io/providers/kreuzwerker/docker/latest/docs/resources/container) — Reading goal: practise imports locally with containers.

**Related:** [P-025 Terraform drift from a console change](P-025-terraform-drift-from-console-change.md) · [F-028 read a Terraform plan](../01-foundations/F-028-read-a-terraform-plan-update-versus-replace.md)
