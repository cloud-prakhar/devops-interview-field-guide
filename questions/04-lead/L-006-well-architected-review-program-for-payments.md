# L-006 · Run an AWS Well-Architected review program across a payments platform

> “We have fourteen workloads in our payments platform. Each team did a Well-Architected review once, two years ago, and nothing changed afterwards. As the platform lead, design a review program that actually reduces risk, and tell me how you'd show the board it's working.”

**ID:** L-006 · **Band:** Lead · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Well-Architected, Security, Reliability, Cost · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You treat Well-Architected as a **continuous mechanism**, not a one-off questionnaire: scope by business criticality, a cadence, an owner per workload, and follow-through.
- You use the AWS Well-Architected Tool features that support scale: **lenses** (including the Financial Services Industry Lens), **review templates** for shared answers, **profiles** for business priorities, **milestones** to measure progress, and an integration that turns improvements into tracked work.
- You define **risk handling**: each high-risk issue (HRI) is fixed, or explicitly accepted by a named owner with a review date.
- You report **outcome measures** to leadership (HRI trend, age of open HRIs, coverage of critical workloads) and you keep reviews blameless and useful to teams.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The last attempt failed because it was an event, not a mechanism. I'd build the mechanism in four parts.

Scope and cadence: tier the fourteen workloads. Tier 1, the card authorisation and ledger path, gets a full review every six months and a light check after major changes; tier 2 yearly. Each workload has a named business owner and a technical owner.

Consistency: in the Well-Architected Tool, apply the Framework lens plus the Financial Services Industry Lens to payments workloads, and a custom lens for our own standards, like our encryption and logging rules. Shared platform answers, such as identity, logging and network controls, go into a review template, so teams don't re-answer them and the answers stay consistent. A profile records our priorities, such as availability and regulatory compliance, so the tool prioritises the right questions.

Follow-through: every HRI becomes a ticket through the Jira connector, with an owner and a due date. If a team can't fix it this half, the business owner formally accepts the risk, with a review date. We save a milestone after each review and after each batch of fixes, so progress is measurable.

Reporting: each quarter the board sees HRIs open by tier, the age of the oldest ones, and accepted risks, alongside incidents. If HRIs aren't falling, that's a resourcing conversation, and that's the point.”

</details>

## How it works and why

**Why one-off reviews fail.** A review produces a list of risks. Without an owner, a due date and a repeat review, the list goes stale while the architecture changes. The program has to make improvement work visible and compete fairly with feature work.

**The tool's building blocks** (AWS Well-Architected Tool):
- **Workloads** are the unit of review: a set of components that deliver business value.
- **Lenses.** The Framework lens is applied automatically. Lenses from the **Lens Catalog** are maintained by AWS; the **Financial Services Industry Lens** covers design principles and best practices across the six pillars for financial services, including payments. **Custom lenses** let you add your own pillars, questions and best practices, and share them with other accounts. AWS documents a limit of five lenses added at a time and 20 per workload.
- **Review templates** contain pre-filled answers for best-practice questions, shareable with accounts or an organization, to drive consistency across teams.
- **Profiles** capture business context and goals, so the tool prioritises the most relevant questions and risks.
- **Milestones** record the state of a workload at a point in time. AWS recommends saving one after the initial review and after each improvement.
- **Risk levels.** A **high-risk issue (HRI)** is a choice AWS has found might have significant negative impact on the business; a **medium-risk issue (MRI)** has less impact.
- **Jira connector** syncs improvement items to Jira projects, automatically or manually, so they are tracked with other work.

**Governance that sticks.**
- **Tiering** focuses effort: a payments authorisation path deserves more scrutiny than an internal reporting tool.
- **Risk acceptance** is a legitimate outcome, but it must be explicit, time-boxed and owned by the business, not by the engineer who ran out of time.
- **Facilitation.** Reviews run as conversations with the team, ideally facilitated by someone outside it, focused on understanding rather than scoring. Teams that feel audited give optimistic answers.

The diagram shows the program loop. Blue is the review, amber is risk handling, green is measured improvement, purple is reporting.

```mermaid
flowchart LR
  T["Tier workloads<br/>owners named"] -->|"Schedule by tier"| R["Review in WA Tool<br/>Framework, FSI and custom lenses,<br/>shared review template"]
  R -->|"Save baseline milestone"| H["HRIs and MRIs"]
  H -->|"Jira connector"| F["Fix: tickets with owner and due date"]
  H -->|"Cannot fix this half"| A["Risk accepted by business owner<br/>with review date"]
  F -->|"Save milestone after fixes"| M["Measured improvement"]
  A -->|"Revisit at review date"| R
  M -->|"Quarterly"| B["Board report<br/>HRI trend, age, accepted risks"]
  B -->|"Resourcing decisions"| T
  classDef rev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef risk fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef rep fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class T,R rev
  class H,A risk
  class F,M good
  class B rep
```

## Worked example

**Tiering and cadence** (illustrative):

