# L-059 · Halve the monitoring bill without going blind

> “Our observability bill has reached eighty-three thousand dollars a month and grows faster than the business. Finance wants it halved in two quarters. The engineers say every metric and every log line is needed. How do you find out what’s really worth paying for, what do you cut first, and how do you stop the cost from coming back?”

**ID:** L-059 · **Band:** Lead · **Technology:** Monitoring and Observability · **Style:** Decision · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Cost, Performance, Reliability, Well-Architected · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **You split the bill first** into metrics, logs, ingestion and storage. The largest item is rarely the one being discussed.
- **You measure use,** not opinions: which data was queried or used in an alert in 90 days?
- **You know which lever affects which cost:** series, interval, retention, tier, number of copies.
- **You protect what matters** during an incident and what the law requires.
- **You cut reversibly:** archive first, delete later.
- **You prevent it from returning** with budgets and visible owners.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I wouldn't begin with a request that everyone delete something. I'd split the bill first. My guess is that logs on fast disks are the largest part, and that only a small share of the metrics is the subject of the arguments.

Then I'd measure use. For metrics: which names appear in a dashboard, a rule or a query from the last 90 days? For logs: how old is the data that people search? In most teams I'd expect that to be hours or a few days, but I'd prove it from the query logs.

Then I'd go in order of money saved per risk taken. First, storage: the same data, but on cheaper disks after seven days, and in an archive after thirty. Nobody loses anything, old searches just take longer. Second, waste: debug logs in production, health checks, metrics nobody uses, labels with customer IDs. Third, resolution: 30 seconds instead of 15 where no alert needs it. Only last would I touch something that someone uses.

Three things I won't touch: the signals behind our SLOs, audit logs with a legal period, and the monitoring of the monitoring.

Every cut is reversible for 90 days. Raw logs are in the archive, and a dropped metric is one line of configuration.

To stop it from returning, each team sees its share every month and has a budget. A new service gets a sensible default. Going above it is possible, but needs a reason and an owner.

And I'd set a counter-measure beside the savings: the time to find the cause of an incident mustn't get worse. Otherwise we've only moved the cost.”

</details>

## How it works and why

**Which lever affects what:**

| Lever | Metrics | Logs |
| --- | --- | --- |
| Fewer sources (series, lines) | Reduces memory, CPU, storage. **The strongest lever** | Reduces everything |
| Longer interval | Halves samples and disk space, barely affects memory | — |
| Shorter retention | Reduces only disk space, usually small | Reduces the largest item |
| Cheaper tier | Object storage instead of local disk | **Usually the strongest lever** |
| Fewer copies | Doubles or halves cost, but costs availability | Cold data can have one copy with a snapshot |
| Better mapping | — | 30–50% less, without losing data |
| Sampling | Not suitable | Only for successful, similar requests |

Metrics and logs therefore behave differently. **Metrics cost by variety, logs by amount × time.** In the lab for [S-058](../03-senior/S-058-prometheus-cardinality-recording-rules-performance.md), each additional series took about 2.7 KB of memory, no matter how often it was scraped.

**Order by risk.** Green steps lose nothing. Amber steps lose data nobody used. Red steps need a decision by the owner.

```mermaid
flowchart LR
  M["Split the bill<br/>and measure use"] -->|"weeks 1-3"| A["1. Tiers and copies<br/>same data, slower access"]
  A -->|"weeks 4-8"| B["2. Mapping and<br/>compression"]
  B -->|"weeks 6-12"| C["3. Remove waste<br/>debug, unused metrics"]
  C -->|"weeks 10-16"| D["4. Lower resolution<br/>30 s, sampling"]
  D -->|"only if still needed"| E["5. Cut used data<br/>owner decides"]
  C -->|"archive keeps raw data 90 d"| R["Way back"]
  D -->|"one line of config"| R
  R -->|"time to diagnose got worse"| C
  classDef start fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef safe fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef risk fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class M start
  class A,B,R safe
  class C,D warn
  class E risk
```

**Protected list, before the first cut:**

1. SLI data and everything used by a paging alert.
2. Audit logs and other data with a legal period. Legal confirms the list in writing.
3. Error and warning lines, with their trace IDs.
4. Metrics about the monitoring itself.

**Downsampling isn't a saving.** Thanos adds data with a lower resolution, so that long queries are fast. You only save when you then give the raw data a shorter retention.

