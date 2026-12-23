# F-049 · Loading files from Cloud Storage into a partitioned BigQuery table

> “Every night, an export drops a day of order files as Parquet into a Cloud Storage bucket. Analysts query them in BigQuery, mostly for the last few days. Show me how you'd create and load the table so their queries stay fast and cheap.”

**ID:** F-049 · **Band:** Foundations · **Technology:** Google Cloud · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Analytics, Cost · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **Partition by the column people filter on:** here `order_date`, a time-unit column partition by day. BigQuery then **prunes**: it scans only partitions that match the filter.
- **On-demand queries are billed by bytes processed,** so pruning and selecting only needed columns directly lower the bill. `LIMIT` on a non-clustered table doesn't reduce cost.
- **Guardrails:** `--require_partition_filter` so a query without a partition filter fails instead of scanning everything; maximum bytes billed; dry runs to estimate before running.
- **The load itself:** `bq load --source_format=PARQUET` with a wildcard URI, into a table created with `--time_partitioning_field`, plus clustering on a common secondary filter.
- **Limits:** 10,000 partitions per table, so daily partitions are fine for decades; hourly may not be.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Analysts mostly query recent days, so I'd partition the table by day on `order_date`. When a query filters on that column, BigQuery only scans the matching partitions. That matters because on-demand queries are billed by bytes processed.

I'd create the table first, with the schema, `--time_partitioning_field=order_date`, `--time_partitioning_type=DAY`, clustering on `customer_id` because that's the other common filter, and `--require_partition_filter=true`, so a query with no date filter fails rather than reading every day.

The nightly load is then a `bq load` with `--source_format=PARQUET`, pointing at the day's files with a wildcard, for example `gs://<bucket>/orders/dt=2026-11-15/*.parquet`. Parquet carries its own schema, and rows land in partitions by their `order_date`.

For analysts I'd add habits and guardrails: select only the columns you need, because BigQuery is columnar and bills the columns it reads; use dry runs or the console's estimate before big queries; and set maximum bytes billed on scheduled queries. `SELECT * ... LIMIT 10` on a non-clustered table still reads everything; table preview is free.

Finally, daily partitions give 10,000 partitions per table, which is plenty. I'd also set a partition expiration if the business only needs, say, two years of detail.”

</details>

## How it works and why

**Partitioning types.** BigQuery can partition by:
- a **time-unit column** (`DATE`, `TIMESTAMP` or `DATETIME`), with hourly, daily, monthly or yearly granularity;
- **ingestion time** (a `_PARTITIONTIME` pseudocolumn based on when rows were loaded);
- an **integer range**.

Rows whose time-unit column is `NULL` go to a `__NULL__` partition; out-of-range values go to `__UNPARTITIONED__`.

**Pruning.** If a query filters on the partitioning column, BigQuery scans only the matching partitions and skips the rest. With **Require partition filter** on, queries without a usable filter fail with: `Cannot query over table 'project_id.dataset.table' without a filter that can be used for partition elimination`.

**Cost.**
- On-demand pricing charges for the number of bytes processed by each query; the first 1 TiB per month is free.
- The cost best-practices guide says: don't query to explore data (use table preview), `LIMIT` won't reduce cost on non-clustered tables, and use maximum bytes billed to cap a query.
- Dry runs estimate bytes before running (except on tables with row-level security, where they return 0).

**Limits.** A partitioned table has a system limit of 10,000 partitions.

The diagram shows the flow.

```mermaid
flowchart LR
  EXP["Nightly export"] -->|"Parquet files<br/>dt=2026-11-15/"| GCS["Cloud Storage bucket"]
  GCS -->|"bq load<br/>--source_format=PARQUET"| BQ["BigQuery table<br/>partitioned by order_date,<br/>clustered by customer_id"]
  AN["Analyst query<br/>WHERE order_date = ..."] -->|"prunes to 1 partition"| BQ
  BAD["Query without<br/>date filter"] -->|"rejected:<br/>require_partition_filter"| BQ
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef good fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class EXP src
  class GCS,BQ store
  class AN good
  class BAD bad
```

## Worked example

**Create the table and load a day** (syntax from the `bq` reference; not run, because it needs a Google Cloud project):

```bash
bq mk --table \
  --time_partitioning_field=order_date \
  --time_partitioning_type=DAY \
  --require_partition_filter=true \
  --clustering_fields=customer_id \
  analytics.orders \
  order_date:DATE,order_id:INT64,customer_id:INT64,amount:NUMERIC,notes:STRING

bq load --source_format=PARQUET \
  analytics.orders \
  "gs://<your-bucket>/orders/dt=2026-11-15/*.parquet"

# Estimate before running
bq query --use_legacy_sql=false --dry_run \
  'SELECT order_id, amount FROM analytics.orders WHERE order_date = "2026-11-15"'
```

