# P-050 · Google Cloud Well-Architected review of a GKE service with Cloud SQL

> “An orders API runs on a GKE Standard zonal cluster with one node pool. Pods use the nodes' default service account, have no resource requests and no PodDisruptionBudget. The Cloud SQL for PostgreSQL instance has no high availability and a public IP open to 0.0.0.0/0. Last month a node upgrade took the API down for ten minutes. Review it.”

**ID:** P-050 · **Band:** Practitioner · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Well-Architected, Reliability, Security, Cost · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Organise by the framework's pillars** (operational excellence; security, privacy and compliance; reliability; cost optimization; performance optimization; sustainability), then **rank** by risk and effort.
- **Security:**
  - close the database's public exposure: private IP, or at least the Cloud SQL Auth Proxy with no open authorized networks;
  - give pods their own identity with Workload Identity Federation for GKE, instead of the node's Compute Engine default service account.
- **Reliability:**
  - a **regional** cluster, so the control plane survives a zone failure and stays available during upgrades;
  - nodes across zones, several replicas and a **PodDisruptionBudget** (PDB), so upgrades drain safely;
  - **Cloud SQL HA** (a regional instance with a standby in another zone), automated backups and point-in-time recovery;
  - an app that reconnects after a failover.
- **Cost and performance:** set **resource requests**. The cluster autoscaler decides on requests, not on actual usage, so without requests it can't size the cluster properly.
- **Operational excellence:** a release channel with maintenance windows, so upgrades happen when someone is watching.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd walk the pillars, then give an order.

**Security, most urgent.** A database with a public IP open to the whole internet is the biggest risk. I'd remove the 0.0.0.0/0 authorized network and move to private IP, with the pods connecting through the Cloud SQL Auth Proxy or a language connector. That gives TLS and IAM-based authorization. Second, pods currently get whatever the node's service account can do, which by default is the Compute Engine default service account, shared by everything on the node. I'd enable Workload Identity Federation for GKE and give the orders API its own identity with just Cloud SQL Client.

**Reliability.** The ten-minute outage during an upgrade tells me the pods weren't protected. GKE drains nodes respecting PodDisruptionBudgets for up to an hour. Without a PDB and with few replicas, every pod can be evicted at once. I'd run at least three replicas spread across zones, add a PDB, and add readiness probes. The cluster itself is zonal, so its control plane is in one zone. A regional cluster replicates the control plane across zones and keeps the API available during upgrades. For the database, Cloud SQL HA keeps a synchronously replicated standby in another zone. During a failover, connections drop and take about a minute to come back, so the app needs connection retries.

**Cost and performance.** No resource requests means the scheduler packs pods blindly and the cluster autoscaler can't make good decisions, because it works from requests. I'd set requests from real usage, then turn on autoscaling.

**Operational excellence.** A release channel plus maintenance windows so upgrades happen in business hours, and alerts on the API's error rate.

Order: database exposure today, then PDB and replicas, then Workload Identity, then Cloud SQL HA and requests, then the regional cluster, which I'd plan as a new cluster and a migration.”

</details>

## How it works and why

**Regional versus zonal clusters.**
- A zonal Standard cluster has one control plane in one zone. A regional cluster replicates the control plane across zones, so a zone failure or a control plane upgrade doesn't make the Kubernetes API unavailable.
- Regional clusters spread nodes across zones by default. Autopilot clusters are always regional.
- The docs state a regional cluster can't be changed to zonal after creation. Plan a move from zonal to regional as building a new regional cluster and migrating workloads, not as an in-place change.

**Node upgrades (surge).** GKE creates a new node, cordons the old one, then drains it while respecting PodDisruptionBudgets and graceful termination for up to one hour. After that, remaining pods are evicted. A PDB like `minAvailable: 2` with three replicas lets the drain move one pod at a time.

**Cloud SQL HA.**
- A regional instance has a primary and a standby in different zones. Writes go synchronously to disks in both zones before commit.
- On failover, existing connections close and reconnecting takes about 60 seconds. The connection name or IP address stays the same.
- HA protects against zone and instance failures, not against bad writes. Backups and point-in-time recovery cover those.

**Connecting securely.** The Cloud SQL Auth Proxy and the language connectors encrypt traffic with TLS 1.3 and authorise with IAM, so you don't need open authorized networks or certificate files.

**Requests and autoscaling.** The cluster autoscaler adds nodes when pods can't be scheduled and removes underused nodes. It decides on pod resource **requests**, not actual utilization.

The diagram shows the target design.

```mermaid
flowchart LR
  LB["External Application<br/>Load Balancer"] -->|"HTTPS"| PODS["orders-api: 3+ replicas<br/>across zones, PDB, requests"]
  subgraph GKE["Regional GKE cluster"]
    PODS
  end
  PODS -->|"Workload Identity:<br/>own principal"| IAM["IAM: Cloud SQL Client only"]
  PODS -->|"Auth Proxy / connector<br/>TLS + IAM, private IP"| SQLP["Cloud SQL primary<br/>zone a"]
  SQLP -->|"synchronous<br/>disk replication"| SQLS["Standby<br/>zone b"]
  SQLP -->|"automated backups<br/>+ point-in-time recovery"| BK["Backups"]
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef app fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef sec fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef db fill:#fef3c7,stroke:#b45309,color:#78350f
  class LB edge
  class PODS app
  class IAM sec
  class SQLP,SQLS,BK db
```

