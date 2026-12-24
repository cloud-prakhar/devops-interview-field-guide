# P-059 · 214 notifications in one night, and the important one was missed

> “A network switch failed at 2 a.m. The on-call engineer got 214 notifications in ten minutes, put the phone on silent, and missed the one that said the payment cluster was unreachable. You own the alerting. How do alerts travel from Prometheus to a phone, and what do you change?”

**ID:** P-059 · **Band:** Practitioner · **Technology:** Monitoring and Observability · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **You separate the two jobs.** Prometheus decides *if* something is wrong. Alertmanager decides *who* hears about it, *when*, and in how many messages.
- **You use grouping, inhibition and routing** for their own purposes, and don't just raise thresholds.
- **You can explain the three timers,** and what they do to the first message.
- **Each page needs an action,** an owner and a runbook.
- **You test the path to the phone,** including the failure of the alerting system itself.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“214 messages for one switch isn't 214 problems. The rules may even be right. What's missing is the step that turns many alerts into one message.

The path is: Prometheus evaluates a rule. If the condition is true, the alert is pending. If it stays true for the `for` time, it's firing, and Prometheus sends it to Alertmanager. Alertmanager groups it, checks if it's silenced or inhibited, chooses a receiver, and sends the message.

I'd change four things. Grouping: one message per alert name and cluster, not one per server. ‘60 instances down in cluster prod-1’ is a single message. Inhibition: when ‘cluster unreachable’ is firing, don't also send ‘instance down’ for the same cluster. It's a consequence, not news. Routing: critical alerts go to the pager, warnings go to a chat channel, and nobody gets woken by a warning. And then I'd go through that night's alerts and ask for each one: what should the person do? If the answer is nothing, delete it or make it a dashboard.

I wouldn't just make the `for` times longer. That delays the important one as well.

Then I'd test it. I'd check the routing with `amtool`, send a test alert, and rehearse with some instances switched off. And I'd add a heartbeat: an alert that always fires, sent to an external service, which calls us if the heartbeat stops. Otherwise, a broken Alertmanager is just a very quiet night.”

</details>

## How it works and why

**From a rule to a phone.** Blue is Prometheus, green is Alertmanager, and amber is people. Each step can hold a message back, which is useful to know when one doesn't arrive.

```mermaid
flowchart LR
  subgraph P["Prometheus: is something wrong?"]
    R["Rule is evaluated"] -->|"condition true"| PE["Pending"]
    PE -->|"still true after 'for'"| F["Firing"]
  end
  subgraph A["Alertmanager: who hears about it?"]
    G["Group<br/>alertname, cluster"] -->|"after group_wait"| I{"Inhibited or<br/>silenced?"}
    I -->|"no"| RT["Route by labels"]
  end
  F -->|"sent to all Alertmanagers"| G
  I -->|"yes"| S["Not sent, but visible"]
  RT -->|"severity critical"| PG["Pager"]
  RT -->|"everything else"| CH["Team chat"]
  classDef prom fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef am fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ppl fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef stop fill:#f1f5f9,stroke:#475569,color:#0f172a
  class R,PE,F prom
  class G,I,RT am
  class PG,CH ppl
  class S stop
```

**The tools and their purpose:**

| Tool | Use it when | Example |
| --- | --- | --- |
| Grouping | Many alerts have one cause | 60 servers in one message |
| Inhibition | One alert makes others pointless | Cluster unreachable hides instance down |
| Routing | Different people or urgency | Database alerts to the database team |
| Silence | You know about it, for a limited time | Planned maintenance until 06:00 |
| Mute times | Regular quiet hours for low priority | No warnings at the weekend |

**The three timers.** The default values are in brackets.

- **`group_wait` (30 s):** how long to wait before the *first* message of a new group, so that related alerts can join, and an inhibiting alert can arrive.
- **`group_interval` (5 m):** how long to wait before sending an update when something in the group has *changed*.
- **`repeat_interval` (4 h):** how long until the same, unchanged message is sent again.

So the time from fault to phone is roughly: scrape interval + rule evaluation + `for` + `group_wait`. With 15 s, 15 s, 2 minutes and 30 s, that's up to about three minutes. Include that when you promise a reaction time.

**Two Alertmanagers.** For high availability, run several as a cluster. They tell each other what has been sent. Prometheus must send to **all** of them. Don't put a load balancer in between: the documentation warns against that explicitly. If the connection between them breaks, you get duplicate messages. That's a deliberate choice, because duplicates are better than silence.

## Worked example

Real run with Prometheus 3.17.0 and Alertmanager 0.35.1. I stopped six servers at the same time. A small receiver wrote down every message. The times are short to keep the test quick.

**1. Rules:**

```yaml
- alert: InstanceDown
  expr: up{job="workers"} == 0
  for: 10s                                   # use minutes in production
  labels: {severity: warning, cluster: prod-1}
- alert: ClusterUnreachable
  expr: count(up{job="workers"} == 0) >= 5
  for: 10s
  labels: {severity: critical, cluster: prod-1}
```

**2. Grouping and routing** (`alertmanager.yml`):

```yaml
route:
  receiver: team-chat                        # when nothing else matches
  group_by: [alertname, cluster]
  group_wait: 10s
  group_interval: 30s
  repeat_interval: 4h
  routes:
    - matchers: ['severity="critical"']
      receiver: pager
```

