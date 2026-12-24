# L-005 · Design a data freshness SLO for finance that auditors will accept

> “Finance runs month-end close from a ledger dataset fed by our payment events. Twice this year they closed on stale data without knowing it. The CFO wants a promise about how fresh the data is, and the auditors want evidence that we kept it. Design the objective, the measurement and the evidence.”

**ID:** L-005 · **Band:** Lead · **Technology:** AWS · **Style:** Architecture · **Roles:** SRE, Cloud Platform · **Domains:** Analytics, Reliability, Security, Architecture · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You define a **freshness service level indicator (SLI)** that matches what finance experiences, such as the age of the newest complete data, measured from outside the pipeline, not “the job succeeded”.
- You set a **service level objective (SLO)** with the business (threshold, window, when it applies), plus a **correctness** check, because fresh but incomplete data is just as dangerous.
- You alert on **error budget burn**, and you show finance the status in their own tools, such as a banner when data is stale.
- You produce **audit evidence** that can't be altered afterwards: immutable SLO reports, change records and access logs, with an owner and a retention period.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with finance: what decision goes wrong when the data is stale, and how stale is too stale? Say they need ledger data no more than 30 minutes behind payments during business hours, and during the close period that's critical.

The SLI is measured from the consumer side: every minute, a probe queries the ledger table for the newest complete event time and publishes `now minus that` as a CloudWatch metric. A minute is ‘good’ if the age is under 30 minutes. The SLO is 99% of business-hour minutes in a month. Fresh isn't enough, so a second SLI reconciles counts and totals against the payment system every hour.

Alerts use burn rates, so we page when we're consuming the monthly budget fast, and open a ticket for slow burns. For finance, the dashboard shows a banner, ‘data as of 10:42’, and turns red when the age crosses the threshold, so nobody closes on stale data without knowing.

For the auditors, every day a job writes the SLO attainment, the probe results and any incidents to an S3 bucket in the log archive account with Object Lock in compliance mode, so nobody, including us, can alter or delete them during the retention period. Changes to the pipeline go through pull requests and are logged in CloudTrail. At audit time we hand over the monthly reports and the change history, not screenshots.”

</details>

## How it works and why

**Freshness as an SLI.** The Google SRE Workbook lists freshness among SLI types and describes pipeline freshness as the proportion of data updated more recently than a time threshold. The important design choice is **where** you measure it. A job's “success” status says nothing about whether the right data arrived. Measuring the newest complete record **in the table finance actually queries** captures every failure upstream: late sources, stuck jobs and partial loads.

**Defining “complete”.** Events arrive out of order, so “the newest event time” can be misleading if a later partition landed before an earlier one. Use a **watermark**: the pipeline writes, for each run, the time up to which all events are known to be loaded, and the probe reads that watermark from the table itself.

**The SLO.** A period-based SLO counts good periods: a minute is good if freshness ≤ 30 minutes. Over a month of business hours (say 22 days × 10 hours = 13,200 minutes), a 99% objective allows **132 bad minutes**. During close, finance may want a stricter objective; make that a second SLO for the close window rather than tightening everything.

**Measuring it on AWS.** Publish the probe's result as a custom metric with `PutMetricData` (high-resolution metrics are available if you need sub-minute data). CloudWatch's SLO feature can use **any CloudWatch metric or metric expression** as the SLI, calculates attainment and error budget for period-based SLOs, and supports burn-rate alarms.

**Alerting on burn rate.** The SRE Workbook recommends alerting on how fast you consume the error budget. Its suggested starting points are paging when 2% of the budget is consumed in 1 hour (burn rate 14.4) or 5% in 6 hours (burn rate 6), and a ticket for 10% in 3 days (burn rate 1). Those burn-rate numbers assume a 30-day window of 720 hours. For a business-hours SLO of about 220 hours a month, the same “2% in 1 hour” rule is a burn rate of 0.02 × 220 = 4.4, so derive the thresholds from your own window.

**Correctness.** A second SLI compares counts and sums with the source of truth (for example, payment provider settlement totals per hour). Freshness without correctness lets you close quickly on incomplete numbers.

**Evidence that holds up.** S3 Object Lock in **compliance mode** means a protected object version can't be overwritten or deleted by any user, including the account's root user, until its retention date. Governance mode allows users with special permissions to override retention. For audit evidence, compliance mode in a separate log archive account (S-003) is the stronger claim. Keep together:
- the daily SLO report;
- incident records for each budget-consuming event;
- CloudTrail events for changes to the pipeline and probe;
- the pull requests that changed them.

The diagram shows the measurement and evidence paths. Grey is the data pipeline, blue is measurement, green is what finance sees, and purple is the evidence store.

```mermaid
flowchart LR
  PAY["Payment events"] -->|"Stream"| PIPE["Pipeline<br/>writes watermark per run"]
  PIPE -->|"Load"| LED["Ledger table<br/>finance queries here"]
  PROBE["Probe every minute<br/>reads watermark from ledger"] -->|"Query"| LED
  PROBE -->|"PutMetricData: freshness age"| CW["CloudWatch SLO<br/>good minute if age ≤ 30 min"]
  REC["Hourly reconciliation<br/>counts and totals vs source"] -->|"Correctness metric"| CW
  CW -->|"Burn-rate alarms"| ONC["On-call page or ticket"]
  CW -->|"Data as of 10:42 banner"| DASH["Finance dashboard"]
  CW -->|"Daily SLO report"| EVID["Log archive bucket<br/>Object Lock compliance mode"]
  classDef pipe fill:#f1f5f9,stroke:#475569,color:#0f172a
  classDef meas fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef user fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef evid fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class PAY,PIPE,LED pipe
  class PROBE,REC,CW,ONC meas
  class DASH user
  class EVID evid
```

