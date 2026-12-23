# L-049 · The finance-close pipeline is late and the CFO is on the call

> “It's 06:15 on the first working day of the month. The overnight finance-close pipeline in BigQuery, which must finish by 07:00 so the CFO's team can start the close, is at step two of four. Last month it finished at 04:36. You're the engineering lead on the incident bridge, and the CFO has just joined. Take me through the next hour, and what happens afterwards.”

**ID:** L-049 · **Band:** Lead · **Technology:** Google Cloud · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Analytics, Reliability, Performance · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Lead the incident, don't debug it alone:** name an incident commander and a communications lead, set an update cadence, and give the CFO a time estimate and options rather than technical detail.
- **Separate “when will it finish” from “why is it late”:**
  - estimate the remaining work from bytes and slot-time of earlier runs, against the slots actually available;
  - then decide whether to add capacity, cut scope or delay the close.
- **Know BigQuery's capacity behaviour:**
  - queries queue when a reservation or project is at its concurrency;
  - inside a reservation, slots are shared **fairly between projects**, so a busy neighbour halves your share;
  - job metadata shows the waiting time (`creation_time` versus `start_time`) and the slot use (`total_slot_ms`).
- **Fast levers with known risks:**
  - raise the reservation's autoscale maximum;
  - pause or move the competing ad-hoc workload;
  - run only the steps finance needs first.
- **Afterwards:**
  - a blameless review with contributing factors (late upstream files, shared capacity, no deadline alerting);
  - a **finish-time SLO** with early-warning alerts;
  - **dedicated capacity** for the close.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“**First five minutes: structure.** I'd confirm an incident commander, which may be me, a scribe and someone who only talks to finance. Updates every 15 minutes. To the CFO I'd say: ‘The close data will be late. In 15 minutes I'll give you a realistic finish time and options.’ No guesses before we have data.

**Next ten minutes: when will it finish?** From job history I'd take how many slot-hours each remaining step used last month, and compare with the slots we're getting right now. If allocations needed 3,600 slot-hours and we're getting 1,000 slots, that's over three and a half hours for that step alone. I'd also check the jobs view for queueing: if `start_time` is well after `creation_time`, jobs are waiting for capacity, not running slowly.

**What's different this month?** Two candidates show up quickly in this kind of incident. The ledger files arrived 90 minutes late. And the finance project shares a reservation with the analytics project, where month-end ad-hoc queries are heavy. BigQuery shares a reservation's slots fairly between projects, so finance is getting about half.

**Options for the CFO, with risks.**
- One: raise the reservation's autoscale maximum now. It costs more for a few hours, but it's the fastest lever, and the risk is low.
- Two: ask the analytics team to pause non-urgent month-end queries, or move them to on-demand, for the next three hours.
- Three: run the steps for the reports the CFO needs first, with the rest after.

I'd recommend one and two together, and give a new finish time, say 08:30, with a confidence level. The CFO decides whether the close team starts at 07:00 on partial data or waits.

**Afterwards: a blameless review.** Contributing factors: no alert when upstream files are late, a shared reservation with no protection for a business-critical deadline, and nobody watching the pipeline's projected finish time. Actions: a dedicated reservation for the close with a baseline sized from its slot-hours, autoscaling for headroom; an SLO of ‘done by 06:00 on close days’, with an alert at 03:00 if the projected finish passes 06:00; an agreement with the upstream team on file arrival times, monitored; and a close-day calendar so other teams know.”

</details>

## How it works and why

**Queueing and fairness in BigQuery.**
- BigQuery dynamically decides how many queries can run concurrently per on-demand project or per reservation. Extra queries wait in a queue (up to 1,000 interactive and 20,000 batch queries per project per region).
- Reservations can set a **maximum concurrency target**, to guarantee each running query some minimum slots.
- **Fair scheduling:** queries from projects with the smallest share of concurrency are dequeued first. During execution, slots are shared fairly **between projects first**, then between jobs within a project. Two busy projects on one reservation each get about half.

