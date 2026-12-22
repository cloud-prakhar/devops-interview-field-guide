# F-011 · Well-Architected review of a one-server website

> “A small client runs their online shop on a single EC2 instance. The web server and MySQL share it, SSH is open to the world and nobody has checked the backups. Use the AWS Well-Architected Framework to tell me the top risks and what you'd fix first.”

**ID:** F-011 · **Band:** Foundations · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Well-Architected, Reliability, Security, Databases, Cost · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You know the framework's **six pillars** and use them to find **concrete risks with evidence**, not to recite definitions.
- You **prioritise** by impact and effort: untested backups and open SSH come before high availability.
- Every recommendation names its **downside**, usually cost or complexity. You remember the review is a conversation with the workload owner, not an audit.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The AWS Well-Architected Framework has six pillars: operational excellence, security, reliability, performance efficiency, cost optimization and sustainability. I'd walk through them with the client, but three risks stand out.

First, reliability: there's no proven backup. If the disk or the instance is lost, the shop and all its orders are gone. My first fix is AWS Backup with daily snapshots, copied to another Region, and a test restore on a new instance. It's cheap and removes the biggest risk.

Second, security: SSH open to `0.0.0.0/0` invites brute-force attacks. I'd close port 22 and use Systems Manager Session Manager, which needs no inbound port and logs sessions.

Third, the database shares the web server. A traffic spike or a bad plugin can take both down, and patching means downtime. Moving MySQL to Amazon RDS gives managed backups and point-in-time restore. Multi-AZ can come later if the budget allows.

Each fix has a downside. RDS adds monthly cost and a short migration window. Session Manager needs the SSM agent and an instance role. So I'd present them in that order: backups this week, SSH next, RDS as a planned change.”

</details>

## How it works and why

**What the framework is.** AWS describes the Well-Architected Framework as a set of foundational questions for understanding how an architecture aligns with cloud best practices. It explicitly says a review is a **constructive conversation, not an audit**. The six pillars, from AWS's own definitions:

| Pillar | Plain-English question |
| --- | --- |
| Operational excellence | Can we run, observe and change this safely? |
| Security | Are data, identities and systems protected, and can we detect problems? |
| Reliability | Does it keep working, and recover when something fails? |
| Performance efficiency | Do we use the right resources as demand changes? |
| Cost optimization | Are we paying only for value delivered? |
| Sustainability | Are we minimising the environmental impact of running it? |

The **AWS Well-Architected Tool** in the console records answers per workload and flags **high-risk issues (HRIs)** and **medium-risk issues (MRIs)**, which become an improvement plan.

**Workload and assumptions.** WordPress-style shop: ~2,000 visits/day, 30 orders/day. One `t3.medium` in a public subnet of the default VPC. MySQL on the same EBS volume. Security group allows 22 and 80/443 from anywhere. No monitoring beyond the defaults. The owner can tolerate a few hours of downtime but not losing orders.

**Findings: risk, evidence, improvement, downside.**

| Pillar | Risk | Evidence you'd collect | Improvement | Downside |
| --- | --- | --- | --- | --- |
| Reliability (HRI) | Total data loss on instance or volume failure | No AWS Backup plan; `describe-snapshots` returns nothing recent | AWS Backup daily plan with cross-Region copy; quarterly restore test | Small storage cost; restore tests take staff time |
| Security (HRI) | SSH brute force; stolen key gives full access | Security group rule `22 0.0.0.0/0`; auth log full of failed logins | Remove port 22; use Session Manager with an instance role | Needs the SSM agent and instance role; team learns a new tool |
| Reliability / Performance | Web and database compete for CPU and memory; patching takes both down | CloudWatch CPU spikes match slow pages; MySQL on the same host | Move MySQL to Amazon RDS (single-AZ first) | Extra monthly cost; migration window; data-transfer planning |
| Operational excellence | Nobody hears about outages | No alarms or health checks | Route 53 or CloudWatch Synthetics check on the home page, plus a status-check alarm | Small cost; someone must own the alerts |
| Cost optimization | Paying for idle capacity at night; old snapshots | Average CPU 8%; manual snapshots from 2023 | Right-size after RDS move; Savings Plan once stable; lifecycle for old snapshots | Commitments reduce flexibility |
| Sustainability | Over-provisioned always-on capacity | Same utilisation evidence | Right-size; serve images from S3 via CloudFront caching | Some code or plugin changes |

**Why this order?** Ranking by *impact × likelihood ÷ effort*: losing orders is catastrophic, and backups are cheap and quick. Open SSH is likely to be exploited and quick to fix. RDS is valuable but a bigger project. High availability (two instances behind a load balancer) is real but last. The owner said a few hours of downtime is acceptable, and that recovery target is met once backups and restores work.

**Avoid forcing a pattern.** “Make it highly available across three Availability Zones” is textbook advice but may triple the bill for a shop with 30 orders a day. The framework is about understanding trade-offs, not maximising every pillar.

Read the two diagrams as before and after. Red boxes are high-risk findings and green boxes are improvements. Dotted arrows are protection flows, such as backups and copies, rather than user requests.

