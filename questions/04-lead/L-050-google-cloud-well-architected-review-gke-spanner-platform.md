# L-050 · Google Cloud Well-Architected review of a two-region GKE and Spanner platform

> “Our claims platform must keep data in Germany. It runs on two regional GKE clusters, in Berlin and Frankfurt, behind a global external Application Load Balancer using a multi-cluster Gateway, with Spanner in the dual-region Germany configuration. The board's targets are: recovery time objective (RTO) 15 minutes and no data loss if a region fails. Before the regulator's audit, you're asked to lead a Well-Architected review across the programme. What do you find, and what do you change first?”

**ID:** L-050 · **Band:** Lead · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Well-Architected, Reliability, Security, Databases · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Run it as a programme review:** use the framework's pillars, gather evidence (configuration, runbooks, drill results), produce a **ranked findings register** with owners, and give leadership a short list of decisions.
- **Check targets against documented behaviour:**
  - Spanner dual-region gives **zero recovery point objective (RPO)**;
  - but automatic Google-managed failover **can take up to 45 minutes**, while a manually triggered failover usually completes within a minute;
  - so a 15-minute RTO needs a **monitored, rehearsed manual failover** with clear decision rights.
- **Residency includes traffic termination:**
  - a global external Application Load Balancer terminates TLS **as close as possible to users**, which can be outside Germany;
  - the docs point workloads with jurisdictional requirements to the **regional external Application Load Balancer**.
- **Write latency and placement:** all writes go through the default leader region (Berlin here), so write-heavy services belong near it.
- **Operational maturity:** staggered cluster upgrades, failover drills, Cloud Armor protection, capacity for one region carrying all traffic, and cost of the active-active design.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run the review in three weeks: collect evidence, interview the teams, and present a ranked register with owners. The headline findings here:

**Reliability: the RTO isn't met as designed.** Spanner dual-region does give zero RPO, which meets ‘no data loss’. But the docs say automatic, Google-managed failover can take up to 45 minutes, because Google verifies the region is really disrupted. A manually triggered failover usually completes within a minute. So a 15-minute RTO depends on people: an alert on the dual-region quorum health metric, a runbook, a named role allowed to trigger failover at 3 a.m., and drills. Today there's no runbook, so this is finding number one.

**Security and compliance: termination outside Germany.** The global external Application Load Balancer terminates HTTPS at Google's edge as close as possible to the user. For a user in Paris that's probably not in Germany. If the regulator reads ‘data stays in Germany’ as including decrypted traffic, we need regional external Application Load Balancers in each region, with DNS-based failover between them. That's a legal interpretation first, so I'd get compliance to rule on it before the audit, not after.

**Performance: writes cross regions.** Berlin is the default leader. Frankfurt's pods write across regions on every transaction. I'd route write-heavy services to Berlin and keep read-mostly ones in both, using stale reads where acceptable.

**Reliability, continued: capacity.** If one region fails, the other must carry everything. I'd check each cluster's autoscaling maximum and quotas can take double load, and test it.

**Operational excellence.** Stagger GKE upgrades so both clusters never upgrade together. Quarterly failover drills that include Spanner, the load balancing layer and the people.

**Cost.** Two full-size clusters plus Spanner dual-region is the price of these targets. I'd show the board the cost of each target, so they can decide whether 15 minutes is worth it, or whether 45 minutes would do.

First changes: the Spanner failover runbook and alert, then the compliance ruling on load balancing, then the capacity test.”

</details>

## How it works and why

**Spanner dual-region configurations.**
- **Layout:** six replicas, three in each region (two read-write and one witness per region). `dual-region-germany1` places them in Berlin (`europe-west10`, the default leader) and Frankfurt (`europe-west3`).
- **Writes:** committing needs at least two voting replicas in each region while both are healthy.
- **Promises:** 99.999% availability, and **zero RPO** during a regional outage or network partition.
- **Failover:**
  - the **Dual-region quorum health** timeline metric shows the health of the dual-region and single-region quorums, so you can decide when to fail over manually;
  - a manually triggered failover usually completes within one minute;
  - automatic, Google-managed failover may take up to 45 minutes after the failure is first detected;
  - don't fail over to a single region when there's no actual disruption.
