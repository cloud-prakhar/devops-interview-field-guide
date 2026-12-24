# L-021 · Define a host observability standard: USE, pressure and cardinality

> “Every team monitors its Linux hosts differently: some have hundreds of dashboards, some have nothing, and the metrics bill doubled last year. You're asked to define one host observability standard for 5,000 hosts. What goes in it, and what stays out?”

**ID:** L-021 · **Band:** Lead · **Technology:** Linux · **Style:** Concept · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Performance, Cost · **Also:** Monitoring and Observability · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- A **method**, not a list of favourite graphs: the USE method, which checks Utilisation, Saturation and Errors for every resource, covers CPU, memory, disk and network.
- **Saturation signals** that averages miss, such as pressure stall information (PSI), run-queue waits and disk queue time.
- A clear role for host metrics. Host metrics are for **diagnosis and capacity**; paging comes from **service symptoms** measured against service level objectives (SLOs).
- **Cardinality** as a design constraint: every unique label combination is a new time series. That means a label standard, a series budget per host, and a curated set of collectors.
- A rollout that teams adopt: a baked-in agent, shared dashboards and alerts as code, plus an exception process.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd define the standard in four parts.

**First, what every host emits,** organised by the USE method. For each of CPU, memory, disk, network and file systems we want utilisation, saturation and errors. Saturation is the part most setups miss, so the standard includes PSI from `/proc/pressure`, CPU steal and disk queue time. Errors include out-of-memory (OOM) kills, network receive errors and file system space.

**Second, the label standard:** service, environment, team, AZ and instance. Nothing unbounded: no user IDs, request paths or container IDs on host metrics.

**Third, a series budget.** I measured a default node_exporter on a 16-vCPU host at 862 series. Turning on only the collectors we need halved that. Across 5,000 hosts the difference is about 2 million active series, which is real money and query speed. Anything beyond the budget needs a reason.

**Fourth, how it's used.** Host metrics drive shared USE dashboards and capacity reports, plus a few host alerts that mean real harm, like disk filling within hours or repeated OOM kills. Paging stays on service SLOs. The agent and its config ship in the golden image, and dashboards and alert rules live in Git.”

</details>

## How it works and why

**The USE method.** For every resource, check:
- utilisation: how busy it was;
- saturation: extra work it couldn't service, usually queued;
- errors.

It's a checklist that finds bottlenecks quickly and avoids starting from whatever metrics happen to exist. A host standard built on it gives every team the same first questions.

| Resource | Utilisation | Saturation | Errors |
| --- | --- | --- | --- |
| CPU | `1 - rate(node_cpu_seconds_total{mode="idle"})` per instance | `node_pressure_cpu_waiting_seconds_total` rate; steal mode | — |
| Memory | `1 - MemAvailable/MemTotal` | `node_pressure_memory_waiting_seconds_total` rate | `node_vmstat_oom_kill` increase |
| Disk | `node_disk_io_time_seconds_total` rate | `node_disk_io_time_weighted_seconds_total` rate; IO pressure | Device errors in kernel logs |
| Network | Bytes per second against instance bandwidth | Drops, softnet squeeze | `node_network_receive_errs_total` rate |
| File system | Used ÷ size | — | Read-only remount, inodes exhausted |

**Why pressure matters.** PSI reports, for CPU, memory and I/O:
- `some`: the share of time at least one task was stalled on that resource;
- `full`: the share of time all non-idle tasks were stalled together.

Utilisation can look moderate while tasks wait. PSI shows the waiting directly. See also [S-020](../03-senior/S-020-memory-pressure-page-cache-and-psi.md) and [L-020](L-020-consolidation-and-utilisation-targets.md).

**Host metrics versus paging.** Users feel latency, errors and availability, not CPU. Page on service symptoms such as the four golden signals and SLO burn. Use host metrics to explain the symptom and to plan capacity. A few host conditions are worth alerting on directly, because they predict harm with little ambiguity:
- disk predicted to fill soon;
- repeated OOM kills;
- a host that stopped reporting.

**Cardinality.** In Prometheus, every unique combination of label values is a separate time series, and cost and query load grow with the number of active series. Prometheus advises against labels with unbounded values such as user IDs. It also suggests keeping most metrics' cardinality low and investigating anything that can grow past about 100. Host metrics already multiply:
- by CPU count (eight CPU modes per CPU);
- by disks;
- by network interfaces;
- by mount points.

So the collector set and the label standard are the levers.

**Rollout.** Bake the agent (node_exporter, the CloudWatch agent or an OpenTelemetry collector) and its configuration into the golden image ([L-019](L-019-golden-image-pipeline-and-cis-hardening.md)). Keep dashboards and alert rules in version control. Measure adoption as “hosts reporting the standard series”.

## Worked example

**Measuring the series cost per host.** This is a real run of node_exporter 1.13.1 in a container on a 16-vCPU Linux machine, scraping its own `/metrics` endpoint.