## Worked example

**1. Which metrics are unused?** Compare the names that exist with those that are used:

```bash
# All metric names, and the largest ones
curl -s localhost:9090/api/v1/label/__name__/values | jq -r '.data[]' | sort > exist.txt
curl -s 'localhost:9090/api/v1/status/tsdb?limit=20' | jq '.data.seriesCountByMetricName'

# Names used in rules
curl -s localhost:9090/api/v1/rules | jq -r '.data.groups[].rules[].query' \
  | grep -oE '[a-zA-Z_:][a-zA-Z0-9_:]*' | sort -u > used.txt

# Candidates: exist, but aren't used in any rule
comm -23 exist.txt used.txt
```

Add the names from exported Grafana dashboards and from Prometheus's query log to `used.txt`. Without them, the list also contains metrics that people need every day. Treat the result as a list of *questions* for the owners.

**2. Remove in one place, reversibly:**

```yaml
metric_relabel_configs:
  - source_labels: [__name__]
    regex: 'apiserver_request_body_size_bytes_bucket|go_gc_.*'
    action: drop
```

In our lab, dropping one metric with 200,000 series reduced Prometheus from 611 to 216 MiB of memory.

**3. Measure logs before moving them.** In a test with the same log lines (OpenSearch 3, an open-source relative of Elasticsearch), automatic mapping needed 9.51 MB, stronger compression 8.23 MB, and stronger compression with an explicit mapping 4.29 MB. That's 55% less, without deleting a single line. Your ratio will be different, so measure one day of your own data.

### Worked cost exercise

All prices and volumes are hypothetical. Replace them with your own.

**Prices a month:** USD 0.30 per 1,000 active series for memory and CPU, 0.023 per GB in object storage, 0.10 per GB on SSD, 0.04 per GB on HDD, and 0.05 per GB of processed logs.

**Today:** 12 million series every 15 seconds, stored for 13 months. 4 TB of logs a day, 90 days on SSD with two copies.

| Item | Calculation | USD a month |
| --- | --- | ---: |
| Metrics, compute | 12,000 × 0.30 | 3,600 |
| Metrics, storage | 4,147 GB × 13 × 0.023 | 1,240 |
| Logs, processing | 4,000 GB × 30 × 0.05 | 6,000 |
| Logs, storage | 4,000 GB × 90 × 2 × 0.10 | 72,000 |
| **Total** | | **82,840** |

87% is log storage. The argument about metrics concerns 6%.

**Step 1, change only tiers:** 7 days SSD and 23 days HDD, both with two copies. All raw logs also go to a compressed archive (10:1) for 90 days.

- SSD: 4,000 × 7 × 2 × 0.10 = 5,600
- HDD: 4,000 × 23 × 2 × 0.04 = 7,360
- Archive: 400 × 90 × 0.023 = 828
- **New total: 24,628.** That's 70% less, and no line has been deleted.

**Steps 2 to 4:** better mapping (index 0.45 × raw), no debug logs in search (2.4 TB a day), 7 million series every 30 seconds:

| Item | Calculation | USD a month |
| --- | --- | ---: |
| Metrics, compute | 7,000 × 0.30 | 2,100 |
| Metrics, storage | 1,210 GB × 13 × 0.023 | 362 |
| Logs, processing | 2,400 × 30 × 0.05 | 3,600 |
| Logs, SSD 7 days | 2,400 × 0.45 × 7 × 2 × 0.10 | 1,512 |
| Logs, HDD 23 days | 2,400 × 0.45 × 23 × 2 × 0.04 | 1,987 |
| Raw archive | 400 × 90 × 0.023 | 828 |
| **Total** | | **10,389** |

**How I'd present it:** step 1 alone exceeds the target. Steps 2 to 4 bring another 14,000, but need work from many teams. So I'd do step 1 now, and connect the rest with normal maintenance. If they need 40 engineer-weeks at a hypothetical USD 4,000 each, a separate project would take almost a year to pay off.

**What isn't included:** licences, staff, network traffic, and the time to restore from the archive. A search in 60-day-old logs now takes hours instead of seconds. The product and security teams must accept that explicitly.

**4. Results that have to be reported together, monthly:**

| Savings | Counter-measure |
| --- | --- |
| Cost per month, and per 1,000 orders | Median time to find a cause |
| Series and GB by team | Number of incidents with “data was missing” |
| Share of data in the cheap tier | Archive restores, and how long they took |

