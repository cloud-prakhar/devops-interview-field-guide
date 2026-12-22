# P-005 · Find the slow endpoint with CloudWatch Logs Insights

> “Users say checkout got slow about an hour ago, but the dashboards only show average latency, and it looks fine. Our app writes JSON request logs to CloudWatch Logs. Show me the queries you'd run to find out what's slow and whether errors went up.”

**ID:** P-005 · **Band:** Practitioner · **Technology:** AWS · **Style:** Hands-on · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You explain why an **average hides tail latency**, and you query **percentiles (p95/p99) over time buckets**, split by endpoint.
- You write correct Logs Insights queries: `filter`, `stats … by bin()`, `pct()`, plus `parse` when logs aren't JSON. You **compare against a baseline** window.
- You keep scans **cheap and targeted**: narrow time range and log groups, because Logs Insights charges by data scanned. Then you turn the finding into a durable metric or alarm.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“An average can stay flat while a small share of requests gets very slow, and those are the users complaining. So I'd look at percentiles.

In Logs Insights I'd pick only the checkout service's log group and the last three hours. Then:

`stats pct(latency_ms, 99) as p99, count(*) as requests by bin(5m)`

That shows when the tail went up and whether traffic changed at the same time. Next I'd group by `path` for the last hour to see *which* endpoint is slow. In parallel I'd count status codes of 500 and above per five minutes, and compare the error rate with the same hour yesterday.

If one endpoint, say `/api/payment/confirm`, went from 300 milliseconds to 2.5 seconds at p99 exactly when a deploy landed, that's my lead. I'd check that endpoint's downstream calls, look at a few slow requests by their request ID, and decide on rollback.

Afterwards I'd make it durable: a metric filter, or better, latency emitted as a metric, with a p99 alarm, so we don't rely on someone running queries.”

</details>

## How it works and why

**Why averages mislead.** Suppose 98% of requests take 200 ms and 2% take 5,000 ms. The average is 0.98 × 200 + 0.02 × 5,000 = **296 ms**, which looks fine. The p99 is **5,000 ms**: one in a hundred users waits five seconds. Percentiles describe what real users experience, and the Google SRE book recommends looking at the latency *distribution*, not just a mean.

**How Logs Insights works.** It queries log events in the log groups and time range you choose. For JSON log events it discovers fields automatically, so `latency_ms`, `status` and `path` are usable directly. Commands are piped:
- `fields` selects fields;
- `filter` keeps matching events;
- `parse` extracts fields from text using glob or regex patterns;
- `stats` aggregates (`count`, `avg`, `sum`, `pct(field, N)`, …) optionally `by` fields and `bin(5m)` time buckets; the `if(condition, a, b)` function turns a condition into a 0/1 field you can sum;
- `sort` and `limit` order and trim the output.

**Cost and limits.** AWS documents that Logs Insights charges by the amount of **uncompressed log data scanned**. Ten log groups × 7 days is far more expensive and slower than one log group × 3 hours. Start narrow and widen only if needed. Field indexes can reduce what's scanned for common filters.

**Investigation order (hypothesis-driven):**
1. *When* did it change? Plot p99 and the request count per 5 minutes.
2. *Where?* Group p99 by path for the bad window.
3. *Errors too?* Look at 5xx and timeout counts per bucket. Timeouts often show up as latency at the timeout value.
4. *Why?* Inspect slow examples (request ID, downstream timing fields) and line them up with deploys and dependency metrics.

The flow below follows that order from top to bottom. Each blue box is one query, and the amber box is where you correlate with changes.

```mermaid
flowchart TD
  Q1["Query 1: p99 and count by 5-minute bin"] -->|"Spike starts 14:05"| Q2["Query 2: p99 by path, 14:05 onwards"]
  Q2 -->|"/api/payment/confirm stands out"| Q3["Query 3: 5xx and timeout counts by bin"]
  Q3 -->|"Timeouts rose too"| Q4["Query 4: slowest requests with request_id and downstream_ms"]
  Q4 -->|"Correlate"| Corr{"Deploy or dependency change at 14:05?"}
  Corr -->|"Deploy at 14:03"| Act["Roll back, then confirm p99 recovers"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef decide fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef act fill:#dcfce7,stroke:#15803d,color:#14532d
  class Q1,Q2,Q3,Q4 q
  class Corr decide
  class Act act
```

## Worked example

**Assumed log line** (one JSON object per request):

```json
{"ts":"2026-12-21T14:07:12Z","service":"checkout","path":"/api/payment/confirm","status":200,
 "latency_ms":2480,"downstream":"payments-gw","downstream_ms":2390,"request_id":"r-7f3a"}
```

