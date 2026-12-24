# L-060 · An observability strategy for three clouds that survives losing one

> “We run on AWS and Azure, and an acquisition brought Google Cloud. Each has its own monitoring, and incidents that cross clouds take hours because nobody can put the pieces together. Give me a strategy for the next eighteen months. It must cover security, growth, reliability and disaster recovery, and it mustn’t fail together with the cloud it’s watching.”

**ID:** L-060 · **Band:** Lead · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** SRE, Cloud Platform · **Domains:** Architecture, Reliability, Security, Cost, Well-Architected · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **You standardise the data before the tools:** names, labels, trace context.
- **Detection and alerting stay in each cloud.** The central view is a convenience.
- **You decide per signal** what moves between clouds, for reasons of law, cost and dependency.
- **Observability has its own disaster recovery,** with targets you test.
- **You treat telemetry as sensitive data,** with identity, encryption and redaction.
- **You leave things alone.** Cloud-native tools stay where they’re better.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The problem isn't that we have three tools. It's that the three don't share a language. A request that starts in AWS and ends in Google Cloud has a different service name in each, and no common trace ID. So the first step is a standard, not a product: OpenTelemetry for collection, the W3C trace context for passing the trace ID along, and five required attributes on everything: service, environment, cloud, region, team.

Second, each cloud must be able to detect its own problems alone. Collection, short-term storage and alerting stay local. If the connection breaks, the alerts still work.

Above that comes one central place to look. I'd decide per signal what goes there. Metrics are small, so history can live centrally. Logs are large and often contain personal data, so they stay in their region and we search across them. For traces, I'd keep all errors and slow ones, and a small share of the rest.

For disaster recovery, I'd ask what we need in the first hour of an outage: alerts, current metrics, recent logs. Those need to be back in minutes. A year of history can take a day. The most important part is a small watcher outside all three clouds. It checks our customer paths and expects a heartbeat from each alerting system.

Security: people sign in through one identity provider, machines use short-lived or narrowly limited credentials, everything is encrypted, and personal data is removed before it leaves the cloud.

I wouldn't replace CloudWatch, Azure Monitor or Google Cloud Monitoring. They're the best source for the managed services. I'd take from them what our SLOs need.

In eighteen months: standard and one customer path in the first quarter, then alerts, then the central view, and a rehearsed loss of one cloud before I call it finished.”

</details>

## How it works and why

**Assumptions:** 9 million series, 3 TB of logs a day, about 250 services, customers in the EU and the US, a central team of seven, and platform teams in each cloud. EU personal data must stay in the EU: legal has to confirm the exact rule.

**What moves, and what stays:**

| Signal | In each cloud | Central | Why |
| --- | --- | --- | --- |
| Metrics | 15 days, alert rules | 13 months | Small: 9 million series every 30 s are about 1.6 TB a month |
| Logs | 30 days, search | Only search across clusters | Personal data, volume, no dependency |
| Traces | Decision on what to keep | 14 days, selected | One trace crosses clouds, so it needs one place |
| Alerts | Rules and first delivery | Overview and statistics | Must work without a connection |
| Audit logs | At the source, unchangeable | Copy for security | Rule and proof |

**The design.** Green works in each cloud on its own. Blue is the central view. Amber stands outside everything and checks whether the others are alive.

```mermaid
flowchart TB
  subgraph AWS["AWS"]
    A1["OTel agents"] -->|"OTLP + TLS"| A2["OTel gateway<br/>labels, redaction, disk queue"]
    A2 -->|"metrics, logs"| A3["Local stores<br/>+ alert rules"]
  end
  subgraph AZ["Azure"]
    B1["OTel agents"] -->|"OTLP + TLS"| B2["OTel gateway"]
    B2 -->|"metrics, logs"| B3["Local stores<br/>+ alert rules"]
  end
  subgraph GCP["Google Cloud"]
    C1["OTel agents"] -->|"OTLP + TLS"| C2["OTel gateway"]
    C2 -->|"metrics, logs"| C3["Local stores<br/>+ alert rules"]
  end
  subgraph CEN["Central view: active in cloud 1, standby in cloud 2"]
    G["Grafana + SSO"]
    M[("Metric history")]
    T[("Selected traces")]
  end
  A3 -->|"history"| M
  B3 -->|"history"| M
  C3 -->|"history"| M
  A2 -->|"errors, slow, 5%"| T
  B2 -->|"errors, slow, 5%"| T
  C2 -->|"errors, slow, 5%"| T
  G -->|"query"| M
  G -->|"query"| T
  G -->|"search across clouds"| A3
  P["On-call service"]
  A3 -->|"page directly"| P
  B3 -->|"page directly"| P
  C3 -->|"page directly"| P
  X["Outside watcher<br/>other provider"] -->|"heartbeat missing or<br/>customer path broken"| P
  classDef local fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef cen fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ext fill:#fef3c7,stroke:#d97706,color:#78350f
  class A1,A2,A3,B1,B2,B3,C1,C2,C3 local
  class G,M,T cen
  class P,X ext
```

