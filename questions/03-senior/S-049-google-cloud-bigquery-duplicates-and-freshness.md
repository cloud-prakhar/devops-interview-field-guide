# S-049 · Duplicate orders and stale dashboards in a streaming BigQuery pipeline

> “Orders flow from the checkout service through Pub/Sub and a Dataflow job into BigQuery. This morning finance saw yesterday's revenue about 4% higher than the payment system says, and the live dashboard was 15 minutes behind for an hour. Nobody changed the code. You're on call. Walk me through it.”

**ID:** S-049 · **Band:** Senior · **Technology:** Google Cloud · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Analytics, Reliability, Databases · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Two symptoms, likely one event:** a restart, redeploy or backlog (stale data) followed by redelivery and retries (duplicates).
- **Delivery guarantees, precisely:**
  - Pub/Sub is **at-least-once** by default;
  - even with exactly-once delivery enabled, **publish-side duplicates** arrive with **different message IDs**;
  - the BigQuery Storage Write API's default stream, and Dataflow's `STORAGE_API_AT_LEAST_ONCE` mode, are at-least-once.
- **So dedupe on a business key** (`order_id`), not on the Pub/Sub message ID.
- **Mitigate first:** give finance a deduplicated view or table quickly and tell them which numbers to trust. Then fix the root cause.
- **Freshness as a measured service level indicator (SLI):** subscription backlog age and `ingest_time − event_time`, with alerts.
- **Prevention:** an idempotent design end to end, plus a daily reconciliation against the system of record.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Two symptoms at the same time usually have one cause, so I'd look for an event around when the dashboard went stale: a Dataflow worker restart, an autoscaling event, a job update, or a publisher outage with retries.

**Mitigate first.** Finance needs a trustworthy number today. I'd check whether duplicates share an `order_id`. If they do, I'd create a view that keeps one row per `order_id` using `QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY ingest_time) = 1`, point the finance report at it, and tell finance which figures were affected and from when. I wouldn't delete rows in the raw table yet; I want the evidence.

**Diagnose.** I'd group the duplicates: how many copies, how many distinct message IDs, and how far apart they arrived.
- Same message ID, minutes apart: a redelivery. The subscriber processed it but didn't acknowledge in time, typically because workers were restarting or overloaded. That's the stale hour too: the backlog grew.
- Different message IDs, seconds apart: the publisher retried a publish it thought had failed. Pub/Sub treats those as separate messages, even with exactly-once delivery enabled.

Then I'd check the pipeline: which write method the BigQuery sink uses. The at-least-once Storage Write API mode is faster but can write duplicates. And I'd check the Pub/Sub oldest unacknowledged message age during the window.

**Fix.**
- Make every consumer idempotent on `order_id`. In BigQuery, either keep raw plus a deduplicated table built with `MERGE`, or dedupe inside the pipeline with a key and a time window.
- If latency allows, use the exactly-once Storage Write API mode for the sink.
- Add a freshness SLO with alerts on backlog age.
- Add a daily reconciliation against the payment system, so a 4% gap is caught by a check, not by finance.”

</details>

## How it works and why

**Where duplicates come from.**

| Source | Signature | Guarantee involved |
| --- | --- | --- |
| Subscriber redelivery | Same message ID; minutes apart (after an ack deadline or restart) | Pub/Sub's default at-least-once delivery |
| Publisher retry | Different message IDs; seconds apart | Publish-side duplicates, even with exactly-once delivery |
| Sink retry | Same row written twice by the pipeline | `STORAGE_API_AT_LEAST_ONCE` or the Write API default stream: at-least-once |

**Pub/Sub exactly-once delivery.**
- Applies to pull subscriptions only (including StreamingPull), within a region, based on Pub/Sub's message ID.
- It prevents redelivery after a successful acknowledgement. It doesn't merge two separate publishes of the same order.

**BigQuery writes.**
- The Storage Write API default stream is at-least-once. Application-created streams with offsets give exactly-once writes.
- In Dataflow, `STORAGE_WRITE_API` helps achieve exactly-once semantics; `STORAGE_API_AT_LEAST_ONCE` has lower latency but allows duplicates.
- The legacy streaming API's `insertId` deduplicates on a best-effort basis for up to one minute only.

**Freshness.**
- Watch `subscription/oldest_unacked_message_age_by_region`. Pub/Sub recommends the regional `_by_region` metrics for alerting.
- In the table, compare `ingest_time` with `event_time`.

The diagram shows where each kind of duplicate enters.

```mermaid
flowchart LR
  PUB["checkout publisher"] -->|"publish; retry on timeout<br/>(new message ID)"| PS["Pub/Sub topic<br/>+ subscription"]
  PS -->|"at-least-once:<br/>redelivery if not acked"| DF["Dataflow job"]
  DF -->|"sink write mode:<br/>at-least-once or exactly-once"| RAW["BigQuery<br/>orders_raw"]
  RAW -->|"QUALIFY / MERGE<br/>on order_id"| CLEAN["orders (one row<br/>per order_id)"]
  CLEAN --> FIN["finance report"]
  PAY["payment system<br/>(system of record)"] -.->|"daily reconciliation"| CLEAN
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef risk fill:#fef3c7,stroke:#b45309,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class PUB,PAY src
  class PS,DF,RAW risk
  class CLEAN,FIN good
```

## Worked example

**A local reproduction** with DuckDB 1.4.3, standing in for BigQuery (the window and `QUALIFY` syntax used here is the same in GoogleSQL). Six rows: one publisher retry (`ord-1002`, two message IDs) and one redelivery after a worker restart (`ord-1003`, same message ID, 12 minutes later). Real output:

