# L-047 · BigQuery editions or on-demand: choosing the organisation's pricing model

> “BigQuery is now our third-largest cloud cost, around seventy thousand dollars a month on on-demand pricing across forty projects, and it swings a lot at month-end. The CFO wants it predictable and lower. Should we move to capacity pricing with editions and commitments? How would you decide, and what would you commit to?”

**ID:** L-047 · **Band:** Lead · **Technology:** Google Cloud · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Analytics · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **The two models measure different things:**
  - on-demand bills **bytes processed** (per TiB);
  - capacity pricing bills **slot-hours** (slots are virtual CPUs).
- **You compare them with slot usage data,** from `INFORMATION_SCHEMA.JOBS.total_slot_ms`, by hour, not with the bill.
- **Editions and commitments:**
  - Standard, Enterprise and Enterprise Plus, with different prices and features;
  - autoscaling bills in 50-slot steps and keeps a peak for at least 60 seconds;
  - baseline slots are billed whether used or not;
  - 1-year and 3-year commitments discount baseline capacity;
  - Standard edition has no commitments and a 1,600-slot reservation limit.
- **Commit to the floor, not the peak:** size the baseline to steady usage and let autoscaling cover month-end.
- **It doesn't have to be all-or-nothing:** reservations are assigned to organisation, folders or projects, and unassigned projects stay on-demand.
- **Fix waste first** (unpartitioned scans, `SELECT *`), because that changes both models' numbers.
- **Govern it:** owners, a showback per team, and a review before each renewal.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd treat it as a capacity-planning decision with data, not a pricing preference.

**First, measure in the right unit.** On-demand charges for bytes; editions charge for slot-hours. So I'd pull 60–90 days of `total_slot_ms` from the jobs view, by hour and by project, and turn it into a slot-usage profile: the overnight floor, the business-hours level and the month-end peak. In parallel I'd run a quick waste review. The top queries by bytes often include a few unpartitioned scans, and fixing those changes both sides of the comparison.

**Then model the options with real prices.**
- Option one: stay on-demand with guardrails: per-user quotas and maximum bytes billed.
- Option two: an edition with autoscaling only. Pay-as-you-go per slot-hour, billed in 50-slot steps, with each scale-up held for at least a minute, so we pay a bit more than raw usage.
- Option three: a baseline covered by a 1-year or 3-year commitment, plus autoscaling above it.

**The rule for commitments:** commit to the floor you're confident you'll use every hour of the year, not the average and certainly not the peak. Baseline slots are billed whether you use them or not, so an oversized commitment turns into a fixed cost with nothing behind it.

**Edition choice:** Standard is cheapest but has no commitments, a 1,600-slot reservation cap and no advanced workload management. If we need commitments, idle-capacity sharing between reservations or more than 1,600 slots at month-end, that points to Enterprise. Enterprise Plus only if we need what it adds, such as compliance controls through Assured Workloads.

**Rollout:** move the steady, heavy projects (scheduled ELT, BI) into a reservation by assigning their folder. Leave spiky or small projects on-demand. Run it for a month or two, then buy the commitment based on observed usage. The CFO's predictability comes from the baseline being fixed and the autoscale maximum capping the variable part.”

</details>

## How it works and why

**On-demand.**
- USD 6.25 per TiB processed at verification, with the first 1 TiB a month free.
- Up to about 2,000 concurrent slots shared per project, with occasional bursts.
- The bill depends on **bytes**, so partitioning and column selection cut it directly.

**Capacity (editions).**
- You pay for **slots over time**, through **reservations**. A reservation has a **baseline** (always allocated, always billed) and can **autoscale** up to a maximum.
- The autoscaler always scales in **multiples of 50 slots**, can add several steps at once, and keeps a new peak for **at least 60 seconds** before scaling down.
- Pay-as-you-go slots are billed per second with a 1-minute minimum by default (fluid scaling, an opt-in, removes the minimum).
- The reservation's **administration project** is billed for the slots; projects that use them are billed for storage, not slots.
- **Commitments** (1 or 3 years) buy capacity at a discount for Enterprise and Enterprise Plus.
- **Idle slots** (committed but not allocated, or allocated but unused) can be shared between reservations in the editions with advanced workload management. Autoscaled slots are never idle slots.

