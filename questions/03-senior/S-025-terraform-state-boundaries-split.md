# S-025 · Where to draw Terraform state boundaries

> “One Terraform state manages our whole production environment: the network, two databases and 30 services, about 2,400 resources. A plan takes 25 minutes, every pull request waits on the same lock, and last month a service change almost replaced a database. How would you split it, and how do you migrate without downtime?”

**ID:** S-025 · **Band:** Senior · **Technology:** Terraform · **Style:** Decision · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Reliability, Performance · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You name the **real costs of one big state:**
  - blast radius: any apply can touch anything;
  - lock contention;
  - slow plans;
  - broad permissions: everyone who applies needs rights to everything.
- **Split criteria with reasons:**
  - by layer and **volatility** (network, data, services);
  - by **owner**;
  - by **environment**;
  - stateful kept apart from stateless.
- **Not too fine.** Each split adds a dependency to manage and a pipeline to run.
- **Explicit cross-state interfaces.** Publish values, for example to a parameter store, instead of every consumer reading the whole remote state, which exposes everything in it.
- **A safe migration path:** `removed` with `destroy = false` in the old state, `import` in the new one, in small batches. Each plan shows zero destroys.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The single state is causing three problems:
- **Blast radius:** a service pull request can plan a database replacement.
- **Throughput:** one lock and a 25-minute plan for everyone.
- **Permissions:** every pipeline that applies needs admin across the whole environment.

I'd split by layer and owner, roughly following how often things change and who changes them:
1. **Network and shared foundations:** VPC, subnets, transit, DNS zones. Owned by the platform team; rarely changes.
2. **Data:** each database in its own state, with `prevent_destroy`, owned with the service team but changed rarely.
3. **Services:** one state per service or small group of services, owned by that team. This changes daily.

And all of that separately per environment.

Between them, explicit interfaces. The network state publishes subnet IDs and security group IDs to Systems Manager Parameter Store, and service states read just those parameters. Reading `terraform_remote_state` requires access to the whole state snapshot, which can include secrets, so I'd limit it.

The migration is a series of small, reversible moves, one service at a time:
1. In the old state, a `removed` block with `destroy = false`.
2. In the new state, `import` blocks for the same objects.
3. Each pull request must plan zero adds and zero destroys on both sides.

Order: services first, because they're numerous and low-risk, which shrinks the big state fastest. Databases last, with backups taken.

I wouldn't go to one state per resource. A dozen states per environment, each with a clear owner, is the target.”

</details>

## How it works and why

**Why one state hurts as it grows.**
- **Blast radius.** HashiCorp's workspace guidance: a change to one resource can affect others in the same state, so keep the blast radius small by grouping only related resources. Manage stateful resources, such as databases, separately from stateless ones, such as compute.
- **Locking.** One state means one lock ([F-026](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md)), so all changes queue.
- **Plan time.** Every plan refreshes every resource through cloud APIs and builds the whole graph. Rate limits make it worse.
- **Permissions.** Whoever applies needs rights for every resource type in the state.

**Split criteria.**

| Criterion | Example boundary | Why |
| --- | --- | --- |
| Volatility | Network (monthly) vs services (daily) | Fast-changing code doesn't put slow-changing, critical things at risk |
| Stateful vs stateless | Databases separate from compute | Limits accidental replacement of data stores |
| Ownership | One team, one state | Permissions and on-call match the code |
| Environment | `prod` and `staging` never share a state | A staging apply can't reach prod |
| Size | Plans finish in a few minutes | Fast feedback; locks held briefly |

HashiCorp's guidance groups workspaces by volatility, for example databases and networks apart from web servers, and suggests names like `<business-unit>-<app>-<layer>-<env>`.

**Too many states is also a problem.** Each boundary creates a dependency to wire up and an ordering to respect, plus a pipeline to maintain. Cross-state changes, like a new subnet needed by a service, become two pull requests in order. Split where ownership and change rate really differ, not by resource count alone.

**Interfaces between states.**
- **`terraform_remote_state`.** It reads another state's outputs. The docs warn that the user must have access to the entire state snapshot, which often includes sensitive information. They recommend explicitly publishing data to a separate location instead.
- **Published values.** The producer writes IDs to Systems Manager Parameter Store, Azure App Configuration or similar, and consumers read them with data sources. Each value gets its own access control.
- **Provider data sources.** Look up by tags or names, for example `aws_vpc` with a filter, when that's stable enough.

The diagram shows the target layout for one environment. Changes flow down from the slow network layer (purple) through data (amber) to the fast-changing services (blue). Each layer publishes only what the next one needs.

```mermaid
flowchart TD
  N["network-prod<br/>VPC, subnets, DNS<br/>(platform team, rare changes)"] -->|"publishes subnet and SG IDs<br/>to Parameter Store"| P[("Parameter Store<br/>/prod/network/*")]
  P -->|"data source read"| D1["data-orders-prod<br/>DB + prevent_destroy"]
  P -->|"data source read"| S1["svc-orders-prod"]
  P -->|"data source read"| S2["svc-payments-prod"]
  D1 -->|"publishes endpoint"| P2[("Parameter Store<br/>/prod/data/orders/*")]
  P2 -->|"data source read"| S1
  classDef net fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef data fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef svc fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef store fill:#e5e7eb,stroke:#6b7280,color:#111827
  class N net
  class D1 data
  class S1,S2 svc
  class P,P2 store
```

