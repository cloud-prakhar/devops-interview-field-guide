# P-047 · Pub/Sub, Dataflow and BigQuery: designing for late data

> “Point-of-sale terminals in shops publish sales events to Pub/Sub. A Dataflow job aggregates revenue per store into 5-minute windows and writes them to BigQuery for a live dashboard. Finance says the dashboard totals never match the end-of-day report: they're always a little low. Terminals sometimes lose connectivity and send their backlog later. Design the pipeline so it handles late data properly.”

**ID:** P-047 · **Band:** Practitioner · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** DevOps, Cloud Platform · **Domains:** Analytics, Reliability, Architecture · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Event time versus processing time:** windows should use the time the sale happened, carried in the event, not when it reached Dataflow.
- **Watermarks define "late":** once the watermark passes the end of a window, data for that window is late. **Beam's default doesn't allow late data**, so it's dropped silently. That's why totals are low.
- **Allowed lateness plus late triggers:** keep windows open for a defined period and emit updated results (late panes). Choose accumulating or discarding panes, and make the BigQuery write handle updates.
- **A bound and a backstop:** decide how late is too late, send anything later to a side output or dead-letter path, and reconcile from a raw archive with a batch job.
- **Delivery semantics:** Pub/Sub delivers at least once; Dataflow streaming uses exactly-once processing by default. The design must not double count when results are updated.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Totals that are always slightly low, with terminals that send backlogs, sounds like late data being dropped.

Dataflow decides when a window is complete using the watermark, its estimate of how far event time has progressed. When the watermark passes the end of a window, anything that arrives for that window is late, and with Beam's default windowing configuration late data isn't allowed, so it's discarded. A terminal that reconnects after ten minutes sends sales that simply vanish from the 5-minute totals.

So first I'd make sure the windows use event time, the timestamp of the sale, set as the element timestamp from the event, not the publish time.

Then I'd set allowed lateness, say 30 minutes, based on how long terminals are usually offline, and a trigger that fires once at the watermark for the live dashboard, then again for each late element or batch of late elements. In accumulating mode each late pane carries the full, corrected total for the window, so BigQuery needs to treat it as an update: write each pane with the window and a pane index, and have the dashboard read the latest pane per window, or MERGE into a final table.

Anything later than 30 minutes I wouldn't drop silently. It goes to a side output, logged and counted. And as a backstop, a Cloud Storage subscription on the same topic archives the raw events, so a nightly batch job can recompute exact daily totals that finance reconciles against.

Pub/Sub can redeliver messages, but Dataflow's exactly-once processing handles that inside the pipeline. The thing to avoid is double-counting when we write updated panes, which is why panes are upserts, not appends.”

</details>

## How it works and why

**Watermarks and late data (Dataflow).** The watermark indicates when Dataflow expects all data in a window to have arrived. If the watermark has passed the end of a window and new data arrives with a timestamp within that window, the data is **late data**.

**Beam's defaults and the knobs.**
- Beam's default windowing configuration advances the watermark past the end of the window when it estimates all data has arrived, and **does not allow late data**.
- **Allowed lateness** keeps a window's state for a further period after the watermark passes, so late elements can still be included.
- **Triggers** decide when results are emitted. `AfterWatermark(late=AfterCount(1))` emits an on-time pane at the watermark and a late pane for each late element.
- **Accumulation mode:** *accumulating* panes contain everything so far (a corrected total); *discarding* panes contain only the new elements (a delta).

**Delivery.**
- Dataflow batch pipelines always use exactly-once processing. Streaming pipelines use it by default, and can be set to at-least-once.
- Pub/Sub subscriptions retain unacknowledged messages for 7 days by default (10 minutes to 31 days), and can forward undeliverable messages to a dead-letter topic.
- A **Cloud Storage subscription** writes messages from a topic straight to a bucket: an easy raw archive for replay and reconciliation.

The diagram shows the design.

```mermaid
flowchart LR
  POS["POS terminals<br/>(event time in payload)"] -->|"publish"| PS["Pub/Sub topic"]
  PS -->|"streaming subscription"| DF["Dataflow<br/>5-min event-time windows,<br/>allowed lateness 30 min"]
  PS -->|"Cloud Storage subscription"| RAW["Raw archive<br/>in Cloud Storage"]
  DF -->|"on-time + late panes<br/>(upsert by window)"| BQ["BigQuery<br/>store revenue"]
  DF -->|"too late: side output"| DLQ["Late-events table<br/>counted + alerted"]
  RAW -->|"nightly batch recompute"| REC["Reconciled daily totals"]
  BQ --> DASH["Live dashboard"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef proc fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class POS,DASH src
  class PS,DF proc
  class RAW,BQ,REC store
  class DLQ warn
```

## Worked example

