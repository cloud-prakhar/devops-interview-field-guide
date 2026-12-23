# P-049 · BigQuery costs: partition, cluster or rewrite the dashboard?

> “Our BigQuery bill on one project jumped to over forty thousand dollars a month. Almost all of it is a dashboard querying one big events table. What are your options, what would you do first, and how would you know it worked?”

**ID:** P-049 · **Band:** Practitioner · **Technology:** Google Cloud · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Analytics, Performance · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **How on-demand billing works:** you pay for the **bytes processed** in the columns you read (USD 6.25 per TiB at verification, first 1 TiB a month free). Rows returned don't matter, and on a table without clustering `LIMIT` doesn't reduce the bill.
- **Find the cause first:** which queries and users scan the most bytes, using job history (`INFORMATION_SCHEMA.JOBS`).
- **Options in order of effort:**
  - partition by date and make queries filter on it, so whole days are skipped;
  - cluster on the column dashboards filter by, so blocks are skipped;
  - select only the needed columns;
  - pre-aggregate for the dashboard;
  - consider capacity pricing only when the workload is steady.
- **Guardrails:** `require_partition_filter`, the maximum bytes billed setting and custom quotas.
- **Measure** before and after: bytes billed per query from job metadata, not the dry-run estimate alone (for clustered tables the estimate is an upper bound).

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“On on-demand pricing, BigQuery bills for the bytes processed in the columns a query reads, so a dashboard that refreshes often against an unpartitioned table pays to scan all of history every time.

First I'd confirm that with data: query `INFORMATION_SCHEMA.JOBS` for the top queries by total bytes billed over the last week, grouped by query text and user. If it's the dashboard, I'd look at what it actually filters on. Usually it's the last few days and maybe a customer.

Then the options, cheapest first:

One, partition the table by event date and make sure every dashboard query has a date filter on that column. If it reads seven days out of two years, the scan drops by about a hundredfold. I'd set `require_partition_filter` so nobody accidentally scans everything.

Two, cluster on the column the dashboard filters by next, such as `customer_id`, so BigQuery can skip blocks inside each partition.

Three, stop `SELECT *`, and if the dashboard only needs daily totals, point it at a small aggregated table or a materialized view.

Capacity pricing with editions is a separate decision. I'd look at it only after fixing the scanning, because otherwise I'd be paying for slots to read data I don't need.

Partitioning also helps storage: each partition goes to the cheaper long-term rate after 90 days without changes. An unpartitioned table that receives daily appends never does.

Finally, guardrails: a maximum bytes billed setting on the dashboard's service account queries, and a custom per-user quota, so a regression shows up as a failed query, not a surprise bill. I'd measure success by bytes billed per query before and after, from the jobs view.”

</details>

## How it works and why

**Billing.**
- On-demand pricing charges per TiB processed: the total data in the **columns** selected, across the partitions and blocks actually scanned. There's a 10 MB minimum per table referenced and per query.
- Capacity pricing (BigQuery editions) charges for slots (virtual CPUs) over time instead, with autoscaling or discounted commitments. It suits steady, heavy workloads.

**Partitioning.**
- Splits a table into segments, usually by a date or timestamp column. A query filtering on the partitioning column reads only the matching partitions (**partition pruning**).
- Limit: 10,000 partitions per table, so daily partitions cover about 27 years.
- `require_partition_filter = true` rejects queries without a usable partition filter.
- Each partition is treated separately for long-term storage: one not modified for 90 consecutive days is billed at the long-term rate, about 50% lower.

**Clustering.**
- Sorts data within the table (or within each partition) by up to four columns, and organizes it into blocks. Filters on those columns let BigQuery skip blocks (**block pruning**).
- Column order matters: a filter that doesn't include the first clustering column isn't optimized.
- BigQuery reclusters automatically in the background as new data arrives; the docs note this has no effect on query capacity.
- For clustered tables, the bytes estimate before running is an **upper bound**, so the bill can be lower than the dry run said.

**Guardrails.**
- **Maximum bytes billed:** BigQuery estimates bytes before running; if the estimate exceeds the limit, the query fails without a charge. For clustered tables the upper-bound estimate can make a query fail that would have been under the limit.
- **Custom quotas** limit query bytes per day per project or per user.

The diagram shows how pruning narrows the scan.

```mermaid
flowchart LR
  Q["Dashboard query<br/>WHERE event_date >= 7 days ago<br/>AND customer_id = 42"] -->|"partition filter"| P["Partitions read:<br/>7 of 730 days"]
  P -->|"cluster filter"| B["Blocks read:<br/>only those that can hold<br/>customer_id 42"]
  B -->|"column selection"| C["Columns read:<br/>4 of 16"]
  C -->|"bytes processed"| BILL["On-demand bill:<br/>bytes × price per TiB"]
  ALL["No partitioning:<br/>every day, every block"] -.->|"same query"| BILL
  classDef q fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef prune fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef cost fill:#fef3c7,stroke:#b45309,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class Q q
  class P,B,C prune
  class BILL cost
  class ALL bad
```

## Worked example

### Worked cost exercise

**Assumptions (hypothetical, except the list prices):**
- One events table, 25 GiB a day for 2 years (730 days): about 17.8 TiB.
- The dashboard reads 4 of 16 similar-width columns (25% of the bytes) and refreshes 50 times a day: 1,500 queries a month.
- Each refresh needs the last 7 days. Most views are per customer.
- Prices: on-demand USD 6.25 per TiB with the first 1 TiB a month free. Storage uses logical-storage list prices in `us-central1` at verification: active USD 0.000031507 and long-term USD 0.000021918 per GiB-hour, about 730 hours a month. Check the pricing page for your region and date.