**Reservations as isolation.**
- A **dedicated reservation** for a critical workload, with a **baseline** (always allocated) and an **autoscale maximum**, protects it from neighbours.
- `ignore_idle_slots=false` lets a reservation borrow idle slots from others, but idle slots aren't guaranteed.

**What job metadata tells you** (`INFORMATION_SCHEMA.JOBS`):
- `start_time − creation_time` is time spent pending (queued);
- `total_slot_ms` is the work done, which you compare across months;
- `total_bytes_processed` tells you whether the data itself grew.

**Leading the incident.** The technical fix may be one command. The lead's job is decisions with trade-offs, honest time estimates, and protecting the people fixing it from interruptions.

The diagram shows the incident's causes and levers.

```mermaid
flowchart LR
  UP["Upstream ledger files<br/>90 min late"] -->|"late start"| PIPE["Finance-close pipeline<br/>(managed Airflow + BigQuery)"]
  ADHOC["Analytics project:<br/>month-end ad-hoc"] -->|"same reservation:<br/>fair share between projects"| RES["Shared reservation"]
  PIPE --> RES
  RES -->|"about half the slots"| LATE["Projected finish 09:42<br/>deadline 07:00"]
  L1["Lever: raise autoscale max"] -.-> RES
  L2["Lever: pause or move ad-hoc"] -.-> ADHOC
  L3["Lever: CFO's reports first"] -.-> PIPE
  classDef cause fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef sys fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef lever fill:#dcfce7,stroke:#15803d,color:#14532d
  class UP,ADHOC,LATE cause
  class PIPE,RES sys
  class L1,L2,L3 lever
```

## Worked example

**Projecting the finish time.**
- The model's inputs are **hypothetical**: slot-hours per step taken from “last month's job history” (300, 2,400, 3,600 and 900), and the slots available in each scenario.
- Real output of a small Python model:

```text
-- normal month: files at 01:00, finance has 2,000 slots
   01:00 -> 01:09  load ledger files    300 slot-h at 2000 slots
   01:09 -> 02:21  reconcile + FX      2400 slot-h at 2000 slots
   02:21 -> 04:09  allocations         3600 slot-h at 2000 slots
   04:09 -> 04:36  close reports        900 slot-h at 2000 slots
   done Mon 04:36  (deadline Mon 07:00)
-- incident: files at 02:30, reservation shared fairly with ad-hoc project
   02:30 -> 02:48  load ledger files    300 slot-h at 1000 slots
   02:48 -> 05:12  reconcile + FX      2400 slot-h at 1000 slots
   05:12 -> 08:48  allocations         3600 slot-h at 1000 slots
   08:48 -> 09:42  close reports        900 slot-h at 1000 slots
   done Mon 09:42  (deadline Mon 07:00)
-- after fix: files at 02:30, dedicated reservation, baseline 1,500 + autoscale to 2,000
   02:30 -> 02:39  load ledger files    300 slot-h at 2000 slots
   02:39 -> 03:51  reconcile + FX      2400 slot-h at 2000 slots
   03:51 -> 05:39  allocations         3600 slot-h at 2000 slots
   05:39 -> 06:06  close reports        900 slot-h at 2000 slots
   done Mon 06:06  (deadline Mon 07:00)
```

What it shows:
- **Neither cause alone misses the deadline.** The late files alone would finish around 06:06; half the slots alone, starting at 01:00, would finish around 08:12. Together they miss it badly. Reviews that look for “the root cause” miss this.
- **Even after the fix, the margin is under an hour** if files are 90 minutes late. That argues for an upstream arrival agreement and an early alert, not just more slots.

**Finding the queueing** (not run here; project names are placeholders):

```sql
SELECT job_id, creation_time, start_time,
       TIMESTAMP_DIFF(start_time, creation_time, MINUTE) AS queued_min,
       total_slot_ms / (1000 * 60 * 60) AS slot_hours
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE project_id = 'finance-close-prod'
  AND creation_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 12 HOUR)
ORDER BY creation_time;
```

