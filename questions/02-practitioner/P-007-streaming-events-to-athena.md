# P-007 · Stream app events to S3 for Athena, with late and duplicate events

> “Our mobile app sends about 5,000 events a second. Product wants to query them in Athena within fifteen minutes. Phones go offline and upload hours later, and retries cause duplicates. Design the pipeline.”

**ID:** P-007 · **Band:** Practitioner · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Analytics, Architecture, Cost · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You trace the path (ingest, buffer, store, catalog, query) and name what each component does, plus where **freshness** is gained or lost.
- You distinguish **event time** from **arrival time**, choose a partition key deliberately, and explain what happens to **late events**.
- You treat delivery as **at-least-once**. You put a unique **event ID** on each event at the source and deduplicate at query or curation time. You also mention file sizes and scan cost.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Phones send batches of events to an ingest API, which writes them to a Kinesis data stream. Amazon Data Firehose reads the stream, converts JSON to Parquet using a schema in the Glue Data Catalog, and writes to S3. Dynamic partitioning puts each event into a folder by its event date and hour. Athena queries the Glue table.

Freshness depends on the Firehose buffer. A few minutes of buffering keeps us well inside fifteen minutes and still produces reasonably large files.

Each event carries an `event_id`, a UUID the app generates once, plus `event_time` from the device and `received_at` from the API. I partition by event time, because analysts ask ‘what happened on Monday’. So a late event lands in Monday's folder whenever it arrives. That means Monday's numbers can change, and I'd tell analysts the data is ‘final after 48 hours’.

Duplicates come from retries on the phone, the API and the stream consumers. Kinesis documents producer and consumer retries as causes. So I'd never trust raw counts. A curated Iceberg table is built from the raw data with `MERGE` on `event_id`, and dashboards query that.

I'd watch stream iterator age, Firehose delivery freshness and the share of late events.”

</details>

## How it works and why

**Workload and assumptions.** 5,000 events/s at ~1 KB = ~5 MB/s ≈ 430 GB/day raw JSON. Parquet with compression typically shrinks this many times over. Freshness target is 15 minutes. Analysts query by event date. Up to ~3% of events arrive more than an hour late, a few after days.

**Components and their jobs:**

| Stage | Component | Job | Freshness or cost lever |
| --- | --- | --- | --- |
| Ingest | API (API Gateway or ALB + service) | Authenticate, validate, add `received_at` | Batch on device to cut requests |
| Buffer | Kinesis Data Streams | Durable ordered buffer, replay | Shard count or on-demand capacity |
| Deliver | Amazon Data Firehose | Batch, convert to Parquet, dynamic partitioning, write to S3 | Buffer size and interval: bigger means cheaper, larger files, later data |
| Store | S3 `raw/` and `curated/` | Durable storage | Lifecycle rules on raw |
| Catalog | AWS Glue Data Catalog | Table schema and partitions | Partition projection avoids partition-discovery jobs |
| Query | Amazon Athena | SQL | Charged by data scanned, so partitions and columnar format matter |

**Event time versus arrival time.**
- *Partition by arrival time* (`received_at`): writes always go to the newest partition. Files are simple and nothing old changes. But “what happened Monday?” must scan several arrival days to catch late events.
- *Partition by event time* (`event_time`): queries by business date prune well. Late events land in *old* partitions, so yesterday's totals can change, and small late files accumulate.

Here, queries are by business date, so partition by event time. Publish a **finality window** (for example, 48 hours) and recompute aggregates for affected days. Guard against bad device clocks: if `event_time` is more than, say, 7 days old or in the future, route the event to a quarantine partition rather than corrupting history.

**Duplicates are normal.** Kinesis's documentation names *producer retries* (a network timeout after a successful write, then a retry) and *consumer retries* as reasons records are delivered more than once. Firehose documents at-least-once delivery for several destination types. The only robust fix is an **idempotency key created at the source**. The app generates `event_id` once per event and reuses it on every retry. Then:
- **Query-time dedup:** `ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY received_at) = 1`. Simple, but every query pays for it.
- **Curated table:** a scheduled job `MERGE`s new raw events into an Apache Iceberg table keyed on `event_id`. Athena supports `MERGE INTO` for Iceberg tables. Dashboards read the clean table.

**Failure paths.** API overload: clients back off and retry, which is why IDs matter. Stream throttling: `WriteProvisionedThroughputExceeded`, so add capacity or use on-demand mode. Firehose transformation errors: records go to an S3 error prefix, so alarm on that prefix growing. Bad schema change from the app: conversion failures, so version the schema and validate at ingest.

**Observability:** Kinesis `GetRecords.IteratorAgeMilliseconds` (consumer lag), Firehose `DeliveryToS3.DataFreshness` (age of the oldest record not yet delivered) and delivery success, the rate of late events, and the duplicate ratio in the curated job.

**Cost drivers:** stream capacity, Firehose ingestion and format conversion, S3 storage and requests (small files mean more requests), Athena bytes scanned, and the curation job. **Alternative:** Firehose can deliver directly into Iceberg tables, which simplifies curation. For complex stateful processing, use Amazon Managed Service for Apache Flink.

Read the diagram left to right. Blue boxes handle ingestion, green boxes store and serve data, and the amber box is the dedup step. The dotted arrow shows late events landing in an older partition.

