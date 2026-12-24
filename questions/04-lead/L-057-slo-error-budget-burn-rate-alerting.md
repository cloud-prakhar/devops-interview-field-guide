# L-057 · Replace sixty threshold alerts with an SLO that people act on

> “Checkout is built by five teams. Together they have sixty alerts, the on-call person gets paged about twelve times a week, and last month a slow problem annoyed customers for two days without a single page. Introduce SLIs, an SLO and burn-rate alerts. Show me the maths, prove that the alerts fire when they should, and tell me how you’d get five teams to agree.”

**ID:** L-057 · **Band:** Lead · **Technology:** Monitoring and Observability · **Style:** Hands-on · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Performance · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **The SLI describes what the customer experiences,** measured at one place for the entire checkout.
- **You can calculate the budget** and translate a burn rate into time.
- **You explain why two windows are used,** and what each one prevents.
- **You test the rules** with invented failures before anyone relies on them.
- **You delete old alerts.** Otherwise you've only added more.
- **You get agreement in advance** on what happens when the budget is used up.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with one sentence that all five teams accept: a customer who presses ‘pay’ gets a correct answer in reasonable time. From that I'd make two SLIs: the share of checkout requests without a server error, and the share faster than, say, one second. Both measured at the entry point, not separately in each team.

The target: I look at the last few weeks and discuss with product what customers accept. Let's say 99.9% in 30 days. The remaining 0.1% is the error budget. With 1,000 checkouts a minute, that's 43,200 failures a month that we may have.

The burn rate says how fast we're using it. Rate 1 uses it up in exactly 30 days. Rate 14.4 uses up 2% in an hour: that deserves a page. Rate 6 over six hours is 5%: also a page. Rate 1 over three days: a ticket. The ticket is what would have caught last month's slow problem.

Each alert has a long window and a short one, and both must be exceeded. The long window proves that it matters. The short window proves that it's still happening, so the alert ends soon after the repair.

I'd test the rules with promtool, using failures I invent. Then I'd let them run silently for four weeks beside the old alerts, and compare: which real incident would have been found, and when?

And then I delete. Alerts about causes, such as CPU, become dashboards or tickets. The five teams agree on one owner for the checkout SLO, and on what happens when the budget is gone. That has to be signed *before* it happens.”

</details>

## How it works and why

**Terms:**

- **SLI,** service level indicator: good events ÷ valid events.
- **SLO,** service level objective: the target for it over a period, here 99.9% in 30 days.
- **Error budget:** 100% − SLO.
- **Burn rate:** the current error rate ÷ allowed error rate. At 99.9%, 1.44% errors are a burn rate of 14.4.

This article is about the alerts. How to choose SLOs for a platform, and the policy for an exhausted budget, are in [L-039](L-039-kubernetes-platform-slos-error-budget-policy.md).

**From budget to threshold.** Burn rate = share of the budget × period ÷ window. For 2% in one hour with 30 days (720 hours): 0.02 × 720 / 1 = 14.4. With a different period, the numbers change. For 28 days it's 13.4.

| Budget used | Long window | Short window | Burn rate | Error rate at 99.9% | Reaction |
| ---: | --- | --- | ---: | ---: | --- |
| 2% | 1 hour | 5 minutes | 14.4 | 1.44% | Page |
| 5% | 6 hours | 30 minutes | 6 | 0.6% | Page |
| 10% | 3 days | 6 hours | 1 | 0.1% | Ticket |

These are the starting values from Google's SRE workbook. The short window is 1/12 of the long one.

**Why not simply “errors over 1% for five minutes”?** A short spike at night with a few customers gives a page, although hardly any budget is used. And 0.8% for two days never gives one, although it uses more than half of the monthly budget. That was last month.

**How a decision is made.** Both windows have to agree. Red is the urgent path, amber the patient one, and grey means that nobody is disturbed.

