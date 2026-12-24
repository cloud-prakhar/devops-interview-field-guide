# F-010 · Turn “CPU above 80%” into an alert worth waking up for

> “Your team asks you to add alerting for a small web service on EC2 behind a load balancer. Someone suggests paging when CPU goes above 80%. What would you alert on instead, and how does a CloudWatch alarm decide to fire?”

**ID:** F-010 · **Band:** Foundations · **Technology:** AWS · **Style:** Concept · **Roles:** SRE · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You page on **symptoms users feel**, such as errors and slow responses, and treat causes like high CPU as dashboard or ticket signals.
- You can explain a CloudWatch alarm's moving parts: **metric, statistic, period, threshold, evaluation periods, datapoints to alarm** (M out of N), and **missing-data treatment**.
- You can name the plumbing: alarm **actions** (for example an SNS topic that pages someone), **status-check alarms** with recovery actions, and the fact that **memory and disk metrics need the CloudWatch agent**.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“High CPU isn't a problem by itself. A healthy server running at 85% is doing useful work, and a broken one can sit at 5% while returning errors. I'd page on what users feel:
- the load balancer's 5xx error rate;
- latency, for example p99 target response time above our target for several minutes;
- healthy host count dropping below what we need.

CPU, memory and disk go on a dashboard and into lower-priority alerts, for example disk 85% full as a ticket.

A CloudWatch alarm watches one metric or expression. Each period, say one minute, it calculates a statistic such as the average, the sum or p99, and compares it to the threshold. To fire, M of the last N periods must breach, for example 3 out of 5. That filters out single spikes. I also decide how missing data counts. For an error metric that only reports when errors happen, I treat missing data as not breaching.

When the alarm goes into the ALARM state, it publishes to an SNS topic connected to our pager. I'd add a status-check alarm with a recover action for hardware problems. I'd also install the CloudWatch agent, because EC2 doesn't publish memory or disk usage by default.”

</details>

## How it works and why

**Symptoms versus causes.** The Google SRE book frames monitoring as answering two questions: what's broken (the symptom) and why (the cause). Pages should be about symptoms that need a human now. Cause-based alerts, such as CPU high, are noisy: they fire when nothing is wrong and stay silent during real failures. Every page should be actionable: someone can and must do something.

**How an alarm evaluates:**

1. **Metric and statistic.** For example `AWS/ApplicationELB HTTPCode_Target_5XX_Count`, statistic `Sum`, or `TargetResponseTime` with statistic `p99`.
2. **Period.** The bucket length, such as 60 seconds. EC2 basic monitoring publishes most instance metrics in **5-minute** periods and status-check metrics in 1-minute periods. Detailed monitoring gives 1-minute periods for a charge.
3. **Threshold and comparison**, for example `> 1.5` (seconds).
4. **Evaluation Periods (N) and Datapoints to Alarm (M).** AWS documents that when M is less than N you have an “M out of N” alarm. The breaching datapoints need not be consecutive. 3 out of 5 at a 1-minute period fires after about 3 bad minutes within 5, and ignores a single spike.
5. **Missing data.** Choose `missing` (the default), `notBreaching`, `breaching` or `ignore`. For a metric published only when errors happen, missing data means “no errors”, so use `notBreaching`.
6. **States and actions.** `OK`, `ALARM` and `INSUFFICIENT_DATA`. Actions on state change can notify an SNS topic, trigger Auto Scaling, or recover, reboot or stop an EC2 instance.

**Error *rate* beats error *count*.** Five 5xx errors are terrible out of ten requests and irrelevant out of a million. CloudWatch metric math can divide `HTTPCode_Target_5XX_Count` by `RequestCount` and alarm on the ratio.

**Instance health.** EC2 runs status checks: system (AWS hardware), instance (your OS and network configuration) and attached EBS, plus newer application and performance checks. A `StatusCheckFailed_System` alarm with the recover action moves the instance to new hardware. EC2 also offers simplified automatic recovery for supported instance types.

**What EC2 doesn't send by default.** Memory use and disk-space use are inside the guest OS, so AWS can't see them. You install and configure the CloudWatch agent to publish them.

The diagram starts with the metric on the left. Blue boxes are data, the amber box is the alarm's decision, and the green and red boxes are its outcomes.

```mermaid
flowchart LR
  M["Metric: 5xx count / request count<br/>1-minute periods"] -->|"Statistic per period"| E{"3 of last 5 periods<br/>above 2%?"}
  E -->|No| OK["State OK<br/>no action"]
  E -->|Yes| AL["State ALARM"]
  AL -->|"Alarm action"| SNS["SNS topic"]
  SNS -->|"Subscription"| Page["On-call pager and chat"]
  MD["Missing datapoints"] -.->|"Treated as notBreaching"| E
  classDef data fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef decide fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class M,MD data
  class E decide
  class OK ok
  class AL,SNS,Page bad
```

