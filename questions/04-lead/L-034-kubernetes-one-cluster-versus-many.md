# L-034 · One shared Kubernetes cluster or many: how do you decide?

> “We have twelve product teams. Today each team has its own Kubernetes cluster per environment: forty-odd clusters, each patched and upgraded at a different pace. Finance wants one big shared cluster. Security wants more separation, not less. You're asked to set the cluster strategy for the next three years. What do you recommend, and how do you decide?”

**ID:** L-034 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Decision · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Architecture, Security, Cost · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Neither extreme by default.** Decide the *boundaries* first (trust, regulation, blast radius, environment), then put as many teams as is safe inside each boundary.
- **What a namespace can't isolate.** Cluster-scoped objects (CustomResourceDefinitions, webhooks, StorageClasses, priority classes), the shared API server, and the node kernel.
- **The real costs on both sides:**
  - **Many clusters:** a fixed cost per cluster, N times the upgrade work, and capacity fragmented across clusters.
  - **One cluster:** a bigger blast radius, a noisy-neighbour control plane, and upgrades that need every team's sign-off.
- **The middle options:** shared clusters per environment and trust level, namespace-as-a-service with guardrails, virtual control planes, and dedicated clusters only where isolation must be hard.
- **A decision that can be revisited:** criteria written down, a small number of cluster "types", and automation that makes a new cluster cheap if a team needs one.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I wouldn't pick one cluster or forty. I'd pick the boundaries first, then share as much as is safe inside each one.

The boundaries come from things a namespace can't give you:
- **Security:** a container escape or kernel bug crosses namespaces on a shared node. So workloads with different trust levels, such as regulated data, untrusted code or customer-supplied code, need separate clusters or at least separate node pools.
- **Environment:** production and non-production should not share a control plane. A dev experiment shouldn't be able to slow the production API server.
- **Cluster-scoped objects:** CRDs and admission webhooks are shared by every tenant. Two teams running different versions of the same operator will collide.
- **Blast radius and change cadence:** one cluster means one upgrade that every team must be ready for.

Inside those boundaries, I'd share. Forty clusters for twelve teams means forty upgrades, forty sets of add-ons and forty half-empty node groups. So I'd move to a handful of shared clusters, perhaps production and non-production per region, plus a separate regulated cluster. Each team gets namespaces as a service, with quotas, network policies, Pod Security and RBAC set up by the platform, and with the platform team owning cluster-scoped add-ons.

I'd keep a path to a dedicated cluster for teams with a real need: hard isolation, an incompatible operator, or a different upgrade cadence. Virtual control planes are a middle option when the need is API isolation rather than node isolation.

To decide and defend it, I'd write the criteria down, model the costs for today and the target, and pilot with two willing teams before moving everyone.”

</details>

## How it works and why

**Where a namespace stops.** The Kubernetes multi-tenancy guide notes that namespace-based isolation doesn't apply to resources that can't be namespaced, such as CustomResourceDefinitions, StorageClasses and webhooks. It also lists the problems that per-tenant control planes solve:
- noisy neighbours in the control plane;
- the uncontrollable blast radius of policy misconfigurations;
- conflicts between cluster-scoped objects such as webhooks and CRDs.

In the lab below, a plain k3s 1.37 cluster has 41 cluster-scoped resource types.

**Why CRDs are the usual breaking point.** A CRD has one definition per cluster. Each version can be served or not, and one version is the storage version. With the default `None` conversion strategy, the API server only rewrites `apiVersion` between versions and assumes the schemas are the same. If two operators need different schemas for the same CRD, one team's install changes what the other team reads. The lab shows exactly that.

**Scale limits are rarely the reason.** Kubernetes v1.38 is designed for up to 5,000 nodes, 110 Pods per node, 150,000 Pods and 300,000 containers per cluster. Few organisations hit those limits. Clusters are usually split for isolation and change management, not size.

**The cost model.**

| Cost | Many small clusters | Few shared clusters |
| --- | --- | --- |
| Control-plane fees (managed) | Per cluster, multiplied | Few |
| Add-ons: ingress, DNS, monitoring, policy, cert management | Installed, patched and upgraded N times | Once per cluster |
| Upgrade effort | N upgrades, some always behind | Few upgrades, each needing every tenant ready |
| Node utilisation | Fragmented: each cluster keeps headroom | Pooled headroom |
| Blast radius | Small | Large; needs strong guardrails |
| Tenant autonomy | High | Bounded by platform policy |

The diagram is the decision path for one workload.

```mermaid
flowchart TD
  W["new workload or team"] --> Q1{"needs hard isolation?<br/>(regulated data, untrusted code,<br/>contractual separation)"}
  Q1 -->|"yes"| DC["dedicated cluster<br/>(own nodes, own control plane)"]
  Q1 -->|"no"| Q2{"needs its own cluster-scoped<br/>objects or API cadence?<br/>(conflicting CRDs, webhooks)"}
  Q2 -->|"yes, but node sharing is fine"| VC["virtual control plane<br/>on a shared cluster"]
  Q2 -->|"no"| Q3{"environment?"}
  Q3 -->|"production"| SP["shared production cluster<br/>for its region: namespaces + guardrails"]
  Q3 -->|"non-production"| SN["shared non-production cluster"]
  SP -.->|"later finds a hard need"| DC
  classDef iso fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef mid fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef shared fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef q fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  class DC iso
  class VC mid
  class SP,SN shared
  class W,Q1,Q2,Q3 q
```

## Worked example

**Lab: two teams, one CRD** (real run, 2026-12-23, k3s v1.37.4). Team A installs an operator whose CRD `widgets.example.com` has version `v1` with a field `spec.size`, and creates a Widget. Team B then installs a different operator that uses the same CRD name, with version `v2` and a field `spec.replicas`.

