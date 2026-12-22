# F-029 · Choose between count and for_each in Terraform

> “You need one IAM user per person on a list of three engineers. Would you use `count` or `for_each`, and what happens to the others when someone leaves the list?”

**ID:** F-029 · **Band:** Foundations · **Technology:** Terraform · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **`count` identifies instances by position** (`[0]`, `[1]`), so removing an item from the middle of a list shifts every later instance and causes unwanted changes or destroys.
- **`for_each` identifies instances by key** (`["alice"]`), so removing one key affects only that instance.
- A clear rule:
  - `for_each` when instances differ, such as users, buckets or subnets per AZ;
  - `count` for identical copies, or for an on/off switch (`count = var.enabled ? 1 : 0`).
- You know that **`for_each` keys must be known at plan time** and can't be sensitive. You also know you can **migrate from `count` to `for_each` with `moved` blocks**, without recreating anything.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd use `for_each` over a set of user names.

With `count`, the instances are numbered: alice is `[0]`, bob is `[1]`, carol is `[2]`. If bob leaves and I remove him from the list, carol moves to position 1. Terraform then plans to change `[1]` from bob into carol, and to destroy `[2]`. For IAM users that means renaming or recreating the wrong person, and losing their access keys and attachments.

With `for_each`, each instance is keyed by the name: `["alice"]`, `["bob"]`, `["carol"]`. Removing bob destroys only `["bob"]`; nobody else is touched.

I'd keep `count` for identical copies, or for a simple on-off switch like `count = var.create_dns ? 1 : 0`.

Two constraints with `for_each`. The keys must be known at plan time, so I can't key on an ID that's only created during apply. And they can't be sensitive values, because the keys appear in resource addresses.

If existing code uses `count` and I want to switch, I'd add `moved` blocks mapping each `[0]`, `[1]`, `[2]` to its new key. The plan then shows moves, not destroys.”

</details>

## How it works and why

**Addresses.** Resources with `count` are addressed `resource.name[INDEX]`; resources with `for_each` are addressed `resource.name["KEY"]`. Terraform's state tracks each instance by that address. When the address of an existing object changes, Terraform sees one instance disappear and another appear.

**Terraform's guidance.** The `for_each` docs say to use `for_each` when instances need distinct values that can't be directly derived from an integer, and `count` for nearly identical instances. You can't use both in the same block.

**Constraints on `for_each`.**
- **Known keys.** All values `for_each` iterates over must be known before Terraform makes any remote changes. Referencing an attribute known only after apply, such as an ID the cloud generates, is an error.
- **No sensitive values.** Terraform uses the keys to identify instances and always shows them in output.
- **Only a map or a set of strings.** Convert a list with `toset()`, or build a map with a `for` expression.

**Decision table.**

| Situation | Use | Why |
| --- | --- | --- |
| Users, buckets, DNS records from a list of names | `for_each` | Stable identity per item |
| One subnet per AZ with different CIDRs | `for_each` over a map of AZ → CIDR | Distinct values per instance |
| Three identical worker nodes | `count` | Instances are interchangeable |
| Optional resource on or off | `count = var.enabled ? 1 : 0` | Simple and readable |
| Keys depend on apply-time IDs | Neither directly; key on known input values | `for_each` keys must be known at plan |

The diagram compares what happens when the middle item is removed. In red, `count` shifts carol into bob's slot and destroys the last index; in green, `for_each` removes only bob's instance.

```mermaid
flowchart LR
  subgraph C["count: list index"]
    C0["[0] alice"]
    C1["[1] bob → carol (changed)"]
    C2["[2] carol (destroyed)"]
  end
  subgraph F["for_each: key"]
    F0["['alice'] unchanged"]
    F1["['bob'] destroyed"]
    F2["['carol'] unchanged"]
  end
  R["Remove bob<br/>from the list"] -->|"positions shift"| C1
  R -->|"positions shift"| C2
  R -->|"only that key"| F1
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef neutral fill:#dbeafe,stroke:#2563eb,color:#172554
  class C1,C2 bad
  class F0,F2,C0 good
  class F1,R neutral
```

## Worked example

**Removing the middle item, both ways** (real run, Terraform 1.15.6, built-in `terraform_data`, no cloud account):