**The common standard,** short enough to fit on one page:

- `service.name`, `deployment.environment.name`, `cloud.provider`, `cloud.region`, `team` on every signal.
- W3C `traceparent` in every call between services, also through queues.
- Logs as JSON with `trace_id`. Time in UTC.
- No customer IDs in metric labels, and no personal data in logs without approval.

The gateway sets the cloud and region attributes. Teams only have to supply the service name and team, which means less can go wrong.

**Security:**

| Risk | Measure |
| --- | --- |
| Central view as a key to all clouds | Read-only access, one identity per data source, no administrator rights |
| Personal data leaves the region | Removal at the gateway *before* sending. Logs stay |
| One team sees another's data | Separate tenants or roles by team. Production logs only when on call |
| Attacker deletes traces | Audit logs in a separate account with protected storage |
| Stolen sending key | It can only write, only to one tenant, and is changed automatically |

**Growth:** gateways scale horizontally. One detail matters: if the decision to keep a trace is made at its *end*, all its parts must reach the same collector. That needs a first layer that distributes by trace ID. For traces that cross clouds, each cloud only sees its own part. So I'd begin with a decision at the start of the trace, passed along with the context, and also keep errors locally.

**Disaster recovery for observability:**

| Level | Content | Back within | Acceptable loss |
| --- | --- | --- | --- |
| 1 | Alerts, on-call delivery, outside watcher | 5 minutes, works without failover | None |
| 2 | Current metrics, logs from the last 24 h, main dashboards | 1 hour | 15 minutes |
| 3 | Central view, traces | 8 hours | 1 day |
| 4 | History over 30 days | 3 days | 1 week |

Level 1 has no failover because each cloud runs its own. That's safer than a plan that has to be carried out during an outage. Dashboards, rules and data sources are in Git, so the central view can be rebuilt in the second cloud.

**What I would not do:** store everything twice in two clouds. It doubles the cost for data we can do without for a day.

## Worked example

**1. The gateway configuration.** Checked with `otelcol-contrib validate` 0.167.0 and used in the test below:

```yaml
extensions:
  file_storage/queue: {directory: /var/lib/otel}
receivers:
  otlp:
    protocols:
      http: {endpoint: 0.0.0.0:4318}        # add TLS in production
processors:
  memory_limiter: {check_interval: 1s, limit_mib: 400}
  resource/standard:
    attributes:
      - {key: cloud.provider, value: aws, action: upsert}
      - {key: cloud.region, value: eu-central-1, action: upsert}
      - {key: deployment.environment.name, value: prod, action: upsert}
  attributes/privacy:
    actions:
      - {key: customer.email, action: delete}
exporters:
  otlp_http/central:
    endpoint: http://central60:4318         # lab only; https in production
    sending_queue: {enabled: true, queue_size: 5000, storage: file_storage/queue}
    retry_on_failure: {enabled: true, max_elapsed_time: 0s, max_interval: 5s}
service:
  extensions: [file_storage/queue]
  pipelines:
    logs:
      receivers: [otlp]
      processors: [memory_limiter, resource/standard, attributes/privacy]
      exporters: [otlp_http/central]
```

**2. What happens when the connection breaks *and* the gateway crashes?** I sent 100 log records, stopped the destination, sent another 1,000, killed the gateway with `SIGKILL`, and started everything again:

| Queue | Accepted during the outage | Arrived afterwards | Duplicates |
| --- | ---: | ---: | ---: |
| On disk (`file_storage`) | 1,000 | **1,000** | 0 |
| In memory (default) | 1,000 | **0** | 0 |

In both cases, the sender got “200 OK” 1,000 times. Without the disk queue, the loss would have been invisible. The test also showed that the email address didn't arrive at the destination, and that the three attributes were on the records.

It was a small test on one machine. Duplicates are possible after a crash, and the queue is limited by the disk and by `queue_size`. For 1 TB of logs a day per cloud and four hours without a connection, you'd need about 167 GB of disk before compression.

**3. Does it pay to centralise logs?** With a hypothetical transfer price of USD 0.08 per GB:

- 3 TB a day × 30 × 0.08 = **7,200 a month** uncompressed, and about 1,440 at 5:1.
- Metric history: 1.6 TB × 0.08 = **about 130 a month**.

So compressed transfer alone wouldn't rule it out. The deciding reasons are the location of personal data, storing everything twice, and the dependency on one place.

**4. Eighteen months:**

| Phase | Content | Done when |
| --- | --- | --- |
| 1, months 1–3 | Standard, one customer path across all clouds, outside watcher | One trace shows the path from AWS to Google Cloud |
| 2, months 4–7 | Gateways and local alerts in each cloud, access through SSO | Connection cut for 4 hours: all pages arrive, no log is lost |
| 3, months 8–12 | Central view, metric history, log search across clouds | Two real incidents were solved starting from the central view |
| 4, months 13–16 | Remaining services, old tools switched off | 90% of services meet the standard, duplicate tools cancelled |
| 5, months 17–18 | Exercise: loss of the cloud with the central view | Levels 1 to 3 within their targets |

