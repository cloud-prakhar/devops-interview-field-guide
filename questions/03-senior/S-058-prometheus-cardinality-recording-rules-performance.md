# S-058 · Prometheus is out of memory again: cardinality and slow queries

> “Our Prometheus has been killed for lack of memory three times this week. Someone doubled its memory last month. Dashboards take 20 seconds to load, and one team says they’ll ‘just drop the label’. Find out what’s using the memory, fix it without breaking anyone’s alerts, and make sure we’re not here again in a month.”

**ID:** S-058 · **Band:** Senior · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** SRE, Cloud Platform · **Domains:** Performance, Reliability, Cost · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You measure before you cut:** active series, the largest metrics, the label with the most values, and churn.
- **You know what each fix changes.** A recording rule makes queries fast, but doesn't save memory. Dropping a metric saves memory, but the target still produces it.
- **You see the danger in `labeldrop`:** it can leave wrong numbers without an error.
- **You check who uses a metric** before removing it.
- **Prevention has a limit, an alert and an owner.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Two separate problems: memory depends on the number of active series, and slow dashboards depend on how many series a query has to read. Both probably have the same cause, one or two metrics with a label that has too many values.

I'd open the TSDB status page. It shows the metrics with the most series, and the labels with the most values. If I see `api_requests_total` with 200,000 series and a `user_id` label with 100,000 values, I've found it. I'd also look at churn, because short-lived pods can create many series that each exist only briefly.

To stop the crash quickly, I'd drop that metric at the scrape with `metric_relabel_configs`. But first I'd search dashboards and alert rules for it, because dropping it silently breaks alerts.

I'd stop the team from simply using `labeldrop`. If I remove `user_id`, a thousand series suddenly have the same name and labels. Prometheus doesn't add them up. In my test it kept one user's value and showed the target as healthy, so the graph was wrong by a factor of about a thousand.

The real fix is in the application: count by route and status, and send the user ID to the logs.

For slow dashboards, I'd use recording rules: Prometheus calculates the expensive sum once every 30 seconds and stores the result as a new series. That was several hundred times faster in my test. But it doesn't reduce memory, because the raw series are still there.

To prevent it: a sample limit on each job, an alert when a target grows quickly, and a review rule for labels.”

</details>

## How it works and why

**What costs what:**

| Resource | Depends mainly on | Longer scrape interval helps? |
| --- | --- | --- |
| Memory | Active series and churn | Hardly |
| Disk | Samples: series × frequency × retention | Yes |
| Query time | Series and samples read | A little |
| Restart time | Size of the write-ahead log | A little |

A *series* is a unique combination of name and labels. The numbers multiply: 20 routes × 5 status codes × 50 pods = 5,000. With 12 histogram buckets, that's 60,000. Add 1,000 customers, and it's 60 million.

**Churn** means that series are replaced by new ones. Each deployment gives every pod a new name, and so new series. The old ones stay in memory until the in-memory block has been written to disk, which takes a few hours.

**Where each measure works.** Follow the path of a sample from left to right. The further left you act, the more you save. The recording rule in purple is at the end. It makes reading fast, but everything before it stays the same.

```mermaid
flowchart LR
  A["Application<br/>user_id label"] -->|"1. fix here: saves everything"| M["/metrics<br/>200,001 samples"]
  M -->|"scrape: sample_limit protects"| R{"metric_relabel_configs"}
  R -->|"2. drop metric: saves memory and disk"| X["Discarded"]
  R -->|"keep"| H["Head block in memory<br/>about 2.7 KB per series"]
  H -->|"every 2 hours"| D[("Blocks on disk")]
  H -->|"3. recording rule"| RR["route:api_requests:rate1m<br/>2 series"]
  RR -->|"1.5 ms"| G["Dashboard"]
  H -->|"raw query: 750 ms"| G
  classDef src fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ctl fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef mem fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef fast fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef out fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,M src
  class R,X ctl
  class H,D mem
  class RR fast
  class G out
```