| Tier | Workloads | Full review | Light check | Lenses |
| --- | --- | --- | --- | --- |
| 1 | Card authorisation, ledger, payouts, fraud scoring | Every 6 months | After any major change | Framework, Financial Services Industry, custom |
| 2 | Merchant portal, reporting, notifications, onboarding, disputes | Yearly | — | Framework, custom |
| 3 | Internal tools (5) | Every 2 years, or self-assessment | — | Framework |

**Pull risk counts for the report** (read-only; the workload ID is a placeholder):

```bash
aws wellarchitected list-workloads --query 'WorkloadSummaries[].[WorkloadName,WorkloadId,RiskCounts]'
aws wellarchitected get-lens-review --workload-id 0123456789abcdef0123456789abcdef \
  --lens-alias wellarchitected --query 'LensReview.RiskCounts'
aws wellarchitected create-milestone --workload-id 0123456789abcdef0123456789abcdef \
  --milestone-name "2026-H2 after fixes"
```

**Quarterly board view** (illustrative):

| Measure | Q1 | Q2 | Q3 | Target |
| --- | --- | --- | --- | --- |
| Tier-1 workloads reviewed in last 6 months | 1 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |
| Open HRIs, tier 1 | 31 | 22 | 12 | ≤ 5 |
| Median age of open tier-1 HRIs | — | 74 days | 58 days | ≤ 90 days |
| Accepted risks (with review date) | 0 | 3 | 4 | All with owner and date |
| Incidents linked to a known open HRI | 2 | 1 | 0 | 0 |

The last row is the most persuasive for a board: it connects the review findings to real customer impact.

**Example HRI handling:**

| HRI | Workload | Decision | Owner | Due |
| --- | --- | --- | --- | --- |
| No tested restore of the ledger database | Ledger | Fix: quarterly restore test with timed evidence | Ledger tech lead | 6 weeks |
| Single Region for card authorisation | Authorisation | Accept for 2 quarters while L-001 analysis completes | VP Payments | Review 2027-06-30 |
| Long-lived access keys in payouts CI | Payouts | Fix: OIDC role for CI | Platform team | 2 weeks |

## What changes if…

**Follow-up:** “Teams complain the reviews take two days each and feel like an audit. Participation is dropping. What do you change?”

<details>
<summary>Worked answer</summary>

Reduce effort and increase value. Move shared platform answers into review templates, so teams only answer what's specific to them; that alone can remove a large share of the questions. Use profiles to focus on the questions that matter for the workload's business goals. Split the review into short sessions per pillar instead of a two-day block. Make the output useful to teams: their top three risks, with the platform team offering paved-road fixes (a module, a pipeline template) that close common HRIs for everyone. Report on the program's success by risks closed, never by naming teams with the most HRIs, because that teaches teams to answer optimistically.

**Common mistake:** measuring the program by number of reviews completed. That rewards running reviews, not reducing risk.

</details>

## Practice and references

**Exercise:** Pick a workload you know. Write a one-page review plan: tier, lenses, which answers would come from a shared template, the business goals for a profile, and the first milestone name. Then list three likely HRIs and decide, for each, fix or accept, with an owner.

<details>
<summary>Answer key</summary>

A good plan names a tier with a reason (customer or revenue impact), applies the Framework lens plus at least one relevant catalog lens, and moves platform-owned controls (identity, central logging, network baseline, backups policy) into a template. Profile goals should be specific (“99.95% availability for authorisation; PCI DSS scope reduction”). Likely HRIs: no tested restore, no load test at peak, overly broad IAM roles, no runbook for dependency failure. Each fix or acceptance has an owner who can actually make the decision, and acceptances have a date.

</details>

**References**

- Official: [Using lenses in AWS WA Tool](https://docs.aws.amazon.com/wellarchitected/latest/userguide/lenses.html) — Reading goal: understand catalog and custom lenses and the per-workload limits.
- Official: [Review templates in AWS WA Tool](https://docs.aws.amazon.com/wellarchitected/latest/userguide/review-templates.html) — Reading goal: learn how pre-filled answers are shared across teams.
- Official: [Milestones](https://docs.aws.amazon.com/wellarchitected/latest/userguide/milestones.html) — Reading goal: use milestones to measure improvement over time.
- Official: [AWS Well-Architected Tool Connector for Jira](https://docs.aws.amazon.com/wellarchitected/latest/userguide/jira.html) — Reading goal: see how improvement items become tracked work.
- Official: [Financial Services Industry Lens](https://docs.aws.amazon.com/wellarchitected/latest/financial-services-industry-lens/financial-services-industry-lens.html) — Reading goal: find best practices specific to payments and other financial workloads.
- Study: [AWS Well-Architected glossary](https://docs.aws.amazon.com/wellarchitected/latest/userguide/definitions.html) — Reading goal: learn the definitions of workloads, milestones, HRIs and MRIs.

**Related:** [F-011 Well-Architected review of a single-instance site](../01-foundations/F-011-well-architected-review-single-ec2-site.md) · [S-007 Well-Architected review of an analytics pipeline](../03-senior/S-007-well-architected-review-analytics-pipeline.md) · [L-001 second region decision](L-001-second-region-for-contractual-rto.md)
