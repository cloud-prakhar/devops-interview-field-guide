# S-032 · A Python metrics exporter keeps getting OOMKilled

> “A small Python service that exposes Prometheus metrics restarts every few hours with OOMKilled. Its memory climbs steadily from start-up, and Prometheus scrapes of it have started timing out. Walk me through finding and fixing the leak.”

**ID:** S-032 · **Band:** Senior · **Technology:** Python · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance · **Also:** Kubernetes, Monitoring and Observability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Steady growth plus slow scrapes points to label cardinality** before anything else. Each new label value creates a series that the client library keeps for the life of the process.
- **Check the series count before reading code:** how many lines `/metrics` returns, which metric names dominate, and which label has the most distinct values.
- **Use `tracemalloc` snapshots compared over time** to show where Python memory grows, and know that tracemalloc's own overhead inflates RSS while it runs.
- **The fix is a bounded label:** a route template instead of a raw path, an allow-list, or dropping the label. Raising the memory limit doesn't fix it.
- **Guard against recurrence:** a scrape `sample_limit`, an alert on the series count, and a code review rule for labels.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Memory rising steadily from start-up, plus scrapes getting slower, tells me the process is accumulating something it also serialises on every scrape. In an exporter, the usual suspect is metric series.

To mitigate first, I'd keep it running by restarting it. If Prometheus is struggling, I'd add a `sample_limit` on the scrape job, so a runaway target fails its own scrape instead of overloading Prometheus.

Then I'd confirm. I'd curl `/metrics` and count the non-comment lines, then group them by metric name and look at the labels. If I see `app_requests_total{path="/orders/100123"}`, `{path="/orders/100124"}` and so on, that's it: each order ID creates a new labelled child. The client library keeps every child for the life of the process and writes all of them on every scrape. Memory and scrape time both grow with the number of distinct IDs seen.

If the metrics looked fine, I'd use `tracemalloc`. Take a snapshot after warm-up, another after some traffic, and `compare_to` them by line number. The top lines show which code is allocating the growth. I'd do that in staging or for a short window, because tracemalloc adds a lot of overhead.

The fix is to bound the label: map the path to its route template, like `/orders/{id}`, before using it as a label, and map anything unknown to `other`. In my reproduction, that took 110,000 requests from 763 MB and a 13-second, 190 MB scrape down to 23 MB and 40 sample lines.

To stop it recurring, I'd alert on `scrape_samples_scraped` per target, keep `sample_limit` in place, and add a review rule: no IDs, emails or raw URLs in labels.”

</details>

## How it works and why

**Why labels leak memory.** In the Prometheus Python client, `metric.labels(...)` returns a child for that exact combination of label values, creating it the first time. Nothing expires children automatically. A counter child and a histogram child per value mean every distinct path permanently adds objects, and adds lines to every scrape. In the test below, each new path added 20 sample lines: the counter, its `_created` line, and the histogram's buckets, `_count`, `_sum` and `_created`.

**Prometheus guidance.** The naming page says not to use labels for high-cardinality dimensions such as user IDs, email addresses or other unbounded sets. The instrumentation page says each label set is an extra time series with RAM, CPU, disk and network costs. As a general guideline, keep a metric's cardinality below 10.

**Finding it.**

| Step | Command or tool | What you learn |
| --- | --- | --- |
| Count series | `curl -s :8000/metrics \| grep -vc '^#'` | Total sample lines; compare with yesterday |
| Find the metric | `grep -v '^#' \| cut -d'{' -f1 \| sort \| uniq -c \| sort -rn \| head` | Which metric names dominate |
| Find the label | Look at a few lines of the top metric | Which label has unbounded values |
| From Prometheus | `scrape_samples_scraped{job="..."}` | Growth over time per target |
| Python memory | `tracemalloc` snapshots + `compare_to(..., "lineno")` | Which lines allocate the growth |

**tracemalloc.** The docs show the pattern: take a snapshot, run the suspect code, take a second snapshot, then call `snapshot2.compare_to(snapshot1, 'lineno')` and print the top differences. It traces every allocation, so it slows the process and uses extra memory. Run it briefly, or reproduce the problem offline.

**Guardrails.** In the Prometheus scrape configuration, `sample_limit` treats the whole scrape as failed if more samples than the limit are present after relabelling. That protects Prometheus, and the failed scrape becomes your alert.

The diagram traces one request through the leaky and fixed paths. Raw paths create a new child for every ID, which grows memory and the scrape; templated routes reuse a few children.

```mermaid
flowchart LR
  R["request /orders/100123"] -->|"label = raw path"| N["new child per ID<br/>kept forever"]
  N -->|"every scrape writes all"| S["2.2M lines, 190 MB<br/>12.75 s scrape"]
  N -->|"objects accumulate"| O["RSS climbs → OOMKilled"]
  R -->|"label = route template"| T["/orders/{id}<br/>existing child"]
  T -->|"bounded"| F["40 lines, RSS flat"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef req fill:#dbeafe,stroke:#2563eb,color:#172554
  class R req
  class N,S,O bad
  class T,F ok
```

## Worked example

**A reproduction** (real runs, Python 3.12, prometheus_client 0.27.0). Requests alternate between `/orders/<id>` and `/users/<id>/cart`, each with a new ID. Each request increments a counter labelled `method, path, code` and observes a histogram labelled `method, path`.

