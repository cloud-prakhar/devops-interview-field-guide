# S-029 · How Terraform stacks depend on each other, and how those links break

> “We split our infrastructure into separate states: network, data, services. Last week the network team renamed an output, and two days later every service pipeline failed. Explain how cross-stack dependencies actually work in Terraform, and how you'd design them so this doesn't happen.”

**ID:** S-029 · **Band:** Senior · **Technology:** Terraform · **Style:** Concept · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Terraform has no dependency graph between states.** `depends_on` and references only work inside one configuration. Across states, order and freshness are your problem.
- **Consumers read a snapshot** of the producer's outputs at their own plan time. A producer change doesn't reach consumers until they run, and a breaking change only shows up then. That's why the failure came days later.
- **Outputs are an interface contract:**
  - add before use, and remove after consumers stop using;
  - never rename in one step;
  - publish values in a dedicated, access-controlled place where possible.
- **Orchestration:** trigger downstream plans after upstream applies (CI fan-out or HCP Terraform run triggers), and run contract checks on the producer.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Inside one configuration, Terraform builds a graph from references, so it knows the order. Between separate states there's no graph. A service state reads the network state's outputs, through `terraform_remote_state` or a published parameter, as a snapshot at its own plan time.

That has two consequences:
- **Changes propagate lazily.** If the network adds a subnet, a service picks it up only when its pipeline next runs.
- **Breaking changes fail late, and somewhere else.** The network team renamed `private_subnet_ids`, and their apply succeeded. Nothing checks consumers. The next service plan failed with ‘Unsupported attribute’, days later, in another team's pipeline.

I'd treat outputs as an API.
- **Additive changes are free.**
- **A rename is a two-step migration:** publish both the old and new names, move consumers, then remove the old one after a search shows no users.
- **The producer's pipeline knows its consumers,** from a registry or a code search, and fails a pull request that removes an output still in use.
- **After a producer apply,** CI triggers plans in the consumer states (HCP Terraform has run triggers for this), so problems appear within minutes, in the right change.

I'd also prefer publishing specific values, like subnet IDs in a parameter store, over `terraform_remote_state`. Remote state needs read access to the whole producer state, which can contain secrets.”

</details>

## How it works and why

**Within one configuration.** References like `aws_subnet.a.id` create edges in the graph, so Terraform orders operations correctly. `depends_on` adds edges where there's no reference, but its docs say it takes references to resources or modules **in the same calling module**.

**Across configurations.** There are no edges. A consumer can read the producer's data in three ways:

| Method | What it reads | Notes |
| --- | --- | --- |
| `terraform_remote_state` | Root-module outputs from the producer's latest state snapshot | Consumer needs access to the whole state snapshot, which may contain secrets |
| Published values (parameter store, app config) | Only what the producer chose to publish | Per-value access control; works across tools |
| Provider data sources (lookup by tag or name) | The real cloud object | No dependency on Terraform at all; the lookup must be unique |

**Snapshot semantics.** All three are read when the consumer plans. Until then, the consumer's state holds whatever it saw last. Producer changes reach consumers only when consumers run.

**Breaking-change patterns.**
- **Rename or remove an output.** The consumer's plan fails with `Unsupported attribute`.
- **Change an output's type,** for example from a list to a map. The consumer's expressions fail or behave differently.
- **Replace an object behind an output,** for example a new subnet ID. Consumers that use the value in create-only attributes plan replacements.
- **Destroy a producer resource consumers still use.** The producer plan doesn't know about the consumers, so the cloud may refuse the delete, or the consumers break.

**Safe change sequence (expand, migrate, contract).**
1. **Expand:** the producer adds the new output alongside the old one.
2. **Migrate:** consumers switch to the new output, each in its own pull request.
3. **Contract:** the producer removes the old output once a search, or a consumer registry, shows no users.

**Orchestration.**
- **CI fan-out:** after a producer apply, trigger plan-only runs for its consumers and report failures to the producer's team.
- **HCP Terraform run triggers:** connect workspaces so a successful apply in one queues runs in others.
- **Terraform Stacks:** HashiCorp's newer model for coordinating many related components, worth evaluating where available.

```mermaid
sequenceDiagram
  box rgb(237,233,254) Producer state (network)
    participant N as network apply
  end
  box rgb(229,231,235) Interface
    participant O as outputs / published values
  end
  box rgb(219,234,254) Consumer state (service)
    participant S as service plan
  end
  N->>O: apply: rename private_subnet_ids → app_subnet_ids
  Note over N,O: Producer apply succeeds: nothing checks consumers
  S->>O: (days later) read private_subnet_ids
  O-->>S: Error: Unsupported attribute
  Note over N,S: Fix: expand (both names) → migrate consumers → contract, and trigger consumer plans after producer applies
```

