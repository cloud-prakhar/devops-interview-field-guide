# S-033 · Counter, gauge or histogram: choosing metric types that tell the truth

> “You're adding metrics to a Python service: requests handled, jobs waiting in a queue, and request latency for an SLO. Which Prometheus metric type do you use for each, and what goes wrong if you pick the wrong one?”

**ID:** S-033 · **Band:** Senior · **Technology:** Python · **Style:** Concept · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Performance · **Also:** Monitoring and Observability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Counters** only go up, except for a reset to zero on restart, and you always query them with `rate()` or `increase()`, which handle resets. Never subtract raw values.
- **Gauges** go up and down, and you query them directly or with `*_over_time` functions. Using `rate()` on a gauge produces nonsense.
- **Histograms for latency SLOs:** buckets can be summed across replicas, then `histogram_quantile()` estimates a fleet-wide percentile.
- **You can't average or add quantiles.** Pre-computed per-instance percentiles, as summaries produce, can't be combined into a fleet percentile.
- **Put a bucket boundary at the SLO threshold**, because then the SLO ratio is exact rather than estimated. Native histograms are now stable in Prometheus, but must be enabled for scraping.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Requests handled is a counter: it only goes up, and it resets to zero when the process restarts. I'd always query it with `rate()` or `increase()`, which detect the drop and adjust for it. Subtracting two raw values breaks on every restart.

Jobs waiting is a gauge, because it rises and falls. I'd graph it directly, or use `max_over_time` to catch spikes between scrapes. I'd never put `rate()` on it: `rate()` reads every drop as a counter reset, so a queue that's actually shrinking can look like it's growing.

Latency for an SLO is a histogram. Each replica exports cumulative bucket counters, such as how many requests took up to 0.1 s and up to 0.5 s. Because they're counters, I can sum the bucket rates across replicas and then run `histogram_quantile(0.9, ...)` to estimate a fleet-wide p90.

The big trap is averaging per-instance percentiles. If one replica handles 95% of traffic quickly and another handles 5% slowly, the average of their p90s is dominated by the slow one. In my test, that average said 2.45 seconds, while the real fleet p90 was about 0.39 seconds. Prometheus's docs say plainly that quantiles can't be aggregated.

And if the SLO is '95% under 0.5 seconds', I'd make 0.5 a bucket boundary. Then the SLO is the bucket's rate divided by the total rate, which is an exact ratio, not an estimate.”

</details>

## How it works and why

**The three types you'll use most.**

| Type | Behaviour | Query with | Never |
| --- | --- | --- | --- |
| Counter | Only increases; resets to 0 on restart | `rate()`, `increase()` | Raw subtraction; use it for values that go down |
| Gauge | Any value, up or down | The value, `max_over_time`, `avg_over_time`, `deriv()` | `rate()` or `increase()` |
| Histogram | A set of counters: `_bucket{le="..."}`, `_count`, `_sum` | `histogram_quantile()` over summed bucket rates; bucket ratios for SLOs | Averaging per-instance quantiles |

**Counters and resets.** The metric types page defines a counter as monotonically increasing, reset to zero on restart. It says not to use a counter for a value that can decrease, such as running processes. The functions page says `increase()` adjusts automatically for breaks in monotonicity such as counter resets. It also extrapolates to cover the whole range, so results can be non-integer.

**Range windows.** Range selectors such as `[10m]` are left-open and right-closed: a sample exactly on the left boundary is excluded. That, together with extrapolation, explains why `increase()` rarely returns a round number.

**Histograms against summaries.** The "Histograms and summaries" practice page explains the trade-off:
- A **summary** computes quantiles in the client. You can't recalculate them later for another window or percentile, and you cannot aggregate them across replicas.
- A **histogram** exports bucket counts, which can be aggregated. The cost is that quantiles are estimated by interpolating within a bucket, so accuracy depends on where the bucket boundaries are.

