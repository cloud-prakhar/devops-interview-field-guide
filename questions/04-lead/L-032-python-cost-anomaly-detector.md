# L-032 · Build or buy a cloud cost anomaly detector

> “Last quarter a routing change tripled our NAT gateway bill, and nobody noticed for three weeks. Leadership wants cost anomalies caught within a day. Would you build a detector in Python, use AWS Cost Anomaly Detection, or both? Show how a detector would actually decide what's an anomaly.”

**ID:** L-032 · **Band:** Lead · **Technology:** Python · **Style:** Hands-on · **Roles:** Cloud Platform, SRE · **Domains:** Cost, Analytics · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Start with the managed service.** AWS Cost Anomaly Detection uses machine-learning models and handles seasonality. Build only for gaps such as your own routing, annotations or business metrics.
- **Know the data limits:** Cost Explorer data can be up to 24 hours behind, so "within a day" is the realistic floor. Cost Explorer API calls are charged per request.
- **A robust baseline:** same weekday, median and median absolute deviation (MAD), not a mean and standard deviation that one spike or the weekend pattern distorts.
- **Alert on dollars as well as percentages,** so a $2 service going to $9 doesn't page anyone. Collapse repeated daily alerts into one alert per episode.
- **Context and ownership:** route by account or cost-allocation tag to an owning team, let teams annotate planned changes, and measure precision. An unread alert is worth nothing.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd do both, in that order.

First, turn on AWS Cost Anomaly Detection with monitors per linked account and per cost-allocation tag for the big teams, and alert subscriptions that route to each team's channel. It uses machine-learning models, accounts for weekly and monthly seasonality and growth, and runs about three times a day once billing data lands. That alone would have caught the NAT gateway problem in a day or two instead of three weeks. The limit is the data: Cost Explorer can be up to 24 hours behind, so 'same day' isn't possible from billing data.

Then I'd build a thin Python layer only where we need more. For example: routing to owners from our service catalogue, suppressing alerts for planned changes from the change calendar, or joining cost with business volume, like cost per thousand orders.

If I write my own detector, the logic matters more than the code. I pull daily cost per service from the Cost Explorer `GetCostAndUsage` API, following `NextPageToken`, because there's no boto3 paginator for it. For each service and day I compare with the same weekday over the previous four weeks, so weekend dips don't look like anomalies. I use the median and the median absolute deviation, so one past spike doesn't inflate the baseline. An alert needs three things at once: a high robust score, an excess of at least $50, and at least 20% above the baseline. Then I collapse repeats: one alert per service per episode, and planned changes annotated in advance are suppressed.

I'd judge it by precision: of the alerts last month, how many led to action? And by time to detect on real incidents, like the NAT one.”

</details>

## How it works and why

**What AWS gives you.** The Cost Management User Guide describes Cost Anomaly Detection as using machine-learning models to detect and alert on anomalous spend. It can evaluate weekly or monthly seasonality and natural growth to reduce false positives, and offers root-cause analysis. It runs approximately three times a day on net unblended cost, after billing data is processed. Because it uses Cost Explorer data, which can be up to 24 hours delayed, detection can take up to 24 hours after the usage. A new service needs 10 days of history before anomalies can be detected for it.

**The Cost Explorer API.** `GetCostAndUsage` returns `ResultsByTime`, grouped (for example) by the `SERVICE` dimension, and a `NextPageToken` when there's more. Each request using your primary billing view costs $0.01, per the Cost Explorer pricing page. A daily job making a few requests is cheap; a dashboard that queries on every page load isn't.

**Why a robust, weekday-aware baseline.**

| Choice | Problem it avoids |
| --- | --- |
| Same weekday, previous 4 weeks | Weekend and weekday patterns read as anomalies |
| Median, not mean | One past spike pulling the baseline up for a month |
| MAD (scaled by 1.4826), not standard deviation | Outliers inflating the spread, hiding the next anomaly |
| Dollar floor ($50) and percentage floor (20%) | Paging on tiny services, or on normal variation in huge ones |
| One alert per episode; planned-change annotations | Daily re-alerts for three weeks after a deliberate step change |

**Build against buy.** The managed service covers detection well, so building a full detector rarely pays. What organisations usually add is context: owners, planned changes, unit economics and their own channels. Keep that layer small, and keep it on top of the managed signal where you can.

