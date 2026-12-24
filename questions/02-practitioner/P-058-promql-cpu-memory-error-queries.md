# P-058 · Three PromQL queries that look right and lie

> “A colleague wrote three panels for our service: CPU, memory and error rate. The error rate shows 100%, but customers are happy. The CPU panel shows 0.4 and nobody knows of what. Review the queries with me and write versions we can trust for alerts.”

**ID:** P-058 · **Band:** Practitioner · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** SRE, DevOps · **Domains:** Performance, Reliability · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **You know how two sets of series are matched in a division.** This explains the 100%.
- **`rate` first, then `sum`, then divide.** And never an average of percentages.
- **You give a unit to each number:** cores, share of the limit, bytes.
- **You choose the memory metric that fits the question.** Containers and hosts differ.
- **You know what happens with no errors and no traffic:** an empty result and a division by zero.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with the 100%, because it's a classic. The query is probably the rate of 5xx divided by the rate of all requests, without a `sum`. PromQL divides series with *identical* labels. The series with status 500 on the left only finds the one with status 500 on the right. So it divides the errors by themselves: always 1. The fix is to add up both sides first, so that the status label disappears, and then divide.

If I want it by service, I write `sum by (service)` on both sides. And I don't average percentages over servers. One server with ten requests would count as much as one with ten thousand.

CPU: `rate` of a CPU seconds counter gives seconds per second, so cores. 0.4 means 0.4 of a core. To know if that's a lot, I divide by the limit, for containers, or by the number of processors, for a host.

Memory is a gauge, so no `rate`. For a host I use MemAvailable. For a container, `container_memory_working_set_bytes` divided by the limit, because that's the value the kubelet looks at.

For alerts, two edge cases. If there were no errors yet, the 5xx series may not exist, so the result is empty instead of zero. For an alert that's fine, because empty doesn't fire. For a dashboard I add `or vector(0)`. And with nearly no traffic, one failure out of two is 50%, so I'd also require a minimum number of requests.

Finally, I'd test the rule with `promtool`, with data where I know the answer.”

</details>

## How it works and why

**Matching is the key idea.** For `left / right`, Prometheus takes each series on the left and looks for one on the right with exactly the same labels. No partner means no result, and no error message.

The diagram shows both versions with the same data. In the red version, each error series finds only itself. In the green version, the sums have no labels left, so there's exactly one pair.

```mermaid
flowchart TB
  subgraph W["Without sum: always 100%"]
    L1["errors: instance a, status 500<br/>50 per min"] -->|"same labels"| R1["all: instance a, status 500<br/>50 per min"]
    R1 -->|"50 / 50"| X1["1 = 100%"]
    R2["all: instance a, status 200<br/>950 per min"] -->|"no partner"| X2["dropped silently"]
  end
  subgraph C["With sum: correct"]
    L3["sum of errors<br/>60 per min"] -->|"no labels left"| R3["sum of all<br/>1,020 per min"]
    R3 -->|"60 / 1,020"| X3["0.059 = 5.9%"]
  end
  classDef inp fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class L1,R1,R2,L3,R3 inp
  class X1,X2 bad
  class X3 good
```

**Units, so that a number means something:**

| Query | Unit | A useful comparison |
| --- | --- | --- |
| `rate(node_cpu_seconds_total{mode!="idle"}[5m])` | Cores, per processor and mode | Average over processors: share of the host |
| `rate(container_cpu_usage_seconds_total[5m])` | Cores used by a container | CPU limit or request |
| `node_memory_MemAvailable_bytes` | Bytes | `MemTotal` |
| `container_memory_working_set_bytes` | Bytes | Memory limit |

**Why not `container_memory_usage_bytes`?** It includes file cache that the kernel can give back, so it often sits near the limit without any danger. The *working set* leaves out the inactive file cache.

**Choosing the range.** A short range reacts fast and jumps around, and a long one is calm and late. `[5m]` is a good start for alerts. For Grafana panels, use `$__rate_interval`, so that zooming doesn't produce empty graphs. Always include at least four scrapes.

**`rate` or `irate`?** `irate` uses only the last two samples. The documentation recommends it only for graphs of fast-moving counters, and `rate` for alerts.

## Worked example

**1. The comparison, with known data.** I gave `promtool` two servers. Server *a* handles 950 good and 50 bad requests a minute, server *b* 10 good and 10 bad ones. The true value is 60 / 1,020 = 5.9%.

| Query (shortened) | Result | Verdict |
| --- | --- | --- |
| `rate(r{status=~"5.."}[5m]) / rate(r[5m])` | 1 and 1 | Wrong: errors divided by themselves |
| `avg(` ratio per server `)` | 0.275 | Wrong: the tiny server counts as much as the big one |
| `sum(rate(r{status=~"5.."}[5m])) / sum(rate(r[5m]))` | **0.0588** | Correct |

**2. Without any errors,** using a series where only status 200 exists:

| Query | Result |
| --- | --- |
| `sum(rate(q{status=~"5.."}[5m])) / sum(rate(q[5m]))` | Empty |
| `(sum(rate(q{status=~"5.."}[5m])) or vector(0)) / sum(rate(q[5m]))` | 0 |

`vector(0)` has no labels, so this works only for a total. With `sum by (route)`, use a different method: let the application create its counters with the value 0 when it starts. The Prometheus documentation recommends exactly that.

**3. The reviewed panels:**

