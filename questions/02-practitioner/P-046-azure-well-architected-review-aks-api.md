# P-046 · Azure Well-Architected review of an API running on AKS

> “Our orders API runs on AKS. It's on the Free tier with one node pool of two nodes in a single zone, people share an admin kubeconfig, the API server is open to the internet, and upgrades happen ‘when someone remembers’. Review it against the Azure Well-Architected Framework and give me a prioritised plan.”

**ID:** P-046 · **Band:** Practitioner · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Well-Architected, Reliability, Security, Cost · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- You use the **AKS service guide** to turn the five pillars into concrete findings, and separate **cluster** concerns from **workload** concerns.
- **Reliability:** Free tier has no financially backed SLA for the API server; Standard tier does. Availability zones, a separate system node pool (at least three nodes) and user pool (at least two), and pod disruption budgets (PDBs).
- **Security:** disable local accounts and use Microsoft Entra ID with Kubernetes RBAC; restrict API server access; Azure Policy.
- **Operational Excellence:** planned maintenance and a regular upgrade rhythm instead of "when someone remembers".
- **Cost Optimization:** the cluster autoscaler, right-sized nodes, Spot for interruptible work, reservations for steady load. Every reliability fix has a price, and you say so.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd walk the AKS service guide pillar by pillar and then rank the findings.

**Security first,** because the exposure is real today. A shared admin kubeconfig means no individual accountability and no easy revocation. I'd integrate Microsoft Entra ID, map groups to Kubernetes RBAC roles, and disable local accounts so the shared credential stops working. I'd also restrict who can reach the API server, either with authorised IP ranges or a private cluster.

**Reliability.** On the Free tier the API server has only best-effort uptime; the Standard tier adds an uptime SLA of 99.95% with availability zones. With two nodes in one zone, a zone failure or a node upgrade can take the API down. I'd move to a three-node system pool and a separate user pool of at least two nodes, spread across zones, run at least two replicas of the orders API with a PDB and topology spread, and give pods requests and limits.

**Operational Excellence.** Being behind on versions is a risk on its own, because unsupported versions don't get fixes. I'd set an auto-upgrade channel with a planned maintenance window, test upgrades in a non-production cluster first, and keep it all in infrastructure as code.

**Cost.** These fixes add nodes and the Standard tier fee. I'd offset some of it with the cluster autoscaler, right-sizing from real usage, and a reservation or savings plan once the baseline is stable.

The order: Entra plus disabling local accounts, API server restriction, then Standard tier, zones and pools with PDBs, then the upgrade process, then cost tuning.”

</details>

## How it works and why

**Cluster tiers and the API server SLA.**
- **Free tier:** for development and testing; recommended for fewer than 10 nodes; supports up to 1,000 nodes; no financially backed uptime SLA.
- **Standard tier:** for production; up to 5,000 nodes; uptime SLA of 99.95% for the API server with availability zones, or 99.9% without.
- In regions with availability zones, the control plane is spread across zones by default whatever the node pools do. Your *nodes* still need zones.

**What the AKS service guide recommends (selected).**

| Pillar | Recommendation |
| --- | --- |
| Reliability | Use availability zones; use the uptime SLA for production; run workloads on user node pools, with at least two user-pool nodes and three system-pool nodes; define PDBs |
| Security | Use Microsoft Entra ID with Kubernetes RBAC and disable local accounts; limit traffic that can reach the API server; use Azure Policy |
| Operational Excellence | Use planned maintenance to schedule cluster and node image upgrades |
| Cost Optimization | Enable the cluster autoscaler; consider Spot VMs (discounts up to 90%, but they can be evicted); reservations or savings plans for predictable load |
| Performance Efficiency | Choose the right VM sizes; scale pods and nodes from measured demand |

**Cluster versus workload.** The guide labels recommendations as cluster, workload, or both. The platform team owns tiers, pools, zones and upgrades; the app team owns replicas, PDBs, requests and probes. A review should give each its own list.

The diagram shows the target layout.

```mermaid
flowchart TB
  DEV["Engineers<br/>(Entra groups)"] -->|"Entra auth + RBAC<br/>local accounts off"| API["AKS API server<br/>Standard tier, uptime SLA<br/>restricted access"]
  API --> SYS["System node pool<br/>3 nodes across zones 1-3"]
  API --> USR["User node pool<br/>2+ nodes across zones,<br/>cluster autoscaler"]
  USR -->|"replicas spread by zone,<br/>PDB minAvailable"| APP["orders-api pods"]
  MW["Planned maintenance<br/>window"] -->|"controlled upgrades"| API
  classDef people fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef ctl fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef nodes fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ops fill:#fef3c7,stroke:#d97706,color:#78350f
  class DEV people
  class API ctl
  class SYS,USR,APP nodes
  class MW ops
```

## Worked example

**Risk register** for the orders API (findings come from the scenario; nothing was deployed):