The diagram shows the combined design: the managed service and the thin custom layer both feed one routing step that knows owners and planned changes.

```mermaid
flowchart LR
  B["billing data<br/>(up to 24 h delay)"] -->|"~3 times a day"| CAD["AWS Cost Anomaly<br/>Detection monitors"]
  B -->|"GetCostAndUsage daily<br/>$0.01 per request"| PY["Python detector:<br/>weekday median + MAD,<br/>$ and % floors"]
  CAD -->|"anomalies"| RT["router: owner lookup,<br/>planned-change filter,<br/>one alert per episode"]
  PY -->|"anomalies + unit cost"| RT
  RT -->|"team channel / ticket"| T["owning team"]
  T -->|"action taken?"| P["precision report"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef buy fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef build fill:#fef3c7,stroke:#d97706,color:#78350f
  class B src
  class CAD buy
  class PY,RT build
  class T,P src
```

## Worked example

**The data** is illustrative and synthetic, generated with a fixed seed: 90 days of daily cost for five services, with weekday patterns, growth and noise. Four events were injected:
- On 16 December, "EC2 - Other" jumps by $900 for one day, like a NAT gateway routing change.
- On 12 December, S3 goes from about $2 to $9: +350%, but only about $7.
- On 22 November, a planned RDS resize steps cost from about $800 to about $1,040 a day.
- On 7 December, ElastiCache appears, at about $120 a day.

**The robust check** (Python 3.12, standard library):

```python
def robust_anomalies(series, day, *, weeks=4, k=4.0, min_usd=50.0, min_pct=0.20):
    """series: {date: cost}. Compare `day` with the same weekday in the previous `weeks` weeks."""
    history = [series.get(day - timedelta(weeks=w)) for w in range(1, weeks + 1)]
    history = [h for h in history if h is not None]
    if len(history) < weeks:
        return None                                        # not enough history: don't guess
    base = st.median(history)
    mad = st.median(abs(h - base) for h in history) or 0.05 * base or 1.0
    cost = series.get(day, 0.0)
    excess = cost - base
    score = excess / (1.4826 * mad)                        # MAD scaled to sigma for normal data
    if score > k and excess > min_usd and excess > min_pct * base:
        return {"day": day, "cost": cost, "baseline": base, "excess": excess, "score": score}
    return None
```

**Results over the last 55 days** (real runs on the synthetic data):

```text
daily alerts: naive 8, robust 29
robust, de-duplicated: 3 alerts
   2026-11-22 Amazon RDS          spike or step cost $ 1010.76 baseline $ 807.25 excess $ 203.51
   2026-12-07 Amazon ElastiCache  new spend     cost $  120.18 baseline $   0.00 excess $ 120.18
   2026-12-16 EC2 - Other         spike or step cost $ 1283.23 baseline $ 323.56 excess $ 959.66
robust, de-duplicated, RDS resize annotated: 2 alerts
   2026-12-07 Amazon ElastiCache  new spend     cost $  120.18 baseline $   0.00 excess $ 120.18
   2026-12-16 EC2 - Other         spike or step cost $ 1283.23 baseline $ 323.56 excess $ 959.66
```

What the comparison shows:
- **The naive mean+3σ detector** (28-day window, 8 alerts) caught the spike, but also paged on the **$7 S3 change**. It alerted on three consecutive days for both the RDS step and the new ElastiCache spend.
- **The robust detector, before de-duplication**, raised 29 daily alerts. Its four-week same-weekday baseline takes weeks to absorb a step change, so it repeats every day. That's why the episode step matters.
- **After de-duplication and one annotation**, two alerts remain: the new service and the real spike. The S3 blip never fires, because of the $50 floor.

Tuning was done on this data, so treat the thresholds as a starting point to measure, not a recommendation.