**Step 1: find the cause.** A query to list the top spenders (not run here; it needs a real project):

```sql
SELECT user_email, LEFT(query, 80) AS query_start,
       COUNT(*) AS runs,
       SUM(total_bytes_billed) / POW(1024, 4) AS tib_billed
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE creation_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
  AND job_type = 'QUERY'
GROUP BY 1, 2
ORDER BY tib_billed DESC
LIMIT 10;
```

**Step 2: model the options.** A small Python model of the assumptions above. Real output; the clustering saving is an assumption, because it depends on how the data is spread:

```text
table size: 17.8 TiB | queries per month: 1500
A  no partitioning (full table)                                per query   4562.50 GiB | month   6683.3 TiB | $ 41,764.69
B  partitioned by day, 7-day filter                            per query     43.75 GiB | month     64.1 TiB | $    394.29
C  B + clustered on customer_id (assume 10% of blocks read)    per query      4.38 GiB | month      6.4 TiB | $     33.80
storage: active 2250 GiB $51.75 + long-term 16000 GiB $256.00 per month
unpartitioned all-active: $419.75
```

**Reading the result.**

| Option | Query cost a month | Effort | Risk |
| --- | --- | --- | --- |
| A: today | about USD 41,765 | none | the bill |
| B: partition by day + filter | about USD 394 | rebuild the table once; add a date filter to the dashboard | queries without the filter: block them with `require_partition_filter` |
| C: B + cluster on `customer_id` | about USD 34 (if 10% of blocks) | the same rebuild, with one more option | the saving depends on the data; measure it |

- **Partitioning is the decision.** It removes about 99% of the cost because the dashboard reads 7 of 730 days.
- **Clustering is nearly free to add** at the same rebuild, but its saving has to be measured, not promised.
- **Storage changes too:**
  - an unpartitioned table appended to every day is entirely active storage: about USD 420 a month;
  - partitioned, older days drop to long-term: about USD 308 a month.

**Step 3: rebuild** (not run here; table names are placeholders):

```sql
CREATE TABLE analytics.events_p
PARTITION BY event_date
CLUSTER BY customer_id
OPTIONS (require_partition_filter = TRUE)
AS SELECT * FROM analytics.events;
```

Then switch the writers and the dashboard to the new table, and keep the old one until the numbers check out. The one-time copy itself scans the full table once, about 17.8 TiB, or roughly USD 111.

**Step 4: verify.** Compare `total_bytes_billed` per dashboard query in `INFORMATION_SCHEMA.JOBS` for a week before and after. Set a maximum bytes billed on the dashboard's queries a little above the new normal.

## What changes if…

**Follow-up:** “Finance asks: shouldn't we just switch to capacity pricing instead? Then it's a fixed price.”

<details>
<summary>Answer</summary>

Fix the scanning first, then decide:
- **Slots still do the work of scanning.** An unpruned query reading 4.5 TiB needs a lot of slot time. You'd pay for capacity to read data you don't need, and the dashboard would still be slow.
- **After partitioning** the on-demand bill in this example is a few hundred dollars. Capacity pricing makes sense when there are many steady workloads together, not one dashboard.
- **When it does make sense,** compare a month of real slot usage (from the jobs view) against the editions prices, with autoscaling or commitments. That is a separate decision for the platform owner.

**Common mistake:** treating the pricing model as the fix. The model only changes *how* you pay; pruning changes *how much work* there is.

</details>

## Practice and references

**Exercise:** After the rebuild, one analyst's notebook query fails with an error that a filter over the partitioning column is required, and another query's dry run says 900 GB but the job billed 120 GB. Explain both.

<details>
<summary>Answer key</summary>

- **The failure** is `require_partition_filter` doing its job: the notebook query has no usable filter on `event_date`. Add one, such as `WHERE event_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)`. Don't remove the option.
- **The difference** is block pruning on the clustered table. The estimate before running is an upper bound, because the blocks to skip are only known while running. The bill uses what was actually read.
- **Watch out:** a maximum bytes billed limit is checked against that upper bound, so set it with room, or queries that would be cheap can still fail.

</details>

**References**

- Official: [BigQuery pricing](https://cloud.google.com/bigquery/pricing) — Reading goal: on-demand price per TiB, the free tier, the 10 MB minimum and storage rates.
- Official: [Introduction to partitioned tables](https://cloud.google.com/bigquery/docs/partitioned-tables) — Reading goal: partition types, pruning and the partition limit.
- Official: [Introduction to clustered tables](https://cloud.google.com/bigquery/docs/clustered-tables) — Reading goal: block pruning, column order and the four-column limit.
- Official: [Manage partitioned tables](https://cloud.google.com/bigquery/docs/managing-partitioned-tables) — Reading goal: set `require_partition_filter` and partition expiration.
- Study: [Optimize query computation](https://cloud.google.com/bigquery/docs/best-practices-costs) — Reading goal: dry runs, maximum bytes billed and why `LIMIT` doesn't help unclustered tables.

**Related:** [F-049 Loading files from Cloud Storage into a partitioned BigQuery table](../01-foundations/F-049-google-cloud-gcs-to-bigquery-partitioned-load.md) · [P-007 Streaming events to Athena](P-007-streaming-events-to-athena.md) · [P-047 Late data from Pub/Sub through Dataflow to BigQuery](P-047-google-cloud-pubsub-dataflow-bigquery-late-data.md)
