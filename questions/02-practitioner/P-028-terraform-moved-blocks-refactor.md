# P-028 · Refactor Terraform into a module without destroying anything

> “Our root configuration has grown to 80 resources in one file. You want to move the queue and alarm resources for each service into a reusable module. How do you do that without Terraform deleting and recreating production queues?”

**ID:** P-028 · **Band:** Practitioner · **Technology:** Terraform · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know that **moving a resource into a module changes its address**, for example `aws_sqs_queue.orders` to `module.orders.aws_sqs_queue.this`. Without help, Terraform plans a destroy and a create.
- You use **`moved` blocks**, which are in code, reviewed, and work for every environment and every caller. You don't use `terraform state mv` by hand against shared state.
- Your acceptance test is a plan with **only “has moved to” lines and 0 to add, 0 to destroy.**
- You **keep historical `moved` blocks** in shared modules, because removing one is a breaking change.
- You know the **`removed` block with `destroy = false`** for handing a resource to another state without deleting it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“State tracks objects by address. If I move `terraform_data.api_queue` into `module.orders`, its address becomes `module.orders.terraform_data.queue`. Terraform sees the old address gone, so it plans a destroy, and the new one appearing, so it plans a create. For a production queue, that's message loss.

So in the same pull request as the refactor, I'd add a `moved` block for each resource, from the old address to the new one. The plan then shows ‘has moved to’ for each, and the summary should be ‘0 to add, 0 to change, 0 to destroy’. Any add or destroy means I've missed or mistyped a mapping.

I'd do it in small steps, one service per pull request, each with a clean plan for every environment that uses this code. I prefer `moved` blocks to `terraform state mv` because they're reviewed, they're applied by CI with locking, and they work automatically for every workspace. A state command fixes only the one state I run it against.

The moved blocks stay in the code. The docs strongly recommend keeping them in shared modules: if a caller still on an old version upgrades after the block is removed, they get a destroy instead of a move.

If a resource needs to leave this configuration entirely, say to move to another team's state, I'd use a `removed` block with `destroy = false` here and an `import` block there.”

</details>

## How it works and why

**Addresses are identity.** State maps each address to a real object ([F-026](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md)). Renaming a resource, adding `count` or `for_each`, or moving it into a module all change the address.

**What `moved` does.** A `moved` block tells Terraform that the object recorded at `from` now belongs at `to`. During planning, Terraform updates the state address before comparing with code, so no destroy or create is needed. It works for:
- renaming resources;
- moving between modules;
- moving between `count` and `for_each` instances ([F-029](../01-foundations/F-029-terraform-count-versus-for-each.md));
- renaming module calls.

`moved` blocks need Terraform v1.1 or later.

**Why `moved` rather than `terraform state mv`.**

| | `moved` block | `terraform state mv` |
| --- | --- | --- |
| Reviewed in a pull request | Yes | No, run from a terminal |
| Applies to every workspace and caller | Yes, automatically | Only the state you ran it against |
| Shown in the plan | “has moved to” | Not until the next plan |
| Undo | Revert the commit | Another manual command |

**Keep them.** The refactoring docs say removing a `moved` block is a breaking change, because configurations still referring to the old address will plan to delete the object. They strongly recommend retaining historical `moved` blocks in modules.

**Leaving a configuration: `removed`.** A `removed` block with `lifecycle { destroy = false }` takes an object out of state without destroying it. The plan says it “will no longer be managed by Terraform, but will not be destroyed”. Pair it with an `import` block in the new owner's configuration ([P-027](P-027-terraform-import-blocks.md)).

The diagram shows the three paths an address change can take: unsafe without a `moved` block (red), safe with one (green), and handing a resource to another state (amber).

```mermaid
flowchart LR
  O["Old address<br/>terraform_data.api_queue"] -->|"no moved block"| D["Plan: destroy old,<br/>create new (data loss)"]
  O -->|"moved block"| N["New address<br/>module.orders.terraform_data.queue<br/>(same object)"]
  O -->|"removed, destroy = false"| X["Forgotten by this state;<br/>import elsewhere"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef neutral fill:#dbeafe,stroke:#2563eb,color:#172554
  class D bad
  class N good
  class X warn
  class O neutral
```

## Worked example

**Moving two resources into a module** (real run, Terraform 1.15.6, built-in `terraform_data` standing in for a queue and an alarm).

Before:

```hcl
resource "terraform_data" "api_queue" { input = "orders-queue" }
resource "terraform_data" "api_alarm" { input = "orders-queue-depth" }
```

The new module, `modules/service/main.tf`:

```hcl
variable "name" { type = string }
resource "terraform_data" "queue" { input = "${var.name}-queue" }
resource "terraform_data" "alarm" { input = "${var.name}-queue-depth" }
```

After, in the root:

```hcl
module "orders" {
  source = "./modules/service"
  name   = "orders"
}
```

Plan without `moved` blocks:

```text
Plan: 2 to add, 0 to change, 2 to destroy.
```

Add the mappings:

```hcl
moved {
  from = terraform_data.api_queue
  to   = module.orders.terraform_data.queue
}
moved {
  from = terraform_data.api_alarm
  to   = module.orders.terraform_data.alarm
}
```

```text
$ terraform plan
  # terraform_data.api_alarm has moved to module.orders.terraform_data.alarm
  # terraform_data.api_queue has moved to module.orders.terraform_data.queue
Plan: 0 to add, 0 to change, 0 to destroy.

$ terraform apply
Apply complete! Resources: 0 added, 0 changed, 0 destroyed.
$ terraform state list
module.orders.terraform_data.alarm
module.orders.terraform_data.queue
```

**Handing the alarm to another team's state** (also real). Remove the alarm from the module, then add:

```hcl
removed {
  from = module.orders.terraform_data.alarm
  lifecycle {
    destroy = false
  }
}
```

```text
 # module.orders.terraform_data.alarm will no longer be managed by Terraform, but will not be destroyed
 # (destroy = false is set in the configuration)
Plan: 0 to add, 0 to change, 0 to destroy.
Warning: Some objects will no longer be managed by Terraform
```

After apply, `terraform state list` shows only `module.orders.terraform_data.queue`. The other team imports the alarm into their state.

## What changes if…

**Follow-up:** “The refactor plan is clean in dev, but in prod it shows one destroy. Same code. Why, and what now?”

<details>
<summary>Answer</summary>

Prod's state doesn't look like dev's. Possible causes:
- Prod has an instance dev doesn't, for example a `count` index or `for_each` key that only exists in prod.
- Someone ran `terraform state mv` or `rm` in prod before.
- A resource exists only in prod because of a variable.

To find it:
1. Run `terraform state list` in prod and compare with dev.
2. Read the destroy line in the prod plan to see the exact old address.
3. Add the missing `moved` block, for example for the `["eu-west-1"]` instance that only prod has.
4. Plan again until prod also shows `0 to destroy`.

Don't apply in prod with a destroy, even if dev was fine. Every environment needs its own clean plan.

**Common mistake:** testing a refactor in one environment and assuming the others match. State is per workspace, and refactors break on its differences.

</details>

## Practice and references

**Exercise:** Reproduce the example. Before applying, deliberately mistype one `to` address, for example `module.orders.terraform_data.alarms`, and plan. What does Terraform do, and how would a reviewer catch it?

<details>
<summary>Answer key</summary>

Terraform still applies the move, but to an address that no resource block declares. The object is moved to `module.orders.terraform_data.alarms`, which then has no configuration, so it is planned for destruction, and the declared `alarm` is created fresh. Real output:

```text
  # module.orders.terraform_data.alarm will be created
  # module.orders.terraform_data.alarms will be destroyed
  # terraform_data.api_queue has moved to module.orders.terraform_data.queue
Plan: 1 to add, 0 to change, 1 to destroy.
```

There was no error, so only reading the plan catches the typo.

The reviewer's rule catches it: a refactor plan must contain only “has moved to” lines. Any add or destroy blocks the merge. A CI check can enforce that by reading `terraform show -json` and failing if any action is `create` or `delete`.

Note that once the moves have been applied, a typo in an old `moved` block no longer matters: nothing is left at the `from` address. In a real test after apply, the mistyped block planned “No changes”.

Runs locally with no cost.

</details>

**References**

- Official: [Refactor modules](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring) — Reading goal: learn `moved` syntax, supported moves and why to retain historical moved blocks.
- Official: [removed block reference](https://developer.hashicorp.com/terraform/language/block/removed) — Reading goal: remove a resource from state without destroying it.
- Official: [JSON output format](https://developer.hashicorp.com/terraform/internals/json-format) — Reading goal: write a CI check that rejects create or delete actions in refactor plans.
- Study: [Use modules in your configuration](https://developer.hashicorp.com/terraform/language/modules/configuration) — Reading goal: see how module addresses are formed.

**Related:** [P-026 module design and versioning](P-026-terraform-module-design-and-versioning.md) · [F-029 count versus for_each](../01-foundations/F-029-terraform-count-versus-for-each.md) · [P-027 import blocks](P-027-terraform-import-blocks.md)