**Fetching the data** (pagination tested with botocore's `Stubber`: two stubbed pages merged in 2 calls; `can_paginate("get_cost_and_usage")` returned `False` in boto3 1.42.91):

```python
def daily_cost_by_service(ce, start: date, end: date, metric="UnblendedCost"):
    """Return {service: {date: cost}}. End is exclusive. Follows NextPageToken by hand."""
    out = defaultdict(dict)
    kwargs = {"TimePeriod": {"Start": start.isoformat(), "End": end.isoformat()},
              "Granularity": "DAILY", "Metrics": [metric],
              "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}]}
    calls = 0
    while True:
        resp = ce.get_cost_and_usage(**kwargs)
        calls += 1
        for period in resp["ResultsByTime"]:
            day = date.fromisoformat(period["TimePeriod"]["Start"])
            for g in period["Groups"]:
                out[g["Keys"][0]][day] = float(g["Metrics"][metric]["Amount"])
        token = resp.get("NextPageToken")
        if not token:
            return dict(out), calls
        kwargs["NextPageToken"] = token
```

## What changes if…

**Follow-up:** “Six months later, teams have muted the anomaly channel. Precision is about 15%. What do you do?”

<details>
<summary>Answer</summary>

Treat it like any noisy alert: measure, then fix the causes.
- **Label a month of alerts** as actioned, expected (a planned change) or noise. Group them by service, team and cause.
- **Planned changes dominate?** Make annotations part of the change process, or read them from the change calendar or infrastructure pull requests automatically.
- **Small services dominate?** Raise the dollar floor, or make it relative to each team's monthly spend.
- **Repeated alerts for one episode?** Lengthen the quiet period, and switch to "sustained change" summaries after the first alert.
- **Wrong owner?** Fix the routing data; an alert sent to the wrong team is noise for everyone.

Also move low-severity findings to a weekly digest and keep real-time alerts for large excesses. Report precision and time to detect monthly, next to the dollars caught.

**Common mistake:** lowering thresholds after a missed incident without measuring precision. The miss gets fixed and the channel floods, so the next real anomaly is missed because nobody reads it.

</details>

## Practice and references

**Exercise:** A team's cost is about $3,000 every weekday and $600 at weekends. Using the robust rule above (same weekday over 4 weeks, `k=4`, $50 and 20% floors), would a Saturday at $1,100 alert? Would a naive 28-day mean+3σ rule? Explain the difference.

<details>
<summary>Answer key</summary>

**Robust rule:** the baseline is the median of the last four Saturdays, about $600. The excess is $500, which is more than $50, and about 83% above baseline, more than 20%. With normal Saturday variation of, say, ±$20, the MAD is small and the score is far above 4. **It alerts**, correctly: Saturday spend nearly doubled.

**Naive rule:** a 28-day window contains 20 weekdays at about $3,000 and 8 weekend days at about $600. The mean is about $2,300 and the standard deviation about $1,100, so $1,100 is *below* the mean. **No alert.** The weekly pattern hides the anomaly, which is exactly why the baseline should compare like with like.

A real check on a synthetic month (20 weekdays near $3,000, 8 weekend days near $600, seed 1) gave a mean of $2,312, a standard deviation of $1,087 and a z-score of −1.11 for $1,100. The four Saturdays had a median of $593 and a MAD of $4.10, giving a robust score of 83 and an excess of 85%. It runs locally with no cost.

</details>

**References**

- Official: [Detecting unusual spend with AWS Cost Anomaly Detection](https://docs.aws.amazon.com/cost-management/latest/userguide/manage-ad.html) — Reading goal: learn how it runs, its data delay and history requirements.
- Official: [GetCostAndUsage API](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_GetCostAndUsage.html) — Reading goal: read `GroupBy`, `Metrics` and `NextPageToken`.
- Official: [AWS Cost Explorer pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/) — Reading goal: check the per-request API charge.
- Official: [What is AWS Cost Explorer](https://docs.aws.amazon.com/cost-management/latest/userguide/ce-what-is.html) — Reading goal: understand how often cost data refreshes.
- Official: [botocore Stubber](https://docs.aws.amazon.com/botocore/latest/reference/stubber.html) — Reading goal: test API paging without an account.
- Study: [Python statistics module](https://docs.python.org/3/library/statistics.html) — Reading goal: use `median`, `mean` and `pstdev` for baselines.

**Related:** [L-004 Savings Plans commitment strategy](L-004-savings-plans-commitment-strategy.md) · [S-033 metric types](../03-senior/S-033-python-metric-types-counter-gauge-histogram.md) · [P-031 boto3 unattached EBS report](../02-practitioner/P-031-python-boto3-report-unattached-ebs-volumes.md)