```mermaid
flowchart TD
  E["Checkout requests<br/>good and bad"] -->|"recording rules"| R["Error rate over 5 m, 30 m, 1 h, 6 h, 3 d"]
  R --> F{"1 h and 5 m<br/>both over 14.4x?"}
  F -->|"yes"| P["Page now<br/>budget gone in 2 days"]
  F -->|"no"| M{"6 h and 30 m<br/>both over 6x?"}
  M -->|"yes"| P2["Page<br/>budget gone in 5 days"]
  M -->|"no"| S{"3 d and 6 h<br/>both over 1x?"}
  S -->|"yes"| T["Ticket for the owner"]
  S -->|"no"| N["No message<br/>visible on the dashboard"]
  classDef in fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef page fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef tick fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef calm fill:#f1f5f9,stroke:#475569,color:#0f172a
  class E,R,F,M,S in
  class P,P2 page
  class T tick
  class N calm
```

**Measuring once, for five teams.** If each team promises 99.9% and a checkout needs all five, the chain reaches only about 99.5% in the worst case (0.999⁵). So the checkout needs its own SLI at the entry point. The teams' internal targets are derived from that, and not the other way round.

## Worked example

**1. Rules:**

```yaml
groups:
  - name: checkout-slo
    rules:
      - record: slo:error_ratio:5m
        expr: sum(rate(http_requests_total{job="checkout",status=~"5.."}[5m]))
              / sum(rate(http_requests_total{job="checkout"}[5m]))
      # the same for 30m, 1h, 6h and 3d
      - alert: CheckoutBudgetBurnFast
        expr: slo:error_ratio:1h > (14.4 * 0.001) and slo:error_ratio:5m > (14.4 * 0.001)
        labels: {severity: page}
      - alert: CheckoutBudgetBurnMedium
        expr: slo:error_ratio:6h > (6 * 0.001) and slo:error_ratio:30m > (6 * 0.001)
        labels: {severity: page}
      - alert: CheckoutBudgetBurnSlow
        expr: slo:error_ratio:3d > (1 * 0.001) and slo:error_ratio:6h > (1 * 0.001)
        labels: {severity: ticket}
```

There's no `for`, because the windows already do that job.

**2. Proof with invented failures.** I had `promtool` 3.17.0 calculate the first two alerts for each minute over eight hours, at 1,000 checkouts a minute:

| Failure | Budget used | Fast alert | Medium alert |
| --- | ---: | --- | --- |
| Everything fails | 2.3% per minute | After **1 minute** | After 3 minutes |
| 20% fail for 15 minutes | 6.9% | After **5 minutes**, ends 3 minutes after the repair | After 11 minutes, ends 28 minutes after the repair |
| 20% fail for 2 minutes | 0.9% | Silent | Silent |
| 0.8% fail continuously | 5% after 4.5 hours | Silent | After **4.5 hours** |
| 0.2% fail continuously | Gone after 15 days | Silent | Silent: needs the ticket alert |

Each row is an argument in the discussion with the teams:

- Row 3 is one of the unnecessary pages of today.
- Row 4 is the two-day problem of last month. It would have been reported on the first morning.
- Row 5 shows why the third rule exists. I didn't test that one, because it needs three days of data.

A detail from row 2: the medium alert continues for nearly half an hour after the repair, because its short window is 30 minutes. The person on call should know that, or they'll look for a fault that's no longer there.

**3. The page contains what's needed for a decision:** current error rate, budget remaining, a link to the dashboard by route and version, and the runbook. The remaining budget over 30 days:

```promql
1 - (
  sum(increase(http_requests_total{job="checkout",status=~"5.."}[30d]))
    / sum(increase(http_requests_total{job="checkout"}[30d]))
) / 0.001
```

This query is expensive, so calculate it with recording rules. Prometheus also needs at least 30 days of data for it.

**4. Introducing it with five teams:**

| Weeks | Step | Done when |
| --- | --- | --- |
| 1–2 | Workshop with product, support and all five teams: one sentence, two SLIs | The same definition is signed by all |
| 3–6 | New alerts run silently. Weekly comparison with real incidents | Every known incident was found, with fewer than two false pages |
| 7 | New alerts page. The old ones only write to a channel | One week without a missed incident |
| 8–10 | Go through the 60 old alerts: delete, ticket, dashboard, or keep with a reason | Fewer than 10 page |
| Quarterly | Check target, budget and policy | Decision is written down |

