# L-056 · One view over fourteen clusters: Thanos, Mimir, or neither?

> “We have fourteen Kubernetes clusters in three regions. Each has its own pair of Prometheus servers with 15 days of data. Leadership wants one place to see everything, 13 months of history, and alerts that still work when a region is cut off. Some engineers want Thanos, others Mimir. Design it, choose, and tell me what would change your mind.”

**ID:** L-056 · **Band:** Lead · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** SRE, Cloud Platform · **Domains:** Architecture, Reliability, Performance, Cost · **Also:** Kubernetes · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **Alerts stay local.** The global view may fail without anyone losing a page.
- **You choose by operating model:** query the data where it is, or send it to a central service.
- **You explain deduplication,** and what an incomplete answer looks like to the person reading it.
- **You have capacity numbers,** and know which component needs them.
- **You migrate without replacing what works,** with exit criteria for each phase.
- **You name the conditions that reverse the decision.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd separate three requirements, because they need different solutions. Alerts that work when a region is cut off: they stay in the local Prometheus, next to the workload. A single view and 13 months of history: that needs a layer above, with object storage.

Thanos and Mimir both offer that layer, but the data flows differently. With Thanos sidecars, Prometheus stays as it is. A sidecar uploads finished blocks to object storage, and a central querier asks all clusters when somebody opens a dashboard. With Mimir, each Prometheus *pushes* its samples to a central service, which stores everything and answers queries.

For this situation I'd choose Thanos with sidecars. We already operate Prometheus pairs that work. It's an addition, not a replacement. If the global layer fails, only the global view is gone. And we don't have a team that wants to run a large write path around the clock.

The price: a global query depends on fourteen connections and is as slow as the slowest one. And up to about two hours of data exist only on the local disks, because blocks are uploaded every two hours.

I'd switch to Mimir if we offered metrics as an internal service for many teams with separate limits, if clusters became too small or short-lived for their own Prometheus with disks, or if global queries were our main use.

One thing I'd insist on: people must see when an answer is incomplete. In a test, a cluster simply disappeared from the results without an error. So I'd have an alert on the list of expected clusters.

I'd start with two clusters, then one region, then the rest, with exit criteria for each step.”

</details>

## How it works and why

**Assumptions:** 20 million active series in total, a 30-second interval, a platform team of four, object storage in every region, no legal ban on moving metrics between regions. Check the last point first.

**The size:**

- 20 million / 30 s ≈ **667,000 samples per second**.
- At 2 bytes per sample, that's about 115 GB a day, or **45 TB for 13 months**. Prometheus pairs upload it twice, unless you deduplicate in the store.

**The two models:**

| | Thanos with sidecars | Mimir |
| --- | --- | --- |
| Data flow | Stays local, is queried from the centre | Is pushed to the centre by remote write |
| Recent data | In each Prometheus | In the central service |
| Old data | Object storage | Object storage |
| Prometheus pairs | Deduplicated when queried | Deduplicated on arrival: one replica is the leader |
| Global query | As slow as the slowest cluster | Consistently fast, everything in one place |
| If the centre fails | Global view is gone. Local alerts and data remain | The same for local alerts. Samples wait for a limited time |
| Teams with separate limits | Possible with extra work | Built in, by tenant ID |
| Operating effort | Many small parts in each cluster | One large, stateful service |

Thanos also has a *Receive* component for pushed data. You can mix: sidecars for normal clusters, and Receive for small sites.

**Mimir's architecture is changing.** Since version 3.0, Mimir prefers an architecture with a Kafka-compatible system between writing and reading. So an evaluation must include the operation of that system. According to its capacity guide, ingesters need about 1 core and 2.5 GB for every 300,000 series in memory. For 20 million series with three copies in the classic design, that's about 200 cores and 500 GB, plus the recommended 50% reserve.

**The chosen design.** Green is in each cluster and works on its own. Blue is the global layer. Amber is the outside check. If you remove all the blue boxes, alerts still reach people.

