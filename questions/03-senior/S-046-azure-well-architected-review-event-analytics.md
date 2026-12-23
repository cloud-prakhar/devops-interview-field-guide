# S-046 · Azure Well-Architected review of an event analytics pipeline

> “Connected devices send telemetry to Azure Event Hubs. A Stream Analytics job aggregates it into a data lake that dashboards read. Traffic is due to double next quarter, the team has twice lost data during a consumer bug, and nobody knows what happens if a zone fails. Review it with the Azure Well-Architected Framework.”

**ID:** S-046 · **Band:** Senior · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Well-Architected, Analytics, Reliability, Performance · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Capacity maths before opinions:** throughput units (TUs) for ingress and egress, and **partitions**, which on Standard tier can't be changed after the event hub is created.
- **Replay and recovery:** retention (1 day maximum on Basic, 7 on Standard, 90 on Premium and Dedicated), **Event Hubs Capture** to storage for durable replay, consumer groups per consumer, and checkpoint storage that's itself redundant.
- **Correctness of time:** Stream Analytics' late-arrival and out-of-order tolerances decide whether late events are adjusted or dropped. That's a data quality decision, not a default.
- **Redundancy:** availability zones and geo-replication for Event Hubs depend on tier; storage redundancy for the lake and the checkpoints.
- **Security and cost:** Microsoft Entra ID and RBAC instead of shared keys; lifecycle tiers for old data; right-sized tier and auto-inflate.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with numbers, because doubling traffic is the known event.

**Performance and reliability of ingestion.** On the Standard tier one throughput unit gives up to 1 MB/s or 1,000 events/s of ingress, whichever comes first, and 2 MB/s of egress. I'd measure today's peak, double it, and size TUs from that, with auto-inflate as a safety net. The harder constraint is partitions: on Standard you can't change the partition count after creation, and partitions cap how many consumers can read in parallel. If the hub was created with four, doubling traffic may mean creating a new event hub with more partitions, or moving to Premium, where you can increase them.

**Data loss.** The two incidents were a consumer bug, so the fix is replay. Retention on Standard is at most seven days, which may be enough if the bug is caught quickly. More robust is turning on Capture, which writes the raw stream to storage, so you can reprocess from any point. I'd also give each consumer its own consumer group, and make sure the checkpoint storage account is zone-redundant.

**Correctness.** I'd review the Stream Analytics time policies. Late or out-of-order events are either adjusted or dropped depending on settings, and dashboards can be quietly wrong. Late events should be measured and the tolerances agreed with the dashboard's owners.

**Zone failure.** Zone redundancy for Event Hubs is in the Premium and Dedicated tiers, and storage needs ZRS or better. Together with the capacity question, that's a real argument for Premium.

**Security and cost.** Replace shared access keys with Entra identities and RBAC; use lifecycle management to move older lake data to cooler tiers.

Then I'd rank: Capture and consumer groups first (prevents repeat data loss), partition and capacity plan before the traffic doubles, time policy review, then tier and zone decisions with a cost comparison.”

</details>

## How it works and why

**Event Hubs capacity.**
- One Standard **throughput unit**: ingress up to 1 MB/s or 1,000 events/s (whichever comes first); egress up to 2 MB/s or 4,096 events/s. Exceeding it throttles ingress.
- **Auto-inflate** (Standard and Premium) scales TUs up during spikes.
- **Partitions**: set at creation, up to 32 per event hub on Basic and Standard. On tiers other than Premium and Dedicated, you can't change the count afterwards. Microsoft recommends choosing at least as many partitions as peak load needs. Partition count doesn't affect price.

**Replay and recovery.**
- Maximum retention: 1 day (Basic), 7 days (Standard), 90 days (Premium, Dedicated).
- **Capture** writes events to Blob Storage or Data Lake Storage in Apache Avro (Parquet through the no-code editor), giving durable storage for replay.
- **Consumer groups**: up to 20 per event hub on Standard. The guide recommends separate consumer groups with one active receiver each.
- **Checkpoints** live in a storage account; the guide recommends redundancy for it.

**Redundancy.** The Event Hubs guide lists availability zones (zone redundancy in Premium and Dedicated), geo-replication, and partition distribution.

**Stream Analytics time handling.** Two policies are configurable: out-of-order tolerance and late-arrival tolerance. For events outside the tolerance, you choose to **drop** them or **adjust** their time. Early events (more than 5 minutes ahead of arrival time) are always dropped.

The diagram shows the pipeline with the review's changes.

```mermaid
flowchart LR
  DEV["Devices"] -->|"Entra or SAS auth"| EH["Event Hubs<br/>partitions, TUs"]
  EH -->|"Capture: raw Avro"| RAW["Storage: raw zone<br/>(replay source)"]
  EH -->|"consumer group: asa"| ASA["Stream Analytics<br/>late / out-of-order policy"]
  EH -->|"consumer group: alerts"| FN["Alerting consumer"]
  FN -->|"checkpoints"| CK["Checkpoint storage<br/>(ZRS)"]
  ASA -->|"aggregates"| LAKE["Data lake<br/>curated zone"]
  LAKE -->|"read"| BI["Dashboards"]
  RAW -.->|"lifecycle: cool / cold"| ARC["Cheaper tiers"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef bus fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef proc fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  class DEV,BI src
  class EH bus
  class ASA,FN proc
  class RAW,CK,LAKE,ARC store
```

## Worked example

**Sizing for next quarter** (hypothetical workload):
- Today: 30,000 devices, one 1.5 KB event every 10 seconds each → 3,000 events/s and 4.5 MB/s on average; peak is twice the average.
- Next quarter: traffic doubles.