```mermaid
flowchart LR
  subgraph Before["Before"]
    U1["Customers"] -->|"HTTP and HTTPS"| EC2a["One EC2 instance<br/>web + MySQL"]
    Adm1["Admins"] -->|"SSH from anywhere"| EC2a
  end
  classDef risk fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef user fill:#dbeafe,stroke:#2563eb,color:#172554
  class EC2a,Adm1 risk
  class U1 user
```

```mermaid
flowchart LR
  subgraph After["After first three fixes"]
    U2["Customers"] -->|"HTTPS"| EC2b["EC2 web server"]
    Adm2["Admins"] -->|"Session Manager, no inbound port"| EC2b
    EC2b -->|"MySQL 3306 from web security group"| RDS[("Amazon RDS MySQL<br/>automated backups")]
    EC2b -.->|"Daily backup"| BK["AWS Backup vault"]
    BK -.->|"Copy"| BK2["Vault in second Region"]
  end
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef user fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef backup fill:#fef3c7,stroke:#d97706,color:#78350f
  class EC2b,RDS good
  class U2,Adm2 user
  class BK,BK2 backup
```

## Worked example

**Collect evidence with read-only commands** (AWS CLI v2; IDs are placeholders, and the output is illustrative):

```bash
# Security: who can reach port 22?
aws ec2 describe-security-groups --group-ids sg-0shop123 \
  --query 'SecurityGroups[0].IpPermissions[?FromPort==`22`].IpRanges[].CidrIp'
# ["0.0.0.0/0"]                                  <- HRI

# Reliability: any recent snapshots or backup plans?
aws ec2 describe-snapshots --owner-ids self --filters Name=volume-id,Values=vol-0shop123 \
  --query 'reverse(sort_by(Snapshots,&StartTime))[0].[SnapshotId,StartTime]'
# null                                           <- no snapshots at all
aws backup list-backup-plans --query 'BackupPlansList[].BackupPlanName'
# []

# Utilisation, for the cost and sustainability discussion (14 days, daily average)
aws cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name CPUUtilization \
  --dimensions Name=InstanceId,Value=i-0shop123example --statistics Average \
  --start-time "$(date -u -d '14 days ago' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 86400 \
  --query 'Datapoints[].Average'
```

**Record it in the AWS Well-Architected Tool:** create a workload, answer the reliability question about backing up data and the security questions about network protection, and save a milestone. The improvement plan lists the HRIs. After fixing backups and SSH, answer again and save a second milestone, so the client sees measurable progress.

**Verify the top fix:** restore the latest backup to a new instance in a test subnet, load the shop, and confirm yesterday's orders are present. Then terminate the test instance.

## What changes if…

**Follow-up:** “The client says money is tight. They can afford one change this month. Which, and how do you justify it?”

<details>
<summary>Worked answer</summary>

Tested backups. It addresses the only risk that is unrecoverable: losing orders and customer data. It costs little, a few dollars of snapshot storage for a small volume, though you should check the current pricing. Closing SSH costs nothing at all, so I'd do that the same day as a no-cost change. The justification is in the client's own terms: “If this server dies today, you lose every order and the shop is down for days while we rebuild. With this change, we can rebuild in about an hour with yesterday's data.”

**Common mistake:** leading with the most impressive architecture (load balancer, Auto Scaling, Multi-AZ RDS) instead of the most valuable fix. It costs more, takes longer, and leaves the shop exposed to data loss in the meantime. Prioritise by risk reduced per unit of cost and effort.

</details>

## Practice and references

**Exercise:** For the same shop, write one row each for the **performance efficiency** and **sustainability** pillars in the format risk / evidence / improvement / downside. Use only evidence you could actually collect.

<details>
<summary>Answer key</summary>

Performance efficiency. Risk: product images served from the instance make pages slow for distant users. Evidence: page-load tests from another continent; high `NetworkOut` on the instance. Improvement: move images to S3 and serve them through CloudFront. Downside: a plugin or configuration change, plus CloudFront request costs.

Sustainability. Risk: an always-on instance far larger than needed. Evidence: CPU averages 8% over 14 days and memory is low (from the CloudWatch agent). Improvement: right-size, for example to a smaller burstable or Graviton instance after testing. Downside: needs a load test and possibly an AMI or architecture change.

</details>

**References**

- Official: [AWS Well-Architected Framework — Definitions (the six pillars)](https://docs.aws.amazon.com/wellarchitected/latest/framework/definitions.html) — Reading goal: learn AWS's one-line definition of each pillar.
- Official: [AWS Well-Architected Tool — Workloads and risks](https://docs.aws.amazon.com/wellarchitected/latest/userguide/workloads.html) — Reading goal: see how HRIs and MRIs are recorded and tracked through milestones.
- Official: [AWS Systems Manager Session Manager](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager.html) — Reading goal: confirm it needs no inbound ports or bastion hosts.
- Study: [AWS Well-Architected Framework overview](https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html) — Reading goal: read why AWS calls a review a conversation, not an audit.

**Related:** [F-009 EBS, instance store, EFS or S3](F-009-choose-ec2-storage.md) · [L-001 second region decision](../04-lead/L-001-second-region-for-contractual-rto.md)