**Recording rules.** The naming convention is `level:metric:operations`, for example `route:api_requests:rate5m`. For ratios, record the numerator and denominator separately, and divide later. You can add up counts, but not ratios.

**Why `labeldrop` is dangerous.** The documentation warns that series must still be unique after a label has been removed. If they aren't, Prometheus can't know that you wanted a sum. It isn't an aggregation function.

## Worked example

Real run with Prometheus 3.17.0. Four instances, each scraping one test target every 5 seconds for 75 seconds.

**1. What cardinality costs:**

| Target | Samples in the scrape | Active series | Memory (RSS) |
| --- | ---: | ---: | ---: |
| 100 users × 2 routes | 201 | 936 | 100 MiB |
| 100,000 users × 2 routes | 200,001 | 200,736 | **611 MiB** |
| The same, metric dropped at the scrape | 200,001 | 734 | 216 MiB |

So about 2.7 KB per series, even with short labels and only a minute of data. The third row still needs more than the first, because Prometheus has to read the whole page before it can discard it. That's why the best fix is in the application.

**2. Find the culprit:**

```text
$ curl -s 'localhost:9090/api/v1/status/tsdb?limit=3' | jq '.data | {seriesCountByMetricName, labelValueCountByLabelName}'
seriesCountByMetricName     api_requests_total 200000, prometheus_http_requests_total 64, …
labelValueCountByLabelName  user_id 100000, __name__ 348, le 88
```

The same page is in the web interface under *Status → TSDB status*. These queries show it by target and over time:

```promql
topk(10, scrape_samples_post_metric_relabeling)       # largest targets
topk(10, sum by (job) (scrape_series_added))          # new series: churn
```

**3. Who uses it?** Search before you delete:

```bash
grep -rn 'api_requests_total' rules/ dashboards/      # rules and dashboards in Git
```

Also ask people who write queries by hand. For Prometheus itself, a query log can be switched on.

**4. The proposal to “just drop the label”.** With 1,000 users, I used this:

```yaml
metric_relabel_configs:
  - regex: user_id
    action: labeldrop
```

| | Value for `/cart` |
| --- | ---: |
| True sum over 1,000 users | more than 70,000 |
| What Prometheus stored | **76** |

`up` was 1, `lastError` was empty, and the counter for duplicate samples was 0. It had kept a single user's value. The graph looks plausible, and is wrong by a factor of about 1,000.

**5. The immediate measure that's correct:** remove the whole metric, and only for this job. A second metric without `user_id` continues to work.

```yaml
scrape_configs:
  - job_name: api
    sample_limit: 5000                    # above normal, far below a disaster
    metric_relabel_configs:
      - source_labels: [__name__]
        regex: api_requests_total
        action: drop
```

`sample_limit` counts *after* relabelling. If it's exceeded, the *whole* scrape is rejected and `up` becomes 0. It's a fuse, not a filter, so set it with room above the normal value, and alert before it's reached.

**6. Recording rule for fast dashboards:**

```yaml
groups:
  - name: api
    interval: 30s
    rules:
      - record: route:api_requests:rate5m
        expr: sum by (route) (rate(api_requests_total[5m]))
```

| Query over one minute, 200,000 series | Three measurements |
| --- | --- |
| Raw: `sum by (route) (rate(api_requests_total[1m]))` | 748, 808, 683 ms |
| Recorded: `route:api_requests:rate1m` | 1.5, 1.2, 1.6 ms |

Calculating the rule took 0.36 seconds each time. It pays off if many people look at the result, not for a query that somebody runs once a week. And a rule has no history from before it was created.

**7. Prevention:**

```yaml
- alert: TargetNearSampleLimit
  expr: scrape_samples_post_metric_relabeling{job="api"} > 0.8 * 5000
  for: 15m
- alert: SeriesGrowingFast
  expr: prometheus_tsdb_head_series > 1.5 * (prometheus_tsdb_head_series offset 1d)
  for: 30m
```