**Reproducing the dropped data.** I ran an Apache Beam 2.70.0 pipeline locally on the DirectRunner (no Google Cloud), using `TestStream` to control the watermark exactly:
1. Three on-time sales (amounts 5, 7 and 3) in the window from +0 s to +300 s.
2. The watermark moves to +330 s, past the window's end.
3. A sale with amount 100 and event time +200 s arrives: **130 seconds late**.
4. The watermark moves to +1,200 s.
5. A sale with amount 1,000 and event time +100 s arrives: **1,100 seconds late**.

The windowing used `FixedWindows(300)`, `AfterWatermark(late=AfterCount(1))`, accumulating panes, and summed per key. Real output (timing 1 is ON_TIME, 2 is LATE):

```text
allowed_lateness = 0 (Beam default)
  [lateness 0] window +0s..+300s  sum=   15  timing=1  pane=0
allowed_lateness = 600 s
  [lateness 600] window +0s..+300s  sum=   15  timing=1  pane=0
  [lateness 600] window +0s..+300s  sum=  115  timing=2  pane=1
```

What it shows:
- **Default lateness (0):** the window reports 15 and the 130-second-late sale of 100 is gone, with no error. That's finance's "slightly low".
- **Allowed lateness 600 s:** a second, LATE pane corrects the total to 115. Because panes accumulate, 115 is the full corrected total, not a delta, so the writer must *replace* the earlier value for that window.
- **The 1,100-second-late sale** is dropped in both runs: it's beyond any lateness we allowed. The design must catch those in a side output and the nightly reconciliation, not pretend they don't exist.

**Choosing the lateness bound** (illustrative): if terminal logs show 99% of offline periods end within 25 minutes, 30 minutes of allowed lateness catches nearly all late sales in streaming. The cost is state held for 30 extra minutes per window. The rest is handled by reconciliation.

**Writing panes to BigQuery** (one approach):
- Each output row includes `store_id`, `window_start`, `pane_index`, `revenue` and `is_final`.
- The dashboard view picks the row with the highest `pane_index` per `store_id` and `window_start`.
- A scheduled `MERGE` compacts to one row per window for long-term storage.

## What changes if…

**Follow-up:** “Product now wants the dashboard to show revenue within 10 seconds of a sale, not at the end of each 5-minute window. What changes?”

<details>
<summary>Answer</summary>

- **Add early firings:** `AfterWatermark(early=AfterProcessingTime(10), late=AfterCount(1))` emits speculative panes every 10 seconds of processing time before the watermark, then the on-time pane, then late panes.
- **Expect more writes and more updates:** each window produces many panes. Accumulating mode still makes each pane a complete running total, so the "latest pane wins" rule keeps working.
- **Label the numbers:** early panes are provisional by definition. Show them as "live, may change" and keep finance on the reconciled table.
- **Watch the cost:** more frequent output means more BigQuery writes and more Dataflow work; measure before and after.

**Common mistake:** switching windows to processing time to make the dashboard "fast and simple". The totals then describe when events reached Dataflow, not when sales happened, and a terminal's backlog lands in the wrong window.

</details>

## Practice and references

**Exercise:** Using discarding panes instead of accumulating panes, what would the two panes in the worked example contain with allowed lateness 600 s, and how would the BigQuery writer need to change?

<details>
<summary>Answer key</summary>

- **Panes:** the on-time pane would be 15, and the late pane would be **100** (only the new element), not 115.
- **Writer:** treat panes as increments: append them and `SUM` per window when reading, rather than taking the latest pane. That's fine for sums and counts, but wrong for non-additive results (like a distinct count or a median), where accumulating panes and "latest wins" are safer.
- **Duplicates:** whichever mode you choose, make writes idempotent (for example, key rows by window and pane index), so a retried write doesn't double count.

</details>

**References**

- Official: [Streaming pipelines (Dataflow)](https://cloud.google.com/dataflow/docs/concepts/streaming-pipelines) — Reading goal: learn windows, watermarks, late data and triggers in Dataflow.
- Official: [Exactly-once in Dataflow](https://cloud.google.com/dataflow/docs/concepts/exactly-once) — Reading goal: understand exactly-once and at-least-once streaming modes.
- Official: [Pub/Sub subscription properties](https://cloud.google.com/pubsub/docs/subscription-properties) — Reading goal: learn message retention defaults and limits.
- Official: [Cloud Storage subscriptions](https://cloud.google.com/pubsub/docs/cloudstorage) — Reading goal: see how to archive a topic's messages to a bucket.
- Study: [Apache Beam programming guide: windowing and triggers](https://beam.apache.org/documentation/programming-guide/) — Reading goal: read the sections on watermarks, allowed lateness and accumulation modes.

**Related:** [S-046 Azure Well-Architected review of an event analytics pipeline](../03-senior/S-046-azure-well-architected-review-event-analytics.md) · [F-049 Loading files from Cloud Storage into a partitioned BigQuery table](../01-foundations/F-049-google-cloud-gcs-to-bigquery-partitioned-load.md)
