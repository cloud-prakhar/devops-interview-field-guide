# S-007 · Review a nightly S3, Glue and Athena pipeline against the AWS Well-Architected Data Analytics Lens

> “Here's our analytics pipeline: files land in S3 as CSV, a Glue job runs nightly, and analysts query with Athena. It mostly works, but last month a bad file broke the finance dashboard and the Athena bill tripled. Walk me through a Well-Architected review and tell me what you'd fix first.”

**ID:** S-007 · **Band:** Senior · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Well-Architected, Analytics, Cost, Security, Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You use the **Data Analytics Lens** of the AWS Well-Architected Framework, not only the general pillars, and you tie each finding to a pillar and a best practice.
- You find the causes of the two real incidents: **no data-quality gate** before the curated layer, and **full scans of uncompressed CSV** with no query limits.
- You rank findings by **risk and effort**, and you propose measurable fixes: quality rules, columnar formats and partitions, workgroup limits, least-privilege access, job retries and alerts.
- You draw the target architecture and say what you'd measure to prove it worked.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run the review with the Data Analytics Lens and focus on the two incidents first.

The broken dashboard is operational excellence and reliability: there's no quality check before data reaches the curated layer, so one bad file flows straight through. I'd add Glue Data Quality rules in the job, for example row counts, not-null keys and value ranges. Failing batches go to a quarantine prefix and alert the owning team, and yesterday's good data stays in place.

The bill is performance and cost: Athena charges by data scanned, and CSV can't skip columns. I'd convert curated data to compressed Parquet, partition by date, and use partition projection so Athena prunes without catalog lookups. Then I'd put analysts in a workgroup with a per-query data scanned limit, so one careless `SELECT *` can't triple the bill again.

Then the rest. Security: who can read raw data that may contain personal data, so Lake Formation permissions on curated tables and encryption. Reliability: job retries, bookmarks so reruns don't double-load, and a backfill runbook. I'd present it as a ranked table: data-quality gate and query limits this sprint, the format change next, governance after.”

</details>

## How it works and why

**The lens.** The Data Analytics Lens applies the six Well-Architected pillars to analytics workloads and numbers its best practices (BP). The ones that matter for this pipeline:

| Pillar | Lens best practice | What we found | Risk |
| --- | --- | --- | --- |
| Operational excellence | BP 1.1 Validate source data quality before transferring for analytics; BP 1.2 Monitor job metrics and source availability | No validation; job “succeeds” on a malformed file | **High** (caused the incident) |
| Operational excellence | BP 2.2–2.4 Test data, staging, standard procedures for deploy, rollback and backfill | Job edited in the console, no staging run | Medium |
| Security | BP 3.2 Classify and protect data; BP 4.3 Required authorization models; BP 5.2 Least privilege | Analysts have `s3:GetObject` on the whole bucket, including raw files with email addresses | **High** |
| Reliability | BP 6.3 Notify on ETL failures; BP 6.4 Automate recovery; BP 7.2 Monitor data-quality anomalies | No alert on failure; rerun loads duplicates | Medium |
| Performance efficiency | BP 10.2 Choose format by access pattern; BP 10.3 Use compression | CSV, unpartitioned, uncompressed | **High** (caused the bill) |
| Cost optimization | BP 12.1 Measure cost per user; BP 13.1 Remove unused data | One workgroup for everyone, no limits; raw data kept forever | Medium |
| Sustainability | BP 15.4 Retention processes; BP 15.6 Avoid unnecessary data movement | Same as above | Low |

