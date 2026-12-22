# L-002 · How do you move a company from one big AWS account to many, without stopping delivery?

> “Everything we run, production, staging, data and experiments, lives in one AWS account that is eight years old. You're the platform lead. Lay out how you would get us to a multi-account setup over the next year, and how you'd keep teams shipping while you do it.”

**ID:** L-002 · **Band:** Lead · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Security, Well-Architected · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You set a **target state and a migration path**, and you know the path is mostly about people, dependencies and sequencing, not about clicking “create account”.
- You get the **management account** right: a new, empty account creates the organization, and the legacy account joins as a member, so guardrails apply to it.
- You move workloads **by building new, not moving resources**: most AWS resources can't be transferred between accounts, so you redeploy from code and migrate data, starting with the least risky workloads.
- You give **measurable milestones**, a funding argument, and a plan for what stays in the legacy account and how it is contained.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd frame it as three phases, each one delivering value on its own.

Phase one, the foundation, in the first quarter. Create a brand-new account to be the organization's management account. The old account must not become the management account, because SCPs don't apply there, and it's full of workloads. Invite the legacy account in as a member, set up a log archive and a security tooling account, IAM Identity Center, and baseline guardrails. The day it joins, the legacy account gets organization-wide CloudTrail and a few protective SCPs, which is already a security improvement with zero workload moves.

Phase two, new work lands in new accounts. Account vending through a pipeline, so any new service starts in its own prod and non-prod accounts. Shared networking from a network account, either Transit Gateway or shared subnets, so new and old can talk during the transition.

Phase three, migrate existing workloads, lowest risk first. Experiments and staging first, then stateless services, then data stores with a planned cutover each. Most resources can't be moved between accounts, so each migration is a redeploy from infrastructure as code plus a data migration.

I'd track it with numbers: share of spend in workload accounts, IAM users with keys, and services still in the legacy account. And I'd agree up front that the legacy account may end up holding one or two hard-to-move systems, fenced by SCPs, rather than chasing 100%.”

</details>

## How it works and why

**Why multiple accounts.** An account is the hard boundary for permissions, service quotas and billing. In one shared account, a broad role or a runaway experiment can reach production, quotas are shared by everyone, and cost allocation depends entirely on tagging discipline. The target is the structure from S-003: OUs for security, infrastructure, workloads (prod and non-prod) and sandboxes.

**The management account decision.** The account that creates an organization becomes its management account, and AWS documents that **SCPs don't affect users or roles in the management account**. The AWS Organizations FAQ adds that you can't change which account is the management account. If the eight-year-old account created the organization, every workload in it would sit outside the guardrails for good. So create a new, empty account first, create the organization there, and **invite** the legacy account. The invited account's owner accepts the invitation. Once it is a member, SCPs, organization trails and delegated security services cover it.

Two SCP details to plan for:
- With SCPs enabled, the default `FullAWSAccess` policy is attached automatically to every entity in the root. AWS warns that removing it without a replacement makes every action from member accounts fail. Add deny statements alongside it.
- Start the legacy account with only a few **deny** guardrails (protect CloudTrail, deny leaving the organization, deny unused Regions after checking usage), because it has eight years of unknown dependencies.

**AWS Control Tower** can set up the landing zone (organization, log archive, audit account, Identity Center and controls) and can **enroll existing accounts**, which is useful for the legacy account once it is in the organization.

**Keeping new and old connected.** During migration, services in new accounts still call databases in the legacy account. Options:
- **Transit Gateway** in a network account, attached to legacy and new VPCs. AWS documents that a transit gateway doesn't route between VPCs with identical or overlapping CIDRs, which is often the first surprise in an old account.
- **VPC sharing** through AWS Resource Access Manager: the network account owns the VPC and shares subnets with participant accounts in the same organization. Participants create their own resources in the shared subnets but can't modify resources that belong to others.

**Moving workloads.** Most resources are tied to the account that created them. Migration means redeploying from infrastructure as code in the new account and moving data: database snapshot sharing or replication, S3 replication, and DNS cutover. That's why order matters: start where there's little state and lots of learning.

The diagram shows the three phases. Blue is the new foundation, amber is the legacy account during transition, green is migrated workloads.

```mermaid
flowchart LR
  subgraph P1["Phase 1: foundation, Q1"]
    MG["New management account<br/>creates organization"] -->|"Invite and accept"| LEG["Legacy account<br/>now a member, under SCPs"]
    MG -->|"Create"| SEC["Log archive and<br/>security tooling accounts"]
    LEG -.->|"Organization trail"| SEC
  end
  subgraph P2["Phase 2: new work lands new, Q2"]
    VEND["Account vending pipeline"] -->|"New service"| NEW["team-x prod and non-prod"]
    NET["Network account<br/>Transit Gateway"] -->|"Attach"| NEW
    NET -->|"Attach"| LEG
  end
  subgraph P3["Phase 3: migrate, Q2 to Q4"]
    LEG -->|"Redeploy from IaC, migrate data, cut over DNS"| MIG["Migrated workload accounts"]
  end
  classDef found fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef legacy fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef done fill:#dcfce7,stroke:#15803d,color:#14532d
  class MG,SEC,VEND,NET found
  class LEG legacy
  class NEW,MIG done
```

