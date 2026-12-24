# F-058 · This counter says 48,000. Is that a lot?

> “I run the query `http_requests_total` and get 48,000. My manager asks if that's a lot, and if the site is busier than this morning. What does that number mean, and which queries would answer the question?”

**ID:** F-058 · **Band:** Foundations · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** DevOps, SRE · **Domains:** Reliability, Performance · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **You recognise a counter:** it only goes up, and starts again at zero when the process restarts. The raw number means very little.
- **`rate()` turns a counter into “per second”,** and `sum by (…)` combines series.
- **You can tell a counter, a gauge and a histogram apart,** and choose a matching query.
- **You can explain the `[5m]`** and why a very short range returns nothing.
- **You don't panic about an empty result.** You check the labels and the range.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The name ends in `_total`, so it's a counter: the number of requests since that process started. 48,000 could be one busy hour, or three quiet weeks. If the application restarts, it goes back to zero. So the raw number doesn't answer anything.

What your manager wants is a speed. `rate(http_requests_total[5m])` looks at the last five minutes and gives the average number of requests per second. It also handles restarts correctly.

I'll get one result for each combination of labels: each server, route and status. To get one number for the site, I put `sum()` around it. If I want it by route, I write `sum by (route)`.

For ‘busier than this morning’, I'd run the same query with `offset 6h` to look six hours back, or simply draw it as a graph for the whole day.

Not everything is a counter. Memory in use is a gauge: it goes up and down, so I look at it directly, without `rate`. And response time is usually a histogram, which counts how many requests fell into each time bucket. From that, I can calculate for example the time that 95% of requests stay under.”

</details>

## How it works and why

**The three types you'll meet first.** There's a fourth, the *summary*, which you'll see less often.

| Type | Behaves like | Examples | Query it with |
| --- | --- | --- | --- |
| Counter | A car's odometer: only goes up, zero after a restart | Requests, errors, bytes sent | `rate()` or `increase()` |
| Gauge | A thermometer: goes up and down | Memory, queue length, temperature | Directly, or `max_over_time()` |
| Histogram | A row of boxes, each counting “up to this size” | Response time, request size | `histogram_quantile()` |

**Labels make series.** `http_requests_total{route="/checkout",status="200"}` and the same name with `status="500"` are two separate time series. A query with only the name returns all of them. Add filters in curly brackets:

- `{status="500"}` is exactly 500, `{status!="200"}` is anything else.
- `{status=~"5.."}` is a pattern: a 5 followed by any two characters, so all 5xx errors.

**How `rate(x[5m])` works.** The `[5m]` selects all the samples from the last five minutes. `rate` calculates the average increase per second between them, and corrects for restarts. It needs **at least two samples** in the range. With a scrape every 15 seconds, `[15s]` often holds just one, and the result is empty. A good habit is a range of at least four scrape intervals.

**First `rate`, then `sum`.** Each server's counter restarts on its own. `rate` can only see and correct a restart in a single series. If you add the counters first, the restart is hidden in the total, and the result is wrong.

The diagram follows one query from the inside to the outside, which is also how you should read it.

```mermaid
flowchart LR
  C["Raw counters<br/>4 series: 2 servers x 2 routes"] -->|"select 1 minute"| R["http_requests_total[1m]<br/>12 samples per series"]
  R -->|"rate()"| S["requests per second<br/>still 4 series"]
  S -->|"sum by (route)"| T["2 results<br/>/products 20.0, /checkout 20.0"]
  S -->|"sum()"| U["1 result<br/>40 requests per second"]
  classDef raw fill:#f1f5f9,stroke:#475569,color:#0f172a
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef out fill:#dcfce7,stroke:#15803d,color:#14532d
  class C raw
  class R,S step
  class T,U out
```

## Worked example

Real results from Prometheus 3.17.0. Two copies of a demo application get about 40 requests per second in total. The scrape interval is 5 seconds.

**1. The raw counters.** Four numbers that don't say much:

```text
http_requests_total{instance="checkout-a:8000", route="/products", status="200"} 854
http_requests_total{instance="checkout-a:8000", route="/checkout", status="200"} 910
http_requests_total{instance="checkout-b:8000", route="/checkout", status="200"} 810
http_requests_total{instance="checkout-b:8000", route="/products", status="200"} 846
```