**Seeing pruning locally.** BigQuery doesn't run offline, but the same idea, skipping data that can't match the filter, can be shown with DuckDB 1.4.3 reading hive-partitioned Parquet files. This is an analogy, not BigQuery: DuckDB reads files, while BigQuery bills logical bytes of the columns it scans. I wrote 3 million synthetic orders over 30 days, partitioned by `order_date` (30 files, 27.2 MB), then ran three queries with `EXPLAIN ANALYZE`. Real output:

```text
files: 30  total MB: 27.2
['order_date=2026-11-01', 'order_date=2026-11-02'] ...
no filter, all columns   files read:  30   rows: 3000000
one day, all columns     files read:   1   rows: 100000
one day, two columns     files read:   1   rows: 100000
```

A filter on the partition column cut the scan from 30 partitions to 1. In BigQuery, the third query would also process fewer bytes than the second, because only two columns are read; here the long `notes` column is most of the data.

**What that means in money** (hypothetical on-demand rate of USD 6.25 per TiB, for a full-size table):
- Two years of daily partitions at 5 GiB per day is about 3.6 TiB.
- A query over everything: about 3.6 TiB × 6.25 ≈ **USD 22.50**.
- The same query for one day: 5 GiB ≈ 0.005 TiB × 6.25 ≈ **USD 0.03**, less if only some columns are selected.

## What changes if…

**Follow-up:** “The export sometimes re-sends a day after fixing errors, and the nightly load appends duplicates. How do you make the load safe to re-run?”

<details>
<summary>Answer</summary>

- **Replace the whole partition** instead of appending. Load into the partition decorator with `--replace`, which overwrites only that partition, for example `bq load --replace --source_format=PARQUET 'analytics.orders$20261115' "gs://<your-bucket>/orders/dt=2026-11-15/*.parquet"`. A re-run then replaces that day only.
- **Or load to a staging table and `MERGE`** into the main table on `order_id`, which handles partial corrections and late rows.
- **Check after loading:** compare row counts per day with the export's manifest, and alert on mismatches.
- **Make the job idempotent by design:** the same input should always produce the same partition, however many times it runs.

**Common mistake:** appending every night with `bq load` (the default is to append) and then de-duplicating in every query. The duplicates cost bytes and confuse every analyst who forgets.

</details>

## Practice and references

**Exercise:** An analyst's dashboard query is `SELECT * FROM analytics.orders WHERE DATE(created_at) >= '2026-11-01' LIMIT 100`, where `created_at` is a `TIMESTAMP` column that isn't the partitioning column. List what makes it expensive and rewrite it.

<details>
<summary>Answer key</summary>

- **Expensive because:** it filters on `created_at`, not `order_date`, so no partitions are pruned (and with `require_partition_filter` it would fail); `SELECT *` reads every column; `LIMIT 100` doesn't reduce bytes on a non-clustered scan.
- **Rewrite:** `SELECT order_id, customer_id, amount FROM analytics.orders WHERE order_date >= '2026-11-01'` (plus the `created_at` condition if it's still needed).
- **Check:** dry-run both and compare the estimated bytes.

</details>

**References**

- Official: [Introduction to partitioned tables](https://cloud.google.com/bigquery/docs/partitioned-tables) — Reading goal: learn the partitioning types, pruning and the 10,000-partition limit.
- Official: [Query partitioned tables](https://cloud.google.com/bigquery/docs/querying-partitioned-tables) — Reading goal: learn which filters prune and the require-partition-filter error.
- Official: [Loading Parquet data from Cloud Storage](https://cloud.google.com/bigquery/docs/loading-data-cloud-storage-parquet) — Reading goal: see the `bq load` options, wildcards and partitioning flags.
- Official: [bq command-line tool reference](https://cloud.google.com/bigquery/docs/reference/bq-cli-reference) — Reading goal: find `--time_partitioning_field`, `--require_partition_filter`, `--clustering_fields` and `--dry_run`.
- Official: [Control costs in BigQuery](https://cloud.google.com/bigquery/docs/best-practices-costs) — Reading goal: learn the guidance on previews, `LIMIT` and maximum bytes billed.
- Official: [Load data into partitioned tables](https://cloud.google.com/bigquery/docs/load-data-partitioned-tables) — Reading goal: learn how to append to or overwrite a single partition with a decorator and `--replace`.
- Study: [BigQuery pricing](https://cloud.google.com/bigquery/pricing) — Reading goal: understand on-demand (bytes processed) and capacity (slot) pricing.

**Related:** [F-007 S3 lifecycle for log archives](F-007-s3-lifecycle-for-log-archives.md)