```text
== naive revenue
│     6 │        730.00 │
== dedup on message_id only
│     5 │        530.00 │
== dedup on business key order_id
│     4 │        450.00 │
== which keys are duplicated
│ order_id │ copies │ message_ids │  spread  │
│ ord-1002 │      2 │           2 │ 00:00:08 │
│ ord-1003 │      2 │           1 │ 00:12:37 │
== ingestion lag per row (freshness)
│ ord-1003 │ m-03       │ 00:12:40 │
│ ord-1004 │ m-04       │ 00:11:41 │
```

What it shows:
- **Deduplicating on message ID isn't enough:** it removes the redelivery but keeps the publisher retry (530 instead of 450).
- **The duplicate signatures differ:**
  - `ord-1002` has 2 message IDs, 8 seconds apart: a publisher retry;
  - `ord-1003` has 1 message ID, 12 minutes apart: a redelivery.
- **Stale data and duplicates line up:** the redelivered copy and `ord-1004` both arrived about 12 minutes late, which matches the backlog.

**The mitigation view in BigQuery** (not run here; names are placeholders):

```sql
CREATE OR REPLACE VIEW sales.orders_dedup AS
SELECT * FROM sales.orders_raw
WHERE event_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 35 DAY)
QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY ingest_time) = 1;
```

The date filter keeps the scan bounded on a partitioned table.

**Incident timeline (illustrative):**

| Time | Event |
| --- | --- |
| 08:40 | Finance flags the revenue gap |
| 08:55 | Duplicates grouped: 2 signatures found (retries and redeliveries) |
| 09:10 | Finance report pointed at the deduplicated view; finance told which numbers are restated |
| 09:40 | Root cause: yesterday 17:05–18:05 Dataflow workers restarted (backlog grew to 15 minutes); the publisher retried during Pub/Sub latency |
| Next days | Idempotent `MERGE` table, exactly-once sink mode, backlog-age alert, daily reconciliation |

## What changes if…

**Follow-up:** “The team proposes turning on Pub/Sub exactly-once delivery and calling it fixed. Is that enough?”

<details>
<summary>Answer</summary>

No:
- **It stops redelivery after a successful acknowledgement**, for pull subscribers in one region. That helps with the `ord-1003` kind.
- **It doesn't remove publish-side duplicates:** a publisher retry is a new message with a new message ID (the `ord-1002` kind).
- **It doesn't cover the sink:** if the pipeline writes to BigQuery in an at-least-once mode, duplicates can still appear there.
- **It has a cost:** the docs say exactly-once subscriptions have significantly higher publish-to-subscribe latency, and high-throughput clients must use streaming pull.

The durable fix is idempotency on the business key at the last step (a `MERGE` on `order_id`, or deduplication in the pipeline), with exactly-once settings as a way to reduce how often it's needed.

**Common mistake:** assuming one component's “exactly-once” makes the whole pipeline exactly-once. Guarantees don't compose automatically: each hop needs its own answer.

</details>

## Practice and references

**Exercise:** Write the alerting for this pipeline's freshness: which signal, what threshold, and how you'd avoid paging on a quiet night when no orders arrive.

<details>
<summary>Answer key</summary>

- **Primary signal:** `subscription/oldest_unacked_message_age_by_region` on the Dataflow subscription. It measures backlog age directly and doesn't depend on traffic volume.
- **Threshold from the SLO,** for example: page if above 10 minutes for 10 minutes; ticket if above 5 minutes for 30 minutes.
- **Secondary, end-to-end:** `MAX(ingest_time - event_time)` over recent rows. But “no new rows” on a quiet night isn't staleness, so pair it with a check that messages are actually waiting (backlog count above zero), or send a synthetic heartbeat event every minute and alert on the heartbeat's age.
- **Use the regional metrics,** as Pub/Sub recommends, so alerting works during a single-region issue.

</details>

**References**

- Official: [Exactly-once delivery](https://cloud.google.com/pubsub/docs/exactly-once-delivery) — Reading goal: learn its scope and why publish-side duplicates still happen.
- Official: [Subscription overview](https://cloud.google.com/pubsub/docs/subscription-overview) — Reading goal: confirm the default at-least-once delivery.
- Official: [Monitor Pub/Sub in Cloud Monitoring](https://cloud.google.com/pubsub/docs/monitoring) — Reading goal: use the regional backlog metrics.
- Official: [Write from Dataflow to BigQuery](https://cloud.google.com/dataflow/docs/guides/write-to-bigquery) — Reading goal: compare the BigQueryIO write methods and their guarantees.
- Official: [BigQuery Storage Write API](https://cloud.google.com/bigquery/docs/write-api) — Reading goal: compare the default stream with application-created streams and offsets.
- Official: [Query syntax: QUALIFY clause](https://cloud.google.com/bigquery/docs/reference/standard-sql/query-syntax) — Reading goal: filter on window functions to keep one row per key.
- Study: [Streaming data with the legacy API](https://cloud.google.com/bigquery/docs/streaming-data-into-bigquery) — Reading goal: see the one-minute best-effort limit of `insertId`.

**Related:** [P-047 Late data from Pub/Sub through Dataflow to BigQuery](../02-practitioner/P-047-google-cloud-pubsub-dataflow-bigquery-late-data.md) · [P-049 BigQuery costs: partition, cluster or rewrite the dashboard?](../02-practitioner/P-049-google-cloud-bigquery-partition-cluster-cost.md)
