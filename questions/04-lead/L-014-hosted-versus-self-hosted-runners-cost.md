# L-014 · GitHub-hosted or self-hosted runners: a cost decision you can defend

> “Our GitHub Actions bill is about USD 14,000 a month and growing. An engineer proposes moving all CI to self-hosted runners on our Kubernetes cluster with spot instances, saying it'll be ‘basically free’. You own the decision. How do you decide, and what do you recommend?”

**ID:** L-014 · **Band:** Lead · **Technology:** GitHub Actions · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Architecture · **Also:** Kubernetes, AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You compare **total cost of ownership**, not just the per-minute bill:
  - compute at realistic utilisation;
  - the cluster and network;
  - engineering time;
  - security work;
  - the cost of slower or failed builds.
- You know the pricing facts:
  - hosted runner minutes are billed per minute and rounded up per job;
  - rates differ by size;
  - GitHub's billing page currently lists self-hosted runner usage as free.
- You account for what self-hosting changes:
  - **utilisation**: you pay for idle and scale-up headroom;
  - **spot interruptions**;
  - **isolation**: ephemeral runners, network design;
  - on-call ownership.
- You look for **cheaper wins first**: fewer minutes (caching, test selection), right-sized runners, then a **hybrid** where it pays.
- You decide with a pilot and a measured comparison, and set a review point.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“‘Basically free’ only counts GitHub's line item. I'd compare total cost over a year.

The hosted side is easy to compute: billed minutes times the rate per runner size. Minutes are rounded up per job, so lots of short jobs inflate it. The self-hosted side has four parts:
- **Compute at real utilisation.** Runners scale up after jobs queue, nodes don't pack perfectly, and we keep warm capacity, so 50 to 70% utilisation is realistic, not 100%.
- **Platform cost.** The cluster, NAT gateways and data transfer, caches and registries.
- **People.** Someone builds and patches the runner platform and is on call when CI is down.
- **Security.** Ephemeral runners, network egress controls, keeping public repositories off them.

On our numbers, the hosted bill is about 13,800 a month. Self-hosted comes out at about 14,000 with on-demand nodes, or 11,500 with mostly spot, once half an engineer is included. That's a modest saving with new operational risk.

So I'd recommend:
1. **Cut minutes first**: caching, test sharding, path filters, cancelling superseded runs. That often saves 20 to 30% with no new platform.
2. **Pilot ARC for the heavy 8-core jobs only**, where the per-minute rate is highest and spot works well with retries.
3. **Keep hosted runners for everything else**, including public repositories.

We review after a quarter with measured utilisation, interruption rate and queue times.”

</details>

## How it works and why

**Hosted pricing.** GitHub bills hosted runner time per minute, rounding each job's time up to the whole minute. Examples from the pricing reference: Linux 2-core x64 USD 0.006 a minute, Linux 8-core USD 0.022, Windows 2-core USD 0.010, macOS USD 0.062. Larger runners need the Team or Enterprise Cloud plan. The billing page lists standard hosted runners in public repositories and self-hosted runners as usage that stays free and doesn't use your included minutes. Check it again before deciding, because pricing changes.

**Self-hosted costs that “free” hides.**
- **Utilisation.** You pay for nodes, not jobs. Scale-up takes time, so you keep a warm pool; nodes can't be filled perfectly; nights and weekends are quiet. ARC can scale runner pods to zero (`minRunners: 0`), but cluster nodes scale on their own schedule.
- **Spot.** Spot capacity is cheaper but AWS can reclaim it with a two-minute interruption notice. CI jobs longer than that fail and must be retried, which costs time and minutes.
- **Platform.** The cluster, NAT and data transfer (image pulls, dependency downloads), caches and registries, monitoring.
- **People.** Building ARC, upgrading runners and images, on-call for “CI is down”. This is usually the largest line.
- **Security.** Ephemeral pods, runner groups per trust level, egress controls, no public repositories ([S-013](../03-senior/S-013-self-hosted-runner-isolation-design.md)).

**What self-hosting can gain.** Bigger machines for less, warm local caches that make jobs faster (fewer minutes), access to private networks without exposing them, and special hardware. GitHub-hosted larger runners also offer static IP addresses and Azure private networking, which covers some network needs without self-hosting.

**Cheaper wins first.** Build minutes are the multiplier on any rate. Dependency caching, test sharding and selection, skipping unaffected jobs, and `concurrency` with `cancel-in-progress` on pull requests often cut minutes substantially ([P-015](../02-practitioner/P-015-speed-up-a-slow-ci-pipeline.md)).

The diagram shows the decision. Blue is analysis, purple is a decision, green is the outcome.

```mermaid
flowchart LR
  A["Current bill by runner size,<br/>minutes per job"] -->|"first"| B["Cut minutes:<br/>cache, shard, filter, cancel"]
  B -->|"remaining spend"| C{"Heavy jobs a large<br/>share of cost?"}
  C -->|"yes"| D["Pilot ARC + spot<br/>for heavy jobs only"]
  C -->|"no"| E["Stay on hosted,<br/>right-size runners"]
  D -->|"measure utilisation,<br/>interruptions, queue time"| F{"TCO lower and<br/>reliability OK?"}
  F -->|"yes"| G["Hybrid: heavy on ARC,<br/>rest hosted"]
  F -->|"no"| E
  classDef an fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef dec fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef out fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,B,D an
  class C,F dec
  class E,G out
```