**Incident log (illustrative):**

| Time | Action | Owner |
| --- | --- | --- |
| 06:15 | Incident declared; roles assigned; CFO told “estimate in 15 minutes” | Lead |
| 06:28 | Projection: 09:42 as is. Causes: late files, half share of slots | Data engineer |
| 06:32 | CFO chooses: raise autoscale max + pause ad-hoc; close team starts at 08:30 | CFO with lead |
| 06:35 | Autoscale max raised; analytics team pauses scheduled month-end queries | Platform, analytics |
| 08:21 | Pipeline done; finance confirms totals | Data engineer, finance |
| +3 days | Blameless review; actions owned and dated | Lead |

## What changes if…

**Follow-up:** “At the review, the analytics lead says their month-end work is just as important, and asks why finance gets dedicated capacity. How do you handle it?”

<details>
<summary>Answer</summary>

Make it a decision about business priorities, with costs shown, not a fight over slots:
- **Agree the facts:** finance close has a hard deadline with regulatory and reporting consequences. Analytics' month-end work matters, but it can usually tolerate hours of delay. Put both requirements in writing.
- **Design for both:**
  - a dedicated finance reservation sized to its critical path;
  - analytics with its own reservation and autoscaling;
  - idle-slot sharing so neither wastes capacity outside the close window.
- **Show the cost:** the extra baseline for finance in money per month, and who pays (showback). If the cost is too high, the alternative is moving the close deadline or making the upstream files earlier.
- **Get a decision owner:** the CFO and the analytics sponsor agree priorities; engineering implements them.

**Common mistake:** solving a priority conflict silently in configuration. Whoever loses finds out in the next incident.

</details>

## Practice and references

**Exercise:** Define a service level indicator, an SLO and two alerts for this pipeline that would have woken someone at 03:00 instead of discovering the problem at 06:15.

<details>
<summary>Answer key</summary>

- **SLI:** on close days, the time the final step completes.
- **SLO:** done by 06:00 on 12 of 12 close days a year, with error-budget review after any miss.
- **Alert 1, upstream arrival:** if the ledger files haven't landed by 01:30 on a close day, page the data on-call and notify the upstream team.
- **Alert 2, projected finish:** every 15 minutes, compute the projected finish from remaining slot-hours (last month's figures) divided by current slot use. Page if it passes 06:00. This catches both late starts and slow progress.
- **Make sure the alerts are tested:** run the projection against last month's data to confirm it would have fired.

</details>

**References**

- Official: [Use query queues](https://cloud.google.com/bigquery/docs/query-queues) — Reading goal: understand dynamic concurrency, queue limits and fair scheduling between projects.
- Official: [Understand reservations](https://cloud.google.com/bigquery/docs/reservations-workload-management) — Reading goal: plan dedicated reservations and assignments.
- Official: [Manage workload reservations](https://cloud.google.com/bigquery/docs/reservations-tasks) — Reading goal: change baseline and autoscale maximum, and idle-slot settings.
- Official: [JOBS view](https://cloud.google.com/bigquery/docs/information-schema-jobs) — Reading goal: find queueing time and slot use per job.
- Official: [Introduction to slots autoscaling](https://cloud.google.com/bigquery/docs/slots-autoscaling-intro) — Reading goal: know how quickly autoscaling adds and releases capacity.
- Study: [Managed Airflow overview](https://cloud.google.com/composer/docs/composer-3/composer-overview) — Reading goal: see how pipelines like this are orchestrated.

**Related:** [L-047 BigQuery editions or on-demand](L-047-google-cloud-bigquery-editions-versus-on-demand.md) · [S-049 Duplicate orders and stale dashboards](../03-senior/S-049-google-cloud-bigquery-duplicates-and-freshness.md) · [L-044 Azure regional outage BCDR decision](L-044-azure-regional-outage-bcdr-decision.md)
