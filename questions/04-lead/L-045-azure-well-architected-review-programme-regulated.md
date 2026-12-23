# L-045 · Running a Well-Architected review programme for a regulated client

> “A regulated insurer has 40 workloads on Azure. Their regulator expects evidence that resilience and security risks are known, owned and being treated. One-off Well-Architected reviews have produced spreadsheets nobody follows up. Design a review programme that actually changes things and produces evidence an auditor would accept.”

**ID:** L-045 · **Band:** Lead · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Well-Architected, Security, Reliability, Cost · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **A programme, not an event:** tier workloads by criticality, set review depth and cadence by tier, and track findings to closure in the same system teams already use for work.
- **Use the platform's continuous signals between reviews:** Azure Advisor (its score is broken down into five categories that represent the Well-Architected pillars), Defender for Cloud's regulatory compliance view (the Microsoft cloud security benchmark is enabled by default), and Azure Policy compliance.
- **Every finding gets an owner, a decision and evidence:** fix, accept with an expiry, or transfer. Accepted risks are signed by the business owner, not the engineer.
- **Map findings to the client's control framework,** so the audit trail speaks the regulator's language.
- **Measure the programme:** findings closed, risk acceptances expiring, repeat findings, and whether incidents trace back to known, untreated findings.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The spreadsheets failed because a review was an event with no owner afterwards. I'd turn it into a programme with three parts.

**Tiering and cadence.** Not all 40 workloads need the same depth. With the business, I'd tier them by impact: say eight tier-1 workloads that are customer-facing or regulated get a facilitated review across all five pillars every six months, and after major changes; tier-2 an annual facilitated review; tier-3 a self-assessment using Microsoft's Well-Architected Review tool, checked by the platform team.

**Continuous signals between reviews.** Reviews are snapshots. Between them I'd use Azure Advisor, whose score is broken down by the five pillars; Defender for Cloud's regulatory compliance dashboard, which has the Microsoft cloud security benchmark by default and can add standards the regulator cares about; and Azure Policy compliance from the landing zone. A drop in any of these for a tier-1 workload triggers a look before the next review.

**Findings as work, with decisions.** Every finding goes into the team's backlog with an owner and a target date, tagged with the pillar and the client's control ID. Each has one of three outcomes: fixed, with evidence such as a policy compliance result or a test report; accepted, signed by the business owner with an expiry date; or transferred, for example to a vendor contract. A monthly risk forum reviews overdue items and expiring acceptances.

**Evidence.** For the regulator, the record is: the review, the findings, the decision for each, and the evidence of closure, all with dates and names. Exported Advisor and compliance reports go into the same record.

I'd measure the programme by closure rates for high findings, the number of expired acceptances, and whether post-incident reviews keep finding causes that were already known findings. If they do, the programme isn't working, whatever the spreadsheets say.”

</details>

## How it works and why

**What the framework gives you.** The Azure Well-Architected Framework is a design framework to improve the quality of a workload, built around five pillars, each with design principles and trade-offs. Microsoft's Azure Well-Architected Review is a self-assessment against those pillars.

**Continuous signals.**
- **Azure Advisor score:** an overall score broken down into five category scores, each representing one Well-Architected pillar. Recommendations you postpone or dismiss are excluded from the score at the next refresh, so dismissals need governance or the score flatters you.
- **Defender for Cloud regulatory compliance:** when Defender for Cloud is enabled, the Microsoft cloud security benchmark (MCSB) is enabled by default. Other compliance standards can be added once at least one paid Defender plan is enabled.
- **Azure Policy compliance:** the landing zone's guardrails, reported per subscription and assignment.

**Why tier.** Facilitated reviews are expensive. Spending them where the impact is highest, and using automation and self-assessment elsewhere, is the only way a small team covers 40 workloads.

The diagram shows the programme loop.

```mermaid
flowchart LR
  TIER["Tier workloads<br/>by business impact"] -->|"sets depth + cadence"| REV["Reviews<br/>facilitated or self-assessed"]
  SIG["Continuous signals<br/>Advisor, Defender, Policy"] -->|"trigger early review"| REV
  REV -->|"findings with pillar<br/>and control ID"| BL["Team backlogs"]
  BL -->|"fix + evidence"| EV["Evidence record"]
  BL -->|"accept: owner signs,<br/>expiry date"| RF["Monthly risk forum"]
  RF -->|"expired or overdue"| BL
  RF --> EV
  EV -->|"audit pack"| REG["Regulator / auditor"]
  classDef plan fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef work fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef gov fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef out fill:#dcfce7,stroke:#15803d,color:#14532d
  class TIER,SIG plan
  class REV,BL work
  class RF gov
  class EV,REG out
```

## Worked example

**Capacity plan for the first year** (illustrative effort figures):

