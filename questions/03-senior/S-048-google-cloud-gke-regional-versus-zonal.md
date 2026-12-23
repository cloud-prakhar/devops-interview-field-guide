# S-048 · Regional or zonal GKE cluster for production?

> “Production runs on a zonal GKE Standard cluster: six nodes in one zone. The finance lead says regional clusters cost more and asks why we'd switch. The SRE lead says a single zone is an unacceptable risk. You decide. Walk me through it.”

**ID:** S-048 · **Band:** Senior · **Technology:** Google Cloud · **Style:** Decision · **Roles:** Cloud Platform, SRE · **Domains:** Reliability, Cost, Architecture · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **What actually differs:**
  - a **zonal** cluster has one control plane in one zone and nodes in that zone (or in several zones, if multi-zonal);
  - a **regional** cluster replicates the control plane across zones and spreads nodes across them;
  - the published control plane service level agreement (SLA) is 99.5% for zonal Standard and 99.95% for regional Standard.
- **Cost drivers, honestly:**
  - the cluster management fee is the same per cluster (USD 0.10 an hour), but the free-tier credit only applies to zonal and Autopilot clusters;
  - **nodes multiply per zone** (`--num-nodes` is per zone in a regional cluster);
  - **inter-zone traffic** is billed.
- **Capacity for zone loss:** to keep full capacity after losing one of three zones, you need about 1.5 times the nodes. Or decide consciously to run degraded.
- **Stateful pieces:** zonal persistent disks pin pods to a zone; regional persistent disks replicate across two zones.
- **A decision, with the cost of the risk stated**, not just “regional is best practice”.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd separate what each lead is right about.

Finance is right that regional costs more, but the cluster fee isn't the main reason. Every cluster pays the same management fee; we just lose the free-tier credit, which only covers a zonal or Autopilot cluster. The real money is nodes and traffic. A regional cluster puts nodes in each zone, and if we want full capacity after losing a zone, we need about nine nodes instead of six. Also, traffic between services in different zones is billed per GiB.

The SRE lead is right that one zone is a single point of failure, in two ways. A zone outage takes everything down. And the control plane is in one zone: during control plane upgrades the Kubernetes API isn't available, and the SLA for it is 99.5% instead of 99.95%.

So I'd put numbers on both. With my illustrative prices: zonal is about 900 dollars a month, regional with the same six nodes about 1,110, and regional sized to survive a zone loss about 1,560. Then I'd compare that 660 dollars a month with what an outage of a few hours costs this business. For a production API with revenue behind it, that's usually an easy call.

My decision: regional for production. Start with six nodes across three zones, accept running at two-thirds capacity during a zone outage, with the HorizontalPodAutoscaler and cluster autoscaler adding nodes in the surviving zones if capacity is available. Go to nine nodes if the SLO can't tolerate degraded capacity. I'd keep non-production zonal. To reduce cross-zone traffic, I'd use topology-aware routing for chatty internal services. Stateful workloads need regional persistent disks or a managed database, otherwise a zone loss strands their volumes.

It's a migration, not a flag: build the regional cluster, move workloads, cut over.”

</details>

## How it works and why

**Cluster types.**
- **Zonal (single-zone):** one control plane replica and nodes in one zone.
- **Multi-zonal:** the control plane is still in one zone; nodes are in several zones.
- **Regional:** the control plane is replicated across zones in a region, so a zone failure doesn't affect it, and the Kubernetes API stays available during control plane upgrades. Nodes spread across zones by default. Autopilot clusters are always regional.
- A regional Standard cluster's default node pool has nine nodes, three per zone. You can reduce it to one per zone.

**Service level agreement (SLA, control plane).** 99.5% for zonal Standard; 99.95% for regional Standard and Autopilot.

**Pricing pieces.**
- **Cluster management fee:** USD 0.10 per cluster per hour, for every type.
- **Free tier:** USD 74.40 a month per billing account, applied only to zonal and Autopilot clusters, so it effectively covers one of those.
- **Inter-zone traffic:** VM-to-VM traffic between zones in the same region is billed per GiB (USD 0.01 per GiB at verification). Traffic within a zone on internal addresses is free.

**Storage.**
- A zonal persistent disk lives in one zone. A pod using it can only run in that zone.
- A **regional persistent disk** replicates across two zones, so a StatefulSet pod can be rescheduled to the other zone.

**Reducing cross-zone traffic.** Kubernetes topology-aware routing (`spec.trafficDistribution: PreferSameZone` on a Service, on versions that support it) prefers endpoints in the client's zone and falls back to other zones when needed.

The diagram compares what survives a zone failure.

```mermaid
flowchart TB
  subgraph Z["Zonal cluster"]
    ZCP["Control plane<br/>zone a"] --> ZN["6 nodes<br/>zone a"]
  end
  subgraph R["Regional cluster"]
    RCP["Control plane replicas<br/>zones a, b, c"] --> RA["nodes zone a"]
    RCP --> RB["nodes zone b"]
    RCP --> RC["nodes zone c"]
  end
  OUT["Zone a fails"] -.->|"everything down"| Z
  OUT -.->|"zone a nodes lost;<br/>API and zones b, c serve"| R
  classDef risk fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ev fill:#fef3c7,stroke:#b45309,color:#78350f
  class ZCP,ZN risk
  class RCP,RA,RB,RC ok
  class OUT ev
```

## Worked example

