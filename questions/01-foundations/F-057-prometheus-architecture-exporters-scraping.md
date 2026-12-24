# F-057 · How does Prometheus get a number out of a server?

> “We've just installed Prometheus, and you'd like to see metrics from a Linux server and from our own web application. Nobody has configured anything yet. Explain how a number gets from those machines into Prometheus, and show me how you'd check that it works.”

**ID:** F-057 · **Band:** Foundations · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Prometheus pulls.** It asks each target for its metrics over HTTP, at a fixed interval. Targets don't send them.
- **You know what an exporter is for:** it translates numbers from something you can't change, such as the Linux kernel, into the Prometheus format.
- **You can read `/metrics`** in a browser or with `curl`, before blaming Prometheus.
- **You check `up`** and the Targets page to prove that a scrape works.
- **You know the limits:** short jobs, and data that must be complete, such as billing.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Prometheus works by pulling. Every target offers a web page, normally at `/metrics`, with its current numbers as plain text. Prometheus visits that page every 15 or 30 seconds, stores each number with a timestamp, and that's called a scrape.

So I need two pages. The Linux server doesn't have one, and I can't change the kernel to add it. So I run Node Exporter on it. An exporter is a small program that reads numbers from somewhere else, here from `/proc` and `/sys`, and shows them in the Prometheus format, on port 9100.

Our own application is different, because we have the code. There we add a Prometheus client library, count requests in the code, and expose `/metrics` directly.

Then I tell Prometheus where they are, in `prometheus.yml`, under `scrape_configs`: one job for the servers, one for the application, with their addresses and ports. I'd validate the file with `promtool check config` and reload.

To check it, I go from the outside in. First `curl` the metrics page from the Prometheus machine. If that fails, it's the network or the exporter. Then I look at the Targets page, which shows each target as up or down with the last error. And then I run the query `up`. Prometheus creates that metric itself: 1 means the last scrape worked, 0 means it failed.”

</details>

## How it works and why

**The parts:**

- **Target:** anything Prometheus scrapes. A *job* is a group of targets with the same purpose, and an *instance* is one address, such as `web-1:8000`.
- **Client library:** code inside your application that keeps counters and shows them at `/metrics`.
- **Exporter:** a separate program that translates for software you can't change: Node Exporter for Linux, others for databases or web servers.
- **Prometheus server:** scrapes, stores the samples in its own time series database on local disk, and answers queries in its language, PromQL. It also evaluates alert rules.
- **Alertmanager:** receives firing alerts and sends notifications.
- **Grafana:** draws dashboards by querying Prometheus.

In the diagram, look at the direction of the blue arrows. They start at Prometheus, because it opens the connection.

```mermaid
flowchart LR
  P["Prometheus server<br/>scrape, store, query"]
  subgraph T["Targets"]
    N["Node Exporter :9100<br/>on the Linux server"]
    A["Your app :8000<br/>client library"]
  end
  K["Linux kernel<br/>/proc and /sys"] -->|"read by"| N
  P -->|"GET /metrics every 15 s"| N
  P -->|"GET /metrics every 15 s"| A
  P -->|"firing alerts"| AM["Alertmanager"]
  AM -->|"email, chat, pager"| H["People"]
  G["Grafana"] -->|"PromQL queries"| P
  classDef core fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef target fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef out fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef src fill:#f1f5f9,stroke:#475569,color:#0f172a
  class P core
  class N,A target
  class AM,G,H out
  class K src
```

**Why pull?**

- **You notice when something is missing.** Prometheus knows its list of targets, so if one doesn't answer, `up` becomes 0. With a system that only receives data, silence could mean “fine” or “dead”.
- **You can test it by hand.** `curl` shows exactly what Prometheus sees.
- **The target stays simple.** It only answers requests, and doesn't need to know where Prometheus is.

The price: Prometheus must be able to *reach* every target. Firewalls must allow it in that direction.

**When pull doesn't fit.** A backup script that runs for five seconds may be gone before the next scrape. For such jobs, the Pushgateway can hold the last result. The documentation recommends it only in limited cases, mainly for service-level batch jobs. It isn't a general way to turn Prometheus into a push system. And Prometheus isn't suited for data that must be 100% accurate, such as billing per request.

**What the page looks like.** `# TYPE` says what kind of metric follows, and `# HELP` describes it. Each other line is one *time series*: a name, labels in curly brackets, and the value now.

## Worked example

Real run with Prometheus 3.17.0, Node Exporter 1.13.1 and a small Python application, in containers on one Docker network.

**1. Look at the application's page.**

```text
$ curl -s http://checkout-a:8000/metrics | grep http_requests
# HELP http_requests_total HTTP requests handled
# TYPE http_requests_total counter
http_requests_total{route="/products",status="200"} 867.0
http_requests_total{route="/checkout",status="200"} 921.0
```