| | Average | Peak |
| --- | --- | --- |
| Today | 3,000 events/s, 4.5 MB/s | 6,000 events/s, 9 MB/s |
| Next quarter | 6,000 events/s, 9 MB/s | 12,000 events/s, 18 MB/s |

TUs are driven by whichever ingress limit you hit first:
- Next quarter's peak needs max(18 MB/s ÷ 1 MB/s, 12,000 ÷ 1,000) = **18 TUs** for ingress, before headroom.
- Today the namespace has 2 TUs with auto-inflate capped at 10, so it already throttles at today's peak (9 TUs needed).
- Egress: two consumers each reading the full stream is 36 MB/s at peak, also 18 TUs at 2 MB/s each, so ingress remains the binding limit.
- Standard allows up to 40 TUs, so it can carry the load, but with **4 partitions** each consumer can read with at most four parallel readers. If Stream Analytics can't keep up with 18 MB/s across four partitions, Standard has no fix short of a new event hub.

**Risk register** (findings come from the scenario):

| # | Pillar | Finding | Fix | Priority |
| --- | --- | --- | --- | --- |
| 1 | Reliability | Data lost twice after consumer bugs | Enable Capture to the raw zone; replay runbook; separate consumer group per consumer | Now |
| 2 | Performance Efficiency | 2 TUs, auto-inflate max 10; peak needs 9 today, 18 next quarter | Raise the auto-inflate maximum; load test at 2× peak | Now |
| 3 | Performance Efficiency | 4 partitions, fixed on Standard | New event hub with more partitions (dual-write cut-over) or Premium | Before the growth |
| 4 | Reliability | Unknown zone-failure behaviour | Premium (zone redundancy) or document accepted risk; ZRS for lake and checkpoints | Decide with cost |
| 5 | Reliability / data quality | Default late-arrival policy; late events silently adjusted or dropped | Measure lateness; agree tolerance and drop-or-adjust with dashboard owners | Next sprint |
| 6 | Security | Devices use one shared access key | Per-device or per-gateway identities; Entra RBAC for consumers | Next quarter |
| 7 | Cost Optimization | Raw data kept in hot tier forever | Lifecycle rules: cool after 30 days, cold or archive after 180 | Low effort |

**The tier decision for items 3 and 4.** Premium allows increasing partitions after creation, zone redundancy and 90-day retention, at a higher price. Compare it against Standard plus a new, larger event hub and Capture. The deciding questions are the zone-failure requirement and whether growth will continue past one more re-partition.

## What changes if…

**Follow-up:** “A device firmware bug sends timestamps three days in the past. What happens in Stream Analytics, and what should you do?”

<details>
<summary>Answer</summary>

- **What happens:** the events fall outside the late-arrival tolerance. Depending on the policy, they're **dropped**, or **adjusted**: their `System.Timestamp` is moved to within tolerance (the event-time field itself isn't changed). Either way, the aggregates for three days ago aren't corrected, and "adjusted" events inflate *today's* windows.
- **Detect:** watch the late input events metric and compare device event time with enqueued time at the edge.
- **Respond:** fix firmware; meanwhile, filter or route bad-timestamp events to a quarantine output, and rebuild the affected days from the Capture data with a batch job.
- **Design lesson:** streaming handles "a bit late"; correcting history belongs to a batch reprocess from the raw zone, which is another reason Capture matters.

**Common mistake:** raising the late-arrival tolerance to days to "keep" the events. Windows then can't close for days, so dashboards stall, and the job holds far more state.

</details>

## Practice and references

**Exercise:** The business adds a fraud model that must read the same stream with under 5 seconds of delay, plus a nightly batch job that rereads the whole previous day. Explain the effect on consumer groups, egress throughput units and retention, and how you'd serve each consumer.

<details>
<summary>Answer key</summary>

- **Fraud model:** its own consumer group; it adds a full copy of egress (another 18 MB/s at peak next quarter, 9 more TUs of egress at 2 MB/s each). Recheck the TU sizing.
- **Nightly batch:** don't reread from Event Hubs; read the previous day from the Capture files in storage. That avoids a large egress spike and doesn't depend on retention.
- **Retention:** keep enough for the fraud consumer to recover from an outage (for example, 1–3 days), not for batch.
- **Consumer groups:** Stream Analytics, alerting and fraud each get one: three of the 20 allowed on Standard.

</details>

**References**

- Official: [Architecture best practices for Azure Event Hubs](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-event-hubs) — Reading goal: read the per-pillar recommendations on partitions, Capture, consumer groups and redundancy.
- Official: [Event Hubs quotas and limits](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-quotas) — Reading goal: compare retention, partitions and consumer groups by tier.
- Official: [Scaling with Event Hubs](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-scalability) — Reading goal: learn throughput unit capacity and the partition-count rules.
- Official: [Event Hubs Capture overview](https://learn.microsoft.com/en-us/azure/event-hubs/event-hubs-capture-overview) — Reading goal: understand Capture formats and destinations.
- Official: [Stream Analytics time handling](https://learn.microsoft.com/en-us/azure/stream-analytics/stream-analytics-time-handling) — Reading goal: learn late-arrival and out-of-order policies and the drop-or-adjust choice.
- Study: [Architecture best practices for Azure Blob Storage](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-blob-storage) — Reading goal: learn redundancy options and lifecycle management for the lake.

**Related:** [P-045 A KQL alert on failed requests](../02-practitioner/P-045-azure-kql-alert-failed-requests.md) · [S-045 Azure SQL zone redundancy versus failover groups](S-045-azure-sql-zone-redundancy-versus-failover-groups.md)