```text
== team B applies its CRD (v2 only)
The CustomResourceDefinition "widgets.example.com" is invalid: status.storedVersions[0]: Invalid value: "v1":
missing from spec.versions; v1 was previously a storage version, and must remain in spec.versions until a
storage migration ensures no data remains persisted in v1 and removes v1 from status.storedVersions

== team B retries, keeping v1 but not serving it
customresourcedefinition.apiextensions.k8s.io/widgets.example.com configured

== team A reads its widget
Error from server (NotFound): the server could not find the requested resource (get widgets.example.com w1)

== the same object read as v2
example.com/v2 spec={}
```

The API server's guard on stored versions stopped the first attempt. The "fix" that a team under pressure would try next broke team A's operator outright: v1 isn't served any more. Reading the object through v2 returned an empty `spec`, because v2's schema has no `size` field. Nothing in team A's namespace changed, and namespace RBAC couldn't have prevented it. That's the case for either a platform-owned CRD lifecycle in shared clusters, or separate control planes for teams with conflicting operators.

**Cost comparison** (all prices hypothetical, for illustration; use your provider's pricing page):

Assumptions:
- A managed control plane costs USD 75 per cluster per month.
- Shared add-ons (ingress controllers, monitoring agents and policy engine) need about 3 vCPU per cluster, at USD 25 per vCPU-month.
- Each cluster keeps 20% node headroom.
- Workloads need 400 vCPU in total.
- One cluster upgrade takes 3 engineer-days, twice a year.

| | 40 clusters (today) | 6 clusters (proposal) |
| --- | --- | --- |
| Control planes | 40 × 75 = USD 3,000/month | 6 × 75 = USD 450/month |
| Add-on overhead | 40 × 3 × 25 = USD 3,000/month | 6 × 3 × 25 = USD 450/month |
| Headroom | 20% held in 40 places, so in practice more: small clusters round up to whole nodes | 20% of a pooled 400 vCPU, shared |
| Upgrade effort | 40 × 3 × 2 = 240 engineer-days/year | 6 × 3 × 2 = 36 engineer-days/year |

The direct savings are about USD 5,100/month plus about 200 engineer-days a year. Against that, put the cost of building the guardrails (quotas, policies, a tenant onboarding flow) and the risk of a larger blast radius. That's why the proposal keeps a regulated cluster separate and production away from non-production, rather than going to one cluster.

## What changes if…

**Follow-up:** “Two years later, the shared production cluster has 70 teams and every upgrade takes a quarter to coordinate. What now?”

<details>
<summary>Answer</summary>

The model is right but the unit is too big. I'd split by *change cadence and ownership*, not back to one per team:
- **Shard the shared cluster** into several identical "cells", each with a subset of teams, built from the same automation and upgraded one after another. A bad upgrade then hits one cell, and teams that are ready aren't held back by those that aren't.
- **Make tenants upgrade-ready by default:**
  - publish the deprecated-API findings per team (see L-035);
  - require PodDisruptionBudgets and multiple replicas for production services;
  - set a deadline after which the platform upgrades anyway.
- **Track the cost of coordination.** If a cell's upgrade still takes weeks, the guardrails or the tenant contract are missing, not the cluster count.

**Common mistake:** choosing one cluster per team "for autonomy" without automation. Clusters drift apart in version and add-ons, the slowest team sets the fleet's support risk, and the platform team spends its time patching rather than improving the platform.

</details>

## Practice and references

**Exercise:** List the cluster-scoped resource types in a cluster you can access (`kubectl api-resources --namespaced=false`). For each of these five, say what goes wrong if two teams in a shared cluster each need their own version: `customresourcedefinitions`, `validatingwebhookconfigurations`, `storageclasses`, `priorityclasses`, `ingressclasses`. Which ones would you let tenants create, and which would the platform own?

<details>
<summary>Answer key</summary>

- **CustomResourceDefinitions:** one schema and set of served versions per cluster. Conflicting operator versions break each other, as in the lab. Platform-owned, with a request process.
- **ValidatingWebhookConfigurations:** a webhook can intercept every tenant's requests. A broken one with `failurePolicy: Fail` blocks the matched requests cluster-wide. Platform-owned.
- **StorageClasses:** shared names and defaults. Two teams can't each have a different "default" class. Platform-owned, with a published catalogue.
- **PriorityClasses:** a tenant creating a high-value class could pre-empt others' Pods. Platform-owned, with quotas per priority class if tenants may use them.
- **IngressClasses:** shared routing entry points. Platform-owned. Tenants create namespaced Ingress or route objects that reference them.

Expected conclusion: tenants own namespaced objects. The platform owns everything cluster-scoped, through a reviewed request process. In a plain k3s 1.37 cluster, `kubectl api-resources --namespaced=false -o name | wc -l` printed 41.

</details>

**References**

- Official: [Multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/) — Reading goal: compare namespace isolation, virtual control planes and dedicated clusters, and what each can't isolate.
- Official: [Considerations for large clusters](https://kubernetes.io/docs/setup/best-practices/cluster-large/) — Reading goal: note the tested size limits, and why size is rarely the reason to split.
- Official: [Versions in CustomResourceDefinitions](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definition-versioning/) — Reading goal: understand served, storage and stored versions, and the None conversion strategy.
- Study: [API Priority and Fairness](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/) — Reading goal: see how a shared API server shares capacity between tenants, and its limits.

**Related:** [S-039 multi-tenant namespace security](../03-senior/S-039-kubernetes-multi-tenant-namespace-security.md) · [L-035 upgrade programme](L-035-kubernetes-upgrade-programme-deprecated-apis.md) · [L-036 API server overload](L-036-kubernetes-api-server-overload-from-controller.md)