- **Write placement:** place write-heavy compute within or close to the default leader region.

**Load balancing.**
- **Global external Application Load Balancer** (Premium Tier) directs traffic to the closest healthy backend with capacity, and terminates HTTP(S) as close as possible to users.
- **Regional external Application Load Balancer:** the docs describe it as often the preferred option where network configuration and traffic termination must stay in a specific region.
- **Multi-cluster Gateways** manage traffic across GKE clusters in a fleet, with one config cluster, health-based failover and capacity-based balancing.
- **Cloud Armor** applies WAF rules, rate limiting and bot management to backend services behind the load balancers.

The diagram shows the current design and its two key findings.

```mermaid
flowchart TB
  U["Users (EU)"] -->|"HTTPS terminated at<br/>nearest Google edge"| GLB["Global external<br/>Application LB<br/>(finding: termination location)"]
  GLB -->|"multi-cluster Gateway"| BER["GKE regional cluster<br/>Berlin europe-west10"]
  GLB -->|"multi-cluster Gateway"| FRA["GKE regional cluster<br/>Frankfurt europe-west3"]
  BER -->|"writes: local leader"| SP["Spanner dual-region-germany1<br/>leader Berlin, zero RPO"]
  FRA -->|"writes: cross-region<br/>to leader"| SP
  MON["Quorum health alert<br/>+ manual failover runbook"] -.->|"finding: needed for RTO 15 min<br/>(automatic: up to 45 min)"| SP
  classDef edge fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef gke fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef db fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ops fill:#fef3c7,stroke:#b45309,color:#78350f
  class GLB edge
  class BER,FRA gke
  class SP db
  class U,MON ops
```

## Worked example

**RTO arithmetic for a Berlin region failure** (the Spanner figures are from the docs; the human steps are illustrative assumptions):

| Step | Automatic failover only | Alert + manual failover |
| --- | --- | --- |
| Detect | Google's service-wide checks | Quorum-health alert fires: about 3 min |
| Decide | — | On-call follows runbook, confirms with incident lead: about 5 min |
| Spanner failover | **Up to 45 min** after detection | **Usually within 1 min** |
| Traffic | Gateway health checks move traffic to Frankfurt | Same |
| **Total** | **Up to about 45+ min: misses 15** | **About 10 min: meets 15, if rehearsed** |

**Findings register** (ranked; owners are roles):

| # | Pillar | Finding | Action | Owner | Due |
| --- | --- | --- | --- | --- | --- |
| 1 | Reliability | RTO 15 min relies on automatic failover (up to 45 min) | Alert on quorum health; manual failover runbook; named decision role; drill | SRE lead | 4 weeks |
| 2 | Security, privacy and compliance | Global LB terminates TLS outside Germany for non-German users | Compliance ruling; if required, regional external Application LBs per region + DNS failover; Cloud Armor on both | Compliance + platform | Ruling before audit |
| 3 | Reliability | Unproven that one region can carry 100% of traffic | Raise autoscaling limits and quotas; load test at 2× per region | Platform | 6 weeks |
| 4 | Performance | Frankfurt services write across regions to Berlin leader | Route write-heavy services to Berlin; stale reads for read-mostly paths | Service owners | Next quarter |
| 5 | Operational excellence | Both clusters on the same upgrade schedule | Different maintenance windows; upgrade one region first | Platform | 2 weeks |
| 6 | Cost optimization | Active-active cost not visible to the board | Cost per target (RTO 15 vs 45 min) in the decision paper | Lead + finance | Next board |

