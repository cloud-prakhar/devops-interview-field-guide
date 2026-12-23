# P-045 · A KQL alert on failed requests that doesn't cry wolf

> “Our web app sends telemetry to Application Insights. The team wants an alert when requests start failing, but the last attempt fired all day because of bots hitting pages that don't exist. Write the query and configure the alert so it catches real failures and stays quiet otherwise.”

**ID:** P-045 · **Band:** Practitioner · **Technology:** Azure · **Style:** Hands-on · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Know the data:** workspace-based Application Insights stores requests in the `AppRequests` table, with columns such as `TimeGenerated`, `OperationName`, `ResultCode`, `Success` and `DurationMs`.
- **Alert on a rate, not a count,** and decide what counts as a failure. 404s from scanners aren't your service failing.
- **Guard against small numbers:** one failure out of one request is 100%. Require a minimum request count.
- **Use the alert rule's settings properly:** evaluation frequency, aggregation granularity (window), split by dimensions (for example, per operation), and "number of violations" so a single bad window doesn't page anyone.
- **Test the logic on data before turning it on,** and route it through an action group with a runbook link.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The previous alert probably counted every request with `Success == false`, which includes 404s from bots. So the first step is deciding what a failure is: for most APIs, server errors (5xx) and timeouts, not client errors.

Then I'd alert on a failure *rate* per operation in five-minute bins, with a minimum volume, because 1 failure out of 2 requests on a quiet admin page isn't an incident. In KQL that's `summarize Total = count(), Failed = countif(...) by bin(TimeGenerated, 5m), OperationName`, then compute the percentage and keep bins with, say, at least 50 requests.

In the log search alert rule, I'd measure the failure percentage, split by `OperationName` so the alert says which endpoint broke, and set the threshold at 5%. I'd evaluate every 5 minutes and require 2 violations out of the last 3 periods, so one noisy window doesn't page anyone but a sustained problem does within about 10 minutes.

Before enabling it, I'd run the query over the last week to see how often it would have fired, and tune the threshold against real incidents. The action group would page on-call with a link to the runbook and the query.”

</details>

## How it works and why

**The table.** In workspace-based Application Insights, request telemetry is in `AppRequests`:
- `Success` (bool) says whether the application handled the request successfully;
- `ResultCode` (string) is the response code;
- `DurationMs` (real) is how long the request took;
- `OperationName` identifies the operation.

**The log search alert rule.** Its key settings, as documented:
- **Frequency of evaluation:** how often the query runs, from one minute to one day.
- **Measure and aggregation:** either count the rows the query returns, or aggregate a numeric column (Total, Average, Minimum, Maximum).
- **Aggregation granularity (window size):** the interval for aggregating records into one value.
- **Split by dimensions:** columns from the query results; each combination is monitored separately and alerts individually.
- **Number of violations:** for example, with a 5-minute granularity, alert only if three failures happened in the last hour. The query must return a datetime column for this.

**Why each design choice matters.**

| Choice | Problem it prevents |
| --- | --- |
| Exclude 4xx from "failed" | Bots and scanners trigger alerts all day |
| Rate, not count | Thresholds that break when traffic grows or shrinks |
| Minimum volume (`Total >= 50`) | 1 of 1 failing on a quiet page looks like 100% |
| Split by `OperationName` | "Something is failing" with no clue where |
| 2 violations out of 3 | One noisy window paging someone at 03:00 |

The diagram shows how a request becomes a page.

```mermaid
flowchart LR
  APP["Web app"] -->|"request telemetry"| AI["Application Insights<br/>(AppRequests table)"]
  AI -->|"query every 5 min"| RULE["Log search alert rule<br/>failure % per operation"]
  RULE -->|"> 5% and Total ≥ 50,<br/>2 of 3 windows"| AG["Action group"]
  RULE -->|"below threshold<br/>or low volume"| OK["No alert"]
  AG -->|"page + runbook link"| ONCALL["On-call engineer"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef rule fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef page fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef quiet fill:#dcfce7,stroke:#15803d,color:#14532d
  class APP,AI src
  class RULE rule
  class AG,ONCALL page
  class OK quiet
```

## Worked example

**The query** (KQL, written against the documented `AppRequests` schema):

```kusto
AppRequests
| where TimeGenerated > ago(15m)
| summarize Total = count(),
            Failed = countif(Success == false and not(ResultCode startswith "4"))
            by bin(TimeGenerated, 5m), OperationName
| where Total >= 50
| extend FailurePct = round(100.0 * Failed / Total, 1)
```

**Running it locally.** No Azure workspace was used. Instead I ran the query in the Kusto emulator, Microsoft's free local Docker container for the Kusto engine, against an hour of synthetic data in an `AppRequests` table with the same column names. The data:
- `POST /checkout`: 40 requests a minute, 1% failing, rising to 12% between minutes 30 and 45;
- `GET /admin/report`: one request every 10 minutes, with one failure at minute 20;
- `GET /wp-login.php`: 5 scanner requests a minute, all 404.

Real output. The lookback was widened from `ago(15m)` to `ago(60m)` to cover the whole synthetic hour, and minutes are counted from the start of that hour:

