# L-004 · How much should we commit to Savings Plans, and which kind?

> “Our AWS compute bill is about USD 80,000 a month, all On-Demand. The CFO wants a commitment discount this quarter, but engineering plans to move some services to containers and possibly another Region next year. How do you decide what to buy, how much, and for how long?”

**ID:** L-004 · **Band:** Lead · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You know the instruments and what each **locks in**: Compute Savings Plans (any instance family, Region, Fargate and Lambda), EC2 Instance Savings Plans (one family in one Region, deeper discount), Database Savings Plans, and Reserved Instances (RIs).
- You size the commitment from the **usage distribution**, not the average: commit near the steady baseline, because unused commitment is paid for anyway.
- You match flexibility to the **roadmap**: planned migrations favour Compute Savings Plans; a stable family in a fixed Region can take an EC2 Instance plan.
- You make it a **governed, repeatable process**: staggered purchases, coverage and utilisation targets, an owner, and a review cadence.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start from the hourly usage curve over the last few months, not the monthly total, because a Savings Plan is a commitment to spend a fixed amount every hour. If our lowest hours are around USD 80 an hour On-Demand and the median is about 110, committing near the floor is risk-free, and committing a bit above it can still pay off. Committing near the peak wastes money in quiet hours.

Then flexibility. Engineering plans to move to containers and maybe another Region, and Compute Savings Plans follow usage across instance families, Regions, Fargate and Lambda. So the core of the purchase is a Compute Savings Plan. For a service that will stay on one instance family in one Region, like our database-adjacent caching fleet, an EC2 Instance Savings Plan gives a deeper discount. Databases are covered separately; AWS now offers Database Savings Plans, or RIs where they fit better.

I'd buy one-year plans in tranches, say a third each quarter, so the commitments expire at different times and follow the roadmap. Targets: utilisation above 95% and coverage around 70 to 80%, reviewed monthly by FinOps with engineering. And I'd present the CFO with three options and their numbers, including the cost of over-committing.”

</details>

## How it works and why

**What a Savings Plan is.** You commit to a fixed amount of spend per hour (in USD per hour, at the discounted rates) for one or three years. Usage up to that amount is billed at Savings Plan rates; anything above is On-Demand. If usage falls below the commitment, you **still pay the full commitment**. AWS documents that Savings Plans can't be cancelled during the term. There is a narrow return window, for plans with an hourly commitment of USD 100 or less, purchased in the last seven days and in the same calendar month, to fix purchase mistakes.