```mermaid
flowchart TB
  subgraph C1["Each of 14 clusters"]
    PA["Prometheus A + sidecar<br/>rules, 7 days locally"]
    PB["Prometheus B + sidecar<br/>zone b"]
  end
  subgraph R["Each of 3 regions"]
    AM["Alertmanager cluster"]
    OBJ[("Object storage<br/>13 months")]
    SG["Store Gateway"]
    CO["Compactor<br/>exactly one per bucket"]
  end
  subgraph GL["Global view, in 2 regions"]
    Q["Thanos Querier<br/>+ Query Frontend"]
    GF["Grafana"]
  end
  PA -->|"local alerts"| AM
  PB -->|"same alerts, deduplicated"| AM
  AM -->|"page"| ON["On-call"]
  PA -->|"blocks every 2 h"| OBJ
  PB -->|"blocks every 2 h"| OBJ
  CO -->|"compacts, downsamples, deletes"| OBJ
  OBJ -->|"old data"| SG
  GF -->|"PromQL"| Q
  Q -->|"last hours, mTLS"| PA
  Q -->|"last hours, mTLS"| PB
  Q -->|"history"| SG
  W["External watchdog"] -->|"heartbeat of each region"| AM
  classDef local fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef glob fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ext fill:#fef3c7,stroke:#d97706,color:#78350f
  class PA,PB,AM local
  class OBJ,SG,CO,Q,GF glob
  class W,ON ext
```

**Three rules that prevent expensive mistakes:**

1. **Unique external labels:** `cluster` and `replica` on each Prometheus. Without them, Thanos can't separate or combine data.
2. **Exactly one Compactor for each bucket.** Two at the same time can damage the data. When sidecars upload, local compaction in Prometheus must be off, with equal minimum and maximum block durations.
3. **Downsampling isn't for saving space.** It creates *additional* data with lower resolution, so that queries over months are fast. Space is saved by retention for each resolution.

**What happens in a failure:**

| Failure | Effect | Reaction |
| --- | --- | --- |
| One Prometheus | Its gap is filled from the other one | None |
| Connection to a region | Region is missing from the global view | Banner and alert. The region works on its own |
| Object storage | No history, uploads wait | Local retention of 7 days gives time |
| Compactor stops | Slowly more blocks, slower queries, no deletion | Alert after 24 hours |
| Global layer | Leadership view is gone | Use each cluster's Grafana |

## Worked example

I tested two important properties with Thanos 0.42.5 and Prometheus 3.17.0: a pair in “eu-1”, a single instance in “us-1”, and one querier.

**1. Configuration:**

```yaml
# prometheus.yml, replica a in cluster eu-1
global:
  external_labels: {cluster: eu-1, replica: a}
```

```bash
prometheus --storage.tsdb.min-block-duration=2h --storage.tsdb.max-block-duration=2h …
thanos sidecar --prometheus.url=http://localhost:9090 --objstore.config-file=bucket.yml …
thanos query --query.replica-label=replica --endpoint=eu-1:10901 --endpoint=us-1:10901 …
```

The lab ran without object storage.

**2. Does the pair really hide a failure?** I stopped replica *a* for about 20 seconds, at a 5-second scrape interval:

| View | Samples | Largest gap |
| --- | ---: | ---: |
| Replica a | 15 | 30 s |
| Replica b | 19 | 5 s |
| Deduplicated | 18 | **15 s** |

The gap became much smaller, but didn't disappear. The algorithm waits a little before it switches to the other replica, so as not to jump back and forth. For dashboards that's irrelevant. For counting exact numbers, it isn't suitable.

**3. What does a missing cluster look like?** I switched off “us-1” and asked for `up`:

| Moment | Result | Warning |
| --- | --- | --- |
| Immediately after the failure | Only eu-1 | “rpc error: Unavailable …” |
| A little later, partial responses *not* allowed | Only eu-1 | **None** |
| The endpoint marked as strict, partial responses not allowed | Error | — |

The middle row is the trap. After a failed health check, the querier removes the endpoint from its list. From then on, the answer counts as complete, although a whole cluster is missing. A dashboard “errors in all clusters” would look *better* than before.

The strict flag I used is deprecated in this version, so I wouldn't build on it. This is independent of the tool:

```yaml
- alert: ClusterMissingFromGlobalView
  expr: |
    absent(up{cluster="eu-1", job="prometheus"})
      or absent(up{cluster="us-1", job="prometheus"})
  for: 10m
```

Generate the list from the cluster inventory, and evaluate the rule against the global view.

**4. Rollout:**