**2. Tell Prometheus about both targets.**

```yaml
# prometheus.yml
global:
  scrape_interval: 15s          # the default is 1m
scrape_configs:
  - job_name: node
    static_configs:
      - targets: ['node:9100']
  - job_name: checkout
    static_configs:
      - targets: ['checkout-a:8000', 'checkout-b:8000']
```

```bash
promtool check config prometheus.yml     # catches typing errors before a restart
```

**3. Check with `up`.**

```text
up{instance="checkout-a:8000", job="checkout"} 1
up{instance="checkout-b:8000", job="checkout"} 1
up{instance="node:9100", job="node"} 1
```

Prometheus added `job` and `instance`. They weren't on the page, and they let you tell two copies of the same application apart.

**4. Ask a first question.** `scrape_samples_scraped` says how many values each target gave:

```text
scrape_samples_scraped{instance="node:9100", job="node"} 982
scrape_samples_scraped{instance="checkout-a:8000", job="checkout"} 45
```

**If `up` is 0,** the Targets page (*Status → Target health*) shows the reason. These are real messages from the lab:

| Message | Meaning | First check |
| --- | --- | --- |
| `connection refused` | The machine answered, but nothing listens on that port | Is the exporter running? Is the port right? |
| `no such host` | The name can't be resolved | Spelling, DNS |
| `server returned HTTP status 404 Not Found` | Wrong path | Is it really `/metrics`? |
| `context deadline exceeded` | No complete answer within the scrape timeout | Firewall, or a very slow exporter |

## What changes if…

**Follow-up:** “`up` is 1 for our application, but customers are getting errors. How can that be?”

<details>
<summary>Worked answer</summary>

`up` only says that Prometheus could read the metrics page. It isn't a health check of the application. The web server can answer `/metrics` perfectly while every checkout fails because the database is down.

So I'd look at what's *inside* the metrics: the rate of requests with status 5xx, and the latency. And I'd add a check from the outside that behaves like a user, which is what the Blackbox Exporter does.

It also works the other way round. `up` can be 0 while customers are happy, for example when a firewall change blocks only the metrics port. That still needs fixing, because you're blind for that server.

**Common mistake:** alerting only on `up == 0` and calling it application monitoring. It tells you that a target can't be scraped, not that users are served.

</details>

## Practice and references

**Exercise:** Run Node Exporter locally, and find out three things using only `curl` and `grep`: how much memory is available, how long the machine has been running, and how many series the page has.

```bash
docker run -d --name ne -p 127.0.0.1:9100:9100 prom/node-exporter:v1.13.1
curl -s http://127.0.0.1:9100/metrics | less
```

<details>
<summary>Answer key</summary>

```bash
curl -s 127.0.0.1:9100/metrics | grep '^node_memory_MemAvailable_bytes'
curl -s 127.0.0.1:9100/metrics | grep -E '^node_(boot_)?time_seconds'
curl -s 127.0.0.1:9100/metrics | grep -vc '^#'
```

- Memory is in bytes. Prometheus metrics use base units, so divide by 1024³ for GiB.
- There's no “uptime” metric. You get the boot time and the current time, and the difference is the uptime in seconds: `node_time_seconds - node_boot_time_seconds`.
- Expect several hundred up to about a thousand lines. It grows with the number of processors and disks.

In a container, some values describe the container and not the host, such as network interfaces. For real host monitoring, run it directly on the host or follow the project's instructions for containers.

Clean up with `docker rm -f ne`.

</details>

**References**

- Official: [Prometheus overview and architecture](https://prometheus.io/docs/introduction/overview/) — Reading goal: name each component, and read when Prometheus does and doesn't fit.
- Official: [Jobs and instances](https://prometheus.io/docs/concepts/jobs_instances/) — Reading goal: learn `up` and the other series that Prometheus creates for each scrape.
- Official: [Exporters and integrations](https://prometheus.io/docs/instrumenting/exporters/) — Reading goal: find an exporter for a system you use.
- Official: [When to use the Pushgateway](https://prometheus.io/docs/practices/pushing/) — Reading goal: understand why it's an exception.
- Study: [Monitoring Linux host metrics with the Node Exporter](https://prometheus.io/docs/guides/node-exporter/) — Reading goal: repeat the setup on a machine of your own.

**Related:** [F-058 metric types and first PromQL queries](F-058-prometheus-metric-types-first-promql.md) · [P-056 monitor Linux servers](../02-practitioner/P-056-monitor-linux-servers-node-exporter-grafana.md) · [S-057 missing metrics and failed scrapes](../03-senior/S-057-missing-metrics-failed-scrapes-no-data.md)