## Worked example

**Inventory first.** Before choosing an order, list what's in the legacy account and how tangled it is (read-only commands, run per Region):

```bash
aws resourcegroupstaggingapi get-resources --region eu-west-1 \
  --query 'ResourceTagMappingList[].ResourceARN' --output text | tr '\t' '\n' | cut -d: -f3 | sort | uniq -c
aws iam list-users --query 'Users[].UserName' --output text | wc -w
aws ec2 describe-vpcs --query 'Vpcs[].CidrBlock'
```

The first command only lists resources that have, or once had, tags, so check it against AWS Config or the billing console too.

**Migration wave plan** (illustrative):

| Wave | Workloads | State | Risk | Approach | Exit criteria |
| --- | --- | --- | --- | --- | --- |
| 0 | Sandbox experiments | None | Low | Recreate in sandbox accounts; delete originals after 30 days | Zero sandbox resources left in legacy account |
| 1 | Staging for 4 services | Test data | Low | Redeploy with IaC; seed data | Staging deploys only to new accounts |
| 2 | Stateless APIs | None | Medium | Redeploy; weighted DNS shift 10% → 100% | Error rate and latency equal for 7 days |
| 3 | Orders database | High | High | Replicate to new account, short write freeze, cut over | Downtime within budget; rollback rehearsed |
| — | Legacy reporting system | High | High, low value | **Stays**, fenced by SCP and network rules | Documented exception, reviewed yearly |

**Lead-level scorecard** reported monthly:

| Measure | Start | Target (12 months) |
| --- | --- | --- |
| Spend in workload accounts, not legacy | 0% | ≥ 85% |
| IAM users with long-lived access keys | 63 | ≤ 5, each with an owner and expiry |
| Services deploying to the legacy account | 41 | ≤ 3 |
| Accounts with baseline guardrails | 1 | 100% |

**Funding argument:** the foundation is mostly engineering time, not AWS charges, because AWS Organizations is offered at no additional charge. The case rests on risk (a compromised experiment can't reach production), audit cost (one evidence pack instead of manual screenshots), and cost visibility per team.

## What changes if…

**Follow-up:** “Two product teams refuse to migrate this year because of their roadmap. What do you do?”

<details>
<summary>Worked answer</summary>

Separate what must happen from what can wait. Guardrails, central logging and Identity Center apply to the legacy account in phase one without any team changing anything, so the security baseline isn't blocked by them. For migration, make the new path the easy path: account vending, pipeline templates and network access that just work, and set a policy that **new** services go to new accounts. For the two teams, agree on a date with their product owners and record the risk they're carrying, for example shared quotas and blast radius, in the risk register with an executive owner. If the risk is unacceptable, such as personal data next to experiments, escalate with numbers, not opinion. A lead's job is to make the trade-off visible and owned, not to win by force.

**Common mistake:** planning a “big bang” migration weekend. Every service has different state and dependencies, so a single cutover multiplies risk and has no realistic rollback.

</details>

## Practice and references

**Exercise:** Your legacy account has VPC CIDR `10.0.0.0/16`, and a recently acquired company's account also uses `10.0.0.0/16`. Both need to reach a shared service in the new network account. Propose two options and the trade-offs.

<details>
<summary>Answer key</summary>

Option 1: re-address one VPC (build a new VPC with a non-overlapping range, migrate workloads into it). This is the cleanest long term, but slow and risky. Option 2: don't route between the overlapping networks. Expose the shared service through AWS PrivateLink (an endpoint service behind a Network Load Balancer), which works across accounts without routing whole CIDRs. AWS's multi-VPC networking whitepaper notes that consumer and provider VPCs can have overlapping ranges. A third possibility is a private NAT gateway, which AWS lists as a way to enable communication between overlapping networks, at the cost of more routing to operate. A good answer picks PrivateLink for the near term and re-addressing as part of the acquired company's migration wave, and adds a central IP address plan so it doesn't happen again.

</details>

**References**

- Official: [Sending account invitations with AWS Organizations](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_accounts_invite-account.html) — Reading goal: learn how an existing account joins an organization and what the invitee must do.
- Official: [Service control policies (SCPs)](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html) — Reading goal: confirm why the management account should hold no workloads, and the FullAWSAccess warning.
- Official: [About enrolling existing accounts in AWS Control Tower](https://docs.aws.amazon.com/controltower/latest/userguide/enroll-account.html) — Reading goal: see what happens to an existing account when it is enrolled.
- Official: [Share your VPC subnets with other accounts](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-sharing.html) — Reading goal: understand owner and participant permissions in a shared VPC.
- Official: [Amazon VPC attachments in AWS Transit Gateway](https://docs.aws.amazon.com/vpc/latest/tgw/tgw-vpc-attachments.html) — Reading goal: note the restriction on identical and overlapping CIDRs before planning connectivity.
- Study: [What is AWS Control Tower?](https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html) — Reading goal: compare a Control Tower landing zone with building the organization yourself.

**Related:** [S-003 multi-account landing zone](../03-senior/S-003-multi-account-landing-zone.md) · [L-001 second region decision](L-001-second-region-for-contractual-rto.md)