**5. So that it doesn't return:** a `sample_limit` for each scrape job, a daily log budget for each team, 14 days as the default retention, and an owner for each exception, with an end date. The platform team manages the defaults. The engineering manager of each team is responsible for its budget. Finance sees one number per product.

## What changes if…

**Follow-up:** “Six weeks after your cuts there’s a major incident, and the review says: ‘The debug logs we needed were gone.’ The CTO wants everything turned back on. What do you say?”

<details>
<summary>Worked answer</summary>

First I'd check whether it's true. The debug lines were taken out of *search*, and the raw archive has them for 90 days. If so, the problem was access: nobody knew about the archive, or restoring took four hours. That's our mistake as a platform, and it can be fixed without going back to 83,000 dollars a month.

Then I'd put the question precisely: which line would have shortened the incident, and by how much? There are usually three possible answers:

- **That one line is important.** Then it isn't debug. Raise its level to warning, and it's always there.
- **Debug was needed for one service for one hour.** Then we need a switch: debug for one service, for a limited time, without a release.
- **It wouldn't have helped.** Then the review should name the actual cause.

To the CTO I'd say: “I'd turn debug back on for this service for two weeks, today. At 100 GB of debug lines a day, that costs about 200 dollars at our prices. I wouldn't restore everything, since it wouldn't have made the incident shorter. In two weeks you'll get the switch and a tested restore that takes less than 30 minutes.”

**Common mistake:** defending the savings because they're your project. If the counter-measure shows that diagnosis has really become slower, the cut was wrong, and has to be reversed.

</details>

## Practice and references

**Exercise:** Another company: 3 million series every 15 seconds, and 600 GB of logs a day, 30 days on SSD with two copies. Use the same prices. (a) What does log storage cost? (b) What does halving the scrape frequency save, with 13 months of retention and 2 bytes per sample? (c) What would you propose first?

<details>
<summary>Answer key</summary>

- **(a)** 600 × 30 × 2 × 0.10 = **3,600** a month.
- **(b)** Today: 3 million ÷ 15 × 2,592,000 s × 2 bytes = 1,037 GB a month. × 13 × 0.023 = 310 a month. Halved: **155 saved**. Compute remains at about 900, because it depends on the number of series.
- **(c)** Tiers: 7 days SSD (840) and 23 days HDD (1,104) cost 1,944 together, so **1,656 saved**, ten times as much as the interval change, without affecting any alert.

A strong answer adds a limit: the entire bill here is around 5,700 a month. A project that occupies two engineers for a month costs more than it saves in a year. Choose good defaults and stop.

</details>

**References**

- Official: [Prometheus storage](https://prometheus.io/docs/prometheus/latest/storage/) — Reading goal: use the formula for disk space, with retention, samples and bytes.
- Official: [Prometheus instrumentation practices](https://prometheus.io/docs/practices/instrumentation/) — Reading goal: read the advice about labels and cardinality.
- Official: [Elasticsearch: tune for disk usage](https://www.elastic.co/docs/deploy-manage/production-guidance/optimize-performance/disk-usage) — Reading goal: make a list of the measures that lose no data.
- Official: [Elasticsearch data tiers](https://www.elastic.co/docs/manage-data/lifecycle/data-tiers) — Reading goal: assign each of your retention periods to a tier.
- Official: [Thanos Compactor](https://thanos.io/tip/components/compact.md/) — Reading goal: read why downsampling doesn't save space, and how to set retention for each resolution.
- Official: [OpenTelemetry sampling](https://opentelemetry.io/docs/concepts/sampling/) — Reading goal: compare deciding at the start with deciding at the end of a trace.
- Study: [Mimir metrics retention](https://grafana.com/docs/mimir/latest/configure/configure-metrics-storage-retention/) — Reading goal: see how retention can be set for each tenant.

**Related:** [S-058 finding the expensive label](../03-senior/S-058-prometheus-cardinality-recording-rules-performance.md) · [S-059 Elasticsearch storage and lifecycle](../03-senior/S-059-elasticsearch-shards-ilm-storage.md) · [L-021 a standard for host metrics](L-021-host-observability-standard-use-and-cardinality.md) · [L-058 the logging platform](L-058-enterprise-logging-platform-terabytes-daily.md)