**Edition differences (summary).**

| Edition | Pay as you go (us-central1, at verification) | 1-year commitment | 3-year commitment | Notes |
| --- | --- | --- | --- | --- |
| Standard | USD 0.04 per slot-hour | — | — | Autoscaling only; max reservation 1,600 slots; no advanced workload management |
| Enterprise | USD 0.06 | USD 0.048 | USD 0.036 | Baseline + autoscaling; idle capacity sharing |
| Enterprise Plus | USD 0.10 | USD 0.08 | USD 0.06 | Adds compliance controls through Assured Workloads |

**Assignments.**
- A reservation is assigned to an organisation, folder or project. A project assignment overrides its folder's, and a folder's overrides the organisation's.
- Projects with no assignment, or assigned to `None`, stay on on-demand pricing.

The diagram shows a mixed model.

```mermaid
flowchart TB
  ORG["Organisation"] --> F1["Folder: data-platform<br/>(ELT, BI)"]
  ORG --> F2["Folder: product teams"]
  ORG --> F3["Folder: sandboxes"]
  F1 -->|"assigned"| RES["Enterprise reservation<br/>baseline 400 (1-yr commit)<br/>+ autoscale to 3,000"]
  F2 -->|"no assignment"| OD["On-demand<br/>bytes × USD per TiB<br/>+ quotas"]
  F3 -->|"assigned to None"| OD
  RES -->|"baseline: fixed monthly cost"| BILL["Predictable floor"]
  RES -->|"autoscale: 50-slot steps,<br/>≥ 60 s per peak"| VAR["Capped variable part"]
  classDef org fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef cap fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef od fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef bill fill:#fef3c7,stroke:#b45309,color:#78350f
  class ORG,F1,F2,F3 org
  class RES cap
  class OD od
  class BILL,VAR bill
```

## Worked example

**Step 1: get the usage profile** (not run here; it needs a real organisation):

```sql
SELECT TIMESTAMP_TRUNC(period_start, HOUR) AS hour,
       SUM(period_slot_ms) / (1000 * 60 * 60) AS avg_slots
FROM `region-us`.INFORMATION_SCHEMA.JOBS_TIMELINE_BY_ORGANIZATION
WHERE period_start > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY hour ORDER BY hour;
```

Each row's slot-milliseconds over one hour, divided by the milliseconds in an hour, gives the average number of slots in use that hour.

**Step 2: model the options.**
- The usage profile is **hypothetical**:
  - weekdays use 1,800 slots during business hours and 400 overnight;
  - weekends use 250;
  - the last 4 days of the month (month-end close) use 3,000 slots by day and 1,200 by night.
- Today's on-demand bytes billed are also hypothetical: 11,500 TiB.
- A 15% overhead models autoscaler rounding and the 60-second retention.
- Prices are Enterprise list prices in us-central1 at verification.

Real output of the script:

```text
used slot-hours: 714,800 | peak 3000 | min 250
option                                       monthly USD
A on-demand (today)                               71,869
B Enterprise, autoscale only (PAYG)               50,496
C baseline 400 slots 1-yr + autoscale             48,048
C baseline 1000 slots 1-yr + autoscale            56,712
C baseline 1000 slots 3-yr + autoscale            48,072
```

**Reading it.**
- **Capacity pricing wins here** because this workload is heavy and steady relative to the bytes it scans. That isn't universal. A workload that scans little but runs complex joins would look different, which is why you model it.
- **The 400-slot baseline is the best option.** It matches the floor the workload never drops below on weekdays. Weekends drop to 250, so even 400 is slightly over the floor.
- **A 1,000-slot 1-year baseline costs *more* than no commitment at all,** because it pays for 1,000 slots through nights and weekends. Only the deeper 3-year discount brings it back to roughly break-even, with three years of lock-in.
- **Predictability:** option C's fixed part is 400 × 720 × 0.048 ≈ USD 13,800 a month. The rest is autoscale, capped by the reservation's maximum, so the worst case is known in advance.

