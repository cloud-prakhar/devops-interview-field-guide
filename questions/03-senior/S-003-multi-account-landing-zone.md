# S-003 · How would you structure AWS accounts for forty product teams?

> “We have forty product teams sharing three AWS accounts, and auditors want proof that nobody can turn off logging. Design the account structure, the guardrails and the central logging.”

**ID:** S-003 · **Band:** Senior · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Security, Architecture, Well-Architected · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You use **accounts as the blast-radius and billing boundary**: one account per workload and environment, grouped into organizational units (OUs) by how they're governed, not by org chart.
- You know what service control policies (SCPs) do and **don't** do. They limit the maximum permissions in member accounts, they never grant anything, and they don't apply to the management account. That's why the management account stays nearly empty.
- You put logs where workload teams can't reach them: an **organization trail** delivering to a separate log archive account, protected by an SCP that denies stopping or deleting trails.
- You give people access through **IAM Identity Center** permission sets and short-lived credentials, not IAM users in every account.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd move to AWS Organizations with an account per workload per environment. That way a mistake or a compromise in one team's dev account can't touch another team's production, and cost lands on the right team automatically.

The management account holds only Organizations, billing and Identity Center administration. No workloads, because SCPs don't apply to it. Under the root I'd have a Security OU with a log archive account and a security tooling account, an Infrastructure OU for shared networking, and Workloads OUs split into Prod and Non-prod, plus a Sandbox OU with tight spend limits.

For logging, an organization trail logs every account into an S3 bucket in the log archive account, with versioning, Object Lock and a bucket policy that only allows CloudTrail to write. An SCP on every OU denies `cloudtrail:StopLogging`, `DeleteTrail` and changes to the Config recorder, except for one break-glass role. Auditors get read-only access to the archive.

People sign in through IAM Identity Center, with permission sets mapped to identity-provider groups, so there are no long-lived keys. New accounts come from a pipeline, an account vending process, so every one starts with the same baseline.”

</details>

## How it works and why

**Accounts are the strongest isolation boundary in AWS.** Identity and Access Management (IAM) policies inside one shared account can be written carefully, but one over-broad role can reach everything. Separate accounts make the default “no access”, give each team its own service quotas, and make the bill readable. AWS Organizations groups accounts into OUs, and policies attached to an OU apply to every account below it.

**SCPs are guardrails, not grants.** AWS documents that SCPs don't grant permissions to the IAM users and roles in your organization. They set the *maximum* available permissions in member accounts. An action has to be allowed by the identity or resource policy **and** not blocked by any SCP on the path from the root. Two details matter in interviews:
- SCPs **don't affect users or roles in the management account**. Anything running there escapes your guardrails, so keep workloads out of it.
- SCPs **do** apply to member accounts acting as delegated administrators. That makes delegated admin a safer way to run security services than running them in the management account.

Resource control policies (RCPs) are the companion: they cap what *resource-based* policies can allow, for example “no S3 bucket in this OU can be read by principals outside the organization”. SCPs limit what your principals can do; RCPs limit what can be done to your resources.

**Central, tamper-resistant logging.** An organization trail, created from the management account or a delegated administrator, logs events for the management account and all member accounts. A copy of the trail appears in each member account, but member accounts can't change or delete it. Deliver to a bucket in a dedicated **log archive account**. The AWS Security Reference Architecture uses exactly this pattern so that log readers and log producers are different accounts. Protect the bucket with:
- versioning and S3 Object Lock;
- a bucket policy that allows only the CloudTrail service principal to write, scoped to your organization's trail;
- an SCP denying `cloudtrail:StopLogging`, `cloudtrail:DeleteTrail`, `cloudtrail:UpdateTrail` and `config:StopConfigurationRecorder` for everyone except a named break-glass role.

**Human access.** IAM Identity Center lets you define permission sets once, such as `ReadOnly`, `Developer` and `PlatformAdmin`, and assign them to identity-provider groups for specific accounts. Users get temporary credentials, and leaving the company is handled by disabling one identity.

The diagram shows the OU tree. Blue is control, purple is the security accounts, green is workloads, and the orange arrows are log flows into the archive.

```mermaid
flowchart TD
  ROOT["Organization root<br/>SCP: deny leaving org, deny disabling CloudTrail"] --> MGMT["Management account<br/>billing, Organizations, Identity Center admin<br/>no workloads"]
  ROOT --> SEC["Security OU"]
  ROOT --> INFRA["Infrastructure OU<br/>network hub account"]
  ROOT --> WL["Workloads OU"]
  ROOT --> SBX["Sandbox OU<br/>SCP: allowed Regions, no large instances"]
  SEC --> LOG["Log archive account<br/>S3 with Object Lock"]
  SEC --> TOOL["Security tooling account<br/>delegated admin for GuardDuty, Config"]
  WL --> PROD["Prod OU<br/>team-a-prod, team-b-prod"]
  WL --> NP["Non-prod OU<br/>team-a-dev, team-b-dev"]
  PROD -.->|"Organization trail events"| LOG
  NP -.->|"Organization trail events"| LOG
  TOOL -.->|"Findings and Config snapshots"| LOG
  classDef ctl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef sec fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef wl fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef sbx fill:#fef3c7,stroke:#d97706,color:#78350f
  class ROOT,MGMT ctl
  class SEC,LOG,TOOL sec
  class WL,PROD,NP,INFRA wl
  class SBX sbx
  linkStyle 9,10,11 stroke:#ea580c,stroke-width:2px
```