```python
ROUTE = [(re.compile(r"^/orders/\d+$"), "/orders/{id}"), (re.compile(r"^/users/\d+/cart$"), "/users/{id}/cart")]

def label_for(path):
    if MODE == "raw":
        return path                 # the bug
    for rx, tmpl in ROUTE:
        if rx.match(path):
            return tmpl
    return "other"                  # unknown paths can't add series
```

RSS from `/proc/self/status`, measured without tracemalloc running:

```text
raw   requests=  30000 rss=   230 MB series=  600000 scrape=  51.6 MB in 3.66s
raw   requests= 110000 rss=   763 MB series= 2200000 scrape= 189.7 MB in 12.75s
route requests=  30000 rss=    23 MB series=      40 scrape=   0.0 MB in 0.00s
route requests= 110000 rss=    23 MB series=      40 scrape=   0.0 MB in 0.00s
```

With raw paths, memory and scrape time grow with every new ID. A typical 10-second scrape timeout would already fail at 110,000 requests. With route templates, both stay flat.

**What tracemalloc showed** (real run, comparing a snapshot after 10,000 requests with one after 110,000, raw mode):

```text
top allocation growth:
   <venv>/lib/python3.12/site-packages/prometheus_client/exposition.py:367: size=181 MiB (+181 MiB), count=1 (+1), average=181 MiB
   <venv>/lib/python3.12/site-packages/prometheus_client/values.py:25: size=157 MiB (+143 MiB), count=3740000 (+3400000), average=44 B
   <venv>/lib/python3.12/site-packages/prometheus_client/metrics.py:671: size=152 MiB (+138 MiB), count=3410000 (+3099999), average=47 B
```

The top line is the scrape output itself, one 181 MiB string. The next two are millions of small value and child objects inside the client library. Your own code doesn't appear, because it only calls `.labels()`, but the counts point straight at labelled children. With tracemalloc enabled, RSS in the same run reached about 3.1 GB, four times the untraced figure. That's why tracemalloc belongs in a reproduction or a short window, not left on in production.

## What changes if…

**Follow-up:** “The team says they genuinely need per-customer request counts for billing. There are 40,000 customers. Can't they just keep the label?”

<details>
<summary>Answer</summary>

Not in this metrics pipeline. 40,000 customers × routes × status codes × histogram buckets is millions of series per instance, multiplied by every replica. Billing data also has different needs from monitoring: it must be exact and complete, and kept for a long time. Prometheus is built for neither.

Better options:
- **Emit an event or log line per request** with the customer ID, and aggregate it in a data pipeline or warehouse built for high-cardinality data.
- **Keep the metrics bounded**, labelled by route, status and maybe a customer *tier* (a handful of values), for alerting and dashboards.
- **If a few customers really need live dashboards**, use an explicit allow-list label, such as the top 20 accounts or `other`.

**Common mistake:** raising the pod memory limit and the scrape timeout until the alerts stop. Memory still grows with every new customer or ID. The exporter fails again later, and Prometheus, which stores every one of those series too, takes the damage next.

</details>

## Practice and references

**Exercise:** You inherit an exporter with 15 metrics. Without reading its code, find which metric and which label are responsible for most of its series, using only `curl` and shell tools against `/metrics`. Write the commands and say what output would confirm a cardinality problem.

<details>
<summary>Answer key</summary>

```bash
# 1. Total sample lines
curl -s localhost:8000/metrics | grep -vc '^#'
# 2. Lines per metric name, largest first
curl -s localhost:8000/metrics | grep -v '^#' | cut -d'{' -f1 | cut -d' ' -f1 | sort | uniq -c | sort -rn | head
# 3. Distinct values of one label on the top metric
curl -s localhost:8000/metrics | grep '^app_requests_total{' | grep -o 'path="[^"]*"' | sort -u | wc -l
```

A cardinality problem shows up as one metric (or one histogram's `_bucket` lines) holding most of the lines, and one label with thousands of distinct values that look like IDs, timestamps or raw URLs. Run the commands again a few minutes later: if the counts keep rising with traffic, it's unbounded.

Real run on the raw-mode reproduction after 500 requests: step 1 printed `10000`, step 2 listed `7500 app_request_duration_seconds_bucket` first (15 bucket lines for each path), and step 3 printed `500`, one distinct `path` per request served.

This runs locally with no cost.

</details>

**References**

- Official: [Prometheus metric and label naming](https://prometheus.io/docs/practices/naming/) — Reading goal: read why high-cardinality labels such as user IDs are discouraged.
- Official: [Prometheus instrumentation: labels](https://prometheus.io/docs/practices/instrumentation/) — Reading goal: understand the cost of every label set, and the guideline to keep cardinality low.
- Official: [Prometheus scrape configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/) — Reading goal: find `sample_limit` and what happens when it is exceeded.
- Official: [Python tracemalloc](https://docs.python.org/3/library/tracemalloc.html) — Reading goal: take snapshots and compare them by line number.
- Official: [Kubernetes: assign memory resources](https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/) — Reading goal: see how a container exceeding its limit is shown as OOMKilled.
- Study: [Prometheus Python client: labels](https://prometheus.github.io/client_python/instrumenting/labels/) — Reading goal: see how labelled children are created, and how `remove()` deletes one.

**Related:** [S-057 missing metrics and failed scrapes](S-057-missing-metrics-failed-scrapes-no-data.md) · [P-033 GIL, threads, asyncio or processes](../02-practitioner/P-033-python-gil-threads-asyncio-processes.md) · [L-021 host observability standard](../04-lead/L-021-host-observability-standard-use-and-cardinality.md)