```text
$ docker run -d --name ne -p 127.0.0.1:19100:9100 quay.io/prometheus/node-exporter:latest
$ curl -s 127.0.0.1:19100/metrics | grep -vc '^#'
862

# top metric families by series
    128 node_cpu_seconds_total        # 16 CPUs × 8 modes
     49 node_scrape_collector_success
     49 node_scrape_collector_duration_seconds
     32 node_cpu_guest_seconds_total
     16 node_softnet_* (7 metrics × 16 CPUs)
```

The same exporter with only the collectors in the standard:

```text
$ docker run -d --name ne2 -p 127.0.0.1:19101:9100 quay.io/prometheus/node-exporter:latest \
    --collector.disable-defaults --collector.cpu --collector.meminfo --collector.loadavg \
    --collector.pressure --collector.filesystem --collector.diskstats --collector.netdev --collector.uname
$ curl -s 127.0.0.1:19101/metrics | grep -vc '^#'
416
```

Removed both containers and the image afterwards.

**Fleet arithmetic** (5,000 hosts, using the measured counts; real hosts vary with CPUs, disks and mounts):

| Configuration | Series per host | Active series for 5,000 hosts |
| --- | --- | --- |
| All defaults | 862 | 4.31 million |
| Curated collectors | 416 | 2.08 million |

**A label mistake, illustrated.** Suppose a team adds a `container_id` label to a host-level metric, on hosts running 30 containers that are replaced a few times a day. Each new container creates new series, and the old ones stay in storage and in every query over that time range. One metric can then hold more series than the whole host standard. Container metrics belong in the container platform's own metrics with bounded labels, not on host metrics.

**Starter queries** (PromQL):

```promql
# CPU utilisation per host
1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m]))
# CPU saturation: share of time some task waited for CPU
rate(node_pressure_cpu_waiting_seconds_total[5m])
# Memory saturation
rate(node_pressure_memory_waiting_seconds_total[5m])
# OOM kills in the last hour
increase(node_vmstat_oom_kill[1h])
```

## What changes if…

**Follow-up:** “A team insists on alerting on CPU above 80% on every host. Do you allow it?”

<details>
<summary>Answer</summary>

Not as a page.

High CPU on a batch host is the goal, and high CPU on a web host may be harmless if latency is fine. A page should mean users are hurting or soon will be. That's the SLO burn alert. The 80% rule produces noise, and people learn to ignore it.

Offer instead:
- the CPU panel on the team's USE dashboard;
- a ticket-level (non-paging) alert for sustained CPU pressure, which signals waiting, not just busy;
- a capacity report showing which services run hot at peak.

If they have a real case where CPU predicts an outage before the SLO does, write it as a symptom-based alert for that service, with a runbook.

**Common mistake:** treating utilisation as a symptom. Utilisation is a cause to investigate after a symptom fires, or a capacity signal. Saturation and errors are closer to harm, and service SLOs are the actual symptom.

</details>

## Practice and references

**Exercise:** Run node_exporter locally in a container. Count the exposed series with defaults, then with `--collector.disable-defaults` and your own collector list. Then write the USE table for your machine using metric names you can see in the output.

<details>
<summary>Answer key</summary>

Expect several hundred series with defaults, growing with CPU count. `node_cpu_seconds_total` alone has eight modes per CPU. A curated set should roughly halve the count on a similar machine.

Your USE table should name real series. Watch for these:
- CPU idle mode;
- `node_memory_MemAvailable_bytes` and `node_memory_MemTotal_bytes`;
- `node_pressure_*_waiting_seconds_total`;
- `node_disk_io_time_seconds_total`;
- `node_network_receive_errs_total`;
- `node_filesystem_avail_bytes`;
- `node_vmstat_oom_kill`.

The pressure series appear only if the kernel exposes `/proc/pressure`.

It runs locally at no cost; remove the container and image afterwards.

</details>

**References**

- Official: [PSI — Pressure Stall Information](https://docs.kernel.org/accounting/psi.html) — Reading goal: understand `some` and `full` and the averaging windows.
- Official: [Prometheus metric and label naming](https://prometheus.io/docs/practices/naming/) — Reading goal: see why each label combination is a new series and what not to use as a label.
- Official: [Prometheus instrumentation practices](https://prometheus.io/docs/practices/instrumentation/) — Reading goal: learn the cardinality guidance and “do not overuse labels”.
- Official: [Monitoring Linux host metrics with the Node Exporter](https://prometheus.io/docs/guides/node-exporter/) — Reading goal: install and scrape node_exporter.
- Official: [The USE Method](https://www.brendangregg.com/usemethod.html) — Reading goal: build a checklist of utilisation, saturation and errors per resource.
- Study: [Monitoring distributed systems (Google SRE book)](https://sre.google/sre-book/monitoring-distributed-systems/) — Reading goal: understand the four golden signals and symptom-based paging.

**Related:** [S-058 finding the label that costs the most](../03-senior/S-058-prometheus-cardinality-recording-rules-performance.md) · [L-059 the cost of observability](L-059-observability-cost-retention-ingestion.md) · [L-019 golden image pipeline](L-019-golden-image-pipeline-and-cis-hardening.md) · [L-020 consolidation and utilisation targets](L-020-consolidation-and-utilisation-targets.md) · [S-020 memory pressure and PSI](../03-senior/S-020-memory-pressure-page-cache-and-psi.md)
