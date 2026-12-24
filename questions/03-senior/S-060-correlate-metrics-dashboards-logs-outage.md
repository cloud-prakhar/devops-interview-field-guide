# S-060 · One in five checkouts fails: use metrics, dashboards and logs together

> “It’s 10:27. An alert says that about 20% of checkouts fail. CPU is low, all pods are running, and the database team says the database is fine. You have Prometheus, Grafana and Kibana. Walk me through the next fifteen minutes: what do you look at, in which order, and when do you act?”

**ID:** S-060 · **Band:** Senior · **Technology:** Monitoring and Observability · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance, Databases · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You keep mitigation and diagnosis apart.** Rolling back needs a good suspicion, not a complete explanation.
- **You compare instead of staring:** route, version, instance, zone. The 20% is an average that hides a pattern.
- **Metrics narrow it down, logs explain it.** You change over with time, labels and trace ID.
- **You distinguish facts, hypotheses and what you've ruled out,** and say so aloud.
- **You confirm the recovery** with the same signal that raised the alarm.
- **You find out why it got to production,** not only the wrong setting.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd declare an incident, name one person to coordinate, and start a timeline. 20% of checkouts is money.

First minute, the size: since when, and only checkout or everything? In Grafana I'd have an error rate by route, with markers for deployments. If there was a release just before the errors began, that's my main suspicion.

Then I'd compare. 20% overall could mean that everybody fails sometimes, or that one part fails very often. So I split by version. If the new version fails at 44% and the old one at zero, I have enough to act. I'd roll back now. I don't need to know why yet.

While that's running, I look for the reason. In Kibana I filter for the same time, service and version, level error, and group by message. If there's one message like ‘pool exhausted, waited 1000 ms, size 2’, it's clear: the new version has only two database connections. That also explains the other facts. The CPU is low because requests are waiting, not working. And the database team is right, because it's *our* pool that is full, not their database.

Then I check the recovery: the error ratio at zero, latency back to normal, and no new error logs. An empty error query isn't proof on its own. I also want to see traffic.

And afterwards: why did a pool size of two reach production? Probably a changed default. The lasting fix is a canary that's compared with the old version automatically, and an alert on pool usage.”

</details>

## How it works and why

**Each tool answers one question:**

| Question | Tool | Why this one |
| --- | --- | --- |
| How bad, since when? | Prometheus alert, Grafana | Complete numbers for all requests |
| What do the failures have in common? | PromQL by label | Comparing groups takes seconds |
| Why do they fail? | Kibana | The reason is in the text |
| Is one request typical? | Trace ID in the logs | Follows one case through all services |
| Did it work? | The same graph as at the beginning | Same measure before and after |

**What links them.** Without these, you search by hand:

- the same names in both worlds: `service`, `version`, `environment`;
- a `trace_id` in each log line;
- synchronised clocks and UTC;
- a metric that carries the version, such as `app_build_info`;
- deployment markers in Grafana.

**The process.** Red is the damage, blue is narrowing down, green is action. Note that the green path branches off *before* the logs have been searched.

```mermaid
flowchart TD
  A["Alert: 22% of checkouts fail"] -->|"minute 1"| B{"Which route?<br/>Since when?"}
  B -->|"only /checkout, since 10:26"| C{"Split by version"}
  C -->|"1.9.0: 44%, 1.8.0: 0%"| D["Enough evidence to act"]
  D -->|"mitigate"| R["Roll back 1.9.0"]
  D -->|"in parallel"| E["Logs: same time, version, level ERROR"]
  E -->|"one message, 429 times"| F["Pool exhausted, size=2"]
  F -->|"check with a metric"| G["Pool usage 100%, CPU 14%"]
  R -->|"verify"| V["Error ratio 0 and traffic normal"]
  G -->|"explains all facts"| P["Postmortem: why was the pool 2?"]
  V -->|"close incident"| P
  classDef hurt fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef look fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef act fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef learn fill:#fef3c7,stroke:#d97706,color:#78350f
  class A hurt
  class B,C,E,F,G look
  class D,R,V act
  class P learn
```