**Stop signal:** if, after phase 1, the customer path doesn't shorten a real or practised diagnosis, I'd fix that before buying or building more.

**Ownership:** the central team owns the standard, gateway configuration and central view. The platform team in each cloud operates its local stores. Product teams own their signals and SLOs. Security approves redaction and access. A monthly forum decides on exceptions, each with an end date.

**What I'd report to management each quarter:** median time to find the cause of cross-cloud incidents (from hours to under 30 minutes), share of services that meet the standard, result of the last failure exercise, and cost per service.

## What changes if…

**Follow-up:** “The CFO asks why we don’t simply buy one SaaS product for everything. It would save your eighteen months. What do you say?”

<details>
<summary>Worked answer</summary>

It's a serious option, and I'd compare it honestly. With seven people, operating the storage ourselves is a considerable burden. A service would take over storage, growth and upgrades.

What it does **not** take over: common names, trace IDs in every call, redaction, useful alerts and SLOs. That's phases 1 and 2, and we need them in either case. So the decision isn't “eighteen months or a product”, but only who runs the storage in phases 3 and 4.

I'd compare four points:

1. **Cost at our volume in three years,** with growth, including all extra charges for series, volume and users. Against that, our infrastructure *and* two to three people.
2. **Location and contract:** EU data in the EU, deletion, audit reports.
3. **Failure:** in which cloud does the provider run? If it's the same region as ours, we still need the outside watcher and basic local alerts.
4. **Leaving:** collection stays with OpenTelemetry, so that changing means a different exporter. Dashboards and rules still have to be rebuilt. That's the real price of leaving.

**My recommendation:** start phase 1 now, and in parallel test a service for 60 days with one customer path and real volumes. Then decide with figures. That costs no time.

**Common mistake:** installing the provider's own agents everywhere because that's quickest. It saves four weeks today, and makes changing later a project for every team.

</details>

## Practice and references

**Exercise:** The cloud hosting the central view fails completely at 03:00. Go through the design: (a) Who gets paged, and by what? (b) What does the on-call person still see for the two healthy clouds? (c) What happens to the metric history of the other two while the central storage is down? (d) Which weakness in the design do you find?

<details>
<summary>Answer key</summary>

- **(a)** The outside watcher pages, because the heartbeat of that cloud's alerting is missing and customer paths fail. The rules in the failed cloud may have failed with it. The two other clouds send their own pages if they're affected.
- **(b)** Everything local: 15 days of metrics and 30 days of logs, using the Grafana or Kibana in each cloud. The view across clouds is missing until the standby is active (level 3, 8 hours).
- **(c)** It remains local for 15 days. If it's uploaded as blocks, the upload catches up afterwards. With remote write, you'd have to check how long the sender can wait: Prometheus loses unsent samples when the outage lasts more than about two hours.
- **(d)** Possible answers: the on-call service is itself a single point, so you need a second route (for example, a phone chain). The identity provider may be in the failed cloud, and then nobody can sign in to the healthy tools: an emergency account per cloud, sealed and tested, is needed. Runbooks and Git may also be there.

Most people miss the identity provider. It's found in an exercise or in a real outage.

</details>

**References**

- Official: [OpenTelemetry Collector: gateway](https://opentelemetry.io/docs/collector/deploy/gateway/) — Reading goal: see when all parts of a trace must reach the same collector.
- Official: [OpenTelemetry Collector: resiliency](https://opentelemetry.io/docs/collector/resiliency/) — Reading goal: compare the memory queue, disk queue and message queue.
- Official: [OpenTelemetry context propagation](https://opentelemetry.io/docs/concepts/context-propagation/) — Reading goal: follow how the trace ID travels from service to service.
- Official: [Search across Elasticsearch clusters](https://www.elastic.co/docs/explore-analyze/cross-cluster-search) — Reading goal: check what happens when a remote cluster can't be reached (`skip_unavailable`).
- Official: [AWS Well-Architected: recovery strategies](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_planning_for_recovery_disaster_recovery.html) — Reading goal: assign each of the four levels to a strategy.
- Official: [Azure Well-Architected: observability](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/observability) — Reading goal: compare its recommendations on correlation with our standard.
- Study: [Prometheus remote write tuning](https://prometheus.io/docs/practices/remote_write/) — Reading goal: find out how long an outage may last before samples are lost.

**Related:** [L-056 metrics across many clusters](L-056-multi-cluster-monitoring-thanos-mimir.md) · [L-058 the logging platform](L-058-enterprise-logging-platform-terabytes-daily.md) · [L-057 SLOs that people act on](L-057-slo-error-budget-burn-rate-alerting.md) · [L-044 regional outage and recovery decision](L-044-azure-regional-outage-bcdr-decision.md)
