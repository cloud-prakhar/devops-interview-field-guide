# L-001 · Does a second region justify its cost?

> “Our contracts promise a four-hour recovery time after a disaster. We run in one AWS Region today. Finance wants to know if a second region is worth the money. What would you recommend?”

**ID:** L-001 · **Band:** Lead · **Technology:** AWS · **Style:** Decision · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Cost, Databases, Architecture · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You **clarify the commitment** before pricing anything: what counts as a disaster in the contract, the recovery point objective (RPO) as well as the recovery time objective (RTO), the penalties, and whether customers can demand test evidence.
- You compare DR strategies with **measured or estimated recovery times and explicit costs**, and you reason about the cost of *missing* the commitment, not just the cost of meeting it.
- You lead the decision. You name owners, a phased plan, **exit criteria** that would make you change course, and how you will tell executives and customers.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd read the contract with Legal. If ‘disaster’ includes loss of a whole AWS Region, then today we don't meet it. Our multi-Availability Zone design protects against a data-centre failure, not a regional one. Our last restore drill into another region took about nine hours. So this isn't really ‘is a second region worth it?’ We've already promised four hours. The real choice is to invest, or to renegotiate what we promised.

Then I'd lay out the four AWS disaster-recovery strategies with our own numbers.
- Backup and restore is cheap but misses four hours.
- Pilot light keeps data continuously replicated: Aurora Global Database for the database, S3 replication for files, infrastructure as code ready to scale. I'd estimate about one to one-and-a-half hours to recover, for roughly 12% more spend.
- Warm standby gets closer to twenty minutes but costs about a third more.
- Active/active needs a redesign we don't need for a four-hour target.

I'd recommend pilot light. Its yearly cost breaks even with our penalty exposure at a fairly low chance of a long regional outage. More importantly, it lets us honour the contract with evidence.

I'd run it as a programme. The platform team owns the secondary environment, service teams own their runbooks, and we rehearse quarterly. The exit criterion is that a rehearsal must recover in under two hours, which leaves margin. If rehearsals drift past two and a half hours, or sales start promising one hour, we move to warm standby. I'd brief the executives on cost and risk, and give Customer Success a short statement with the date of the next DR test.”

</details>

## How it works and why

### Start with the commitment, not the architecture

Clarify, or supply assumptions for, these questions:

| Question | Why it changes the answer | Assumption used here |
| --- | --- | --- |
| Does “disaster” include a full Region outage? | If not, multi-AZ may already comply | Yes, contract says “loss of primary hosting location” |
| What RPO is promised? | Drives replication choice more than RTO does | 15 minutes |
| What happens if we miss it? | Sets the cost of failure | 10% monthly service credit to affected customers, plus a termination right |
| Must we show test evidence? | Untested DR is a promise without proof | Annual DR test report on request |
| Which dependencies are regional? | Often the real blocker | KMS keys, secrets, container images, identity provider callbacks, partner IP allowlists |

The AWS DR whitepaper defines RTO as the maximum acceptable delay between interruption and restoration, and RPO as the maximum acceptable time since the last recovery point. It also points out that a multi-AZ design may be enough when your disaster scope is a single data centre. That is exactly why the contract wording matters.

### The four strategies

AWS groups DR strategies into four approaches, from cheapest and slowest to most expensive and fastest. The times in this table are **illustrative for this workload**. Measure your own in rehearsals.

| Strategy | What runs in Region B | Data replication | Illustrative RTO | Main risk |
| --- | --- | --- | --- | --- |
| Backup and restore | Nothing; backups copied cross-Region | AWS Backup copies, S3 replication | Many hours (our drill: ~9 h) | Restore time grows with data size; rarely rehearsed |
| Pilot light | Data stores live; compute off or minimal | Aurora Global Database (typically under 1 s lag per AWS), S3 Cross-Region Replication | ~1–1.5 h | Scaling up depends on control-plane APIs during a crisis |
| Warm standby | Scaled-down full stack serving test traffic | Same | ~15–30 min | Cost; drift between Regions |
| Multi-site active/active | Full production in both | Multi-writer design | Near zero | Data consistency redesign; highest cost |

**Data plane versus control plane.** The whitepaper advises using data-plane operations for failover where possible, because data planes are typically designed for higher availability than control planes. Launching instances or changing Auto Scaling settings are control-plane calls. Pilot light depends on them during the very event that may impair them. Warm standby depends on them less, because capacity already runs. A lead should name this trade-off explicitly rather than treat all RTO estimates as equally reliable. Amazon Application Recovery Controller (ARC) routing controls exist to make the traffic switch itself highly reliable.