## Worked example

**Two local states, one producer and one consumer** (real run, Terraform 1.15.6, local backends).

Producer (`network/main.tf`):

```hcl
resource "terraform_data" "subnets" {
  input = ["subnet-0aaa111example", "subnet-0bbb222example"]
}
output "private_subnet_ids" {
  value = terraform_data.subnets.output
}
```

Consumer (`app/main.tf`):

```hcl
data "terraform_remote_state" "network" {
  backend = "local"
  config = {
    path = "../network/terraform.tfstate"
  }
}
resource "terraform_data" "service" {
  input = data.terraform_remote_state.network.outputs.private_subnet_ids
}
```

**1. The producer adds a subnet, and the consumer isn't re-run:**

```text
(network) Apply complete! ...
(app)     app state still has 2 subnets
(app)     $ terraform plan
              + "subnet-0ccc333example",
          Plan: 0 to add, 1 to change, 0 to destroy.
```

The consumer only learns about the third subnet at its next plan.

**2. The producer renames its output:**

```text
(network) output "private_subnet_ids" → output "app_subnet_ids"
(network) Apply complete! ...                 <- succeeds; nothing checks consumers
(app)     $ terraform plan
          Error: Unsupported attribute
          This object does not have an attribute named "private_subnet_ids".
```

That's the incident in the question: the break appears in the consumer's pipeline, whenever it next runs.

**The expand step done safely:**

```hcl
output "app_subnet_ids" {
  value = terraform_data.subnets.output
}
output "private_subnet_ids" {   # deprecated: remove after all consumers use app_subnet_ids
  value = terraform_data.subnets.output
}
```

## What changes if…

**Follow-up:** “The network team wants to delete an old subnet. How do they know whether any service still uses it, given there's no graph across states?”

<details>
<summary>Answer</summary>

Combine three sources of evidence before deleting:
1. **Code search** across consumer repositories for references to the output or the subnet ID.
2. **The cloud itself.** Look for network interfaces still in that subnet: `aws ec2 describe-network-interfaces --filters Name=subnet-id,Values=<id>`, which is read-only. That catches users outside Terraform too.
3. **Consumer plans.** Temporarily publish the subnet list without it, as a pull request, and trigger plan-only runs in all consumers. Any consumer that would replace or change resources is still using it.

Then delete in a planned change, with the consumers already moved.

**Common mistake:** trusting the producer's plan. It will happily show `1 to destroy` for the subnet, because it can't see consumers. The cloud API may then fail the delete (dependency violation), or, for some resources, succeed and break consumers.

</details>

## Practice and references

**Exercise:** Recreate the two local states. Rename the output using expand, migrate and contract:
1. add `app_subnet_ids` alongside the old output;
2. switch the consumer;
3. remove `private_subnet_ids`.

Run the consumer plan after each step.

<details>
<summary>Answer key</summary>

1. **After expand:** the consumer plan shows no errors and no changes, because it still reads the old name, which still exists.
2. **After migrating the consumer** to `outputs.app_subnet_ids`: the plan shows no changes, since the value is the same list.
3. **After contract:** the producer removes the old output, and the consumer plan still works because it no longer uses it.

At no point does the consumer see `Unsupported attribute`. Compare with the one-step rename above, which failed.

Runs locally with no cost.

</details>

**References**

- Official: [terraform_remote_state data source](https://developer.hashicorp.com/terraform/language/state/remote-state-data) — Reading goal: see that it reads root outputs from the latest snapshot and needs full state access.
- Official: [depends_on](https://developer.hashicorp.com/terraform/language/meta-arguments/depends_on) — Reading goal: confirm it only references objects in the same calling module.
- Official: [HCP Terraform run triggers](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/settings/run-triggers) — Reading goal: chain workspace runs after upstream applies.
- Official: [Output values](https://developer.hashicorp.com/terraform/language/values/outputs) — Reading goal: treat outputs as a module's interface.
- Study: [Terraform Stacks overview](https://developer.hashicorp.com/terraform/language/stacks) — Reading goal: understand HashiCorp's approach to coordinating components.

**Related:** [S-025 state boundaries](S-025-terraform-state-boundaries-split.md) · [P-026 module design and versioning](../02-practitioner/P-026-terraform-module-design-and-versioning.md)