| # | Pillar | Owner | Finding | Fix | Effort |
| --- | --- | --- | --- | --- | --- |
| 1 | Security | Platform | Shared admin kubeconfig | Entra integration, group-to-role mapping, disable local accounts | Medium |
| 2 | Security | Platform | API server reachable from anywhere | Authorised IP ranges now; private cluster later | Low |
| 3 | Reliability | Platform | Free tier: no API server SLA | Standard tier | Low, ongoing cost |
| 4 | Reliability | Platform | Two nodes, one zone, system and app pods mixed | 3-node system pool and 2+ node user pool, both across zones | Medium |
| 5 | Reliability | App | One replica, no PDB, no requests | 3 replicas, topology spread across zones, PDB `minAvailable: 2`, requests and limits | Low |
| 6 | Operational Excellence | Platform | Upgrades "when someone remembers" | Auto-upgrade channel plus planned maintenance window; staging cluster upgraded first | Medium |
| 7 | Cost Optimization | Platform | Nodes sized by guess | Autoscaler and right-sizing from 30 days of usage | Low |

**Costing the reliability changes** (hypothetical prices, for illustration only):

| Item | Today | After |
| --- | --- | --- |
| Cluster management | Free tier: USD 0 | Standard tier: USD 73/month |
| Nodes at USD 140/month each | 2 nodes: USD 280 | 3 system + 3 user: USD 840 |
| Monthly total | USD 280 | USD 913 |

That's about 3.3 times the bill. Two ways to bring it down, both from the guide:
- **Smaller system nodes.** The system pool runs only system pods, so it can use a smaller VM size than the user pool.
- **Autoscaler plus a reservation** for the steady baseline. With a hypothetical 30% saving on the user pool, the total falls to about USD 787.

The business decides whether the uptime SLA and zone resilience are worth the difference. The review's job is to make that trade-off visible.

**Why item 5 matters as much as item 4.** Zones don't help if all three replicas land in the same zone, and a PDB without enough replicas blocks node drains during upgrades. Topology spread and the PDB have to be sized together: with three replicas and `minAvailable: 2`, one pod at a time can be evicted.

## What changes if…

**Follow-up:** “Leadership wants the cheapest option that still survives a zone failure. What's your minimum design?”

<details>
<summary>Answer</summary>

- **Keep:** Standard tier (the SLA and a supported production tier), nodes in at least two zones, the orders API with replicas spread across zones and a PDB. Without these you don't survive a zone failure.
- **Trim:**
  - a small system pool (the guide's minimum is three nodes, on a small VM size);
  - a user pool at two or three nodes, with the autoscaler adding capacity only when needed;
  - Spot node pools for batch or interruptible work only, never for the only copy of the API;
  - a reservation or savings plan for the steady baseline.
- **Be honest about headroom:** if one of three zones fails, the remaining nodes must carry the load. Running at 90% utilisation across three zones means you can't absorb losing a third.

**Common mistake:** putting the API on Spot nodes to save money. Spot capacity can be evicted when Azure needs it back, often across many nodes at once.

</details>

## Practice and references

**Exercise:** Split the risk register into a "platform team" list and an "app team" list. For each item, write the evidence you'd collect to prove it's fixed (a command, a setting or a dashboard).

<details>
<summary>Answer key</summary>

- **Platform:**
  - local accounts disabled (cluster property shows it; shared kubeconfig fails);
  - API server access restricted (authorised IP ranges or private cluster setting);
  - Standard tier (cluster SKU tier);
  - node pools in zones (`kubectl get nodes -L topology.kubernetes.io/zone` shows three zones);
  - auto-upgrade channel and maintenance configuration set;
  - autoscaler enabled with min/max counts.
- **App:**
  - `kubectl get pdb` shows allowed disruptions of at least 1;
  - pods spread across zones (`kubectl get pods -o wide` plus node zone labels);
  - every container has requests and limits;
  - readiness probes pass during a test node drain.

</details>

**References**

- Official: [Architecture best practices for AKS](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-kubernetes-service) — Reading goal: list the cluster and workload recommendations per pillar.
- Official: [AKS Free, Standard and Premium pricing tiers](https://learn.microsoft.com/en-us/azure/aks/free-standard-pricing-tiers) — Reading goal: learn the uptime SLA differences and node limits.
- Official: [Azure Well-Architected Framework pillars](https://learn.microsoft.com/en-us/azure/well-architected/pillars) — Reading goal: connect each finding to a pillar.
- Study: [Kubernetes Pod disruption budgets](https://kubernetes.io/docs/tasks/run-application/configure-pdb/) — Reading goal: understand how PDBs interact with node drains during upgrades.

**Related:** [S-034 Kubernetes PDB blocks node drain](../03-senior/S-034-kubernetes-pdb-blocks-node-drain.md) · [S-037 Kubernetes topology spread for zone resilience](../03-senior/S-037-kubernetes-topology-spread-for-zone-resilience.md) · [F-046 Azure Well-Architected review of App Service and Azure SQL](../01-foundations/F-046-azure-well-architected-review-app-service-sql.md)
