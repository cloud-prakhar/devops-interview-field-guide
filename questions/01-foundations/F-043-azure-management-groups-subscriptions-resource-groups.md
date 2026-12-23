# F-043 · Azure management groups, subscriptions and resource groups

> “You've joined a company that's starting on Azure. They have one subscription with everything in it: dev and prod, three teams, all mixed together. Explain how management groups, subscriptions and resource groups fit together, and how you'd organise things so permissions and policies are easier to manage.”

**ID:** F-043 · **Band:** Foundations · **Technology:** Azure · **Style:** Concept · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Security · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **Four levels of scope:** management group, subscription, resource group, resource. Access (Azure role-based access control, RBAC) and Azure Policy assigned at a level are **inherited** by everything below it.
- **Management groups** organise subscriptions for governance. They can be nested up to six levels deep (not counting the root and the subscription level), and each management group or subscription has only one parent.
- **Subscriptions** are a unit of management, billing and scale. Separate prod from non-prod with different subscriptions, not just different resource groups.
- **Resource groups** hold resources that share a lifecycle: deployed, updated and deleted together. Each resource is in exactly one resource group. Deleting the group deletes its resources.
- **Least privilege by scope.** Grant roles at the narrowest scope that works, and apply guardrails (for example, allowed regions) high up, so they can't be missed.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Azure has four levels you can manage at:
- **Management groups:** folders for subscriptions.
- **Subscriptions:** each has its own billing and limits.
- **Resource groups:** containers inside a subscription.
- **Resources:** the VMs, databases and so on.

The key idea is inheritance. A role assignment or a policy at one level applies to everything underneath.

With everything in one subscription, it's hard to give the dev team freedom without also giving them access to prod, and the bills are mixed. I'd start with separate subscriptions for production and non-production. Subscriptions are a unit of management, billing and scale, so that also separates costs and limits.

Above them, I'd create a small management group tree under the root, for example 'Platform', 'Workloads' with 'Prod' and 'NonProd' under it, and 'Sandbox'. Then policies like 'only these regions' or 'require a cost-centre tag' go on the management group once, and every subscription below inherits them.

Inside each subscription, resource groups hold things that share a lifecycle, like one application's web app, database and storage account. You deploy and delete them together, and deleting the resource group deletes everything in it. That's convenient in dev and dangerous in prod, so I'd also put delete locks on important production groups.

For access, I'd grant each team Contributor on its own resource groups or subscription, not on the whole tenant.”

</details>

## How it works and why

**The scope hierarchy.** Azure Resource Manager has four levels of management scope: management groups, subscriptions, resource groups and resources. Scopes are parent-child, and each scope ID shows its place:

| Scope | Example ID |
| --- | --- |
| Management group | `/providers/Microsoft.Management/managementGroups/workloads-prod` |
| Subscription | `/subscriptions/00000000-0000-0000-0000-000000000000` |
| Resource group | `/subscriptions/00000000-…/resourceGroups/rg-shop-prod` |
| Resource | `…/resourceGroups/rg-shop-prod/providers/Microsoft.Sql/servers/sql-shop-prod` |

**Management groups.** Per the documentation:
- one directory can support 10,000 management groups;
- a tree can be six levels deep, not counting the root or the subscription level;
- each management group and subscription has only one parent.

Governance applied to a management group cascades by inheritance to all its subscriptions. For example, a policy limiting VM locations, applied at a "Corp" management group, applies to every VM in every subscription beneath it. One role assignment on a management group can grant access to all its subscriptions.

**Subscriptions.** The Cloud Adoption Framework calls subscriptions a unit of management, billing and scale. They're the natural boundary for:
- separating environments (prod and non-prod);
- separate budgets and cost reports;
- quotas and service limits, which apply per subscription.

**Resource groups.**
- Put resources that share a lifecycle in the same resource group, so they're deployed, updated and deleted together.
- Each resource can exist in only one resource group, and resources can be moved between groups.
- The resource group stores metadata about its resources, and its location decides where that metadata is stored. Resources inside it can be in other regions.
- When you delete a resource group, Resource Manager deletes all the resources in it.

The diagram shows a starting hierarchy and where controls attach.

```mermaid
flowchart TD
  ROOT["Tenant root group"] --> PLAT["mg: Platform"]
  ROOT --> WL["mg: Workloads"]
  ROOT --> SBX["mg: Sandbox"]
  WL --> PROD["mg: Prod"]
  WL --> NP["mg: NonProd"]
  PROD --> SP["sub: shop-prod"]
  NP --> SD["sub: shop-dev"]
  PLAT --> SC["sub: connectivity"]
  SP --> RG1["rg-shop-prod:<br/>web app, SQL, storage"]
  SD --> RG2["rg-shop-dev"]
  POL["Policy: allowed regions,<br/>require cost-centre tag"] -.->|"assigned once, inherited"| WL
  RBAC["Role: shop team Contributor"] -.->|"narrow scope"| RG2
  classDef mg fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef sub fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef rg fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ctl fill:#fef3c7,stroke:#d97706,color:#78350f
  class ROOT,PLAT,WL,SBX,PROD,NP mg
  class SP,SD,SC sub
  class RG1,RG2 rg
  class POL,RBAC ctl
```

