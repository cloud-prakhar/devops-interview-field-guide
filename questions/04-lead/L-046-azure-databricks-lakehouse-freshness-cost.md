# L-046 · An Azure Databricks lakehouse: buying freshness without burning money

> “Our Azure Databricks bill has doubled in six months, and at the same time the business complains the orders dashboard is an hour stale. Engineering wants to move everything to streaming. Finance wants to cut the bill by a third. As the platform lead, how do you approach both?”

**ID:** L-046 · **Band:** Lead · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Analytics, Cost, Architecture · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Measure before deciding:** cost per workload from the billing system table (`system.billing.usage`), grouped by SKU and tags; freshness defined per dataset as an objective ("orders visible within 20 minutes"), not "real time".
- **Know where waste usually hides:** all-purpose (interactive) compute running scheduled work or left idle. The Well-Architected guide recommends job compute for scheduled workloads, so compute ends when the job does.
- **Freshness is a cost curve:** hourly batch, frequent micro-batch, or continuous streaming, each with a price. Pay for freshness only where the business value justifies it.
- **Guardrails, not memos:** cluster policies, auto termination, tags for chargeback, budgets and alerts on usage anomalies.
- **Data layout matters for cost too:** sensible partitioning (or liquid clustering), and incremental ingestion with Auto Loader instead of rescanning folders.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“These two requests aren't in conflict until we know where the money goes and what 'fresh enough' means, so I'd get both numbers first.

**Cost.** Databricks has a billing system table, `system.billing.usage`, with the SKU, the usage quantity in DBUs and any custom tags for every usage record. Grouping a month of it by SKU, team tag and job tells us who is spending what. A common big line is interactive, all-purpose compute doing scheduled work or sitting idle. The Well-Architected guide for Databricks says to run scheduled workloads on job compute, which ends when the job finishes.

**Freshness.** I'd ask the dashboard's owners what decision they make with it and how late is too late, then write it down as an objective per dataset, for example 'orders visible within 20 minutes, 99% of the time'. Most datasets won't need streaming; a few will.

Then I'd show the cost curve for the orders table: hourly batch, a 15-minute micro-batch, or continuous streaming, with the staleness and the monthly cost of each. Usually a micro-batch meets a 20-minute objective for much less than continuous streaming.

The savings to pay for it come from guardrails, not one-off clean-ups:
- cluster policies that force auto termination and limit sizes;
- job compute for anything scheduled;
- tags required on every cluster, so chargeback works;
- budget alerts and an anomaly query on the billing table.

On the data side, Auto Loader for incremental ingestion and a sensible table layout reduce the work each run does.

I'd report monthly on both numbers, cost per team and freshness against objective, so neither side has to argue from anecdotes.”

</details>

## How it works and why

**Billing data.**
- Azure Databricks bills in Databricks units (DBUs), units of processing capability per hour based on the VM instance type.
- The billable usage system table is `system.billing.usage`. Each record includes `sku_name` (for example `STANDARD_ALL_PURPOSE_COMPUTE`), `usage_quantity`, `usage_unit` (DBU) and `custom_tags`. Records are typically available within 12 hours.

**What the Azure Databricks service guide recommends (selected).**
- **Cost:** deploy job clusters for scheduled workloads instead of all-purpose clusters to eliminate idle compute costs; use system tables to track usage and detect cost anomalies.
- **Reliability:** consider serverless compute, which shifts infrastructure management to Microsoft; use structured streaming checkpoints, Auto Loader's rescued data and pipeline quality constraints for resilient ingestion.
- **Performance:** avoid over-partitioning (fewer than 10,000 partitions, at least 1 GB each); consider liquid clustering where tables have several partition candidates; Photon and adaptive query execution speed up queries.
- **Security and governance:** Unity Catalog; cluster policies to restrict what users can create.

**Guardrails.**
- **Auto termination:** compute terminates after a configured period of inactivity, between 10 and 43,200 minutes (30 days).
- **Auto Loader** incrementally processes new files as they arrive, instead of re-listing and re-reading everything.

The diagram shows the target design.

```mermaid
flowchart LR
  SRC["Order files<br/>in ADLS"] -->|"Auto Loader,<br/>incremental"| BR["Bronze table"]
  BR -->|"job compute<br/>every 15 min"| SV["Silver / Gold<br/>orders tables"]
  SV -->|"SQL warehouse"| DASH["Orders dashboard<br/>objective: ≤ 20 min"]
  POL["Cluster policies<br/>auto termination, sizes, tags"] -.->|"applied to all compute"| BR
  BILL["system.billing.usage"] -->|"cost per team,<br/>anomaly alerts"| FIN["Monthly report:<br/>cost + freshness"]
  DASH -->|"freshness measured"| FIN
  classDef data fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef comp fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef gov fill:#fef3c7,stroke:#d97706,color:#78350f
  class SRC,BR,SV data
  class DASH,FIN comp
  class POL,BILL gov
```

## Worked example

**Where the money goes.** I generated 30 days of synthetic usage records shaped like `system.billing.usage` (SKU, team tag, purpose tag, DBUs), priced with hypothetical per-DBU rates (all-purpose USD 0.55, jobs USD 0.30, serverless SQL USD 0.70), and grouped them. Real output from the script:

