# S-043 · An Azure landing zone with policy guardrails teams don't fight

> “We're moving 30 application teams onto Azure. Security wants hard controls; the teams want to self-serve subscriptions without waiting on tickets. Design the landing zone: the management group structure, how subscriptions get created, and how you roll out Azure Policy without breaking everyone on day one.”

**ID:** S-043 · **Band:** Senior · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Security, Well-Architected · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **A reference hierarchy, kept flat:** an intermediate root under the tenant root, Platform (identity, management, connectivity), Landing zones (for example Corp and Online), Sandbox and Decommissioned. Microsoft advises three to four levels at most and warns against copying the org chart.
- **Subscription vending:** a pipeline that creates a subscription from a request, places it in the right management group, wires networking and budgets, and grants the team access. Self-service with guardrails, not tickets.
- **Policy as code, rolled out in phases:** audit first (or assignment `enforcementMode: DoNotEnforce`), review compliance, then enforce. Clear non-compliance messages. Exemptions with a category and expiry.
- **The right effect for the job:** `deny` for hard rules, `modify` or `deployIfNotExists` to fix things automatically (with a managed identity and remediation tasks for existing resources), `audit` for things you only want to see.
- **Ownership:** platform team owns the hierarchy and policy; app teams own their subscriptions within those limits.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start from the Azure landing zone reference rather than invent a structure.

**Hierarchy.** Under the tenant root, an intermediate root for the company, then:
- *Platform*, with subscriptions for identity, management (logging) and connectivity (the hub network);
- *Landing zones*, split by what the workloads need, typically *Corp* for internal apps connected to the hub and *Online* for internet-facing apps;
- *Sandbox* for experiments, with looser policy and no corporate connectivity;
- *Decommissioned* for subscriptions being cancelled.

I'd keep it to three or four levels and resist a management group per department. Differences between teams go in tags and RBAC, not more levels.

**Subscriptions on demand.** A team fills in a request: name, environment, cost centre, Corp or Online. A pipeline creates the subscription, moves it into the right management group, peers its virtual network to the hub if it's Corp, sets a budget, and gives the team's Entra group Contributor. That's subscription vending: minutes, not a ticket queue.

**Policy without a day-one outage.** Guardrails go on management groups so new subscriptions inherit them. I'd write them as code, Bicep or Terraform, in a repo with pull request review. For each new rule I'd assign it first in `DoNotEnforce` mode or with the audit effect, look at the compliance report for a couple of weeks, fix or exempt what's legitimately different, then switch to enforce. Exemptions get a category and an expiry date, so they don't live forever.

I'd use `deny` sparingly, for things like allowed regions and no public IPs in Corp. For things we can fix automatically, like sending diagnostic logs to the central workspace, I'd use `deployIfNotExists`, which needs a managed identity on the assignment and remediation tasks for resources that already exist.

The measure of success is that teams rarely meet the guardrails because the golden path already complies, and when they do, the message tells them exactly what to change.”

</details>

## How it works and why

**The reference hierarchy.** The Cloud Adoption Framework (CAF) recommends:
- grouping landing zones by workload type, such as online, corp, local or sandbox, so each group gets matching policy and RBAC;
- a sandbox management group, isolated from development, test and production, with less restrictive policies;
- a Decommissioned management group for cancelled landing zones, which Azure deletes after 30–60 days;
- a reasonably flat hierarchy, ideally no more than three to four levels, rather than mirroring the organisation chart.

By default, every new subscription lands under the tenant root management group, which is one more reason to vend subscriptions through a pipeline that places them deliberately.

**Policy effects.** Azure Policy supports effects including `append`, `audit`, `auditIfNotExists`, `deny`, `denyAction`, `deployIfNotExists`, `disabled`, `manual` and `modify`.
- `deployIfNotExists` and `modify` act through a **managed identity on the assignment**. They apply to new and updated resources; for existing resources you run **remediation tasks**.

**Safe rollout tools.**
- **Enforcement mode:** an assignment with `enforcementMode: DoNotEnforce` evaluates and reports compliance without blocking.
- **Non-compliance messages:** custom text shown when a request is denied.
- **Exemptions:** two categories. *Mitigated* means the policy intent is met another way; *Waiver* means the risk is accepted. Exemptions can have an `expiresOn` date.

The diagram shows the hierarchy and where guardrails attach.