```hcl
variable "users" {
  type    = list(string)
  default = ["alice", "bob", "carol"]
}

resource "terraform_data" "by_count" {
  count = length(var.users)
  input = var.users[count.index]
}

resource "terraform_data" "by_each" {
  for_each = toset(var.users)
  input    = each.value
}
```

```text
$ terraform state list
terraform_data.by_count[0]
terraform_data.by_count[1]
terraform_data.by_count[2]
terraform_data.by_each["alice"]
terraform_data.by_each["bob"]
terraform_data.by_each["carol"]

$ terraform plan -var 'users=["alice","carol"]'
  # terraform_data.by_count[1] will be updated in-place
      ~ input  = "bob" -> "carol"
  # terraform_data.by_count[2] will be destroyed
  # (because index [2] is out of range for count)
      - input  = "carol" -> null
  # terraform_data.by_each["bob"] will be destroyed
  # (because key ["bob"] is not in for_each map)
      - input  = "bob" -> null
Plan: 0 to add, 1 to change, 2 to destroy.
```

The `count` side changes one instance and destroys another to remove one person. With a real `aws_iam_user`, the name change would force replacement of carol's user. The `for_each` side removes exactly bob.

**Keys must be known at plan time** (real error):

```hcl
resource "terraform_data" "seed" {}
resource "terraform_data" "child" {
  for_each = toset([terraform_data.seed.id])
}
```

```text
Error: Invalid for_each argument
    │ terraform_data.seed.id is a string, known only after apply
When working with unknown values in for_each, it's better to use a map value
...
```

Fix it by keying on values you know, such as names from a variable, and using the generated IDs as attribute values instead.

## What changes if…

**Follow-up:** “The existing module already creates 40 users with `count`. How do you switch to `for_each` without recreating them?”

<details>
<summary>Answer</summary>

Change the resource to `for_each`, then add one `moved` block per existing instance, mapping old index to new key:

```hcl
moved {
  from = aws_iam_user.this[0]
  to   = aws_iam_user.this["alice"]
}
```

Generate the 40 blocks from the current list with a short script rather than by hand. Then run a plan. It should list only `has moved to` lines and `0 to add, 0 to change, 0 to destroy`. If any destroy appears, a mapping is wrong; fix it before applying.

Keep the `moved` blocks. HashiCorp strongly recommends retaining historical `moved` blocks in shared modules, because removing one is a breaking change: any configuration still at the old address would plan a delete instead of a move.

**Common mistake:** switching to `for_each` and applying without `moved` blocks. Every instance gets a new address, so Terraform destroys and recreates all of them. For IAM users, that deletes their access keys and login profiles.

</details>

## Practice and references

**Exercise:** Create three `terraform_data` instances with `count` from a list, apply, then convert to `for_each` and plan. Note the summary line. Add `moved` blocks and plan again.

<details>
<summary>Answer key</summary>

Real results:
- After converting without `moved`: `Plan: 3 to add, 0 to change, 3 to destroy.`
- After adding three `moved` blocks (`[0]` → `["alice"]`, `[1]` → `["bob"]`, `[2]` → `["carol"]`): the plan shows `terraform_data.user[0] has moved to terraform_data.user["alice"]` and the same for the other two, with `Plan: 0 to add, 0 to change, 0 to destroy.`

It runs locally with no cost.

</details>

**References**

- Official: [for_each meta-argument](https://developer.hashicorp.com/terraform/language/meta-arguments/for_each) — Reading goal: learn when to prefer `for_each`, the known-value rule and the sensitive-value restriction.
- Official: [count meta-argument](https://developer.hashicorp.com/terraform/language/meta-arguments/count) — Reading goal: see how `count.index` and indexed addresses work.
- Official: [Refactor modules with moved blocks](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring) — Reading goal: move instances from `count` to `for_each` without destroying them.
- Study: [Create a Terraform plan (tutorial)](https://developer.hashicorp.com/terraform/tutorials/cli/plan) — Reading goal: practise reading the plan lines that show destroys and moves.

**Related:** [F-028 read a Terraform plan](F-028-read-a-terraform-plan-update-versus-replace.md) · [F-027 variables, locals and outputs](F-027-terraform-variables-locals-outputs-and-precedence.md)
