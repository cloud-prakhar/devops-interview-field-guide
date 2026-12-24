# P-056 · Monitor forty Linux servers so that you know before the users do

> “You’ve inherited forty Linux servers with no monitoring. Last month one filled its disk, and we heard about it from a customer. Set up monitoring with Prometheus, Node Exporter and Grafana. What do you install, what do you put on the dashboard, and what do you alert on?”

**ID:** P-056 · **Band:** Practitioner · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Performance, Security · **Also:** Linux · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **A repeatable rollout:** Node Exporter as a service through automation, and targets from a file or discovery, not typed in by hand.
- **Port 9100 isn't open to the world.**
- **You use the right memory metric:** `MemAvailable`, not `MemFree`.
- **Few alerts, each with an action.** Disk alerts look at the trend, not only a percentage.
- **You notice a silent server,** and somebody notices when Prometheus itself is gone.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd do it in four steps: collect, check, show, alert.

Collect: Node Exporter on every server, as a systemd service with its own user, rolled out with Ansible or whatever we already use. The firewall allows port 9100 only from the Prometheus server. The list of servers goes into a target file with labels like environment and role. Prometheus re-reads that file, so adding a server is a change to a file, not a restart.

Check: the query `up{job="node"}` must return forty results, all 1. If I get 38, two servers are missing from my list, and `up == 0` would never tell me.

Show: one dashboard with a drop-down for the server. CPU, memory, disk space, disk activity and network, plus an overview table with the worst servers first. For memory I use MemAvailable, because Linux uses free memory for caching files, and MemFree makes a healthy server look full.

Alert: only on things somebody must act on. The disk that will be full within a few hours, based on the trend. A server that hasn't answered for five minutes. Very low available memory. I wouldn't page anyone for 80% CPU, because a busy server may be doing exactly its job.

Then I'd test it. I'd fill a disk on a test server, and see if the message arrives with the right server name. And I'd have something outside check that Prometheus is alive.”

</details>

## How it works and why

**Assumptions:** forty servers with systemd, one Prometheus server in the same network, Grafana already installed or added next to it. Forty servers are little work for Prometheus. In my lab, one Node Exporter returned 982 samples per scrape on a machine with 16 processors. Forty of them are roughly 40,000 series, and at a 15-second interval about 2,600 samples per second.

**The setup.** In the diagram, green runs on each server, blue is central, and amber is what people see. The red arrow is the check from outside. Without it, a dead Prometheus looks exactly like a quiet day.

```mermaid
flowchart LR
  subgraph S["40 Linux servers"]
    N1["Node Exporter :9100<br/>systemd service, own user"]
  end
  AN["Automation<br/>Ansible, Git"] -->|"installs"| N1
  AN -->|"writes targets file"| P["Prometheus<br/>rules and storage"]
  P -->|"scrape every 15 s"| N1
  G["Grafana<br/>dashboard with drop-down"] -->|"queries"| P
  P -->|"firing alerts"| AM["Alertmanager"]
  AM -->|"with server name and link"| T["On-call person"]
  X["External check"] -->|"is Prometheus alive?"| P
  classDef host fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef core fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef out fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ext fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class N1 host
  class P,AM,AN core
  class G,T out
  class X ext
```

**Why `MemAvailable`?** Linux keeps recently read files in unused memory and gives it back when programs need it. That memory isn't “free”, but it is available. On my lab machine at the same moment, `MemFree` suggested 49% in use, and `MemAvailable` 26%.

**Why a trend for disks?** 85% full means different things on different servers. A disk that has been at 85% for a year is fine. One that went from 40% to 70% this morning isn't. `predict_linear()` draws a straight line through the recent past and extends it.

**What each part of the disk alert is for:**

- the prediction finds fast growth early;
- the condition “less than 25% free” prevents alarms about a nearly empty disk with a short burst of writing;
- `for: 10m` ignores a temporary file that disappears again.

**Security.** Node Exporter shows kernel versions, mount points and network details. Limit the port with a firewall. The exporter also supports TLS and a password, through a web configuration file.

## Worked example

**1. The service** (`/etc/systemd/system/node_exporter.service`). Prerequisite: the binary was downloaded from the project's release page and its checksum verified.

```ini
[Unit]
Description=Prometheus Node Exporter
After=network-online.target

[Service]
User=node_exporter
ExecStart=/usr/local/bin/node_exporter --web.listen-address=10.0.4.17:9100
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict

[Install]
WantedBy=multi-user.target
```

**2. Targets from a file.** Prometheus watches it and needs no restart:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: node
    file_sd_configs:
      - files: ['/etc/prometheus/targets/node-*.yml']
```

```yaml
# targets/node-prod.yml
- targets: ['10.0.4.17:9100', '10.0.4.18:9100']
  labels: {env: prod, role: web}
- targets: ['10.0.5.10:9100']
  labels: {env: prod, role: database}