```mermaid
flowchart TB
  ROOT["Tenant root"] --> IR["Intermediate root<br/>(company)"]
  IR --> PLAT["Platform"]
  IR --> LZ["Landing zones"]
  IR --> SBX["Sandbox<br/>looser policy"]
  IR --> DEC["Decommissioned"]
  PLAT --> IDN["sub: identity"]
  PLAT --> MGT["sub: management<br/>(logs)"]
  PLAT --> CON["sub: connectivity<br/>(hub network)"]
  LZ --> CORP["Corp<br/>no public IPs"]
  LZ --> ONL["Online<br/>internet-facing"]
  CORP --> S1["vended subscriptions"]
  ONL --> S2["vended subscriptions"]
  VEND["Subscription vending<br/>pipeline"] -->|"create, place, peer,<br/>budget, RBAC"| S1
  POL["Policy as code<br/>audit, then enforce"] -.->|"assigned at IR and LZ"| LZ
  classDef mg fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef sub fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef ctl fill:#fef3c7,stroke:#d97706,color:#78350f
  class ROOT,IR,PLAT,LZ,SBX,DEC,CORP,ONL mg
  class IDN,MGT,CON,S1,S2 sub
  class VEND,POL ctl
```

## Worked example

**Guardrails as code.** This Bicep file deploys at management group scope. It creates a custom policy (resource groups need a `costCenter` tag) and assigns it with the built-in *Allowed locations* policy, both in `DoNotEnforce` mode to begin with:

```bicep
targetScope = 'managementGroup'

@description('Regions workloads may use')
param allowedLocations array = [
  'uksouth'
  'ukwest'
]

@description('Start in audit-only mode; switch to Default after reviewing compliance')
@allowed([
  'Default'
  'DoNotEnforce'
])
param enforcementMode string = 'DoNotEnforce'

// Custom definition: every resource group must carry a costCenter tag
resource requireCostCenter 'Microsoft.Authorization/policyDefinitions@2023-04-01' = {
  name: 'require-rg-costcenter-tag'
  properties: {
    displayName: 'Resource groups must have a costCenter tag'
    policyType: 'Custom'
    mode: 'All'
    policyRule: {
      if: {
        allOf: [
          { field: 'type', equals: 'Microsoft.Resources/subscriptions/resourceGroups' }
          { field: 'tags[\'costCenter\']', exists: 'false' }
        ]
      }
      then: { effect: 'deny' }
    }
  }
}

resource assignTag 'Microsoft.Authorization/policyAssignments@2024-04-01' = {
  name: 'lz-require-costcenter'
  properties: {
    displayName: 'Landing zones: require costCenter tag on resource groups'
    policyDefinitionId: requireCostCenter.id
    enforcementMode: enforcementMode
    nonComplianceMessages: [
      { message: 'Add a costCenter tag to the resource group. See the platform wiki: tagging.' }
    ]
  }
}

// Built-in definition: Allowed locations
resource assignLocations 'Microsoft.Authorization/policyAssignments@2024-04-01' = {
  name: 'lz-allowed-locations'
  properties: {
    displayName: 'Landing zones: allowed locations'
    policyDefinitionId: tenantResourceId('Microsoft.Authorization/policyDefinitions', 'e56962a6-4747-49cd-b67b-bf8b01975c4c')
    enforcementMode: enforcementMode
    parameters: {
      listOfAllowedLocations: { value: allowedLocations }
    }
  }
}
```

`az bicep build` (Bicep 0.50.24, offline) compiled it with no warnings. A summary of the real output, printed from the generated JSON:

```text
https://schema.management.azure.com/schemas/2019-08-01/managementGroupDeploymentTemplate.json#
Microsoft.Authorization/policyDefinitions require-rg-costcenter-tag None
Microsoft.Authorization/policyAssignments lz-require-costcenter [parameters('enforcementMode')] [extensionResourceId(managementGroup().id, 'Microsoft.Authorization/policyDefinitions', 'r…
Microsoft.Authorization/policyAssignments lz-allowed-locations [parameters('enforcementMode')] [tenantResourceId('Microsoft.Authorization/policyDefinitions', 'e56962a6-4747-49cd-b67b-bf…
```

