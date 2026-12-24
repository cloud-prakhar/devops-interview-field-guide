# S-057 · “No data”: find out where the metric got lost

> “The payments dashboard in Grafana says ‘No data’ since this morning. The team insists that the service is running. There was a Prometheus upgrade last night, a network policy change, and a new release of the service. Lead the investigation. How do you find the broken link without guessing?”

**ID:** S-057 · **Band:** Senior · **Technology:** Monitoring and Observability · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Networking · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You treat it as an incident:** if the dashboard is blind, the alerts probably are too. Someone checks the service another way.
- **You split the path in half,** starting with one query directly in Prometheus.
- **You read the scrape error literally.** Each message points to a different owner.
- **You separate “target down” from “target missing”.** `up == 0` finds only the first.
- **You know what changed in Prometheus 3** with content types.
- **You prevent it** with alerts on missing data, not only with a fix.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First question: are we blind on alerts as well? If the metrics are missing, an alert like ‘error rate over 5%’ can't fire. So one person verifies payments in another way, for example from the load balancer or with a test payment, while I look for the metric.

Then I'd cut the path in the middle. I run the simplest query, `up{job="payments"}`, directly in Prometheus. There are three possible answers.

If it's 1, scraping works. Then the problem is behind it: the query, a renamed metric or label, or Grafana with the wrong data source or variable.

If it's 0, the target is known, but the scrape fails. The Targets page gives the exact error. Connection refused is a wrong port or a dead process. A timeout looks like the network policy. 404 is the path. ‘Unsupported Content-Type’ fits the Prometheus upgrade, because version 3 is stricter there.

If there's no result at all, Prometheus doesn't know the target. Then it's discovery: a changed label, a selector, or a missing permission. This is the dangerous case, because an alert on `up == 0` stays silent too.

With three changes in one night, I'd use the times. When exactly was the last sample? And is it only payments, or also others? If only payments is missing, the upgrade is less likely than the release.

Afterwards, I'd add an `absent` alert for each important service, and a check of the number of targets after each change to Prometheus.”

</details>

## How it works and why

**The path of a sample has five links.** Each one fails in its own way:

1. **Expose:** the application shows the metric at `/metrics`.
2. **Discover:** Prometheus knows the address.
3. **Scrape:** the request works, in time, and in the right format.
4. **Keep:** relabelling and limits don't throw it away.
5. **Query:** the panel asks for the right name, labels, range and data source.

**A decision tree** that starts in the middle. Blue is a question, amber is an area to search, and red is the case that your alerts probably don't see.

```mermaid
flowchart TD
  S["Panel: No data"] -->|"first"| B["Second person checks the service<br/>another way: alerts may be blind"]
  S -->|"then, in Prometheus"| U{"up for this job?"}
  U -->|"1"| M{"Does the plain metric name<br/>return anything?"}
  U -->|"0"| E["Read the scrape error<br/>port, path, TLS, timeout, format, limit"]
  U -->|"no result"| D["Not discovered<br/>selector, label, permission, port name"]
  M -->|"no"| K["Renamed in the release,<br/>or dropped by relabelling"]
  M -->|"yes"| Q{"Does the panel's query<br/>work in Prometheus?"}
  Q -->|"no"| L["Labels, range too short,<br/>division without a partner"]
  Q -->|"yes"| G["Grafana: data source, variables,<br/>time range, permissions"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef area fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class S,U,M,Q q
  class E,K,L,G area
  class D,B bad
```

**What happens to old values?** When a scrape fails or a series disappears, Prometheus marks it as *stale*, and queries stop returning it soon after. So a graph ends within one or two scrapes. For exporters that send their own timestamps, the last value may stay visible for up to five minutes. The end of the line is therefore a good clue to the time of the fault.

**Prometheus 3 and content types.** Version 2 fell back to the text format if a target sent a missing or wrong `Content-Type`. Version 3 fails the scrape. The solution is to correct the header, or to set `fallback_scrape_protocol` for the job for a limited time.

## Worked example

**1. The error catalogue.** I built one broken target for each case with Prometheus 3.17.0. These are the real messages, with `up` at 0 each time:

| Message on the Targets page | Cause in the lab | Who can fix it |
| --- | --- | --- |
| `connect: connection refused` | Wrong port | Service team |
| `lookup checkout-c …: no such host` | Name doesn't exist | Service team, DNS |
| `server returned HTTP status 404 Not Found` | Wrong `metrics_path` | Service team |
| `context deadline exceeded` | The page took 8 s, the timeout was 4 s | Service team, or network if packets are dropped |
| `tls: first record does not look like a TLS handshake` | `scheme: https` for an HTTP port | Whoever changed the scheme |
| `received unsupported Content-Type "text/html" and no fallback_scrape_protocol specified for target` | A login or error page instead of metrics | Service team, or a proxy |
| `sample limit exceeded` | More samples than `sample_limit` | Service team: check cardinality |

A dropped packet and a slow page give the same message. Tell them apart with `curl` from the *Prometheus pod*:

```bash
kubectl -n monitoring exec prometheus-main-0 -c prometheus -- \
  wget -qO- -T 5 http://<pod-ip>:8000/metrics | head
```

**2. All failures at once,** without clicking through pages:

```bash
curl -s 'http://localhost:9090/api/v1/targets?state=active' \
  | jq -r '.data.activeTargets[] | select(.health!="up") | [.labels.job, .labels.instance, .lastError] | @tsv'
```

Use `state=dropped` for targets that discovery found, but relabelling removed.

**3. This incident, as an illustration.** The times are invented to show the reasoning:

| Time | Event or observation | What it tells us |
| --- | --- | --- |
| 01:10 | Prometheus upgraded from 2 to 3 | |
| 05:40 | Network policy changed | |
| 07:02 | Payments release 4.2 | |
| 07:03 | Last sample for payments | Not the upgrade, not the policy: both were hours earlier |
| 09:20 | `up{job="payments"}`: no result | Not discovered. A network problem would show 0 |
| 09:24 | Other jobs are complete | Prometheus and its permissions are fine |
| 09:26 | The release renamed the Service port from `http-metrics` to `metrics` | The ServiceMonitor still asks for the old name |

**Hypothesis:** the renamed port. **Test:** change the name in the ServiceMonitor. **Confirmed** when `up` shows 1 for all pods and new samples arrive. **Rollback:** undo that one change, since the service itself isn't affected.

The gap from 07:03 stays forever. Prometheus can't scrape the past. For the report about that period, use the load balancer's numbers.

**4. When scraping works and the panel is still empty:**

| Query | Result in the lab | Reason |
| --- | --- | --- |
| `rate(x[5s])` at a 5 s interval | Empty | Only one sample in the range |
| `{job="Checkout"}` | Empty | Labels are case-sensitive |
| `errors / all` with no errors | Empty | The error series doesn't exist |
| Panel with `[$__interval]` | 0 points | Range shorter than two scrapes |
| The same with `[$__rate_interval]` | 23 points | Grafana chose 20 s |

**5. Prevention:**

```yaml
- alert: PaymentsMetricsMissing
  expr: absent(up{job="payments"})          # not discovered at all
  for: 5m
  labels: {severity: critical}
- alert: TargetsDisappeared
  expr: count by (job) (up) < 0.7 * count by (job) (up offset 1h)
  for: 15m
  labels: {severity: warning}
```

The second rule catches a partial loss, but not a job that has gone completely, because then nothing is left to compare. You need both. In CI, check that the Service port and the ServiceMonitor have the same name.

## What changes if…

**Follow-up:** “All targets are up, the query is right, but every graph has short gaps every few minutes, for many services. What now?”

<details>
<summary>Worked answer</summary>

Many services at once means a shared cause, so I'd look at Prometheus itself:

- **Scrapes that take too long.** Compare `scrape_duration_seconds` with the timeout. If many are slow at the same time, Prometheus may be short of CPU.
- **Restarts.** `changes(process_start_time_seconds{job="prometheus"}[6h])`. If it's killed for lack of memory, there's a gap while it reads its write-ahead log.
- **Two replicas behind a load balancer.** Each one has different gaps, and the graph changes with every refresh. That's typical if reloading the page makes the gap move. Query one replica, or deduplicate with Thanos.
- **Clocks.** If the clock of the browser, Grafana or Prometheus is wrong, the newest minutes seem to be missing. See [S-021](S-021-time-sync-and-clock-skew.md).
- **Scrape interval against query range.** With a 60-second interval, `rate(x[1m])` works only sometimes.

**Common mistake:** connecting the gaps in Grafana with *Connect null values*, so that the graph looks nice. The gap is information. Hiding it also hides the next restart of Prometheus.

</details>

## Practice and references

**Exercise:** After a deployment, `up{job="orders"}` is 1 for all six pods, but `sum(rate(orders_created_total[5m]))` is empty. `curl` on a pod shows `orders_created_total 5120`. Give three explanations that fit *all* of these facts, and the one query or command that separates them.

<details>
<summary>Answer key</summary>

The scrape works, and the metric is on the page. So it's lost in step 4 or 5:

1. **`metric_relabel_configs` drops it.** The scrape is successful, and samples are removed afterwards. Compare `scrape_samples_scraped` with `scrape_samples_post_metric_relabeling`. If the second is smaller, something is removed.
2. **The metric is new,** and there's only one sample so far. `rate` needs two. The plain query `orders_created_total` returns values. Wait for one more interval.
3. **You're asking another Prometheus,** for example the wrong data source or a different shard. The plain query is empty, but both scrape numbers are equal. Check on the instance whose Targets page shows the job.

**The one step that separates them:** run the plain name `orders_created_total` on the Prometheus that shows the six targets. A value means explanation 2, or a wrong data source before. Empty means explanation 1, confirmed with the two scrape numbers.

“The service is down” doesn't fit: `curl` returned a value.

</details>

**References**

- Official: [Jobs and instances](https://prometheus.io/docs/concepts/jobs_instances/) — Reading goal: learn the automatic series, such as `up` and `scrape_samples_post_metric_relabeling`.
- Official: [Prometheus 3 migration guide](https://prometheus.io/docs/prometheus/latest/migration/) — Reading goal: read “Scrape protocols”, and note other changes that affect queries.
- Official: [HTTP API: targets](https://prometheus.io/docs/prometheus/latest/querying/api/) — Reading goal: find active and dropped targets, and compare discovered labels with final labels.
- Official: [Querying basics: staleness](https://prometheus.io/docs/prometheus/latest/querying/basics/) — Reading goal: understand when a series disappears from results.
- Official: [Prometheus Operator troubleshooting](https://prometheus-operator.dev/docs/platform/troubleshooting/) — Reading goal: check a ServiceMonitor step by step.
- Study: [Effective troubleshooting (Google SRE book)](https://sre.google/sre-book/effective-troubleshooting/) — Reading goal: compare its approach of dividing the system with the decision tree above.

**Related:** [S-056 Kubernetes monitoring design](S-056-kubernetes-monitoring-prometheus-operator-design.md) · [F-059 what Grafana stores](../01-foundations/F-059-grafana-data-sources-dashboards-deleted.md) · [P-058 queries that lie](../02-practitioner/P-058-promql-cpu-memory-error-queries.md) · [S-032 exporter runs out of memory](S-032-python-exporter-memory-leak.md)