**RPO mechanics.** Aurora Global Database replicates to secondary Regions with latency AWS describes as typically under a second, which comfortably meets 15 minutes. S3 Replication Time Control replicates 99.9% of objects within 15 minutes, which is just inside the RPO for documents. Track the replication metrics, because the guarantee is statistical.

### Worked cost exercise

**All rates below are hypothetical round numbers for teaching, not published AWS prices.** Replace them with your Cost Explorer data and current pricing pages before presenting.

**Assumptions:** production spend in Region A is **USD 60,000/month**. Annual recurring revenue (ARR) is USD 24 million, spread across 400 customers. If an outage exceeds RTO: credits of 10% of one month's fees for all customers = 24,000,000 / 12 × 10% = **USD 200,000**. Plus an assumed churn of 10% of ARR = **USD 2.4 million** (the dominant term). Total exposure per missed-RTO event ≈ **USD 2.6 million**.

| Option | Added monthly cost | Added annual cost | Meets 4 h RTO? |
| --- | ---: | ---: | --- |
| Backup and restore (cross-Region backup copies, S3 replication) | 1,500 | 18,000 | No (drill: ~9 h) |
| Pilot light (Aurora secondary cluster, replication, idle networking, rehearsals) | 7,000 | 84,000 | Yes (target < 2 h) |
| Warm standby (25% capacity running) | 19,000 | 228,000 | Yes, with margin |
| Active/active (full second stack plus re-architecture amortised) | 45,000 | 540,000 | Yes |

**Break-even probability** for pilot light versus backup-and-restore:

(84,000 − 18,000) / 2,600,000 ≈ **2.5% per year**.

If you believe the annual chance of a regional event long enough to breach four hours is above ~2.5%, pilot light pays for itself in expected-value terms.

**Sensitivity.**

| Annual probability of a breaching event | Expected loss with backup/restore | Pilot light worth it on expected value? |
| --- | ---: | --- |
| 1% | 26,000 | No (66,000 extra cost > 26,000) |
| 2.5% | 65,000 | Break-even |
| 5% | 130,000 | Yes |
| Churn assumption halved (exposure 1.4 M), p = 5% | 70,000 | Marginal |

**Why expected value is not the whole answer.** The commitment already exists in signed contracts, and customers can ask for evidence. At 1% probability the maths says “don't bother”. But knowingly holding a promise you cannot meet is a legal and trust risk, not just a financial one. The honest alternatives are to invest, or to renegotiate to “RTO 4 h for Availability Zone failures; best effort for Region loss” at renewal. A lead presents both options.

### Recommended architecture (pilot light)

Read left to right. Region A (green) serves all traffic. Dotted arrows are continuous replication into Region B (amber), where data is live but compute is minimal. The red path is used only during failover and is a planned, rehearsed switch.

```mermaid
flowchart LR
  Users["Customers"] -->|"DNS via ARC routing control"| R53["Route 53"]
  R53 -->|"Normal: 100%"| AppA["Region A app tier<br/>full capacity"]
  R53 -.->|"Failover only"| AppB["Region B app tier<br/>scaled to minimum"]
  AppA -->|"Reads and writes"| DBA[("Aurora primary cluster")]
  DBA -.->|"Global Database replication, under 1 s typical"| DBB[("Aurora secondary cluster")]
  S3A["S3 documents, Region A"] -.->|"Replication Time Control"| S3B["S3 replica, Region B"]
  IaC["Pipeline + IaC for Region B"] -->|"Scale up during failover"| AppB
  AppB -->|"After promotion"| DBB
  classDef primary fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef standby fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef control fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef failover fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class AppA,DBA,S3A primary
  class DBB,S3B standby
  class Users,R53,IaC control
  class AppB failover
```

### Leading it: owners, phases, exit criteria, communication

| Phase | Scope | Owner | Exit criteria |
| --- | --- | --- | --- |
| 0. Dependency inventory (2 weeks) | List every Region-pinned dependency: KMS keys, Secrets Manager, ECR images, IdP redirect URLs, partner allowlists | Platform lead + each service owner | Signed-off list with an owner and a Region B plan for each item |
| 1. Data replication (4 weeks) | Aurora Global Database, S3 Replication Time Control, multi-Region KMS keys, cross-Region backup copies | Data platform team | Replication lag dashboards; RPO alarm under 15 minutes |
| 2. Recovery environment (6 weeks) | Region B infrastructure as code, minimal compute, runbook, DNS switch with ARC | Platform team | Automated scale-up tested in isolation |
| 3. Rehearsal (1 day, then quarterly) | Full failover of a staging copy, then production during a maintenance window | SRE lead as incident commander | Recovery under **2 h** measured end to end; no data loss beyond RPO |
| 4. Evidence and comms | DR test report, customer statement, executive memo | Engineering director + Customer Success + Legal | Report filed; trust page updated |