**Migration mechanics.** For each object moving out:
1. **Old state:** add a `removed` block with `lifecycle { destroy = false }` ([P-028](../02-practitioner/P-028-terraform-moved-blocks-refactor.md)).
2. **New state:** add an `import` block and the resource configuration ([P-027](../02-practitioner/P-027-terraform-import-blocks.md)).
3. **Check both plans.** They must show no create, update that matters, or destroy. Apply the new state's import first, then the removal, so the object is never unmanaged and unprotected for long.

## Worked example

**How plan time grows with state size** (real local measurement, Terraform 1.15.6). This uses `terraform_data` resources, so there are no cloud API calls. Real resources add an API refresh call per object on top of this.

```text
resources  plan (default)   plan -refresh=false
   750        0.36 s            0.38 s
  3000        4.07–4.54 s       4.11 s
state file at 3000 resources: 1,506,039 bytes
```

Four times the resources took about eleven times as long to plan, before a single cloud API call. In a real account, 2,400 resources each needing a read call, under provider rate limits, is how plans reach 25 minutes.

**A split for this scenario** (illustrative):

| State | Resources (approx.) | Owner | Changes |
| --- | --- | --- | --- |
| `network-prod` | 150 | Platform | Monthly |
| `data-orders-prod`, `data-ledger-prod` | 40 each | Data + service team | Monthly, with `prevent_destroy` |
| `svc-<name>-prod` × 30 | 50–80 each | Service team | Daily |

**Publishing an interface instead of sharing state** (producer side, AWS provider; names are placeholders):

```hcl
resource "aws_ssm_parameter" "private_subnets" {
  name  = "/prod/network/private_subnet_ids"
  type  = "StringList"
  value = join(",", aws_subnet.private[*].id)
}
```

Consumer side:

```hcl
data "aws_ssm_parameter" "private_subnets" {
  name = "/prod/network/private_subnet_ids"
}

locals {
  private_subnet_ids = split(",", data.aws_ssm_parameter.private_subnets.value)
}
```

The service pipeline's role gets read access to `/prod/network/*` parameters only, not to the network state bucket.

**One migration step** (service `orders`, illustrative addresses):

```hcl
# old monolith state
removed {
  from = module.orders
  lifecycle {
    destroy = false
  }
}
```

```hcl
# new svc-orders-prod state
import {
  to = aws_sqs_queue.orders
  id = "https://sqs.eu-west-1.amazonaws.com/123456789012/orders"
}
```

## What changes if…

**Follow-up:** “After the split, a network change needs every service to pick up a new subnet. Now it's 31 pull requests. Did we make things worse?”

<details>
<summary>Answer</summary>

For this kind of change, yes. That trade-off was accepted on purpose, and you can shrink it.

1. **Make the interface do the work.** If services read the subnet list from the published parameter rather than hard-coding it, they pick up the new value on their next routine plan. The only work is running each service's pipeline, which a platform job can trigger in bulk.
2. **Rare cross-cutting changes are fine.** If they happen monthly while service changes happen daily, the split still wins.
3. **If they're frequent, the boundary is wrong.** For example, if services constantly need network changes, maybe service-specific security groups belong in the service state, not the network state.

**Common mistake:** splitting by resource type, so all security groups go in one state and all queues in another. Every service change then touches several states, and ownership is unclear. Split along ownership and change rate, so that most changes stay inside one state.

</details>

## Practice and references

**Exercise:** Create a local configuration with 3,000 `terraform_data` resources using `count` and apply it with `-parallelism=50`. Time `terraform plan`. Then do the same with 750 and compare. What does this tell you, and what's missing compared with a real cloud?

<details>
<summary>Answer key</summary>

On the machine used here, 750 resources planned in about 0.36 s and 3,000 in about 4.1–4.5 s. That's superlinear growth from graph building and state handling alone. Your numbers will differ, but the shape should be similar.

What's missing: real providers make an API read per resource during refresh, subject to rate limits and network latency. That usually dominates. So real plans grow faster and are much slower than this local test.

The lesson: keep states small enough that plans stay quick even with refresh.

Runs locally; the 1.5 MB state file can be deleted afterwards. No cloud cost.

</details>

**References**

- Official: [HCP Terraform workspace best practices](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/best-practices) — Reading goal: learn blast radius, volatility grouping and naming guidance.
- Official: [terraform_remote_state data source](https://developer.hashicorp.com/terraform/language/state/remote-state-data) — Reading goal: note why full-state access is a risk and the advice to publish data separately.
- Official: [removed block reference](https://developer.hashicorp.com/terraform/language/block/removed) — Reading goal: hand objects to another state without destroying them.
- Official: [import block reference](https://developer.hashicorp.com/terraform/language/block/import) — Reading goal: adopt objects into the new state.
- Study: [Terraform Stacks overview](https://developer.hashicorp.com/terraform/language/stacks) — Reading goal: see HashiCorp's approach to coordinating many related configurations.

**Related:** [P-028 refactor with moved blocks](../02-practitioner/P-028-terraform-moved-blocks-refactor.md) · [P-027 import blocks](../02-practitioner/P-027-terraform-import-blocks.md) · [F-026 Terraform state and locking](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md)