## Worked example

**Probe logic** (Python, illustrative; the query runs against the ledger store finance uses):

```python
import datetime as dt
import boto3

cloudwatch = boto3.client("cloudwatch")

def publish_freshness(read_watermark):
    """read_watermark() returns the newest fully loaded event time (UTC) from the ledger table."""
    watermark = read_watermark()
    age_min = (dt.datetime.now(dt.timezone.utc) - watermark).total_seconds() / 60
    cloudwatch.put_metric_data(
        Namespace="Finance/Ledger",
        MetricData=[{"MetricName": "FreshnessAgeMinutes", "Value": age_min, "Unit": "None"}],
    )
    return age_min
```

If the probe itself fails, publish nothing and alarm on **missing data** (treat it as breaching), so a broken probe can't look like perfect freshness.

**SLO definition** (one page, agreed with finance):

| Item | Value |
| --- | --- |
| SLI 1, freshness | Minutes in business hours where ledger watermark age ≤ 30 min ÷ business-hour minutes |
| SLI 2, correctness | Hours where ledger count and total match settlement within 0.01% ÷ hours |
| Objective | 99% (freshness), 99.5% (correctness), per calendar month |
| Close window | Freshness 99.9% on the last 3 business days of the month |
| Error budget | 132 minutes a month (freshness) |
| Owner | Data platform lead; finance systems manager as customer |
| Consequence of exhausting budget | Freeze non-urgent pipeline changes until next month; reliability work prioritised |

**Monthly evidence record** (illustrative, written to the locked bucket):

| Month | Freshness attainment | Bad minutes | Correctness attainment | Incidents | Changes to pipeline |
| --- | --- | --- | --- | --- | --- |
| 2026-11 | 99.62% | 50 | 100% | INC-2211 (late source file, 38 min) | 7 pull requests, all reviewed |

Lock evidence objects with a retention period your auditors specify (for example seven years): set a default retention on the bucket in compliance mode, and test that a delete attempt is refused.

## What changes if…

**Follow-up:** “Finance says 30 minutes isn't good enough during close. They want real time. How do you respond?”

<details>
<summary>Worked answer</summary>

Ask what decision needs it. Usually close needs **certainty** (the numbers are complete and won't change) more than seconds of freshness. Offer the trade-off with costs: a 5-minute freshness SLO during the close window means streaming ingestion and more frequent loads, perhaps doubling pipeline cost for three days a month, plus on-call coverage during close. A cheaper alternative is a “close cut-off”: at a declared time, the pipeline runs a final load, reconciliation must pass, and the dataset is marked final. Finance closes on a known, complete snapshot. Put the options with costs in front of the CFO and let them choose; then write the chosen one into the SLO.

**Common mistake:** measuring freshness from the pipeline's own job status. When the job silently processes zero files, it reports success, and the SLO shows green while finance closes on yesterday's data.

</details>

## Practice and references

**Exercise:** For a 99% freshness SLO over 13,200 business-hour minutes, calculate the error budget. Then calculate how long a full outage (every minute bad) takes to trigger the 2%-in-1-hour page condition, and what burn rate a 20-minute outage inside one hour represents.

<details>
<summary>Answer key</summary>

Budget = 1% × 13,200 = **132 minutes**. 2% of the budget = 2.64 minutes; a full outage burns one bad minute per minute, so after about **3 minutes** of the 1-hour window the page condition is met. Burn rate compares the bad fraction to the allowed fraction: a 20-minute outage in one hour is 20/60 ≈ 33% bad versus 1% allowed, a burn rate of about **33**. For this business-hours window, the “2% in 1 hour” page corresponds to a burn rate of 0.02 × 220 h = 4.4, so it pages comfortably, and it would also exceed the Workbook's 14.4 for a 30-day window.

</details>

**References**

- Official: [Service level objectives (SLOs) in Amazon CloudWatch](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-ServiceLevelObjectives.html) — Reading goal: learn how period-based SLOs, error budgets and burn-rate alarms are calculated.
- Official: [Publish custom metrics (PutMetricData)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/publishingMetrics.html) — Reading goal: publish the probe's freshness metric correctly.
- Official: [Locking objects with S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html) — Reading goal: understand the difference between compliance and governance modes.
- Official: [Google SRE Workbook — Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/) — Reading goal: learn multi-window burn-rate alerting and the recommended starting thresholds.
- Study: [Google SRE Workbook — Implementing SLOs](https://sre.google/workbook/implementing-slos/) — Reading goal: see how freshness and correctness SLIs are specified for pipelines.

**Related:** [L-057 burn-rate alerts, tested](L-057-slo-error-budget-burn-rate-alerting.md) · [S-007 Well-Architected review of an analytics pipeline](../03-senior/S-007-well-architected-review-analytics-pipeline.md) · [S-003 multi-account landing zone](../03-senior/S-003-multi-account-landing-zone.md) · [P-007 streaming events to Athena](../02-practitioner/P-007-streaming-events-to-athena.md)