```

**3. Dashboard queries,** with real values from the lab machine:

```promql
# CPU in use, 0 to 1                                                        → 0.43
1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m]))
# Memory in use                                                             → 0.26
1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes
# Disk space in use on /                                                    → 0.10
1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"}
# Table: the five fullest disks
topk(5, 1 - node_filesystem_avail_bytes{fstype!~"tmpfs|overlay"} / node_filesystem_size_bytes)
```

**4. Alert rules:**

```yaml
groups:
  - name: node
    rules:
      - alert: DiskFullIn4Hours
        expr: |
          predict_linear(node_filesystem_avail_bytes{mountpoint="/"}[1h], 4 * 3600) < 0
            and node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"} < 0.25
        for: 10m
        labels: {severity: warning, team: platform}
      - alert: HostMemoryLow
        expr: node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes < 0.10
        for: 10m
        labels: {severity: warning, team: platform}
      - alert: NodeExporterDown
        expr: up{job="node"} == 0
        for: 5m
        labels: {severity: warning, team: platform}
```

**5. Test the disk rule before trusting it.** `promtool` can feed it invented data. Both servers lose 100 MB a minute. `n1` has 20 GB left and `n2` has 80 GB:

```yaml
# excerpt of the test file
- series: 'node_filesystem_avail_bytes{mountpoint="/",instance="n1"}'
  values: '20e9-1e8x60'
- series: 'node_filesystem_avail_bytes{mountpoint="/",instance="n2"}'
  values: '80e9-1e8x60'
```

After 30 minutes, only `n1` fires. That's right: at 6 GB an hour, `n1` has about three hours left and `n2` about thirteen. `promtool test rules` reports `SUCCESS`.

**6. Accept the work** only if all of this is true:

- `count(up{job="node"})` equals the number of servers in your inventory;
- a test alert arrives, with the server's name in it;
- stopping the exporter on one server triggers `NodeExporterDown` after five minutes.

## What changes if…

**Follow-up:** “It's running. One server has 100% CPU according to Grafana, but `top` on the machine shows only one busy process and everything feels fast. Who's right?”

<details>
<summary>Worked answer</summary>

Look at the query first. Two likely explanations:

- **The query doesn't average over processors.** `rate(node_cpu_seconds_total{mode!="idle"}[5m])` returns a value for each processor and mode. If the panel shows the highest one, a single-threaded process that fills one of 16 processors looks like 100%. `avg by (instance)` would show about 6%.
- **`top` uses a different scale.** By default, it shows 100% for *one* full processor, so a process on a 16-processor machine can show 1,600%.

So both can be right. For the team, I'd show the average, and beside it the busiest single processor, because a process that can only use one processor may be limited even when the average is low.

If tasks really are waiting for CPU, the pressure metric shows it better than the percentage: `rate(node_pressure_cpu_waiting_seconds_total[5m])`.

**Common mistake:** importing a big ready-made dashboard and turning every panel into an alert. Forty servers with twenty alerts each are 800 possible messages. People mute the channel, and the next full disk is again reported by a customer.

</details>

## Practice and references

**Exercise:** `/` has 40 GB free of 200 GB. Free space was 46 GB one hour ago and has fallen evenly. Does `DiskFullIn4Hours` fire? What if the disk still had 60 GB free, with the same speed? What would you do for a server where a nightly job writes 30 GB and deletes it again?

<details>
<summary>Answer key</summary>

- **40 GB free, 6 GB an hour:** in four hours, 40 − 24 = 16 GB are left. The prediction isn't below zero, so it **doesn't fire**. The disk is full in about 6.7 hours. It fires when less than 24 GB remain, which is about 2.7 hours later, plus the 10 minutes of `for`.
- **60 GB free:** also no. The condition for less than 25% free isn't met either, with 30%.
- **The nightly job:** it might trigger the alert every night if the disk is already fairly full. Use a longer range such as `[6h]`, so that a short burst counts less. Or give that server a separate threshold through a label. Don't silence it every night: a real problem at that time would be missed.

To be warned earlier, look 12 hours ahead with a ticket instead of a page.

</details>

**References**

- Official: [Node Exporter guide](https://prometheus.io/docs/guides/node-exporter/) — Reading goal: install it, and find the metrics used above.
- Official: [Node Exporter project](https://github.com/prometheus/node_exporter) — Reading goal: see which collectors are on by default, and the notes about running in a container.
- Official: [Alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/) — Reading goal: understand `for`, labels and annotations.
- Official: [Unit testing for rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) — Reading goal: write a test for the disk alert.
- Study: [HTTPS and authentication for exporters](https://prometheus.io/docs/prometheus/latest/configuration/https/) — Reading goal: see how the web configuration file protects a metrics endpoint.

**Related:** [F-057 how Prometheus collects metrics](../01-foundations/F-057-prometheus-architecture-exporters-scraping.md) · [P-059 alert routing with Alertmanager](P-059-alertmanager-routing-alert-storm.md) · [P-017 high load, low CPU](P-017-high-load-low-cpu.md) · [L-021 a host standard for 5,000 servers](../04-lead/L-021-host-observability-standard-use-and-cardinality.md)