## Worked example

**Restructuring the single subscription** (illustrative names; no commands were run against Azure).

| Today | Problem | Target |
| --- | --- | --- |
| One subscription for everything | Dev access implies prod access; one bill | `shop-prod` and `shop-dev` subscriptions under `Workloads/Prod` and `Workloads/NonProd` |
| Region rules in a wiki | Easy to ignore | Azure Policy "allowed locations" assigned at `Workloads` |
| Teams are Owners of the subscription | Anyone can change anything | Each team gets Contributor on its own resource groups; Owner is held by a small platform group |
| Resource groups per resource type (`rg-databases`, `rg-vms`) | Can't delete or deploy an app as a unit | Resource groups per application and environment (`rg-shop-prod`) |

**The CLI shape of the hierarchy** (the syntax of each `az account management-group` command was checked with `az … --help` in the Azure CLI 2.94.1 container; they weren't run, because they would change a real tenant):

```bash
az account management-group create --name workloads --display-name "Workloads"
az account management-group create --name workloads-prod --display-name "Prod" --parent workloads
az account management-group subscription add --name workloads-prod --subscription <shop-prod-subscription-id>
az group create --name rg-shop-prod --location <region>
```

`--parent` takes the name or full ID of the parent management group. If you leave it out, the new group is placed under the tenant root group.

**How inheritance plays out:** an "allowed locations" policy at `workloads` applies to `shop-prod` and `shop-dev`, and to every resource group in them. The shop team's Contributor role on `rg-shop-dev` lets them change resources there and nothing in `rg-shop-prod`.

## What changes if…

**Follow-up:** “A developer asks for Owner on the production subscription ‘just to fix things faster’. What do you say?”

<details>
<summary>Answer</summary>

No, but help them get what they actually need:
- **Owner includes managing access.** An Owner can grant roles to anyone, including themselves, and change things outside their application. On a production subscription that's far more than "fixing things".
- **Narrow the scope and the role.** Contributor (or a more specific built-in role, such as one for web apps) on the application's resource group lets them change their resources without touching access control or other teams' resources.
- **Make urgent access time-bound.** Use just-in-time elevation (for example, Microsoft Entra Privileged Identity Management, where licensed), with approval and expiry, rather than a permanent grant.
- **Better still, fix through the pipeline,** so production changes are deployed from code, not made by hand.

**Common mistake:** organising resource groups by resource *type* (all databases together). Lifecycle and permissions follow the application, so grouping by application and environment makes deployment, deletion and access far simpler.

</details>

## Practice and references

**Exercise:** A company has two products (shop, payments), each with dev, test and prod, plus a shared networking team. Sketch a management group and subscription layout, and say at which scope you'd assign: (a) a policy requiring an `owner` tag; (b) the payments team's write access to payments test; (c) read-only access to everything for the security team.

<details>
<summary>Answer key</summary>

- **Layout (one reasonable answer):**
  - Root → `Platform` (subscription `connectivity` for shared networking);
  - Root → `Workloads` → `Prod` (subscriptions `shop-prod`, `payments-prod`) and `NonProd` (subscriptions `shop-dev`, `shop-test`, `payments-dev`, `payments-test`, or one non-prod subscription per product with resource groups per environment).
- **(a)** At `Workloads` (or the root), so every workload subscription inherits it.
- **(b)** Contributor on the `payments-test` subscription, or on the payments resource groups within it. Not at `NonProd`, which would include shop.
- **(c)** Reader at the tenant root group (or at `Workloads` and `Platform`), so it's inherited everywhere, including future subscriptions.

The principle: guardrails and broad read access high, write access as low and narrow as it can be.

</details>

**References**

- Official: [What are Azure management groups?](https://learn.microsoft.com/en-us/azure/governance/management-groups/overview) — Reading goal: learn the limits (10,000 groups, six levels, one parent) and how inheritance works.
- Official: [Azure Resource Manager overview](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/overview) — Reading goal: understand the four scopes and the rules for resource groups.
- Official: [Understand scope for Azure RBAC](https://learn.microsoft.com/en-us/azure/role-based-access-control/scope-overview) — Reading goal: read scope ID formats and how role assignments inherit.
- Official: [Subscription considerations (Cloud Adoption Framework)](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/landing-zone/design-area/resource-org-subscriptions) — Reading goal: see why subscriptions are a unit of management, billing and scale.
- Study: [Manage resource groups in the portal](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/manage-resource-groups-portal) — Reading goal: learn lifecycle grouping and where resource group metadata is stored.

**Related:** [S-003 Multi-account landing zone on AWS](../03-senior/S-003-multi-account-landing-zone.md) · [L-002 From a single AWS account to many](../04-lead/L-002-single-account-to-multi-account.md)
