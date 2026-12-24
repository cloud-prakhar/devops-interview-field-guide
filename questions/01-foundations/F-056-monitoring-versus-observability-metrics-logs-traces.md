# F-056 · Monitoring or observability, and which signal answers which question?

> “A customer says checkout was slow yesterday at around three o'clock. You have metrics, logs and traces. What does each one tell you, which would you open first, and is ‘observability’ just a new word for monitoring?”

**ID:** F-056 · **Band:** Foundations · **Technology:** Monitoring and Observability · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Monitoring** checks things you decided to watch. **Observability** is how well you can ask *new* questions about a system from the data it gives you.
- **Each signal has a job:** metrics show *that* something changed and when, traces show *where* the time went, logs show *what exactly happened*.
- **You know the cost of each:** a metric stays cheap as traffic grows, while logs and traces grow with every request.
- **You connect them** using shared labels, time and a trace ID.
- **You start wide and then narrow down,** instead of searching logs at random.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd open metrics first. They're numbers over time, so in a few seconds I can see if checkout latency really rose around three, for how long, and for which route or version. That tells me if it was everyone or just this customer.

Then a trace, if we have tracing. A trace follows one request through all the services, and shows how long each step took. If a slow checkout took four seconds and three and a half were in the payment call, I know where to look.

Then logs, for that service and that minute. A log line is a record of one event, with details a metric can't hold, like the order ID and the error message. If the logs contain the trace ID, I can go straight from the slow trace to its log lines.

On the words: monitoring means watching known things, for example an alert when errors pass 5%. It answers questions I thought of in advance. Observability is a property of the system: can I work out what's wrong from the outside, even when it's a problem nobody predicted? I still need monitoring to wake me up. Observability helps me once I'm awake.

And having all three tools doesn't make a system observable. If the metrics have no version label and the logs have no trace ID, I just have three separate piles of data.”

</details>

## How it works and why

**The three signals.** The word *telemetry* means the data a system sends out about itself.

| | Metric | Log | Trace |
| --- | --- | --- | --- |
| What it is | A number measured over time, with labels | A timestamped record of one event | The path of one request through the services |
| Best question | Is something wrong? Since when? How much? | What exactly happened here? | Where did the time go? |
| Example | 2% of checkouts fail | `pool exhausted, waited 1000 ms` | payment call: 3.5 s of 4.0 s |
| Cost grows with | Number of label combinations | Number of events and their size | Number of requests kept |
| Weak at | Details of one request | Trends over long periods | Rare problems, if you keep only a sample |
| Tool in this guide | Prometheus | ELK Stack | OpenTelemetry (named only) |

A trace is made of **spans**. Each span is one step, such as “call payment API”, with a start time and a duration.

**Why metrics stay cheap.** A counter for “checkout requests with status 200” is one number, whether it counts ten requests or ten million. A log needs a line for each. That's why you alert on metrics and keep them for longer. The price is detail: a metric can't tell you which customer was affected, and you shouldn't add a customer label, because each value creates another series.

**Monitoring and observability.**

- **Monitoring** collects and displays chosen measurements, and alerts on them. It covers *known* failure modes, such as a full disk.
- **Observability** means being able to understand a system from the outside, by asking questions about it without knowing its inner workings. OpenTelemetry's introduction uses the phrase “unknown unknowns” for the problems this helps with.

They aren't rivals. Monitoring is one thing you do with telemetry, and good telemetry is what makes the system observable.

**Following a problem.** The diagram shows the usual order. Blue is what you ask, green is the signal that answers it, and amber is the piece of data that carries you to the next step. Without the amber parts, you have to guess.

```mermaid
flowchart LR
  A["Is it real?<br/>Since when?"] -->|"look at"| M["Metric<br/>p95 latency rose at 15:02"]
  M -->|"time, route, version"| K1["shared labels"]
  K1 -->|"narrow down"| B["Where is the time?"]
  B -->|"look at"| T["Trace<br/>payment span took 3.5 s"]
  T -->|"copy the ID"| K2["trace_id"]
  K2 -->|"search"| C["What happened exactly?"]
  C -->|"look at"| L["Log line<br/>pool exhausted"]
  classDef ask fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef sig fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef key fill:#fef3c7,stroke:#d97706,color:#78350f
  class A,B,C ask
  class M,T,L sig
  class K1,K2 key
```