```text
rows ingested: 2706
== P-045 query, ago(60m) — columns: TimeGenerated, OperationName, Total, Failed, FailurePct
  bin  0  POST /checkout   Total 120  Failed  2  FailurePct   1.7
  bin  5  POST /checkout   Total 200  Failed  1  FailurePct   0.5
  ...
  bin 25  POST /checkout   Total 200  Failed  3  FailurePct   1.5
  bin 30  POST /checkout   Total 200  Failed 23  FailurePct  11.5  > 5
  bin 35  POST /checkout   Total 200  Failed 20  FailurePct  10.0  > 5
  bin 40  POST /checkout   Total 200  Failed 28  FailurePct  14.0  > 5
  bin 45  POST /checkout   Total 200  Failed  2  FailurePct   1.0
  ...
== P-045 query, ago(15m)
  bin 45  POST /checkout   Total 120  Failed  1  FailurePct   0.8
  bin 50  POST /checkout   Total 200  Failed  2  FailurePct   1.0
  bin 55  POST /checkout   Total 200  Failed  1  FailurePct   0.5
naive whole-hour failure % counting 404s: 14.5
```

What it shows:
- **The real incident is caught:** three consecutive breaching bins for `/checkout`, so "2 of 3" fires by the second bin, about 10 minutes in.
- **The quiet page doesn't page:** at minute 20 the admin page is 1 of 1 failing (100%), but `Total >= 50` removes it. It never appears in the output, and neither do the scanner requests (25 per bin).
- **The old approach was noise:** counting every `Success == false`, including scanner 404s, gives 14.5% for the whole hour, above the threshold all the time.
- **Partial bins:** `ago()` isn't aligned to bin boundaries, so the oldest bin in each run holds only part of its 5 minutes (Total 120 instead of 200). A partial bin has fewer requests, so its percentage is noisier. The `Total >= 50` floor limits how much that can matter.

**The alert rule** (syntax from `az monitor scheduled-query create --help` in Azure CLI 2.94.1; not created):

```bash
az monitor scheduled-query create -g rg-shop-prod -n "checkout-failure-rate" \
  --scopes <app-insights-resource-id> \
  --condition "avg FailurePct from 'FailRate' > 5 at least 2 violations out of 3 aggregated points" \
  --condition-query FailRate="<the query above>" \
  --window-size 5m --evaluation-frequency 5m --severity 2 \
  --action-groups <action-group-id>
```

The exact condition grammar is shown in the CLI help (`{avg,min,max,total,count} ["METRIC COLUMN" from] "QUERY_PLACEHOLDER" ... [at least MinTimeToFail violations out of EvaluationPeriod aggregated points]`). The grammar also has a `where DIMENSION includes VALUE` clause for dimensions; I'd set the split by `OperationName` and check the whole rule in the portal after creating it, because a mistake in the condition string is easy to miss.

## What changes if…

**Follow-up:** “Failures are fine, but users complain the site is slow. Extend the alert.”

<details>
<summary>Answer</summary>

Add a latency condition based on percentiles, not averages:
- **Query:** `summarize P95 = percentile(DurationMs, 95), Total = count() by bin(TimeGenerated, 5m), OperationName`, keeping the same minimum-volume filter.
- **Threshold from an objective:** for example, page if the 95th percentile for `/checkout` exceeds 800 ms for 2 of 3 windows, if that's what the service level objective (SLO) says users need.
- **Separate rules,** so the alert name says "slow" or "failing" without opening the query.
- **Consider burn-rate alerts** if the team has SLOs: alert on how fast the error budget is being used, with a fast window for paging and a slow window for tickets.

**Common mistake:** alerting on the average duration. A few very slow requests hide behind many fast ones, and the average moves too slowly to page on.

</details>

## Practice and references

**Exercise:** The `/health` endpoint is called every 10 seconds by the load balancer and never fails. It makes up 60% of requests. What does it do to a failure-rate alert that isn't split by operation, and how would you change the query?

<details>
<summary>Answer key</summary>

- **Effect:** it dilutes the rate. If `/checkout` is 30% of traffic and 20% of it fails, the overall failure rate is only about 6%, close to the threshold. A smaller real incident would never fire.
- **Fix:** exclude probes (`| where OperationName !in ("GET /health")`, or filter on synthetic sources) and split by `OperationName`, so each endpoint is judged on its own traffic.
- **Bonus:** if `/health` checks dependencies, alert on its failures separately, because it measures something different from user requests.

</details>

**References**

- Official: [AppRequests table reference](https://learn.microsoft.com/en-us/azure/azure-monitor/reference/tables/apprequests) — Reading goal: learn the columns, especially `Success`, `ResultCode` and `DurationMs`.
- Official: [Create or edit a log search alert rule](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-create-log-alert-rule) — Reading goal: understand measure, aggregation granularity, dimensions and number of violations.
- Official: [countif() aggregation function](https://learn.microsoft.com/en-us/kusto/query/countif-aggregation-function) — Reading goal: count conditional rows inside `summarize`.
- Official: [bin() function](https://learn.microsoft.com/en-us/kusto/query/bin-function) — Reading goal: group timestamps into fixed windows.
- Study: [Kusto emulator](https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-install) — Reading goal: run KQL locally on sample data (starting the container requires accepting Microsoft's licence terms).

**Related:** [L-039 Kubernetes platform SLOs and error budget policy](../04-lead/L-039-kubernetes-platform-slos-error-budget-policy.md)