**Rollout and success:** test in staging, then one replica, then the other. Done means that memory is stable for a week including deployments, the main dashboard loads in under two seconds, and no alert rule points to a metric that no longer exists.

## What changes if…

**Follow-up:** “You've cleaned up, and memory is still growing by 10% a month. There's no single bad metric any more. What do you do?”

<details>
<summary>Worked answer</summary>

Then it's real growth, or many small wastes. I'd check three things:

1. **Compare series with business size.** Series per pod, over time. If pods grew by 10%, it's normal, and I plan capacity. If series per pod grew, the metrics are getting wider.
2. **Unused metrics.** Compare the names in Prometheus with those in rules and dashboards. Usually a large part is never queried. Often these are standard histograms from libraries with many buckets.
3. **Histograms.** Fewer buckets, or native histograms. These have been stable since version 3.8, but the application and the scrape configuration must support them.

After that I'd split by function, or move long-term data elsewhere ([L-056](../04-lead/L-056-multi-cluster-monitoring-thanos-mimir.md)). I'd plan that when memory reaches 60–70% of the largest reasonable machine, and not after the next crash.

**Common mistake:** increasing the scrape interval from 15 to 60 seconds to save memory. The number of series stays the same, so memory hardly changes. But you lose resolution, and `rate(x[1m])` breaks in all dashboards.

</details>

## Practice and references

**Exercise:** A histogram has 14 buckets, plus `_sum` and `_count`. It has the labels `route` (25 values), `method` (4) and `status` (8), on 60 pods. How many series could that be at most? Which two changes give the largest saving without losing the latency by route? Estimate the memory using the measured value.

<details>
<summary>Answer key</summary>

- **Maximum:** (14 + 2) × 25 × 4 × 8 × 60 = **768,000 series**. In reality fewer, because not every combination occurs. At 2.7 KB each, that's about 2 GB.
- **Remove `status` from the histogram** and keep it on a separate counter: factor 8, down to 96,000. Latency by status code is rarely needed. If you do need it, use two values, `success` and `error`.
- **Remove `method`,** if a route normally has only one: up to factor 4, down to 24,000. Or halve the buckets, which saves a bit less than half. Keep the bucket at your SLO threshold.
- The new counter by route, method and status adds 25 × 4 × 8 × 60 = 48,000 at most.

Dropping the `pod` label isn't a solution, for the same reason as in the example. A recording rule can add up over pods, but the raw series remain in memory.

</details>

**References**

- Official: [Instrumentation: do not overuse labels](https://prometheus.io/docs/practices/instrumentation/) — Reading goal: learn the guideline for how many label values are acceptable.
- Official: [Recording rules: naming and aggregation](https://prometheus.io/docs/practices/rules/) — Reading goal: learn the naming scheme and why ratios are recorded in two parts.
- Official: [Configuration: metric relabelling and limits](https://prometheus.io/docs/prometheus/latest/configuration/configuration/) — Reading goal: read the warning at `labeldrop`, and what `sample_limit` does.
- Official: [HTTP API: TSDB statistics](https://prometheus.io/docs/prometheus/latest/querying/api/) — Reading goal: find the endpoint that lists the largest metrics and labels.
- Official: [Storage](https://prometheus.io/docs/prometheus/latest/storage/) — Reading goal: use the disk formula, and understand blocks and the write-ahead log.
- Study: [promtool](https://prometheus.io/docs/prometheus/latest/command-line/promtool/) — Reading goal: see how `promtool tsdb analyze` examines cardinality and churn in a stored block.

**Related:** [S-032 the same problem inside an exporter](S-032-python-exporter-memory-leak.md) · [S-056 Kubernetes monitoring design](S-056-kubernetes-monitoring-prometheus-operator-design.md) · [L-021 a series budget for hosts](../04-lead/L-021-host-observability-standard-use-and-cardinality.md) · [L-059 the cost of monitoring](../04-lead/L-059-observability-cost-retention-ingestion.md)