**Decision recorded:**
1. Fix the top 10 queries by bytes first.
2. Create an Enterprise reservation for the data-platform folder: baseline 400, maximum 3,000. Product teams stay on-demand with quotas.
3. After 60 days of observed usage, buy a 1-year commitment for the confirmed floor.
4. Review at each renewal with showback per folder.

## What changes if…

**Follow-up:** “Finance offers to sign a 3-year commitment for 2,000 slots because the discount is the deepest. What do you say?”

<details>
<summary>Answer</summary>

Not on this profile:
- **Baseline slots bill every hour,** used or not. This workload's floor is a few hundred slots, so most of 2,000 committed slots would sit idle at night and on weekends.
- **Idle capacity sharing** helps only if other reservations can use the spare slots. It doesn't make unused capacity free.
- **Three years is long in analytics:** query optimisation, partitioning, new tools or a move of workloads can all shrink demand, and the commitment stays.
- **What I'd offer instead:**
  - commit to the observed floor, adding more each renewal as the floor grows;
  - show finance the model with 400, 1,000 and 2,000 baseline slots, so the trade-off is visible;
  - put a budget alert on the autoscaled part.

**Common mistake:** sizing a commitment to the peak, or to the average, instead of the floor. A discount on capacity you don't use is still a cost.

</details>

## Practice and references

**Exercise:** After moving the data-platform folder to a reservation, an analyst complains their ad-hoc queries in a product-team project are slower. Another team's project, also under the data-platform folder, now shows no BigQuery query charges at all. Explain both.

<details>
<summary>Answer key</summary>

- **The slower analyst:** their project isn't assigned, so it's still on-demand, sharing that project's on-demand slots. The slowdown is probably unrelated to the reservation. Check their query plans and bytes. If the project really needs guaranteed capacity, assign it to a reservation deliberately.
- **No charges in the other project:** it inherits the folder's assignment, so its queries run on the reservation and are billed as slot-hours under the reservation's administration project, not as bytes in the project. That's expected. Showback has to come from the jobs view (slot-milliseconds per project), not from per-project query charges.
- **Lesson:** decide assignments explicitly and publish them, so teams know which model they're on.

</details>

**References**

- Official: [BigQuery pricing](https://cloud.google.com/bigquery/pricing) — Reading goal: compare on-demand and per-edition slot prices, and commitment discounts.
- Official: [Understand BigQuery editions](https://cloud.google.com/bigquery/docs/editions-intro) — Reading goal: compare edition features, reservation limits and commitment plans.
- Official: [Introduction to slots autoscaling](https://cloud.google.com/bigquery/docs/slots-autoscaling-intro) — Reading goal: learn 50-slot steps, the 60-second scale-down window and baseline versus autoscaled slots.
- Official: [Understand reservations](https://cloud.google.com/bigquery/docs/reservations-workload-management) — Reading goal: learn how assignments are inherited and which projects stay on-demand.
- Official: [JOBS view](https://cloud.google.com/bigquery/docs/information-schema-jobs) — Reading goal: use `total_slot_ms` and bytes billed to measure usage.
- Study: [JOBS_TIMELINE view](https://cloud.google.com/bigquery/docs/information-schema-jobs-timeline) — Reading goal: build an hourly slot-usage profile.

**Related:** [P-049 BigQuery costs: partition, cluster or rewrite the dashboard?](../02-practitioner/P-049-google-cloud-bigquery-partition-cluster-cost.md) · [L-004 Savings Plans commitment strategy](L-004-savings-plans-commitment-strategy.md) · [L-046 Azure Databricks lakehouse freshness and cost](L-046-azure-databricks-lakehouse-freshness-cost.md)