**If you pick the wrong signal first.** Starting with logs means reading thousands of lines without knowing if anything was unusual. Starting with a single trace may show you a request that isn't typical.

## Worked example

This comes from a small lab: a checkout service with two copies, Prometheus collecting metrics, and logs in text files. One copy was given a deliberately bad release.

**1. The metric says that something is wrong, and how bad it is.** This query returns the share of failed requests by route:

```promql
sum by (route) (rate(http_requests_total{status=~"5.."}[30s]))
  / sum by (route) (rate(http_requests_total[30s]))
```

```text
{route="/checkout"}  0.2187
```

About 22% of checkouts were failing. `/products` isn't in the result, because it had no errors at all.

**2. A log line says what happened to one request:**

```text
2026-12-24T10:26:22.851Z ERROR checkout version=1.9.0 trace_id=fa6f5f4125501452 route=/checkout status=503 duration_ms=1000 msg="payment-db: pool exhausted, waited 1000 ms (size=2)"
```

The metric couldn't have told me “pool size 2”. The log couldn't have told me “22% of all checkouts” without counting every line.

**3. A trace of the same request** would look like this. The lab had no tracing, so this part is illustrative:

```text
trace fa6f5f4125501452                      1004 ms
└─ POST /checkout                           1003 ms
   ├─ load basket                              3 ms
   └─ wait for payment-db connection        1000 ms   ← here
```

**How to check that your own signals connect:** take one failed request and try to go from the graph to its log line using only labels and IDs, without guessing. If you can't, write down which label or ID was missing. That's your next improvement.

## What changes if…

**Follow-up:** “Storage is expensive. A colleague says: let's log everything as JSON and calculate the metrics from the logs, then we only need one system. What do you think?”

<details>
<summary>Worked answer</summary>

It can work for a small service, and calculating a few numbers from logs is normal. I wouldn't use it as the main way to monitor.

- **Cost:** log volume grows with traffic, so you pay the most exactly when you're busiest. A counter stays the same size.
- **Speed and safety:** an alert that has to search millions of lines is slower. And if the log pipeline falls behind during an incident, the alert is late too.
- **History:** I might keep detailed logs for 14 days, but want a year of metrics to compare with last December.

I'd do it the other way round: metrics for alerts and trends, logs for details, and fewer useless log lines.

**Common mistake:** believing that buying a tool gives you observability. If the services don't send useful labels, consistent times and a trace ID, a new tool only shows the same gaps on nicer screens.

</details>

## Practice and references

**Exercise:** For each question, choose the first signal you'd open, and say why:

1. Did the error rate change after yesterday's release?
2. Why was order 7731 rejected?
3. One page calls six services and is slow. Which one is responsible?
4. Will the disk be full before Monday?
5. Did anybody log in as `admin` last night?

<details>
<summary>Answer key</summary>

1. **Metric.** You're comparing a rate before and after a point in time.
2. **Log.** It's about one event, and the reason is text. Search for the order ID.
3. **Trace.** It shows the duration of each of the six calls in one picture.
4. **Metric.** You need the trend of free space.
5. **Log**, from the login or audit records. A metric could count logins, but not reliably tell you who and from where.

If you answered “log” for number 1, think about how many lines you'd have to count to compare two days.

</details>

**References**

- Official: [OpenTelemetry observability primer](https://opentelemetry.io/docs/concepts/observability-primer/) — Reading goal: learn the definitions of observability, logs, spans and distributed traces.
- Official: [OpenTelemetry signals](https://opentelemetry.io/docs/concepts/signals/) — Reading goal: see how traces, metrics and logs are described side by side.
- Official: [Prometheus overview](https://prometheus.io/docs/introduction/overview/) — Reading goal: read “When does it fit?” and “When does it not fit?”.
- Study: [Monitoring distributed systems (Google SRE book)](https://sre.google/sre-book/monitoring-distributed-systems/) — Reading goal: understand the four golden signals, and the difference between a symptom and a cause.

**Related:** [F-057 how Prometheus collects metrics](F-057-prometheus-architecture-exporters-scraping.md) · [F-060 how a log line reaches Kibana](F-060-elk-stack-log-processing-flow.md) · [F-010 alarms worth waking up for](F-010-actionable-cloudwatch-alarms.md)