**Why low CPU isn't a sign of health.** A request that waits for a connection doesn't use the processor. Limits such as pools, locks and queues can bring down a service whose machine is nearly idle. Look for a measure of *waiting* or *fullness*, not only of work.

## Worked example

I reproduced this incident: two copies of a checkout service, about 20 checkouts per second each, scraped by Prometheus, with logs through Filebeat and Logstash. At 10:26:20 UTC I replaced one copy with version 1.9.0, whose connection pool had been reduced from 20 to 2. All values are real. The times are shorter than in production.

**1. Which route?**

```text
sum by (route) (rate(http_requests_total{status=~"5.."}[30s])) / sum by (route) (rate(http_requests_total[30s]))
{route="/checkout"}  0.219
```

**2. Which version?** The request metric has no version. The join brings it in through `instance`:

```promql
  sum by (version) (rate(http_requests_total{route="/checkout",status=~"5.."}[30s])
      * on (instance) group_left (version) app_build_info)
/ sum by (version) (rate(http_requests_total{route="/checkout"}[30s])
      * on (instance) group_left (version) app_build_info)
```

```text
{version="1.9.0"}  0.440        (1.8.0 has no errors, and therefore no result)
```

**3. Both copies get the same traffic,** so it isn't the load balancer:

```text
{instance="checkout-a:8000"}  20.1 requests per second
{instance="checkout-b:8000"}  19.8
```

**Decision after step 3:** roll back.

**4. The logs, in Kibana:**

```text
service.name : "checkout" and service.version : "1.9.0" and log.level : "ERROR"
```

In the lab, I ran the same grouping on the pipeline's output instead of in Kibana. There were 429 errors with one single message, and none from version 1.8.0:

```text
2026-12-24T10:26:22.851Z ERROR checkout version=1.9.0 trace_id=fa6f5f4125501452 route=/checkout status=503 duration_ms=1000 msg="payment-db: pool exhausted, waited 1000 ms (size=2)"
```

**5. Check the hypothesis with other data:**

| Signal | Version 1.8.0 | Version 1.9.0 |
| --- | ---: | ---: |
| Highest pool usage | 20% | **100%** |
| 95th percentile of checkout time | 0.29 s | **2.42 s** |
| CPU of the host | 14% for both together | |

Read the 2.42 s with care. The failed requests really took just over 1.0 second, as the logs show. They fall into the bucket from 1 to 2.5 seconds, and `histogram_quantile` assumes that they're spread evenly in there. The direction is right, but the exact value isn't.

**And with arithmetic.** A checkout holds a connection for about 0.185 seconds. Two connections can serve 2 / 0.185 ≈ 10.8 checkouts per second. 20 arrive, so about 46% must fail. Measured: 44%. A cause that also predicts the *size* of the damage is much more convincing than one that merely fits.

**6. Timeline and evidence:**

| Time (UTC) | Fact |
| --- | --- |
| 10:26:20 | Version 1.9.0 starts on one of two copies |
| 10:26:22 | First error in the logs |
| 10:27:08 | Last error in the logs |
| 10:27:09 | Version 1.8.0 is back |

Ruled out: the host (CPU 14%) and the load balancer (equal distribution). The lab only simulated the database. In a real incident, also ask the database team for the number of connections and the slowest queries in this period, instead of accepting “the database is fine”.

**7. Is it really over?** After the rollback, the error query returned an **empty result**. That can mean “no errors”, or “no data”. So check both:

```promql
sum(rate(http_requests_total{route="/checkout",status="200"}[1m]))     # is traffic back to normal?
(sum(rate(http_requests_total{route="/checkout",status=~"5.."}[1m])) or vector(0))
```

**8. Follow-up actions,** each with an owner and a date:

- Compare the error rate of new and old versions automatically during rollout, and stop at a difference.
- Alert when pool usage is over 90% for some minutes.
- Show the pool size at start-up, and check for changed defaults in the release.
- Test with realistic parallel load. With one request at a time, a pool of two works perfectly.

## What changes if…

**Follow-up:** “Same start, but the split by version shows 21% for both. No release in the last week. What now?”

<details>
<summary>Worked answer</summary>

Then the release is ruled out, and I look for a different dividing line. I'd go through these quickly:

- **By instance or zone:** if all failures come from one zone, take it out of the load balancer. That's again an action before the explanation.
- **By time:** did it start suddenly or slowly? Sudden suggests a configuration change, certificate or failover. Slow suggests a resource that's filling up.
- **By dependency:** duration and errors of outgoing calls. If all versions fail equally, a shared dependency is likely.
- **By the logs:** group the error messages, and compare with the hour before. A message that is *new* is more interesting than one that's frequent.

If nothing separates them, I ask what else changed: feature flags, infrastructure, the payment provider's status, traffic from a new customer. And I'd look for a mitigation that doesn't need the cause, such as switching off an optional step in the checkout.

**Common mistake:** searching Kibana for “error” first and following the loudest message. Most systems log errors all day that have nothing to do with the incident. Without a comparison with normal times, you find *an* error, but not *the* error.

</details>

## Practice and references

**Exercise:** A service gets 50 requests per second. Each one holds a database connection for 80 ms. There are five copies, with a pool of 3 each. (a) Is that enough? (b) What happens if the database gets slower and a request holds its connection for 400 ms? (c) Which metric would have warned you *before* the first error?

<details>
<summary>Answer key</summary>

- **(a)** Connections needed on average = rate × time: 50 × 0.08 = 4 in total, or 0.8 for each copy. A pool of 3 is enough, with room for peaks.
- **(b)** 50 × 0.4 = 20 in total, 4 per copy, and there are only 3. The pool can serve 3 / 0.4 = 7.5 requests per second for each copy, and 10 arrive. About **25% fail** or wait until the timeout. The database is only slower, but users see errors.
- **(c)** Pool usage: it rises from about 27% to 100%. Even better is the time spent waiting for a connection. The error rate comes last.

It's not always right to enlarge the pool. If the database is slow because it's overloaded, more connections make it worse. In (b), first find out why a query takes 400 ms.

</details>

**References**

- Official: [Effective troubleshooting (Google SRE book)](https://sre.google/sre-book/effective-troubleshooting/) — Reading goal: read about triage, and why you stabilise before you look for the cause.
- Official: [Managing incidents (Google SRE book)](https://sre.google/sre-book/managing-incidents/) — Reading goal: learn the roles, and why one person coordinates.
- Official: [Prometheus operators: vector matching](https://prometheus.io/docs/prometheus/latest/querying/operators/) — Reading goal: understand the `group_left` join from step 2.
- Official: [Kibana Query Language](https://www.elastic.co/docs/explore-analyze/query-filter/languages/kql) — Reading goal: write filters with several conditions.
- Study: [OpenTelemetry context propagation](https://opentelemetry.io/docs/concepts/context-propagation/) — Reading goal: see how a trace ID gets from one service to the next, and into the logs.
- Study: [Introduction to exemplars in Grafana](https://grafana.com/docs/grafana/latest/fundamentals/exemplars/) — Reading goal: learn how a point on a latency graph can link directly to a trace.

**Related:** [P-002 database connections are exhausted](../02-practitioner/P-002-rds-connection-exhaustion.md) · [S-008 5xx errors after a deployment](S-008-5xx-after-deploy-behind-cloudfront.md) · [S-057 when the metrics themselves are missing](S-057-missing-metrics-failed-scrapes-no-data.md) · [L-057 alerts from an error budget](../04-lead/L-057-slo-error-budget-burn-rate-alerting.md)