```promql
# CPU: share of the host that is busy
1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m]))

# CPU: container usage as a share of its limit
sum by (namespace, pod, container) (rate(container_cpu_usage_seconds_total{container!=""}[5m]))
  / sum by (namespace, pod, container) (kube_pod_container_resource_limits{resource="cpu"})

# Memory: container working set as a share of its limit
max by (namespace, pod, container) (container_memory_working_set_bytes{container!=""})
  / max by (namespace, pod, container) (kube_pod_container_resource_limits{resource="memory"})

# Errors by route, worst first
topk(5,
  sum by (route) (rate(http_requests_total{job="checkout",status=~"5.."}[5m]))
    / sum by (route) (rate(http_requests_total{job="checkout"}[5m])))
```

The container queries need cAdvisor metrics from the kubelet and kube-state-metrics. `container!=""` removes the totals for the whole pod. Without it, everything is counted twice. I ran the host and error queries in the lab. The container queries follow the metric documentation, and I didn't run them for this article.

**4. The alert, with protection against low traffic:**

```yaml
- alert: CheckoutHighErrorRatio
  expr: |
    sum(rate(http_requests_total{job="checkout",status=~"5.."}[5m]))
      / sum(rate(http_requests_total{job="checkout"}[5m])) > 0.05
    and
    sum(rate(http_requests_total{job="checkout"}[5m])) > 1
  for: 5m
  labels: {severity: critical}
  annotations:
    summary: "Checkout is failing {{ $value | humanizePercentage }} of requests"
```

I tested the version without the traffic condition with 10% errors from minute 9: silent at minute 14, firing at minute 20, with the text “Checkout is failing 10% of requests”.

**5. See who's failing.** Join the error rate with a version label from another metric:

```promql
sum by (version) (
  rate(http_requests_total{status=~"5.."}[5m]) * on (instance) group_left (version) app_build_info
)
```

`on (instance)` says which label must match, and `group_left (version)` copies the version to the result. `app_build_info` always has the value 1, so the multiplication changes nothing.

## What changes if…

**Follow-up:** “The alert expression is right. Last night the whole service was down for 20 minutes and the alert never fired. Why?”

<details>
<summary>Worked answer</summary>

If the service is completely down, it doesn't count any requests, not even failed ones. The `rate` becomes empty, or the traffic is zero and the result is `NaN`. A comparison with either of them is never true, so there's no alert.

An error ratio can only judge requests that somebody counted. I'd add:

- **`absent(up{job="checkout"})`**, for when all targets have disappeared from the configuration or discovery, and **`up{job="checkout"} == 0`**, for targets that don't answer. Both are needed: `up == 0` finds nothing if there are no targets left. I tested the first with a job that didn't exist, and it fired.
- **A probe from outside,** which doesn't depend on the application's own counters.
- **The error rate from the load balancer,** which still counts when the application can't.

**Common mistake:** adding `or vector(0)` to the *whole* alert expression. It turns “I have no data” into “everything is fine”, and hides exactly this outage.

</details>

## Practice and references

**Exercise:** Find the mistake in each query, and correct it:

1. `rate(sum by (job) (http_requests_total)[5m:15s])`
2. `rate(node_memory_MemAvailable_bytes[5m])`
3. `histogram_quantile(0.99, sum by (route) (rate(http_request_duration_seconds_bucket[5m])))`
4. `avg(node_filesystem_avail_bytes / node_filesystem_size_bytes) < 0.1`

<details>
<summary>Answer key</summary>

1. **It adds before `rate`.** The subquery makes it valid, but if one server restarts, the *sum* falls, and `rate` treats that as a restart of everything. The result jumps far too high. Correct: `sum by (job) (rate(http_requests_total[5m]))`.
2. **Memory is a gauge.** Use the value directly, or `deriv(node_memory_MemAvailable_bytes[30m])` for the trend.
3. **`le` is missing** from `sum by`. Without bucket limits, no percentile can be calculated, and the result is empty. Correct: `sum by (le, route) (…)`.
4. **The average hides the full disk.** With ten disks, one can be at 0% free while the average is fine. Leave out `avg`, and you get one alert for each disk that's really full.

The pattern in 1 and 4 is the same: adding up or averaging too early removes the information you need.

</details>

**References**

- Official: [Operators and vector matching](https://prometheus.io/docs/prometheus/latest/querying/operators/) — Reading goal: understand one-to-one matching, `on`, and `group_left`.
- Official: [Query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/) — Reading goal: compare `rate`, `irate` and `absent`.
- Official: [Instrumentation: avoid missing metrics](https://prometheus.io/docs/practices/instrumentation/) — Reading goal: see why counters should start at 0.
- Official: [Unit testing for rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) — Reading goal: check a query against data where you know the answer.
- Study: [Histograms and summaries](https://prometheus.io/docs/practices/histograms/) — Reading goal: learn why percentiles can't be averaged.

**Related:** [F-058 metric types and first queries](../01-foundations/F-058-prometheus-metric-types-first-promql.md) · [S-033 counter, gauge or histogram](../03-senior/S-033-python-metric-types-counter-gauge-histogram.md) · [S-017 CPU throttling while CPU looks idle](../03-senior/S-017-p99-latency-spikes-from-cpu-throttling.md) · [P-005 the same questions in CloudWatch Logs Insights](P-005-logs-insights-latency-and-errors.md)