Three things to notice:
- `targetScope = 'managementGroup'` produced a management-group deployment template. The custom definition's ID is built from `managementGroup().id`, so it lives at that management group and is visible to everything below.
- The built-in policy is referenced by its fixed tenant-level ID. Its definition (in Microsoft's public azure-policy repository) defaults to `Deny`, and it **excludes resource groups and resources that use the 'global' region**. So it doesn't stop someone creating a resource group in another region; pair it with "Allowed locations for resource groups" if that matters.
- Flipping `enforcementMode` to `Default` is a one-line, reviewed change, which is exactly the phased rollout.

**Rollout plan for one new rule** (illustrative):

| Week | Step | Exit criterion |
| --- | --- | --- |
| 1 | Assign in `DoNotEnforce` at Landing zones | Compliance data populated |
| 2–3 | Share the non-compliant list with owners; fix or file exemptions (category, reason, expiry) | Non-compliant resources are fixed or exempted |
| 4 | Switch to `Default` in Sandbox, then Online, then Corp | No unexpected denials in deployment logs for a week |
| 5+ | Track exemptions approaching expiry | Each one renewed with a reason or removed |

## What changes if…

**Follow-up:** “A team says the ‘no public IP’ policy in Corp blocks a legitimate vendor integration. How do you handle it?”

<details>
<summary>Answer</summary>

- **Check where the workload belongs.** If it really needs inbound internet traffic, it may belong in *Online*, which has different guardrails. Moving the subscription is cleaner than punching a hole in Corp.
- **If it must stay in Corp,** route through the platform's sanctioned path, such as the hub firewall or an application gateway in a shared subscription, so the exposure is controlled centrally.
- **If an exception is still right,** create a policy exemption scoped to the specific resource or resource group, category *Waiver*, with the reason, the approver and an expiry date. Review it before it expires.
- **Feed it back.** If several teams hit the same wall, the guardrail or the golden path is wrong, not the teams.

**Common mistake:** excluding the whole subscription from the assignment (`notScopes`) to unblock one resource. It silently removes every protection the policy gave that subscription, with no expiry and no audit trail of why.

</details>

## Practice and references

**Exercise:** Choose an effect (`deny`, `audit`, `modify` or `deployIfNotExists`) and a management group for each rule, and say whether it needs a managed identity: (a) only approved regions; (b) every resource group has a `costCenter` tag, copied to its resources if missing; (c) diagnostic settings send logs to the central Log Analytics workspace; (d) report storage accounts that allow shared key access.

<details>
<summary>Answer key</summary>

- **(a)** `deny` at the intermediate root (or Landing zones, if Platform needs exceptions). No identity.
- **(b)** `deny` on resource groups without the tag (as in the example), plus `modify` to inherit the tag from the resource group onto resources. `modify` needs a managed identity on the assignment, and remediation tasks for existing resources.
- **(c)** `deployIfNotExists` at the intermediate root, so Platform subscriptions are covered too. Needs a managed identity with rights to create diagnostic settings, and remediation for existing resources.
- **(d)** `audit` at Landing zones first. Move to `deny` once teams have migrated to Entra authorisation for storage.

</details>

**References**

- Official: [Management groups design area (Cloud Adoption Framework)](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/landing-zone/design-area/resource-org-management-groups) — Reading goal: learn the recommended hierarchy, Sandbox and Decommissioned groups, and the "keep it flat" advice.
- Official: [Azure Policy effect basics](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-basics) — Reading goal: list the effects and when each applies.
- Official: [Azure Policy assignment structure](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/assignment-structure) — Reading goal: learn enforcement mode, excluded scopes and non-compliance messages.
- Official: [Remediate non-compliant resources](https://learn.microsoft.com/en-us/azure/governance/policy/how-to/remediate-resources) — Reading goal: understand the assignment's managed identity and remediation tasks.
- Official: [Azure Policy exemption structure](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/exemption-structure) — Reading goal: learn the Mitigated and Waiver categories and expiry.
- Official: [Subscription vending implementation guidance](https://learn.microsoft.com/en-us/azure/architecture/landing-zones/subscription-vending) — Reading goal: see how a request becomes a placed, networked and governed subscription.
- Study: [Azure Policy built-in definitions repository](https://github.com/Azure/azure-policy) — Reading goal: read the source of built-in policies such as Allowed locations, including what they exclude.

**Related:** [F-043 Azure management groups, subscriptions and resource groups](../01-foundations/F-043-azure-management-groups-subscriptions-resource-groups.md) · [S-003 Multi-account landing zone](S-003-multi-account-landing-zone.md) · [L-037 Kubernetes internal developer platform golden path](../04-lead/L-037-kubernetes-internal-developer-platform-golden-path.md)