**Why the fixes work.**
- **Data quality.** AWS Glue Data Quality uses rules written in the Data Quality Definition Language (DQDL). Evaluating them inside the job lets you stop a batch before it reaches the curated layer.
- **Columnar formats.** Athena's documentation describes Apache Parquet and ORC as columnar formats optimised for fast retrieval. Athena reads only the columns a query needs, and compression reduces bytes further. Since Athena pricing is per data scanned, fewer bytes means a smaller bill.
- **Partitions and projection.** Partitioning by date lets Athena skip whole folders. With partition projection, Athena calculates partition values from configuration rather than calling `GetPartitions` on the Glue Data Catalog, which can be slow for highly partitioned tables.
- **Workgroup limits.** An Athena workgroup can have a per-query data usage control. Any query that scans more than the limit is cancelled, and AWS notes that cancelled queries are still charged according to Athena pricing, so the limit bounds the damage rather than removing it.
- **Job bookmarks.** Glue job bookmarks store state so that reruns process only new data, which prevents reprocessing. The state is saved when the script calls `job.commit()`.
- **Fine-grained access.** AWS Lake Formation adds a permissions model for tables, columns and rows on top of IAM, so analysts can query the curated `orders` table without being able to read raw files.

The diagram shows the target pipeline. Grey is the landing zone, red is the quarantine path, green is the curated, query-ready data, and blue is governance and control.

```mermaid
flowchart LR
  SRC["Source systems"] -->|"CSV drops"| RAW["S3 raw prefix<br/>encrypted, 90-day lifecycle"]
  RAW -->|"Nightly trigger"| GLUE["Glue job<br/>bookmarks on, 2 retries"]
  GLUE -->|"Evaluate DQDL rules"| DQ{"Quality rules pass?"}
  DQ -->|"No: move batch, alert owner"| Q["S3 quarantine prefix"]
  DQ -->|"Yes: write Parquet, partitioned by date"| CUR["S3 curated prefix"]
  CUR -->|"Partition projection"| ATH["Athena workgroup<br/>per-query scan limit"]
  LF["Lake Formation<br/>table and column grants"] -->|"Authorizes analyst queries"| ATH
  ATH -->|"Results"| BI["Finance dashboard"]
  classDef land fill:#f1f5f9,stroke:#475569,color:#0f172a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ctl fill:#dbeafe,stroke:#2563eb,color:#172554
  class SRC,RAW land
  class Q bad
  class CUR,BI good
  class GLUE,DQ,ATH,LF ctl
```

## Worked example

**A data-quality ruleset** for the nightly orders batch (DQDL, illustrative thresholds):

```text
Rules = [
  RowCount between 50000 and 500000,
  IsComplete "order_id",
  IsUnique "order_id",
  ColumnValues "amount_cents" >= 0,
  ColumnValues "currency" in ["EUR", "GBP", "USD"]
]
```

**Athena cost before and after** (Athena prices are **hypothetical** at USD 5 per TB scanned; sizes are illustrative):

| Query pattern | Before: CSV, unpartitioned | After: Parquet (Snappy), by date | Saving |
| --- | --- | --- | --- |
| Finance dashboard: 3 columns, last 7 days, 40 runs a day | 2 TB scanned per run → 80 TB/day → USD 400/day | ≈ 6 GB per run → 0.24 TB/day → USD 1.20/day | ≈ 99% |
| Ad hoc `SELECT *` on all history | 2 TB → USD 10 | Cancelled by a 200 GB per-query limit | Bounded |

The per-run figure after the change assumes 3 of 30 columns, 7 of ~700 daily partitions, and Parquet compression shrinking that slice to about 6 GB. Measure the real ratio by running the query and reading the bytes scanned in the query statistics.

**Create the analyst workgroup** with a scan limit (safe, no data access):

```bash
aws athena create-work-group --name analysts \
  --configuration 'EnforceWorkGroupConfiguration=true,BytesScannedCutoffPerQuery=214748364800,PublishCloudWatchMetricsEnabled=true'
```

`214748364800` bytes is 200 GiB. Publishing CloudWatch metrics lets you report scanned bytes per workgroup, which is the start of cost per team (BP 12.1).

**Ranked remediation plan:**