| Tier | Workloads | Review type | Cadence | Effort per review | Yearly effort |
| --- | --- | --- | --- | --- | --- |
| 1 | 8 | Facilitated, all pillars, with app team and business owner | Every 6 months | 3 days | 8 × 2 × 3 = 48 days |
| 2 | 20 | Facilitated, focused on the two weakest pillars from Advisor | Yearly | 1.5 days | 20 × 1.5 = 30 days |
| 3 | 12 | Self-assessment, platform team spot-check | Yearly | 0.5 days | 12 × 0.5 = 6 days |
| | | | | **Total** | **84 days** |

Eighty-four days is roughly 40% of one engineer's working year. Without tiering, facilitated all-pillar reviews of all 40 workloads twice a year would take 40 × 2 × 3 = 240 days.

**One finding, end to end** (fictional example):

| Field | Value |
| --- | --- |
| Workload | Claims API (tier 1) |
| Pillar | Reliability |
| Finding | Database has no tested restore; PITR retention is the default |
| Client control ID | `<client-BCM-04>` (backup and restore testing) |
| Owner | Claims platform team lead |
| Decision | Fix by end of quarter |
| Evidence of closure | Restore test report with date, duration and row-count check; retention setting exported from the resource |
| Status at next review | Closed; next restore test scheduled quarterly |

**An accepted risk** (fictional): "Claims API runs in one region; regional outage RTO is 24 hours via geo-restore." Signed by the claims business owner, expiry in 12 months, with the condition that it's revisited if the claims volume doubles. The auditor sees the risk, who accepted it, why, and when it will be reconsidered.

**Programme metrics reported monthly:**
- high-severity findings open past their target date;
- risk acceptances expiring in the next 60 days;
- Advisor dismissals in tier-1 workloads (each needs a reason);
- incidents whose root cause matched an open or accepted finding.

## What changes if…

**Follow-up:** “Teams start dismissing Advisor recommendations to push their scores up before reviews. How do you respond?”

<details>
<summary>Answer</summary>

- **Expect it:** if the score is a target, it will be gamed. Dismissed and postponed recommendations are excluded from the score at the next refresh, so a rising score can mean nothing changed.
- **Govern dismissals:** require a reason for dismissals in tier-1 and tier-2 workloads, and review them in the risk forum like any accepted risk.
- **Change what you report:** report closed findings with evidence and incident outcomes, not the score alone. Use the score as a signal for where to look.
- **Keep it blameless:** teams game metrics when they're punished for them. Make clear that a known, owned risk is better than a hidden one.

**Common mistake:** making the review programme a compliance exercise run by a central team that "grades" app teams. Teams then optimise for the grade. The review is most useful when the owning team presents its own risks and decisions.

</details>

## Practice and references

**Exercise:** The regulator asks for evidence that the insurer's tier-1 workloads can recover from a regional outage within their stated RTO. Using the programme above, list what you'd hand over and where each item comes from.

<details>
<summary>Answer key</summary>

- **Inventory:** tier-1 workload list with each RTO and RPO, approved by business owners.
- **Design evidence:** the latest Well-Architected review for each, with reliability findings and their decisions.
- **Test evidence:** DR test reports with dates, measured recovery times against RTO, and issues found and fixed (see L-044).
- **Accepted risks:** any workload that doesn't meet its RTO, with the signed acceptance, reason and expiry.
- **Continuous evidence:** exported Advisor reliability recommendations and Defender for Cloud compliance status at the time of the request.
- **Governance:** minutes of the risk forum showing overdue and expiring items being handled.

</details>

**References**

- Official: [What is the Azure Well-Architected Framework?](https://learn.microsoft.com/en-us/azure/well-architected/what-is-well-architected-framework) — Reading goal: understand what the framework is for and how it handles trade-offs.
- Official: [Azure Well-Architected Framework pillars](https://learn.microsoft.com/en-us/azure/well-architected/pillars) — Reading goal: review each pillar's concerns and trade-offs.
- Official: [Azure Advisor score](https://learn.microsoft.com/en-us/azure/advisor/advisor-score) — Reading goal: learn how the score maps to pillars and how dismissals affect it.
- Official: [Regulatory compliance in Defender for Cloud](https://learn.microsoft.com/en-us/azure/defender-for-cloud/regulatory-compliance-dashboard) — Reading goal: learn the default benchmark and how to add standards.
- Study: [Azure Well-Architected Review assessment](https://learn.microsoft.com/en-us/assessments/azure-architecture-review/) — Reading goal: try the self-assessment used for tier-3 workloads.

**Related:** [F-046 Azure Well-Architected review of App Service and Azure SQL](../01-foundations/F-046-azure-well-architected-review-app-service-sql.md) · [L-044 Leading a regional outage](L-044-azure-regional-outage-bcdr-decision.md)