```text
sku            team          purpose                     USD/30d  share
ALL_PURPOSE    analytics     orders-refresh-notebook        2376    52%
ALL_PURPOSE    data-science  exploration                     891    20%
SQL_SERVERLESS finance       dashboards                      840    19%
JOBS           data-eng      orders-ingest-hourly            432    10%
total                                                       4539
```

Half the bill is one notebook on an all-purpose cluster that's left running all day to refresh the orders table. The model counts DBU charges only, at hypothetical rates; check Azure Databricks pricing for the full cost of each compute type.

**The freshness cost curve** for the orders table (same synthetic model, jobs rate; staleness is the worst case of interval plus run time):

```text
Freshness options for the orders table (30 days, JOBS rate):
  hourly batch (today)     worst-case staleness ~ 75 min   USD    432/30d
  every 15 min batch       worst-case staleness ~ 21 min   USD    691/30d
  continuous streaming     worst-case staleness ~  2 min   USD    864/30d
```

**Putting it together:**
- Move the orders refresh off the always-on notebook onto job compute every 15 minutes, with Auto Loader so each run only reads new files. The notebook's USD 2,376 becomes part of the USD 691 orders pipeline, and staleness drops from about 75 minutes to about 21.
- Apply a cluster policy with auto termination (for example 30 minutes) for exploration clusters.
- The model's total falls from USD 4,539 to roughly USD 2,000–2,400 depending on exploration habits: well past the one-third cut, *and* fresher data.
- Streaming would cut staleness to about 2 minutes for about USD 170 more a month than the 15-minute batch. Choose it only if someone can name the decision that needs 2 minutes rather than 20.

**Guardrails so it stays fixed:**
1. Cluster policy: auto termination required, maximum workers capped, `team` and `purpose` tags required.
2. Scheduled jobs must use job compute (reviewed in pull requests for job definitions).
3. Weekly query on `system.billing.usage`: spend by team and SKU, plus all-purpose compute running for more than 12 hours, sent to owners.
4. Freshness metric per gold table (latest event time vs now) on the same monthly report as cost.

## What changes if…

**Follow-up:** “A data science team says the cluster policy's auto termination keeps killing their long interactive sessions and losing work. What do you do?”

<details>
<summary>Answer</summary>

- **Listen first:** find out what the long sessions are doing. Often it's training or batch scoring run interactively, which belongs in a job (on job compute, with checkpoints), not a notebook kept alive.
- **Offer a separate policy** for the cases that are genuinely interactive and long-running, with a longer inactivity timeout, tagged and reported, so the cost is visible and owned.
- **Fix the "losing work" part:** save state to tables or files, use experiment tracking, and checkpoint long jobs, so a terminated cluster doesn't mean lost results.
- **Keep the guardrail default.** Exceptions are fine when they're explicit and charged to the team that asked.

**Common mistake:** removing auto termination "for now" for a whole workspace to stop complaints. Idle all-purpose compute is exactly how the bill doubled.

</details>

## Practice and references

**Exercise:** Write the query, in SQL against `system.billing.usage`, that finds the top 10 tag combinations (`custom_tags['team']`, `custom_tags['purpose']`) by DBUs in the last 30 days, split by `sku_name`, and say how you'd use the result in a monthly review.

<details>
<summary>Answer key</summary>

```sql
SELECT custom_tags['team']    AS team,
       custom_tags['purpose'] AS purpose,
       sku_name,
       SUM(usage_quantity)    AS dbus
FROM system.billing.usage
WHERE usage_date >= date_sub(current_date(), 30)
  AND usage_unit = 'DBU'
GROUP BY ALL
ORDER BY dbus DESC
LIMIT 10;
```

- **Use:** bring the top lines to the review with their owners; check that all-purpose SKUs aren't doing scheduled work; track rows with no tags as a governance gap (the cluster policy should prevent them).
- **Cost in currency:** join to the pricing system table, or use the cost table where available, rather than hard-coding rates.

</details>

**References**

- Official: [Architecture best practices for Azure Databricks](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-databricks) — Reading goal: read the cost, reliability and performance recommendations, including job clusters and partitioning guidance.
- Official: [Billable usage system table reference](https://learn.microsoft.com/en-us/azure/databricks/admin/system-tables/billing) — Reading goal: learn the columns of `system.billing.usage` and record availability.
- Official: [Manage compute](https://learn.microsoft.com/en-us/azure/databricks/compute/clusters-manage) — Reading goal: learn automatic termination and its limits.
- Official: [What is Auto Loader?](https://learn.microsoft.com/en-us/azure/databricks/ingestion/cloud-object-storage/auto-loader/) — Reading goal: understand incremental file ingestion.
- Study: [Azure Databricks concepts](https://learn.microsoft.com/en-us/azure/databricks/getting-started/concepts) — Reading goal: understand DBUs, compute types and workspaces.

**Related:** [L-038 Kubernetes shared cluster cost allocation](L-038-kubernetes-shared-cluster-cost-allocation.md) · [S-046 Azure Well-Architected review of an event analytics pipeline](../03-senior/S-046-azure-well-architected-review-event-analytics.md)