| # | Fix | Pillars | Effort | Proves it worked |
| --- | --- | --- | --- | --- |
| 1 | Data-quality gate and quarantine, failure alert | Ops, Reliability | 2 days | Next bad file stops in quarantine; dashboard unaffected |
| 2 | Analyst workgroup with scan limit | Cost | 1 hour | No query above 200 GiB; daily scanned bytes graph |
| 3 | Parquet, date partitions, projection | Performance, Cost | 1 week incl. backfill | Bytes scanned per dashboard run down >90% |
| 4 | Lake Formation grants; remove bucket-wide S3 read | Security | 1 week | Analyst can't `aws s3 cp` a raw file |
| 5 | Bookmarks, retries, backfill runbook, job in version control | Reliability, Ops | 3 days | Rerun of a day produces no duplicates |
| 6 | Raw retention lifecycle | Cost, Sustainability | 1 hour | Lifecycle rule in place; raw prefix stops growing |

## What changes if…

**Follow-up:** “The source team says the quality rules will block real business days, like Black Friday, when row counts triple. How do you avoid false alarms without removing the gate?”

<details>
<summary>Worked answer</summary>

Split the rules into **blocking** rules, which protect correctness (not-null keys, unique IDs, valid currency), and **warning** rules, which watch volume and distributions. Volume should be compared with history, not a fixed band. For example, warn when the count is outside the range seen on the same weekday over recent weeks, plus a known-events calendar. Blocking failures quarantine the batch; warnings publish to the dashboard with an annotation and page nobody. Give the source team ownership of the rules (BP 3.4 in spirit: data owners decide), and review false positives in a monthly session.

**Common mistake:** making every rule blocking with tight thresholds. The gate fires on good days, people learn to bypass it, and the next real bad file goes through.

</details>

## Practice and references

**Exercise:** Open the Data Analytics Lens and pick one best practice from each of Security, Reliability and Cost optimization that this pipeline still doesn't meet after the six fixes. For each, write the finding, the risk, and one measurable fix.

<details>
<summary>Answer key</summary>

Good answers include: **BP 5.4** Secure audit logs (CloudTrail data events for the curated bucket delivered to a separate account, as in S-003); **BP 6.5** a disaster-recovery plan (cross-Region replication of the curated prefix, or re-runnable raw data plus the job code in version control, with a stated recovery time); **BP 7.3** data lineage (record which job run produced each partition); **BP 14.1** payment options (for steady Glue or Athena use, compare provisioned capacity with on-demand). Each finding should include a measurable check, such as “restore of one day's partition tested quarterly in under 2 hours”.

</details>

**References**

- Official: [Data Analytics Lens — AWS Well-Architected Framework](https://docs.aws.amazon.com/wellarchitected/latest/analytics-lens/analytics-lens.html) — Reading goal: read the best practices for each pillar and the batch processing scenario.
- Official: [Use columnar storage formats in Athena](https://docs.aws.amazon.com/athena/latest/ug/columnar-storage.html) — Reading goal: understand why Parquet and ORC reduce scanned data.
- Official: [Use partition projection with Amazon Athena](https://docs.aws.amazon.com/athena/latest/ug/partition-projection.html) — Reading goal: learn when projection is faster than catalog lookups and how to configure it.
- Official: [Configure per-query and per-workgroup data usage controls](https://docs.aws.amazon.com/athena/latest/ug/workgroups-setting-control-limits-cloudwatch.html) — Reading goal: set a per-query scan limit and know how cancelled queries are billed.
- Official: [AWS Glue Data Quality](https://docs.aws.amazon.com/glue/latest/dg/glue-data-quality.html) — Reading goal: learn DQDL rules and how to evaluate them in a job.
- Study: [Tracking processed data using job bookmarks](https://docs.aws.amazon.com/glue/latest/dg/monitor-continuations.html) — Reading goal: see how bookmarks prevent reprocessing and how to rewind them for a backfill.

**Related:** [P-007 streaming events to Athena](../02-practitioner/P-007-streaming-events-to-athena.md) · [S-003 multi-account landing zone](S-003-multi-account-landing-zone.md) · [F-007 S3 lifecycle for log archives](../01-foundations/F-007-s3-lifecycle-for-log-archives.md)