**The types** (maximum discounts from AWS's Savings Plans guide; actual rates depend on term, payment option and usage):

| Instrument | Applies to | Flexibility | Up to |
| --- | --- | --- | --- |
| Compute Savings Plans | EC2 in any family, size, OS, tenancy or Region; Fargate; Lambda | Highest | 66% off On-Demand |
| EC2 Instance Savings Plans | One instance family in one Region, any size, OS, tenancy | Medium | 72% |
| Database Savings Plans | Aurora, RDS, DynamoDB, ElastiCache, DocumentDB, Neptune, Keyspaces, Timestream, DMS, OpenSearch Service (latest instance generations, plus serverless) | Engine, family, size, AZ and Region | 35% |
| Standard / Convertible RIs | A specific instance configuration; Convertible can be exchanged manually | Lowest / medium | 72% / 66% |

**How they're applied.** AWS applies EC2 RIs first, then Savings Plans. Within Savings Plans, **EC2 Instance Savings Plans apply before Compute Savings Plans**, because Compute plans have broader applicability. Savings Plans don't apply to Spot usage or usage already covered by RIs. In an organization, a plan applies first to the account that owns it, then to others according to sharing preferences (open by default; group or level sharing can restrict it to particular teams).

**Why size from the distribution.** Because you pay the commitment every hour, the best commitment level depends on how many hours your usage sits above it. Commit at the floor and every committed dollar is used. Commit at the median and you lose some value in the quietest hours, but save more in busy ones. Commit near the peak and the idle commitment outweighs the extra savings. The worked exercise below shows this.

**Roadmap fit.** Moving from EC2 to Fargate or Lambda, changing instance families (for example to Graviton), or shifting Regions keeps a Compute Savings Plan's discount, but would strand an EC2 Instance plan or Standard RI. That is the main reason to keep the flexible instrument as the core when the architecture is changing.

The diagram shows the layering. Green is committed, blue is flexible On-Demand, amber is Spot for interruptible work.

```mermaid
flowchart TB
  U["Hourly compute usage, On-Demand equivalent<br/>floor 80, median 110, peak 160 USD/h"] -->|"Stable family, fixed Region"| L1["EC2 Instance Savings Plan<br/>cache fleet, 1 year"]
  U -->|"Changing architecture"| L2["Compute Savings Plan<br/>bought in quarterly tranches"]
  U -->|"Databases"| L3["Database Savings Plan or RIs"]
  U -->|"Above the commitment"| L4["On-Demand<br/>peaks, new services"]
  U -->|"Interruptible batch"| L5["Spot"]
  classDef commit fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef flex fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef spot fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef src fill:#f1f5f9,stroke:#475569,color:#0f172a
  class U src
  class L1,L2,L3 commit
  class L4 flex
  class L5 spot
```

### Worked cost exercise

All rates are **hypothetical**: assume a one-year, no-upfront Compute Savings Plan gives 30% off On-Demand, so covering USD 1.00/h of On-Demand usage costs USD 0.70/h of commitment. Usage is simplified to three levels of On-Demand-equivalent spend: 40% of hours at USD 90/h, 40% at USD 115/h and 20% at USD 145/h (average USD 111/h, about USD 81,000 a month at 730 hours).

The hourly cost at usage *u* with commitment *c* covering *k* = c / 0.70 of On-Demand usage is: *c* + max(0, *u* − *k*).

| Option | Commitment (USD/h) | Covers On-Demand (USD/h) | Cost at 90 | Cost at 115 | Cost at 145 | Weighted average (USD/h) | Monthly (×730) | Saving vs none |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A. None | 0 | 0 | 90 | 115 | 145 | 111.0 | 81,030 | — |
| B. Floor | 56 | 80 | 66 | 91 | 121 | 87.0 | 63,510 | 17,520 (21.6%) |
| C. Median | 77 | 110 | 77 | 82 | 112 | 86.0 | 62,780 | 18,250 (22.5%) |
| D. Near peak | 91 | 130 | 91 | 91 | 106 | 94.0 | 68,620 | 12,410 (15.3%) |

Weighted average for C: 0.4 × 77 + 0.4 × 82 + 0.2 × 112 = 30.8 + 32.8 + 22.4 = 86.0.

**Reading it:** C saves only USD 730 a month more than B, but it is exposed if usage falls. If next year's container migration cuts usage by 15%, C's commitment sits partly idle in the quiet hours while B's is still fully used. D is clearly worse: the idle commitment in quiet hours costs more than the extra discount gains at peak. **Recommendation:** buy B now as a Compute Savings Plan; revisit in a quarter and add a tranche toward C if usage holds. Real discounts vary by instance, Region, term and payment option; use Cost Explorer recommendations and the purchase analyser with your own data.

## Worked example

**Read the evidence** (Cost Explorer APIs; requests have a small per-request charge):

```bash
aws ce get-savings-plans-purchase-recommendation \
  --savings-plans-type COMPUTE_SP --term-in-years ONE_YEAR \
  --payment-option NO_UPFRONT --lookback-period-in-days THIRTY_DAYS
aws ce get-savings-plans-utilization --time-period Start=2026-11-01,End=2026-12-01
aws ce get-savings-plans-coverage --time-period Start=2026-11-01,End=2026-12-01 --granularity MONTHLY
```

**Governance one-pager** (illustrative):

| Item | Decision |
| --- | --- |
| Owner | FinOps lead; purchase approved by finance and the platform lead |
| Cadence | Monthly review; purchases quarterly in tranches of about a third |
| Targets | Utilisation ≥ 95%; coverage 70–80% of steady compute |
| Guardrails | No 3-year plans until architecture is stable; EC2 Instance plans only for families with a 12-month roadmap commitment |
| Sharing | Open sharing across the organization; level sharing for a business unit that funds its own commitment |
| Reporting | Effective savings rate and unused commitment, by month |

## What changes if…

**Follow-up:** “Six months in, utilisation of our Savings Plans dropped to 82% after a big service was rewritten and got much cheaper. What now?”

<details>
<summary>Worked answer</summary>

The commitment can't be cancelled, so the job is to fill or absorb it. First, check whether the unused commitment can be absorbed elsewhere: with open sharing, other accounts' eligible usage picks it up automatically; if sharing is restricted, consider widening it. Second, pause new purchases and let the next tranche expire without renewal, which is exactly why tranches are staggered. Third, look for eligible usage that's currently paying On-Demand or would move from Spot to On-Demand for reliability. Report it honestly: the rewrite saved more than the idle commitment costs, so the business still came out ahead. Record the lesson in the purchase criteria: don't commit to a service's usage when its rewrite is on the roadmap.

**Common mistake:** buying the full recommendation from a 30-day lookback just before a known migration. Recommendations look backwards; commitments look forwards.

</details>

## Practice and references

**Exercise:** Using the same hypothetical 30% discount, a workload uses USD 60/h for 50% of hours, USD 90/h for 30% and USD 150/h for 20%. Compute the weighted hourly cost for commitments covering 60, 90 and 120 USD/h of On-Demand, and recommend one.

<details>
<summary>Answer key</summary>

No commitment: 0.5 × 60 + 0.3 × 90 + 0.2 × 150 = 30 + 27 + 30 = **87.0**. Cover 60 (commit 42): 42, 72, 132 → 21 + 21.6 + 26.4 = **69.0**. Cover 90 (commit 63): 63, 63, 123 → 31.5 + 18.9 + 24.6 = **75.0**. Cover 120 (commit 84): 84, 84, 114 → 42 + 25.2 + 22.8 = **90.0**, worse than buying nothing. Recommend covering 60, the floor: the spiky distribution means any commitment above the floor sits idle half the time. Pair it with autoscaling or Spot for the peaks.

</details>

**References**

- Official: [Savings Plans types](https://docs.aws.amazon.com/savingsplans/latest/userguide/plan-types.html) — Reading goal: compare the four plan types and what each applies to.
- Official: [Compute Savings Plans and Reserved Instances](https://docs.aws.amazon.com/savingsplans/latest/userguide/sp-ris.html) — Reading goal: see the flexibility comparison and that plans can't be cancelled.
- Official: [Understanding how Savings Plans apply to your usage](https://docs.aws.amazon.com/savingsplans/latest/userguide/sp-applying.html) — Reading goal: learn the order of application and the sharing preferences.
- Official: [Returning a purchased Savings Plan](https://docs.aws.amazon.com/savingsplans/latest/userguide/return-sp.html) — Reading goal: know the narrow conditions under which a purchase can be undone.
- Study: [What are Savings Plans?](https://docs.aws.amazon.com/savingsplans/latest/userguide/what-is-savings-plans.html) — Reading goal: understand the commitment model and where recommendations come from.

**Related:** [L-001 second region decision](L-001-second-region-for-contractual-rto.md) · [S-006 cross-zone data transfer cost](../03-senior/S-006-cross-zone-data-transfer-cost.md) · [F-007 S3 lifecycle for log archives](../01-foundations/F-007-s3-lifecycle-for-log-archives.md)