```mermaid
flowchart LR
  App["Mobile app<br/>event_id, event_time"] -->|"Batched HTTPS, retries reuse event_id"| API["Ingest API<br/>adds received_at"]
  API -->|"PutRecords"| KDS["Kinesis data stream"]
  KDS -->|"Read"| FH["Amazon Data Firehose<br/>Parquet + dynamic partitioning"]
  FH -->|"Buffered writes"| Raw["S3 raw/<br/>dt=event date/hr=hour"]
  FH -.->|"Late event from Monday"| RawOld["S3 raw/ dt=Monday partition"]
  Raw -->|"Scheduled MERGE on event_id"| Cur["Iceberg curated table"]
  RawOld -->|"Same MERGE"| Cur
  Cur -->|"SQL"| Ath["Athena + dashboards"]
  classDef ingest fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef dedup fill:#fef3c7,stroke:#d97706,color:#78350f
  class App,API,KDS,FH ingest
  class Raw,RawOld,Ath store
  class Cur dedup
```

## Worked example

**Firehose S3 prefix with dynamic partitioning** (configuration excerpt). The `partitionKeyFromQuery` keys are extracted from each record with a JQ expression on `event_time`:

```text
Prefix:            raw/events/dt=!{partitionKeyFromQuery:dt}/hr=!{partitionKeyFromQuery:hr}/
ErrorOutputPrefix: raw/errors/!{firehose:error-output-type}/dt=!{timestamp:yyyy-MM-dd}/
JQ metadata query: {dt: .event_time[0:10], hr: .event_time[11:13]}
```

**Query-time dedup in Athena** (works on the raw table immediately):

```sql
WITH ranked AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY received_at) AS rn
  FROM raw_events
  WHERE dt = '2026-12-21'                      -- partition filter: scans only one day
)
SELECT event_name, count(*) AS events
FROM ranked WHERE rn = 1
GROUP BY event_name ORDER BY events DESC;
```

**Curated table with MERGE** (Iceberg, Athena engine version 3). Run it hourly over the last 2 days of raw partitions to absorb late events:

```sql
MERGE INTO curated_events t
USING (
  SELECT * FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY received_at) AS rn
    FROM raw_events WHERE dt >= cast(current_date - interval '2' day AS varchar)
  ) WHERE rn = 1
) s
ON t.event_id = s.event_id
WHEN NOT MATCHED THEN INSERT (event_id, event_name, event_time, received_at, user_id, dt)
  VALUES (s.event_id, s.event_name, s.event_time, s.received_at, s.user_id, s.dt);
```

**Verify:** `SELECT count(*) - count(DISTINCT event_id) FROM raw_events WHERE dt = '2026-12-21'` shows the duplicate count, illustratively around 0.2%. The same check on `curated_events` must return 0. Late share: `count_if(date_diff('hour', from_iso8601_timestamp(event_time), from_iso8601_timestamp(received_at)) > 1) * 1.0 / count(*)`.

**What can go wrong:** an app version that regenerates `event_id` on each retry. Dedup then silently stops working. Alarm on the duplicate ratio dropping to exactly zero, as well as on it rising.

## What changes if…

**Follow-up:** “Finance wants a daily revenue number from these events that never changes after it's published. How does that fit with late events?”

<details>
<summary>Worked answer</summary>

Separate *operational* numbers, which can change, from a *published* figure, which is frozen. Compute the daily revenue figure only after the finality window, for example at 03:00 two days later. Store it in a separate “published” table with the run timestamp and the data cut-off. Late events that arrive afterwards go into a **corrections** table and next month's reconciliation, never silently into the published number. Measure what share of events arrive after the cut-off, so you can show the figure is complete to, say, 99.9%.

**Common mistake:** building finance reports directly on the live raw table. The number shifts every time someone reruns it, and nobody can reproduce last week's figure for an auditor. Freeze, timestamp and reconcile.

</details>

## Practice and references

**Exercise:** At 5,000 events/s, a Firehose buffer that flushes every 5 minutes, and one output file per partition per flush, how many files per day land in S3 if events span only the current hour? What if 3% of events are late and spread across the previous 48 hours?

<details>
<summary>Answer key</summary>

Current hour only: 288 flushes/day × 1 partition ≈ **288 files/day**. With late events, each flush may also write small files into up to 48 older hourly partitions, so up to 288 × 49 ≈ **14,000 files/day**, most of them tiny. That is the small-file problem: more S3 requests and slower Athena queries. Mitigate with compaction (Iceberg `OPTIMIZE`), coarser partitions for late data (daily instead of hourly), or a separate late-events prefix that is compacted nightly.

</details>

**References**

- Official: [Handle duplicate records (Kinesis Data Streams)](https://docs.aws.amazon.com/streams/latest/dev/kinesis-record-processor-duplicates.html) — Reading goal: understand producer and consumer retries and why the application must deduplicate.
- Official: [Partition streaming data in Amazon Data Firehose](https://docs.aws.amazon.com/firehose/latest/dev/dynamic-partitioning.html) — Reading goal: learn how partition keys are extracted and used in the S3 prefix.
- Official: [MERGE INTO (Amazon Athena)](https://docs.aws.amazon.com/athena/latest/ug/merge-into-statement.html) — Reading goal: confirm MERGE is supported only for Iceberg tables, and its syntax.
- Study: [Understand data delivery in Amazon Data Firehose](https://docs.aws.amazon.com/firehose/latest/dev/basic-deliver.html) — Reading goal: read the at-least-once delivery semantics and which destinations can receive duplicates.

**Related:** [F-007 S3 storage classes for logs](../01-foundations/F-007-s3-lifecycle-for-log-archives.md)