**2. How busy is the site?**

```text
sum(rate(http_requests_total{job="checkout"}[1m]))
{}  40
```

**3. Which route?**

```text
sum by (route) (rate(http_requests_total{job="checkout"}[1m]))
{route="/products"}  20.04
{route="/checkout"}  19.96
```

**4. How long do requests take?** This is the *95th percentile*: 95% of requests were faster than this.

```text
histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket[1m])))
{route="/products"}  0.0475
{route="/checkout"}  0.29
```

So 95% of checkouts finish within about 0.29 seconds. `le` means “less than or equal”: it's the upper limit of each bucket, and you must keep it in the `sum by`. The value is an estimate, because Prometheus only knows the bucket and not the exact time.

**5. Two empty results, with different reasons:**

```text
http_requests_total{job="Checkout"}                      (empty result)
rate(http_requests_total{route="/checkout"}[5s])         (empty result)
```

The first has a capital letter in the label, and labels are case-sensitive. In the second, a 5-second range holds only one sample. Neither shows an error. That's why “no data” means “check the query” before it means “the site is down”.

**Queries to keep:**

```promql
increase(http_requests_total{route="/checkout"}[1h])     # about how many in the last hour
sum(rate(http_requests_total[5m] offset 6h))             # the same speed, six hours ago
topk(3, sum by (route) (rate(http_requests_total[5m])))  # the three busiest routes
max_over_time(node_load1[1h])                            # highest load in the last hour (gauge)
```

## What changes if…

**Follow-up:** “I used `increase(orders_total[1h])` and it says 118.7 orders. How can there be 0.7 of an order? Is Prometheus broken?”

<details>
<summary>Worked answer</summary>

No. Prometheus doesn't see each order. It sees the counter only at each scrape. The first and last samples rarely fall exactly on the edges of the hour, so it extends the trend to cover the full hour. That estimate can have decimals.

For “are orders dropping?” that's accurate enough. For an invoice or a sales report, it's the wrong tool. Count the rows in the orders database.

**Common mistake:** using `rate()` on a gauge, such as memory in use. `rate` treats every fall as a restart, so the result looks reasonable and is nonsense. For the trend of a gauge, use `deriv()`, or just draw it.

</details>

## Practice and references

**Exercise:** Say if each is a counter, gauge or histogram, then write the query:

1. `emails_sent_total`: emails per second over the last 10 minutes, over all servers.
2. `queue_messages_waiting`: the longest the queue has been in the last hour.
3. `http_requests_total`: requests per second that failed with 5xx, by server.
4. `job_duration_seconds_bucket`: the time that 90% of jobs stay under.

<details>
<summary>Answer key</summary>

1. Counter: `sum(rate(emails_sent_total[10m]))`
2. Gauge: `max_over_time(queue_messages_waiting[1h])`
3. Counter: `sum by (instance) (rate(http_requests_total{status=~"5.."}[5m]))`
4. Histogram: `histogram_quantile(0.9, sum by (le) (rate(job_duration_seconds_bucket[5m])))`

If you wrote `rate(sum(...))` for number 1, Prometheus returns a parse error, because `rate` needs a range of raw samples. That's helpful: it stops you from adding first.

For number 3, an empty result can simply mean that there were no errors.

</details>

**References**

- Official: [Metric types](https://prometheus.io/docs/concepts/metric_types/) — Reading goal: learn the four definitions and when not to use a counter.
- Official: [Query examples](https://prometheus.io/docs/prometheus/latest/querying/examples/) — Reading goal: read each example aloud as a normal sentence.
- Official: [Query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/) — Reading goal: compare `rate()`, `increase()` and `deriv()`.
- Study: [Querying basics](https://prometheus.io/docs/prometheus/latest/querying/basics/) — Reading goal: understand label matchers, range selectors and the section on staleness.

**Related:** [F-057 how Prometheus collects metrics](F-057-prometheus-architecture-exporters-scraping.md) · [P-058 PromQL for CPU, memory and errors](../02-practitioner/P-058-promql-cpu-memory-error-queries.md) · [S-033 choosing metric types when you write the code](../03-senior/S-033-python-metric-types-counter-gauge-histogram.md)