Servers stopped at 10:15:33. Six alerts became one message, and the critical one went to the pager:

```text
10:15:55 /chat   firing {"alertname": "InstanceDown", "cluster": "prod-1"}        alerts 6
10:16:00 /pager  firing {"alertname": "ClusterUnreachable", "cluster": "prod-1"}  alerts 1
```

**3. Inhibition,** to remove the message that nobody needs:

```yaml
inhibit_rules:
  - source_matchers: ['alertname="ClusterUnreachable"']
    target_matchers: ['alertname="InstanceDown"']
    equal: [cluster]                         # only within the same cluster
```

I stopped the servers again, and asked Alertmanager for the state of each alert:

```text
ClusterUnreachable  -        active
InstanceDown        w1:9100  suppressed   (inhibited by 1)
InstanceDown        w2:9100  suppressed   (inhibited by 1)
…                                          all six suppressed
```

The six alerts are still visible in the web interface. They just don't send a message. `equal` is essential: without it, a problem in one cluster would hide the alerts of all the others.

**Look at the order in step 2.** The chat message was sent five seconds *before* the critical one. If the inhibiting alert comes later than `group_wait`, the first message has already left. So give the important rule a `for` that isn't longer than that of the alerts it should hide.

**4. Check the routing without an outage:**

```bash
amtool check-config alertmanager.yml
amtool config routes test --config.file=alertmanager.yml severity=critical team=payments
```

**5. The heartbeat:**

```yaml
- alert: Watchdog
  expr: vector(1)                            # always firing, on purpose
  labels: {severity: heartbeat}
```

Route it with a short `repeat_interval`, for example 5 minutes, to an external service that raises an alarm when the message *stops* coming.

**6. After the change, compare** messages per night, share of pages that needed an action, and time to first reaction. Success isn't zero alerts. It's that every page is worth reading.

## What changes if…

**Follow-up:** “The alert shows as firing in Prometheus, but nothing arrived on the phone. Where do you look?”

<details>
<summary>Worked answer</summary>

I'd follow the path, and stop at the first step without the alert:

1. **Did it leave Prometheus?** On the *Alerts* page, is it *pending* or really *firing*? Is the Alertmanager listed as active on the status page? `prometheus_notifications_errors_total` and `prometheus_notifications_dropped_total` show failures.
2. **Is it in Alertmanager?** `amtool alert query`, or the web page. If it's there but *suppressed*, a silence or inhibition is holding it back. Forgotten silences are common, so always set an end and write a reason.
3. **Which route did it take?** `amtool config routes test` with the alert's real labels. A label such as `severity: Critical` with a capital letter doesn't match `critical`, and the alert goes to the default receiver.
4. **Did sending fail?** `alertmanager_notifications_failed_total` by integration, and Alertmanager's log. Typical: an expired token, or a blocked outgoing connection.

An alert on failed notifications should go through a *different* channel than the one that's broken.

**Common mistake:** setting `group_by: ['...']`, which means grouping by all labels, so each alert is its own group and message. That rebuilds the 214 notifications. The opposite is also bad: one single group for everything hides a payment problem in a list of 60 others.

</details>

## Practice and references

**Exercise:** `group_wait: 30s`, `group_interval: 5m`, `repeat_interval: 4h`, grouped by `alertname` and `cluster`. At 02:00:00 server A fires `InstanceDown`. At 02:00:20 server B, at 02:03:00 server C, all in the same cluster. A, B and C recover at 02:20. Which messages are sent, and when?

<details>
<summary>Answer key</summary>

- **02:00:30:** the first message with A and B. The group began at 02:00:00, and waited 30 seconds.
- **02:05:30:** an update with A, B and C. C came at 02:03, but the group is only checked again after `group_interval`.
- **02:20:30:** “resolved”, if `send_resolved` is on for this receiver. The checks are at 02:05:30, 02:10:30, 02:15:30 and 02:20:30.
- **No repeat,** because `repeat_interval` is four hours.

So C was reported two and a half minutes late. That's acceptable for one more server in a known problem. If C were in a *different cluster*, it would be a new group, and the message would be sent after 30 seconds. That's why `cluster` belongs in `group_by`.

</details>

**References**

- Official: [Alertmanager concepts](https://prometheus.io/docs/alerting/latest/alertmanager/) — Reading goal: explain grouping, inhibition and silences in your own words.
- Official: [Alertmanager configuration](https://prometheus.io/docs/alerting/latest/configuration/) — Reading goal: read the comments for `group_wait`, `group_interval` and `repeat_interval`.
- Official: [Alertmanager high availability](https://prometheus.io/docs/alerting/latest/high_availability/) — Reading goal: see why it prefers duplicates to missed messages.
- Official: [Alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/) — Reading goal: follow an alert from pending to firing, and read about `keep_firing_for`.
- Study: [Alerting practices](https://prometheus.io/docs/practices/alerting/) — Reading goal: use it as a checklist when you delete alerts.

**Related:** [F-010 alarms worth waking up for](../01-foundations/F-010-actionable-cloudwatch-alarms.md) · [P-056 monitor Linux servers](P-056-monitor-linux-servers-node-exporter-grafana.md) · [L-057 burn-rate alerts for an SLO](../04-lead/L-057-slo-error-budget-burn-rate-alerting.md) · [P-045 an alert that doesn't cry wolf, in Azure](P-045-azure-kql-alert-failed-requests.md)