## Worked example

**A findings register** (illustrative, ranked):

| # | Pillar | Finding | Fix | Effort |
| --- | --- | --- | --- | --- |
| 1 | Security | Cloud SQL public IP, authorized network 0.0.0.0/0 | Remove the network; private IP; Auth Proxy or connector | Low–medium |
| 2 | Reliability | No PDB, too few replicas: upgrade outage | 3 replicas, topology spread across zones, PDB, readiness probe | Low |
| 3 | Security | Pods use the node's default service account | Workload Identity Federation for GKE; dedicated principal | Medium |
| 4 | Reliability | Cloud SQL without HA; backups unchecked | Enable HA; automated backups and point-in-time recovery; test a restore | Low (billed at Cloud SQL's HA prices) |
| 5 | Cost / performance | No resource requests | Set requests from observed usage; cluster autoscaler | Medium |
| 6 | Operational excellence | Upgrades at random times | Release channel, maintenance window, alerting | Low |
| 7 | Reliability | Zonal control plane | Regional cluster: build new, migrate, cut over | High |

**Fix 2 as manifests** (illustrative; check against your app):

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: orders-api
  namespace: orders
spec:
  minAvailable: 2
  selector:
    matchLabels:
      app: orders-api
---
# Fragment of the Deployment's pod template
spec:
  topologySpreadConstraints:
    - maxSkew: 1
      topologyKey: topology.kubernetes.io/zone
      whenUnsatisfiable: ScheduleAnyway
      labelSelector:
        matchLabels:
          app: orders-api
  containers:
    - name: api
      resources:
        requests:
          cpu: 250m
          memory: 256Mi
```

**Why the order.**
- Finding 1 is an active exposure, and the quickest win.
- Finding 2 is cheap and prevents the outage already seen.
- Finding 7 is real but needs a new cluster. Schedule it once 2 and 6 make upgrades safe.

## What changes if…

**Follow-up:** “After enabling Cloud SQL HA, a test failover still causes about a minute of 500 errors. The team says HA is broken. Is it?”

<details>
<summary>Answer</summary>

No, that's expected behaviour:
- **During failover, connections close** and take about 60 seconds to be re-established at the same address. HA means the data survives and the instance comes back without manual action; it doesn't mean zero interruption.
- **What to improve in the app:**
  - retry with backoff on connection errors, with a connection pool that discards dead connections;
  - make readiness probes reflect database reachability only if failing them helps (otherwise every pod goes unready at once and the load balancer has nothing to send to);
  - return a clear, retryable error to clients during the window.
- **What to improve in the process:** test failover on a schedule, and measure time-to-recover against the service level objective.

**Common mistake:** expecting a high-availability database to be invisible to the application. Plan for the reconnect.

</details>

## Practice and references

**Exercise:** A node pool upgrade has been stuck draining one node for 50 minutes. `kubectl get pdb` shows `orders-api` with `ALLOWED DISRUPTIONS 0`, and the Deployment has 2 replicas with `minAvailable: 2`. What is happening and what do you change?

<details>
<summary>Answer key</summary>

- **The PDB can never be satisfied.** With 2 replicas and `minAvailable: 2`, no pod may ever be evicted, so the drain waits.
- **GKE respects PDBs for up to one hour**, then evicts the remaining pods forcibly. So in about 10 minutes both pods may be evicted anyway, the outage the PDB was meant to prevent.
- **Fix:** run 3 replicas, or set `maxUnavailable: 1` (or `minAvailable: 1` with 2 replicas) so one pod can move at a time. Check the change with `kubectl get pdb` showing at least 1 allowed disruption before the next upgrade.

</details>

**References**

- Official: [Google Cloud Well-Architected Framework](https://cloud.google.com/architecture/framework) — Reading goal: list the pillars and their main principles.
- Official: [About regional clusters](https://cloud.google.com/kubernetes-engine/docs/concepts/regional-clusters) — Reading goal: compare zonal and regional control planes.
- Official: [About node upgrade strategies](https://cloud.google.com/kubernetes-engine/docs/concepts/node-pool-upgrade-strategies) — Reading goal: learn how surge upgrades drain nodes and the one-hour PDB limit.
- Official: [About high availability in Cloud SQL for PostgreSQL](https://cloud.google.com/sql/docs/postgres/high-availability) — Reading goal: understand the standby, synchronous replication and failover behaviour.
- Official: [About the Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy) — Reading goal: learn how the proxy secures and authorises connections.
- Official: [About GKE cluster autoscaling](https://cloud.google.com/kubernetes-engine/docs/concepts/cluster-autoscaler) — Reading goal: see why requests drive scaling decisions.
- Study: [Specifying a Disruption Budget for your Application](https://kubernetes.io/docs/tasks/run-application/configure-pdb/) — Reading goal: write PDBs with `minAvailable` and `maxUnavailable`.

**Related:** [F-050 Google Cloud Well-Architected review of a Cloud Run service](../01-foundations/F-050-google-cloud-well-architected-review-cloud-run.md) · [P-048 GKE Workload Identity Federation](P-048-google-cloud-gke-workload-identity-to-gcs.md) · [P-046 Azure Well-Architected review of an AKS API](P-046-azure-well-architected-review-aks-api.md)