**Native histograms.** The native histograms specification says they are a stable feature from Prometheus v3.8.0. Scraping them still has to be enabled with the `scrape_native_histograms` setting. They use automatically chosen, finer buckets, removing most of the bucket-design work. Classic bucket histograms remain the most widely supported.

The diagram shows why histograms aggregate and summaries don't: buckets from each replica are added before the quantile is estimated, while pre-computed quantiles can only be averaged, which is wrong.

```mermaid
flowchart LR
  A["replica a: 950 req/min<br/>all under 0.5 s"] -->|"bucket counters"| S["sum by (le)<br/>rate(req_seconds_bucket)"]
  B["replica b: 50 req/min<br/>1 to 5 s"] -->|"bucket counters"| S
  S -->|"histogram_quantile(0.9)"| OK["fleet p90 ≈ 0.39 s"]
  A -->|"own p90 = 0.30 s"| AV["avg of per-replica p90"]
  B -->|"own p90 = 4.6 s"| AV
  AV -->|"wrong"| BAD["2.45 s"]
  classDef rep fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class A,B rep
  class S,OK ok
  class AV,BAD bad
```

## Worked example

**Defining the three types in Python** (prometheus_client):

```python
from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("app_requests_total", "Requests handled", ["route", "code"])
QUEUE = Gauge("app_queue_depth", "Jobs waiting")
LATENCY = Histogram("app_request_duration_seconds", "Request latency",
                    ["route"], buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))   # 0.5 = the SLO threshold

REQUESTS.labels("/orders/{id}", "200").inc()
QUEUE.set(len(pending_jobs))
with LATENCY.labels("/orders/{id}").time():
    handle()
```

**Proving the query behaviour with `promtool test rules`** (real run, promtool 3.17.0, offline). The input series are synthetic:
- `http_requests_total` rises by 10 a minute; the process restarts at minute 6, so the counter drops to 0.
- Two replicas export latency buckets. Replica a serves 950 requests a minute, 80% under 0.1 s and all under 0.5 s. Replica b serves 50 a minute, all between 1 s and 5 s.

```yaml
input_series:
  - series: 'http_requests_total{instance="a"}'
    values: '0 10 20 30 40 50 0 10 20 30 40'
  - series: 'req_seconds_bucket{instance="a",le="0.1"}'
    values: '0+760x10'
  - series: 'req_seconds_bucket{instance="a",le="0.5"}'
    values: '0+950x10'
  # ... le="1", "5" and "+Inf" for a at 950; b at 0 up to le="1", then 50 for le="5" and "+Inf"
```

Results at minute 10, all passing as the test's expected values:

| Query | Result | Meaning |
| --- | --- | --- |
| `http_requests_total - http_requests_total offset 10m` | 40 | Wrong: the reset hid the first 50 requests |
| `increase(http_requests_total[10m])` | 88.9 | Reset corrected; 80 seen across 9 minutes of samples, extrapolated to 10 |
| `histogram_quantile(0.9, sum by (le) (rate(req_seconds_bucket[5m])))` | 0.395 s | Fleet p90, interpolated within the 0.1–0.5 s bucket |
| Per-replica `histogram_quantile(0.9, sum by (instance, le) (...))` | a: 0.30 s, b: 4.6 s | Each replica's own p90 |
| `avg(...)` of those per-replica p90s | 2.45 s | Wrong: six times the real fleet p90 |
| `sum(rate(..{le="0.5"}[5m])) / sum(rate(..{le="+Inf"}[5m]))` | 0.95 | Exact SLO ratio: 95% of requests under 0.5 s |

```text
$ promtool test rules test.yml
Processing test file: test.yml
  SUCCESS
```

The last row is why the SLO threshold should be a bucket boundary. The ratio uses two counters directly, with no interpolation.

## What changes if…

**Follow-up:** “Your SLO is 99% of requests under 300 ms, but your histogram's buckets are 0.1, 0.25, 0.5 and 1 second. The dashboard shows a p99 of 280 ms. Do you trust it?”