## Worked example

**An error-rate alarm using metric math** (AWS CLI v2; the load balancer dimension value and topic ARN are placeholders):

```bash
cat > metrics.json <<'EOF'
[
  { "Id": "errors", "ReturnData": false,
    "MetricStat": { "Metric": { "Namespace": "AWS/ApplicationELB", "MetricName": "HTTPCode_Target_5XX_Count",
      "Dimensions": [{ "Name": "LoadBalancer", "Value": "app/web-alb/0123456789abcdef" }] },
      "Period": 60, "Stat": "Sum" } },
  { "Id": "requests", "ReturnData": false,
    "MetricStat": { "Metric": { "Namespace": "AWS/ApplicationELB", "MetricName": "RequestCount",
      "Dimensions": [{ "Name": "LoadBalancer", "Value": "app/web-alb/0123456789abcdef" }] },
      "Period": 60, "Stat": "Sum" } },
  { "Id": "error_rate", "Label": "5xx percent", "ReturnData": true,
    "Expression": "IF(requests > 50, 100 * errors / requests, 0)" }
]
EOF
aws cloudwatch put-metric-alarm --alarm-name web-5xx-rate-high \
  --metrics file://metrics.json --comparison-operator GreaterThanThreshold --threshold 2 \
  --evaluation-periods 5 --datapoints-to-alarm 3 --treat-missing-data notBreaching \
  --alarm-actions arn:aws:sns:eu-west-1:123456789012:oncall-page \
  --alarm-description "Users are seeing errors. Runbook: <link to runbook>"
```

The `IF(requests > 50, …)` guard avoids alarming on two errors out of three requests at 3 a.m. Choose the floor based on your traffic.

**Test the wiring without breaking anything:**

```bash
aws cloudwatch set-alarm-state --alarm-name web-5xx-rate-high --state-value ALARM \
  --state-reason "Test of paging path"     # the page should arrive; the alarm returns to OK on next evaluation
aws cloudwatch describe-alarm-history --alarm-name web-5xx-rate-high --max-records 3
```

**What can go wrong:** an alarm with `--evaluation-periods 1` on a noisy metric pages on every blip, and people learn to ignore it. An alarm on a metric with the wrong dimension sits in `INSUFFICIENT_DATA` forever, so check its state the day you create it.

## What changes if…

**Follow-up:** “The service only gets traffic during business hours. Your latency alarm goes to `INSUFFICIENT_DATA` every night and someone complains. What do you do?”

<details>
<summary>Worked answer</summary>

No requests overnight means no latency datapoints, so the alarm has nothing to evaluate. That isn't a failure. Set `--treat-missing-data notBreaching` (or `ignore` to keep the last state) for the latency alarm, so quiet periods read as healthy. Make sure a *different* alarm catches “the service is down and nobody can reach it”. A synthetic canary, for example a CloudWatch Synthetics check every five minutes, produces traffic and data around the clock, and alarms if it fails.

**Common mistake:** treating missing data as `breaching` everywhere “to be safe”. The nightly lull then pages someone every night, and on-call fatigue makes real pages easier to miss. Choose the missing-data treatment per metric, based on what absence means.

</details>

## Practice and references

**Exercise:** An alarm uses period 60 s, evaluation periods 5, datapoints to alarm 3, threshold > 2%. The per-minute error rates are 1, 4, 0, 3, 5 (oldest to newest). Does it fire? What if M were 4?

<details>
<summary>Answer key</summary>

The breaching minutes are 4, 3 and 5, which is three of the last five, so with M = 3 the alarm goes to ALARM. With M = 4 it stays OK, because only three datapoints breach. A higher M means fewer false alarms but slower detection, roughly one more period of delay.

</details>

**References**

- Official: [Alarm evaluation (CloudWatch)](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-evaluation.html) — Reading goal: understand Evaluation Periods, Datapoints to Alarm and M-out-of-N alarms.
- Official: [How CloudWatch alarms treat missing data](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html) — Reading goal: pick the right treatment for sparse error metrics.
- Official: [Status checks for Amazon EC2 instances](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/monitoring-system-instance-status-check.html) — Reading goal: learn the five status-check types and what each detects.
- Study: [Google SRE book — Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/) — Reading goal: read “Symptoms Versus Causes” and the four golden signals.

**Related:** [F-056 monitoring and observability](F-056-monitoring-versus-observability-metrics-logs-traces.md) · [F-008 why a target is unhealthy](F-008-read-an-unhealthy-target-reason.md)