**Query 1: when did the tail move?** Log group `/app/checkout`, last 3 hours.

```text
fields latency_ms
| stats pct(latency_ms, 50) as p50, pct(latency_ms, 99) as p99, count(*) as requests by bin(5m)
| sort bin(5m) asc
```

Illustrative result: p50 steady at ~120 ms, p99 jumps from ~400 ms to ~2,600 ms at 14:05, and requests are flat. So it isn't a traffic surge.

**Query 2: which endpoint?** Time range 14:05 to now.

```text
stats pct(latency_ms, 99) as p99, count(*) as n by path
| sort p99 desc
| limit 10
```

Ignore paths with only a handful of requests (small `n`): a p99 from ten requests is noise.

**Query 3: errors and timeouts.**

```text
fields if(status >= 500, 1, 0) as is_error, if(latency_ms >= 3000, 1, 0) as is_slow
| stats sum(is_error) as errors, sum(is_slow) as near_timeout, count(*) as n by bin(5m)
```

**Query 4: inspect slow examples.**

```text
fields @timestamp, request_id, path, latency_ms, downstream, downstream_ms
| filter path = "/api/payment/confirm" and latency_ms > 2000
| sort latency_ms desc
| limit 20
```

**If logs are plain text instead**, for example `... path=/api/x status=200 dur=2480ms`:

```text
parse @message "path=* status=* dur=*ms" as path, status, dur
| stats pct(dur, 99) by bin(5m)
```

**Run it from the CLI** (useful in runbooks):

```bash
QID=$(aws logs start-query --log-group-name /app/checkout \
  --start-time "$(date -u -d '3 hours ago' +%s)" --end-time "$(date -u +%s)" \
  --query-string 'stats pct(latency_ms, 99) as p99 by bin(5m)' --query queryId --output text)
sleep 5; aws logs get-query-results --query-id "$QID" --query 'results[*][*].value' --output text
```

**Interpretation:** downstream_ms ≈ latency_ms for slow requests, so the time is spent in `payments-gw`, not in our code. Next step: check that dependency's health and the 14:03 deploy, which changed its client timeout or retry settings.

**What can go wrong:** `pct()` on a field that is sometimes a string (`"2480"`) silently drops those events. Check with `filter not isNumeric(latency_ms) | stats count(*)` and fix the logging format.

## What changes if…

**Follow-up:** “It turns out you need this every day. Running ad-hoc queries feels fragile. What would you build?”

<details>
<summary>Worked answer</summary>

Emit latency as a **metric**, not just a log field. Either publish it directly (CloudWatch Embedded Metric Format in the log line, or an OpenTelemetry metric), or create a **metric filter** on the log group. Metrics are cheap to keep, fast to graph and alarmable. Then:
- alarm on p99 latency per critical path with an M-of-N evaluation;
- alarm on the error *rate*, not the count;
- save the Logs Insights queries in the console, so the next on-call engineer starts from the same investigation path.

**Common mistake:** alarming on `avg(latency_ms)`. As the arithmetic above shows, a 2% tail at 5 seconds barely moves the average. Use percentile statistics for latency SLOs. Also make sure the metric uses the same window as the objective, for example the 99th percentile over 5 minutes.

</details>

## Practice and references

**Exercise:** Write one query that shows, per 5-minute bucket, the request count, the error rate as a percentage, and the p95 latency for `/api/cart`. Then say what pattern would suggest a *dependency* problem rather than a *capacity* problem.

<details>
<summary>Answer key</summary>

```text
filter path = "/api/cart"
| fields if(status >= 500, 1, 0) as is_error
| stats count(*) as n, 100 * sum(is_error) / count(*) as err_pct, pct(latency_ms, 95) as p95 by bin(5m)
```

A capacity problem usually shows latency and errors rising **with** request count, and on every endpoint. A dependency problem shows latency or errors rising at a **flat** request count, concentrated on the endpoints that call that dependency, often with `downstream_ms` close to the total latency.

</details>

**References**

- Official: [Analyzing log data with CloudWatch Logs Insights](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html) — Reading goal: note automatic JSON field discovery and that charges depend on uncompressed data scanned.
- Official: [Logs Insights `stats` command](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax-Stats.html) — Reading goal: learn `pct()` and `bin()` and the supported time units.
- Official: [Logs Insights `parse` command](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax-Parse.html) — Reading goal: practise glob and regex extraction for non-JSON logs.
- Study: [Google SRE book — Service Level Objectives](https://sre.google/sre-book/service-level-objectives/) — Reading goal: read why distributions and percentiles describe user experience better than means.

**Related:** [F-010 actionable CloudWatch alarms](../01-foundations/F-010-actionable-cloudwatch-alarms.md)