<details>
<summary>Answer</summary>

Not much. 280 ms falls inside the 0.25–0.5 s bucket. `histogram_quantile()` assumes observations are spread evenly within a bucket and interpolates. So the real p99 could be anywhere between 250 ms and 500 ms; you can't tell whether you meet the 300 ms objective.

Fix the measurement:
- **Add a bucket boundary at exactly 0.3 s.** Then compute the SLO as `rate(bucket{le="0.3"}) / rate(bucket{le="+Inf"})`, an exact fraction of requests under 300 ms, and alert on that ratio rather than on the p99 estimate.
- **Add more buckets near the threshold** if you also want a useful percentile graph.
- **Or enable native histograms**, if your Prometheus and client library support them, to get much finer automatic resolution.

Changing buckets changes the series, so expect a break in historical comparisons.

**Common mistake:** reporting SLO compliance from a percentile estimate when the threshold falls between buckets. A p99 of 280 ms looks green even if well over 1% of requests take between 300 and 500 ms; the buckets can't tell those apart from requests at 260 ms.

</details>

## Practice and references

**Exercise:** Someone exports queue depth as a gauge and builds an alert on `rate(queue_depth[10m]) > 0`, meaning "the queue is growing". Over ten minutes the depth goes `50 80 30 90 20 70 10 60 40 85 25`. What do `rate()`, `deriv()` and `max_over_time()` return, and which one should the alert use?

<details>
<summary>Answer key</summary>

Real promtool results at minute 10, multiplied by 60 to get per-minute values where relevant:
- `rate(queue_depth[10m]) * 60` = **+36.7 per minute**. `rate()` treats every drop as a counter reset and adds the new value. The result says "growing fast", which is false.
- `deriv(queue_depth[10m]) * 60` = **−1.8 per minute**: the least-squares slope, slightly shrinking.
- `max_over_time(queue_depth[10m])` = **90**, the peak depth in the window.
- (`avg_over_time` = 51.)

For "is the queue growing?", alert on `deriv()` over a long enough window, or compare `avg_over_time` across two windows. For "is it too deep?", alert on the gauge or on `max_over_time` against a threshold. `rate()` and `increase()` are for counters only.

It runs offline with promtool and no cost.

</details>

**References**

- Official: [Prometheus metric types](https://prometheus.io/docs/concepts/metric_types/) — Reading goal: learn the counter, gauge, histogram and summary definitions.
- Official: [Histograms and summaries](https://prometheus.io/docs/practices/histograms/) — Reading goal: understand why quantiles can't be aggregated and how bucket choice affects error.
- Official: [PromQL functions](https://prometheus.io/docs/prometheus/latest/querying/functions/) — Reading goal: read how `rate()`, `increase()`, `deriv()` and `histogram_quantile()` behave.
- Official: [Querying basics: range vectors](https://prometheus.io/docs/prometheus/latest/querying/basics/) — Reading goal: see the left-open, right-closed range rule.
- Official: [Unit testing for rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) — Reading goal: write `promql_expr_test` cases with `promtool`.
- Official: [Native histograms specification](https://prometheus.io/docs/specs/native_histograms/) — Reading goal: note the stable status from v3.8.0 and the scrape setting.
- Study: [Prometheus Python client: histogram](https://prometheus.github.io/client_python/instrumenting/histogram/) — Reading goal: set custom buckets and time code with a histogram.

**Related:** [F-058 metric types and first PromQL queries](../01-foundations/F-058-prometheus-metric-types-first-promql.md) · [P-058 PromQL for CPU, memory and errors](../02-practitioner/P-058-promql-cpu-memory-error-queries.md) · [S-032 exporter memory leak](S-032-python-exporter-memory-leak.md) · [L-021 host observability standard](../04-lead/L-021-host-observability-standard-use-and-cardinality.md)