## Worked example

### Worked cost exercise

Runner rates are GitHub's published prices. All other prices are **hypothetical** round numbers for the exercise; use your own quotes.

**Workload:** 1.2 million job-minutes a month on Linux 2-core, 300,000 on Linux 8-core.

**Hosted:**

| Item | Calculation | Monthly USD |
| --- | --- | --- |
| Linux 2-core | 1,200,000 × 0.006 | 7,200 |
| Linux 8-core | 300,000 × 0.022 | 6,600 |
| **Total** | | **13,800** |

**Self-hosted on Kubernetes (ARC):**

- Core-minutes needed: 1,200,000 × 2 + 300,000 × 8 = 4,800,000, which is 80,000 core-hours.
- At 60% average utilisation: 80,000 ÷ 0.6 ≈ 133,333 core-hours provisioned, which is about 16,667 node-hours of 8-core nodes.

| Item | On-demand nodes | 70% spot / 30% on-demand |
| --- | --- | --- |
| Nodes (hypothetical USD 0.34/h on-demand, 0.12/h spot) | 16,667 × 0.34 ≈ 5,667 | 11,667 × 0.12 + 5,000 × 0.34 = 1,400 + 1,700 = 3,100 |
| Cluster fee (hypothetical) | 73 | 73 |
| NAT, data transfer, cache storage (hypothetical) | 800 | 800 |
| Engineering: 0.5 engineer (hypothetical USD 15,000/month loaded) | 7,500 | 7,500 |
| **Total** | **≈ 14,040** | **≈ 11,473** |

**Reading it.**
- On-demand self-hosting costs about the same as hosted.
- Mostly-spot saves about USD 2,300 a month, around 17%, if utilisation really reaches 60% and spot interruptions stay rare.
- Engineering time is over half the self-hosted cost, so the result depends heavily on it.
- At 40% utilisation, nodes alone would be 1.5 times higher. The saving disappears.

**A cheaper first step.** If caching and test selection cut minutes by 25%, the hosted bill drops to about USD 10,350 with no new platform. That beats the spot option, and the two can be combined later.

**Recommendation from these numbers:**
1. Cut minutes now.
2. Pilot ARC with spot nodes for the 8-core jobs only, which are 48% of the hosted bill.
3. Decide on the measured pilot.

## What changes if…

**Follow-up:** “Builds also need access to an on-premises artifact server and test databases, and security won't expose them to the internet. Does that change the decision?”

<details>
<summary>Answer</summary>

Yes. Now the question is network access, not only cost. Options:
- self-hosted runners inside that network (ARC on an on-premises or connected cluster), for the jobs that need it;
- GitHub-hosted larger runners with Azure private networking or static IPs, if the network can be reached that way and the plan allows;
- move the test dependencies to a reachable environment.

I'd put only the jobs that need private access on self-hosted runners, in their own runner group with strict egress. Everything else stays hosted, which limits both the blast radius and the operational load.

**Common mistake:** moving all CI to self-hosted because a few jobs need private network access. You take on the whole platform's cost and risk to solve a problem that affects a small share of jobs.

</details>

## Practice and references

**Exercise:** Export one month of your organization's Actions usage (or invent a plausible one). Split it by runner size and job length. Compute the hosted cost, then a self-hosted estimate at 40%, 60% and 80% utilisation using your own node price and engineering estimate. At what utilisation does self-hosting break even?

<details>
<summary>Answer key</summary>

With the example numbers and mostly-spot nodes, node cost scales with 1 ÷ utilisation. At 60%, nodes cost USD 3,100. At 40%, about 4,650. At 80%, about 2,325.

Fixed costs are 73 + 800 + 7,500 = 8,373, so totals are about 13,023, 11,473 and 10,698. Self-hosting breaks even with hosted (13,800) at about 35% utilisation. Below that, hosted is cheaper.

If engineering time is a full engineer instead of half, self-hosted never wins on these numbers. That's why the engineering estimate needs the most scrutiny. Using exported usage data costs nothing.

</details>

**References**

- Official: [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) — Reading goal: get per-minute rates and the rounding rule.
- Official: [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) — Reading goal: see which usage is free and how included minutes apply.
- Official: [Larger runners](https://docs.github.com/en/actions/concepts/runners/larger-runners) — Reading goal: compare static IPs and private networking with self-hosting.
- Official: [Actions Runner Controller](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller) — Reading goal: understand autoscaling runner scale sets.
- Official: [Spot Instance interruption notices](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html) — Reading goal: plan for the two-minute warning.
- Study: [AWS Well-Architected Cost Optimization pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost-optimization.html) — Reading goal: frame the decision as total cost of ownership.

**Related:** [P-015 speed up a slow CI pipeline](../02-practitioner/P-015-speed-up-a-slow-ci-pipeline.md) · [S-013 self-hosted runner isolation](../03-senior/S-013-self-hosted-runner-isolation-design.md) · [L-004 Savings Plans commitment strategy](L-004-savings-plans-commitment-strategy.md)