## Worked example

**Guardrail SCP** attached at the root (illustrative; test it in a non-production OU first, because a mistake here can lock every account out of an action):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ProtectAuditTrail",
      "Effect": "Deny",
      "Action": [
        "cloudtrail:StopLogging",
        "cloudtrail:DeleteTrail",
        "cloudtrail:UpdateTrail",
        "config:StopConfigurationRecorder",
        "config:DeleteConfigurationRecorder"
      ],
      "Resource": "*",
      "Condition": {
        "ArnNotLike": {
          "aws:PrincipalArn": "arn:aws:iam::*:role/BreakGlassAudit"
        }
      }
    },
    {
      "Sid": "NoLeavingTheOrganization",
      "Effect": "Deny",
      "Action": "organizations:LeaveOrganization",
      "Resource": "*"
    }
  ]
}
```

**Prove it works** from a member account, using a developer role (read-only and safe: the call is denied before anything changes):

```bash
aws cloudtrail stop-logging --name <your-org-trail-arn> --profile team-a-dev
# Illustrative output:
# An error occurred (AccessDeniedException) ... with an explicit deny in a service control policy
```

**Evidence pack for the auditor:**

| Claim | Evidence |
| --- | --- |
| Every account is logged | Organization trail `IsOrganizationTrail: true`, plus the list of accounts in the organization |
| Nobody can stop logging | The SCP above, attachment at root, denied test call recorded in CloudTrail |
| Logs can't be altered | Object Lock configuration and bucket policy on the archive bucket |
| Access is personal and temporary | Identity Center assignments, no IAM users with console passwords |

**What can go wrong:** someone runs a workload in the management account “just for now”. It is outside every SCP. Detect it with a Config rule or a simple inventory check, and treat it as a finding.

## What changes if…

**Follow-up:** “A team says the SCP blocks their legitimate Terraform run. How do you handle exceptions without weakening the guardrail?”

<details>
<summary>Worked answer</summary>

First check that the block is real: the error message names an explicit deny in an SCP, and the CloudTrail event shows which action was refused. If the action is one the guardrail exists to stop, the answer is no; the team changes its approach. If it's a genuine need, use the narrowest exception: a condition on a specific role ARN (for example the platform's deployment role), a specific Region, or a specific resource ARN, never removing the statement. Track every exception in code review, with an owner and an expiry date, and keep the policy in version control so the diff is the audit record.

**Common mistake:** moving the account to a “temporary” OU without the SCP. Exceptions should be narrow and visible, not structural. A second mistake is writing SCPs with `Allow` lists without remembering that the default `FullAWSAccess` policy must stay attached, or every action is implicitly denied.

</details>

## Practice and references

**Exercise:** Draw the OU tree for a company with 3 product lines, each with dev, staging and prod, plus a data-platform team that needs read access to all prod logs. Write one SCP and one RCP you would attach, and say where.

<details>
<summary>Answer key</summary>

A good tree: Security OU (log archive, security tooling), Infrastructure OU (network), Workloads → Prod OU (3 prod accounts plus data-platform-prod), Workloads → Non-prod OU (dev and staging accounts), Sandbox OU. SCP at root: deny disabling CloudTrail and Config, deny leaving the organization; at Sandbox: deny Regions outside an approved list. RCP at Prod OU: deny S3 access from principals outside the organization (`aws:PrincipalOrgID` condition), with care for AWS service principals. Data-platform access to logs comes from a role in the log archive account it can assume, read-only, not from copying logs into its account.

</details>

**References**

- Official: [Service control policies (SCPs)](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html) — Reading goal: confirm that SCPs grant nothing and don't affect the management account.
- Official: [Resource control policies (RCPs)](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_rcps.html) — Reading goal: see how RCPs cap resource-based policies, and which services support them.
- Official: [Creating a trail for an organization](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/creating-trail-organization.html) — Reading goal: learn what member accounts can and can't do with an organization trail.
- Official: [What is IAM Identity Center?](https://docs.aws.amazon.com/singlesignon/latest/userguide/what-is.html) — Reading goal: understand permission sets and how they are assigned across accounts.
- Study: [AWS Security Reference Architecture: Log Archive account](https://docs.aws.amazon.com/prescriptive-guidance/latest/security-reference-architecture/log-archive.html) — Reading goal: compare your design with the reference layout for log producers and log readers.

**Related:** [P-003 cross-account S3 access denied](../02-practitioner/P-003-cross-account-s3-access-denied.md) · [F-006 instance role instead of access keys](../01-foundations/F-006-instance-role-instead-of-access-keys.md)