**A cost model.** The cluster fee and the inter-zone price are list prices at verification. Node price and traffic volume are **hypothetical**. Cross-zone share assumes traffic spread evenly across three zones (two-thirds crosses a zone). Real output of a small Python script:

```text
A zonal, 1 zone                    nodes  6 | fee $  0.00 | inter-zone $   0.00 | total $   900.00 | zone loss: down; upgrades: API unavailable
B regional, 3 zones x 2 nodes      nodes  6 | fee $ 73.00 | inter-zone $ 136.53 | total $  1109.53 | zone loss: 4 of 6 nodes left (67%)
C regional, 3 zones x 3 nodes      nodes  9 | fee $ 73.00 | inter-zone $ 136.53 | total $  1559.53 | zone loss: 6 of 9 nodes left (100% of need)
note: A assumes the billing account's free-tier credit covers this zonal cluster's fee
```

Assumptions: node USD 150 a month, 6 nodes needed at peak, 20 TiB of service-to-service traffic a month. Fee: 0.10 × 730 hours = USD 73.

**Reading it.**

| Option | Extra per month vs A | What you get |
| --- | --- | --- |
| B | about USD 210 | Control plane survives a zone; API available during control plane upgrades; 67% capacity after a zone loss |
| C | about USD 660 | B, plus full peak capacity after a zone loss |

- **Break-even thinking:** option C costs about USD 7,900 a year more than A. If a single zone outage of a few hours would cost the business more than that in lost revenue and penalties, C is cheap insurance. Option B is a reasonable middle if peak traffic rarely coincides with an outage.
- **Reduce the traffic line:** topology-aware routing on the chattiest Services can bring the inter-zone cost down, at the price of less even load spreading.
- **Decision recorded:** production goes to B now, moving to C if the service level objective (SLO) review shows degraded capacity isn't acceptable. Non-production stays zonal and uses the free-tier credit.

**Creating it** (from the docs; not run here):

```bash
gcloud container clusters create prod-eu --location=europe-west2 \
  --num-nodes=2 --release-channel=regular
# --num-nodes is per zone: 2 x 3 zones = 6 nodes
```

## What changes if…

**Follow-up:** “Half the workloads are StatefulSets with zonal persistent disks. Does the regional cluster still help them?”

<details>
<summary>Answer</summary>

Only partly:
- **The control plane and stateless workloads benefit.**
- **A pod with a zonal persistent disk is pinned to that zone.** If the zone fails, the pod can't be rescheduled elsewhere: its volume is there. The workload is still effectively zonal.
- **Options:**
  - **regional persistent disks** (synchronously replicated across two zones), so the pod can start in the other zone. Costs more, and writes are replicated;
  - **application-level replication** across zones (a database with replicas in each zone), with zonal disks per replica;
  - **move the state to a managed service** with its own high availability, such as Cloud SQL HA.
- **Test it:** simulate a zone failure in a non-production regional cluster and watch what doesn't come back.

**Common mistake:** assuming a regional cluster makes everything in it zone-resilient. It makes the control plane and node placement regional; storage and replica counts are still your design.

</details>

## Practice and references

**Exercise:** After moving to a regional cluster with `--num-nodes=2`, a Deployment with 2 replicas and no topology settings has both pods in zone b. Explain the risk and fix it.

<details>
<summary>Answer key</summary>

- **Risk:** Kubernetes' built-in default spreading is only a preference (`ScheduleAnyway`), so it doesn't guarantee replicas land in different zones. With both replicas in zone b, losing zone b takes the service down despite the regional cluster.
- **Fix:**
  - use at least 3 replicas;
  - add a `topologySpreadConstraints` entry with `topologyKey: topology.kubernetes.io/zone` and `maxSkew: 1`;
  - add a PodDisruptionBudget, so upgrades and drains also keep pods spread and available.
- **Choose `whenUnsatisfiable` deliberately:** `DoNotSchedule` guarantees the spread but can leave pods pending during a zone outage. `ScheduleAnyway` prefers the spread but keeps scheduling.

</details>

**References**

- Official: [About regional clusters](https://cloud.google.com/kubernetes-engine/docs/concepts/regional-clusters) — Reading goal: compare zonal, multi-zonal and regional clusters and the default node layout.
- Official: [Google Kubernetes Engine pricing](https://cloud.google.com/kubernetes-engine/pricing) — Reading goal: check the cluster fee, the free tier rules and the SLA figures.
- Official: [VPC network pricing](https://cloud.google.com/vpc/network-pricing) — Reading goal: find the inter-zone data transfer price.
- Official: [Provisioning regional persistent disks](https://cloud.google.com/kubernetes-engine/docs/how-to/persistent-volumes/regional-pd) — Reading goal: learn how a regional disk replicates across two zones.
- Official: [Topology Aware Routing](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/) — Reading goal: keep Service traffic in-zone where possible.
- Study: [Pod Topology Spread Constraints](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/) — Reading goal: spread replicas across zones.

**Related:** [S-002 Capacity for zone loss](S-002-capacity-for-zone-loss.md) · [S-037 Topology spread for zone resilience](S-037-kubernetes-topology-spread-for-zone-resilience.md) · [S-006 Cross-zone data transfer cost](S-006-cross-zone-data-transfer-cost.md) · [P-050 Google Cloud Well-Architected review of a GKE service with Cloud SQL](../02-practitioner/P-050-google-cloud-well-architected-review-gke-cloud-sql.md)