**Decision paper for the board (summary):**
- “No data loss” is met by design (Spanner dual-region, zero RPO).
- “Back in 15 minutes” is met **only** with actions 1 and 3, and quarterly drills. Otherwise, expect up to about 45 minutes.
- The residency interpretation for traffic termination needs a compliance decision. The engineering options and costs are ready either way.

## What changes if…

**Follow-up:** “During the first drill, the on-call engineer hesitates for 20 minutes before triggering the Spanner failover, worried about making things worse. What do you change?”

<details>
<summary>Answer</summary>

Treat it as a design problem, not a personal failing:
- **Decision rights in writing:** the runbook states that the on-call SRE *may* trigger failover when defined conditions hold (for example, the quorum-health alert shows a single-region quorum loss for more than N minutes, and the cloud status page or region probes confirm a disruption). No call to a director needed.
- **Make the conditions observable:** a dashboard with exactly the signals the runbook names, and a clear “don't fail over if…” section. The docs advise not failing over when there's no regional disruption.
- **Practice until it's boring:** run the drill again within a month, rotating engineers, and time each step.
- **Plan the failback** too, so the engineer knows the action is reversible and how.
- **Blameless review of the drill:** hesitation is data. It shows the runbook wasn't trusted.

**Common mistake:** adding approvals after a slow drill. More approval steps make the RTO longer; clear criteria make it shorter.

</details>

## Practice and references

**Exercise:** Compliance rules that TLS termination must happen in Germany. Sketch the new edge design and list three things that get worse compared with the global load balancer, and how you'd mitigate each.

<details>
<summary>Answer key</summary>

- **Design:** a regional external Application Load Balancer in each of Berlin and Frankfurt, each in front of its own cluster. DNS with health-checked failover (or weighted records) chooses the region. Cloud Armor policies on both.
- **What gets worse, and mitigations:**
  1. **Latency for users far from Germany:** TLS terminates in Germany, not at the nearest edge. Acceptable for an EU-only service; measure it.
  2. **Failover speed:** DNS-based failover depends on health-check intervals and client DNS caching. Use short TTLs, health checks on a real dependency path, and include it in drills.
  3. **Operational duplication:** two load balancers, two certificates, two Cloud Armor policy attachments. Manage all of it in one Terraform module, so both regions stay identical.
- **Also check** that logging and monitoring data from the load balancers is stored in-region, since that may fall under the same ruling.

</details>

**References**

- Official: [Google Cloud Well-Architected Framework](https://cloud.google.com/architecture/framework) — Reading goal: structure the review by pillars.
- Official: [Regional, dual-region and multi-region configurations](https://cloud.google.com/spanner/docs/instance-configurations) — Reading goal: learn the dual-region layout, quorum health metric, failover times and best practices.
- Official: [Application Load Balancer overview](https://cloud.google.com/load-balancing/docs/application-load-balancer) — Reading goal: compare global and regional external load balancers, including jurisdictional compliance.
- Official: [External Application Load Balancer overview](https://cloud.google.com/load-balancing/docs/https) — Reading goal: see where the global load balancer terminates traffic.
- Official: [Multi-cluster Gateways](https://cloud.google.com/kubernetes-engine/docs/concepts/multi-cluster-gateways) — Reading goal: learn fleet-wide traffic management and health-based failover.
- Official: [Google Cloud Armor overview](https://cloud.google.com/armor/docs/cloud-armor-overview) — Reading goal: list the protections to attach to the backends.
- Study: [About regional clusters](https://cloud.google.com/kubernetes-engine/docs/concepts/regional-clusters) — Reading goal: recall what each cluster survives on its own.

**Related:** [S-050 Google Cloud Well-Architected review: Cloud SQL or Spanner](../03-senior/S-050-google-cloud-well-architected-review-global-database.md) · [L-045 Azure Well-Architected review programme for a regulated workload](L-045-azure-well-architected-review-programme-regulated.md) · [L-044 Azure regional outage BCDR decision](L-044-azure-regional-outage-bcdr-decision.md)