| Phase | Content | Done when |
| --- | --- | --- |
| 0, 2 weeks | External labels, naming standard, inventory | All 14 clusters have unique labels |
| 1, 4 weeks | 2 clusters with sidecars, 1 bucket | Global and local values agree. A restore was tested |
| 2, 6 weeks | One region, network failure rehearsed | Local alerts arrive while the region is cut off |
| 3, 8 weeks | All clusters, 13 months, old dashboards moved | 95% of global queries under 5 s, cost within budget |

**Way back:** switch off the sidecars. Prometheus continues as before. I'd reduce local retention from 15 to 7 days only after phase 3.

**Ownership:** the platform team is responsible for the global layer and its SLO. Product teams own their metrics and rules. The security team approves the network paths between regions.

## What changes if…

**Follow-up:** “The company buys a competitor with 200 small shops. Each has one small server and a poor internet connection. Does your design still fit?”

<details>
<summary>Worked answer</summary>

Not for the shops. With sidecars, the querier would have to reach 200 locations behind poor connections, and every global query would wait for the slowest. Pull from the centre isn't suitable there.

I'd turn the direction around: a small Prometheus in agent mode, or an OpenTelemetry Collector, scrapes locally and *pushes* the samples to a regional receiver. That can be Thanos Receive, which would keep our querier and storage. Or it's the moment for Mimir, if we need separate limits for each shop as well.

Three things I'd check:

- **Buffer:** remote write reads from the local write-ahead log. After an outage of some hours, older samples can be missing. Estimate it from the longest expected outage.
- **Alerts:** an agent doesn't evaluate rules. So the alerts for shops run centrally, and we need an alert for “shop hasn't sent anything for 15 minutes”.
- **Amount:** only the metrics we need. 200 × 500 series are only 100,000.

**Common mistake:** deciding on one tool for everything because it's simpler to explain. The common standard should be the labels, the query language and the dashboards. The way the data travels may differ by location.

</details>

## Practice and references

**Exercise:** A proposal says: “We remove the local Prometheus servers, send everything to a central Mimir in Frankfurt, and evaluate all alerts there. It saves 28 servers.” Write down your three strongest objections, one argument *in favour*, and a counter-proposal that still saves something.

<details>
<summary>Answer key</summary>

**Objections:**

1. **Alerts depend on the connection and on Frankfurt.** If a region is cut off, its alerts fail exactly when they're needed.
2. **One failure affects all fourteen clusters.** The central service needs higher availability than any one of its customers.
3. **It doesn't save 28 servers.** Something must still scrape in each cluster, and the central service needs hundreds of cores. Traffic between regions is added.

**In favour:** fast global queries, clear limits for each team, and one place for upgrades. For many small clusters, that's convincing.

**Counter-proposal:** keep a Prometheus pair locally with the critical rules and 24–48 hours of data, much smaller than today. Send only aggregated or selected series to the centre. That saves disks and memory, and keeps local alerts.

A good answer also asks: what does the central service cost in on-call time?

</details>

**References**

- Official: [Thanos design](https://thanos.io/tip/thanos/design.md/) — Reading goal: follow the path of a block from Prometheus to object storage.
- Official: [Thanos Querier](https://thanos.io/tip/components/query.md/) — Reading goal: understand deduplication and partial responses.
- Official: [Thanos Compactor](https://thanos.io/tip/components/compact.md/) — Reading goal: read why there may be only one, and what downsampling is for.
- Official: [Mimir architecture](https://grafana.com/docs/mimir/latest/get-started/about-grafana-mimir-architecture/) — Reading goal: compare the ingest storage and classic architectures.
- Official: [Mimir: high-availability deduplication](https://grafana.com/docs/mimir/latest/configure/configure-high-availability-deduplication/) — Reading goal: see how one replica is elected, and what happens at a change.
- Official: [Planning Mimir capacity](https://grafana.com/docs/mimir/latest/manage/run-production-environment/planning-capacity/) — Reading goal: calculate the resources for your own number of series.
- Study: [Thanos quick tutorial](https://thanos.io/tip/thanos/quick-tutorial.md/) — Reading goal: repeat the test with two replicas on your laptop.

**Related:** [S-056 monitoring one Kubernetes cluster](../03-senior/S-056-kubernetes-monitoring-prometheus-operator-design.md) · [L-059 the cost of observability](L-059-observability-cost-retention-ingestion.md) · [L-060 strategy across several clouds](L-060-multi-cloud-observability-strategy.md) · [L-034 one cluster or many](L-034-kubernetes-one-cluster-versus-many.md)