**Who gets paged?** One rotation for the checkout as a whole, with a clear way to call in the five teams. If all five are paged at once, everyone waits for the others.

**Measure success** by pages per week (from 12 to about 2), share with an action (over 80%), and whether support hears about problems before we do.

## What changes if…

**Follow-up:** “One of the five services handles only 30 requests an hour, for business customers. The first failed request triggers a page. What do you do?”

<details>
<summary>Worked answer</summary>

One failure out of 30 is 3.3%, a burn rate of 33. The method assumes enough events, and here there aren't.

I'd check these options in this order:

1. **Measure together.** Is it part of the checkout that's already covered? Then the common SLI is enough, and the service needs no page of its own.
2. **Create artificial traffic.** A test order every minute gives 60 extra events an hour, and also finds failures at night. It must be recognisable, and mustn't distort the business figures.
3. **Set a minimum number.** The alert needs, for example, at least five failures in the window. It then reports later. That must be agreed with the business.
4. **Change the promise.** 99.9% of 21,600 requests a month allows only 21 failures. Perhaps 99% is honest.
5. **Make a single failure less serious,** with safe automatic repeats.

If each of these requests is very valuable, I'd look at each failure individually, as a ticket with a short deadline. That's no longer statistics, but it's right for 30 requests.

**Common mistake:** setting the SLO at 100% or 99.99% “because it's checkout”. The budget is then so small that every little thing triggers a page, and after two months the team ignores the SLO as it did the sixty alerts before.

</details>

## Practice and references

**Exercise:** SLO 99.5% in 30 days, 200 requests a second. (a) How large is the budget in requests? (b) Which error rate is a burn rate of 14.4? (c) A faulty release causes 10% errors for 25 minutes. How much of the budget is used, and does the fast alert fire? (d) A colleague wants to page at burn rate 14.4 on the 5-minute window only. What do you say?

<details>
<summary>Answer key</summary>

- **(a)** 200 × 2,592,000 s = 518.4 million requests. 0.5% is **2.59 million**.
- **(b)** 14.4 × 0.5% = **7.2%**.
- **(c)** Failures: 200 × 1,500 s × 10% = 30,000, or about **1.2%** of the budget. The error rate over the one-hour window reaches 10% × 25/60 = 4.2% at most, less than 7.2%. **The fast alert doesn't fire.** The medium one doesn't either: over six hours it's 10% × 25/360 = 0.7%, and the threshold is 3%. That's correct according to the definition, since only 1.2% of the budget is gone. If the business finds that unacceptable, the target is too low, not the alert wrong.
- **(d)** It's faster, but it fires on every short spike: 7.2% errors in five minutes use only 0.17% of the budget. The one-hour window makes sure that the page is worth it.

(c) is the most important one. An SLO is also a decision about which failures you *don't* get up for.

</details>

**References**

- Official: [Alerting on SLOs (Google SRE workbook)](https://sre.google/workbook/alerting-on-slos/) — Reading goal: follow the six steps up to several windows and burn rates, and the section on low traffic.
- Official: [Implementing SLOs (Google SRE workbook)](https://sre.google/workbook/implementing-slos/) — Reading goal: see how SLIs are chosen and how the parties agree.
- Official: [Service level objectives (Google SRE book)](https://sre.google/sre-book/service-level-objectives/) — Reading goal: read why 100% is the wrong target.
- Official: [Unit testing for rules](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) — Reading goal: turn your last incident into a test.
- Study: [Example error budget policy](https://sre.google/workbook/error-budget-policy/) — Reading goal: use it as a draft for the agreement between the five teams.

**Related:** [L-039 SLOs and budget policy for a platform](L-039-kubernetes-platform-slos-error-budget-policy.md) · [L-005 a freshness SLO for finance](L-005-finance-data-freshness-slo.md) · [P-059 grouping and routing of alerts](../02-practitioner/P-059-alertmanager-routing-alert-storm.md) · [S-060 working through an outage](../03-senior/S-060-correlate-metrics-dashboards-logs-outage.md)