**Change-course triggers:** two rehearsals over 2.5 h → move to warm standby. Sales commits to an RTO under 1 hour → re-run this analysis. Regional dependency that can't be replicated, such as a partner IP allowlist → escalate to contract or vendor.

**Communication:** a one-page executive memo (risk, options, cost, recommendation, decision needed by date), a customer-facing statement that is accurate about scope, and an internal runbook with named roles.

## Worked example

**Rehearsal scorecard (illustrative output from a staging rehearsal):**

| Step | Target | Observed | Note |
| --- | --- | --- | --- |
| Declare disaster and assemble | 10 min | 14 min | Paging list was out of date |
| Fail over Aurora Global Database to Region B | 5 min | 3 min | Unplanned-failover procedure, primary treated as lost |
| Scale Region B compute to 100% | 30 min | 52 min | Hit a vCPU service quota in Region B |
| Switch DNS with routing control | 5 min | 2 min | Data-plane operation |
| Smoke tests and declare recovered | 15 min | 18 min | One secret missing in Region B |
| **Total** | **< 2 h** | **1 h 29 min** | Pass, with 3 actions |

**Actions:** raise the Region B quotas *now* (a quota increase during an incident is a control-plane dependency); add the missing secret to replication; automate the paging roster.

Read-only checks you can run anytime:

```bash
# Aurora global database: confirm a secondary exists in Region B
aws rds describe-global-clusters --global-cluster-identifier orders-global \
  --query 'GlobalClusters[0].GlobalClusterMembers[].{arn:DBClusterArn,writer:IsWriter}'
# S3 replication configuration includes Replication Time Control
aws s3api get-bucket-replication --bucket docs-prod-region-a \
  --query 'ReplicationConfiguration.Rules[].ReplicationTime.Status'
# Region B quota headroom for On-Demand standard instances (vCPU)
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A --region eu-central-1 \
  --query 'Quota.Value'
```

## What changes if…

**Follow-up:** “The CFO says: we've never had a regional outage in five years. Can't we just accept the risk?”

<details>
<summary>Worked answer</summary>

“We can, but then let's accept it explicitly and fix the promise. Five years without an event tells us the probability is low. It doesn't tell us it's zero, and the exposure is large, about USD 2.6 million on these assumptions. There are two coherent positions. Either we fund pilot light (around USD 84,000 a year) and can show customers a passing DR test, or we change contract language at renewal to cover zone failures only, and accept the regional risk with Legal's sign-off. What isn't coherent is keeping the four-hour promise without the means to meet it. If we choose risk acceptance, I'd record it in the risk register with an owner and a review date.”

**Common mistake:** presenting only the cost of the solution (USD 84,000) without the cost of failure, or treating the decision as purely technical. Finance hears a cost with no benefit and says no, and the contractual gap stays hidden. Always pair the spend with the exposure it reduces, and show the decision options, including renegotiation.

</details>

## Practice and references

**Exercise:** Re-run the break-even with these changes. Pilot light rises to USD 10,000/month, churn on a breach is 5% of ARR, and credits stay at USD 200,000. What annual probability makes pilot light worth it? What non-financial argument remains?

<details>
<summary>Answer key</summary>

Exposure = 200,000 + 5% × 24,000,000 = 1,400,000. Extra annual cost versus backup/restore = 120,000 − 18,000 = 102,000. Break-even = 102,000 / 1,400,000 ≈ **7.3% per year**. That is much harder to justify on expected value alone. The remaining argument is contractual: you have promised four hours and may be asked for evidence. So either fund it, or renegotiate the scope.

</details>

**References**

- Official: [Disaster recovery options in the cloud (AWS whitepaper)](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html) — Reading goal: compare the four strategies and read the data-plane versus control-plane guidance for failover.
- Official: [Business continuity plan: RTO and RPO](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/business-continuity-plan-bcp.html) — Reading goal: use the official definitions of RTO and RPO and see how cost rises as targets shrink.
- Official: [Using Amazon Aurora Global Database](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-global-database.html) — Reading goal: confirm the typical replication latency and the RPO management options.
- Official: [S3 Replication Time Control](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html) — Reading goal: note the 99.9%-within-15-minutes objective and the metrics to alarm on.
- Study: [AWS Well-Architected Reliability Pillar — Plan for disaster recovery](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/plan-for-disaster-recovery-dr.html) — Reading goal: map this decision to the reliability best practices and the requirement to test DR regularly.

**Related:** [S-001 hung process detection and replacement](../03-senior/S-001-hung-process-health-checks.md)
