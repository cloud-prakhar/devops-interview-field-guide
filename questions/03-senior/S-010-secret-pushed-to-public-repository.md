# S-010 · An AWS access key was pushed to a public repository: what do you do in the first hour?

> “A developer pushed a commit containing an AWS access key to a public GitHub repository twenty minutes ago. They've already pushed another commit deleting the file. Walk me through the first hour, and what you'd change afterwards.”

**ID:** S-010 · **Band:** Senior · **Technology:** Git and GitHub · **Style:** Incident · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Security · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You know that **deleting the file doesn't help**: the secret is in history, in forks and caches, and public repositories are scanned within moments. You treat it as **compromised**.
- Your first action is to **revoke or rotate** the credential, before rewriting history. GitHub's own guidance says that once a secret is revoked or rotated, you generally don't need to rewrite history.
- You **investigate use** of the key: CloudTrail by access key ID, new resources, billing spikes, and you know AWS may already have attached a quarantine policy.
- You prevent repeats with **push protection**, roles with short-lived credentials instead of long-lived keys, and a blameless review.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd treat the key as stolen. Public repositories are scanned constantly, and the delete commit doesn't remove it from history.

First five minutes: deactivate the access key in IAM. I'd deactivate rather than delete, so I can still search CloudTrail by its ID, then create a new key only if something legitimate really needs one. Then I'd find everything that used it, so I know what will break.

Next, investigate. GitHub's partner program sends secrets found in public repositories straight to the provider, so AWS may already have emailed us and attached the `AWSCompromisedKeyQuarantineV3` policy to the user. That policy denies a set of risky actions; AWS says not to remove it and to follow the support case it opens. I'd search CloudTrail for events with that access key ID since the push: anything like `RunInstances`, `CreateUser`, `CreateAccessKey` or policy changes in any Region. I'd also check billing and GuardDuty findings. If I find attacker activity, this becomes a full security incident with its own commander.

Then clean up: history rewrite only if the file holds other sensitive data, because GitHub says rotation usually makes it unnecessary.

Afterwards, prevention: enable push protection so the push is blocked next time, replace the long-lived key with a role, for example OIDC from CI or IAM Identity Center for people, and run a blameless review.”

</details>

## How it works and why

**Why the delete commit is useless.** A Git commit stores a snapshot; the next commit removing the file leaves the earlier one in history. Anyone who cloned, forked or fetched in between has it. GitHub's documentation on removing sensitive data lists the side effects of rewriting history: collaborators must rebase, forks keep the old commits, and pull request diffs that include the data are lost. That's why their guidance is to **revoke or rotate first**. After the secret no longer works, you generally don't need to rewrite history.

**Who else already knows.** GitHub secret scanning runs automatically and free on public repositories. **Secret scanning for partners** sends an alert straight to the service provider when their credential format appears in a public repository, so the provider can act. For AWS, the managed policy **`AWSCompromisedKeyQuarantineV3`** is described as being applied by AWS when an IAM user's credentials have been compromised or exposed publicly. It denies a list of actions often used for fraud, such as `ec2:RunInstances`, `iam:CreateAccessKey` and `iam:AttachUserPolicy`, without affecting existing resources. AWS's policy page says not to remove it, and to follow the instructions in the support case created for the event. Note that it also denies `cloudtrail:LookupEvents`, so investigate with a different, trusted principal.

**Deactivate, don't delete (at first).** `aws iam update-access-key --status Inactive` stops the key working immediately and keeps it listed, so you can still match it in logs and see when it was last used with `get-access-key-last-used`. Delete it after the investigation.

**Investigate with CloudTrail.** Event history can be filtered by `AccessKeyId`. Look at all Regions; attackers often launch instances in Regions you don't use. Also review the billing console and Amazon GuardDuty findings.

**Prevent the next one.**
- **Push protection** blocks pushes that contain supported secrets *before* they reach the repository, instead of alerting afterwards.
- **No long-lived keys:** CI should use OpenID Connect (OIDC) federation to assume a role, and people should use IAM Identity Center. There's then no key to leak.
- **Pre-commit scanning** on developer machines is a cheap extra layer.

The diagram shows the order of actions. Red is the exposure, amber is containment, blue is investigation, green is prevention.

```mermaid
flowchart LR
  E["Key pushed to public repo<br/>T plus 0"] -->|"Scanners, partner alert to AWS"| Q["AWS may attach quarantine policy"]
  E -->|"T plus 5 min: first action"| D["Deactivate key in IAM"]
  D -->|"Identify legitimate users of the key"| R["Issue replacement or move to a role"]
  D -->|"Search by AccessKeyId, all Regions"| I["CloudTrail, billing, GuardDuty"]
  I -->|"Attacker activity found"| S["Escalate: full security incident"]
  I -->|"No activity"| C["Delete key; history rewrite only if needed"]
  C -->|"Blameless review"| P["Push protection, OIDC roles, no long-lived keys"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef contain fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef inv fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef prev fill:#dcfce7,stroke:#15803d,color:#14532d
  class E,S bad
  class Q,D,R contain
  class I,C inv
  class P prev
```

## Worked example

Run these from a trusted administrator session, not with the leaked key. The key ID and user are placeholders.

```bash
# 1. Contain: stop the key working
aws iam update-access-key --user-name ci-deployer --access-key-id AKIAIOSFODNN7EXAMPLE --status Inactive

# 2. When was it last used, and where?
aws iam get-access-key-last-used --access-key-id AKIAIOSFODNN7EXAMPLE

# 3. What did it do? Repeat for each Region in use, and the ones you don't use
aws cloudtrail lookup-events --region eu-west-1 \
  --lookup-attributes AttributeKey=AccessKeyId,AttributeValue=AKIAIOSFODNN7EXAMPLE \
  --start-time 2026-12-22T09:00:00Z \
  --query 'Events[].[EventTime,EventName,EventSource]' --output table

# 4. Is the quarantine policy attached?
aws iam list-attached-user-policies --user-name ci-deployer
```

Illustrative findings:

| Time (UTC) | Event | Source IP | Assessment |
| --- | --- | --- | --- |
| 09:02 | `GetCallerIdentity` | Unknown hosting provider | Attacker testing the key |
| 09:03 | `RunInstances` (denied) | Same | Blocked by quarantine policy |
| 09:20 | Key set to Inactive | Our admin | Contained |

Because a third party *used* the key, even though the actions were denied, escalate to a security incident: check every Region for resources, review IAM for new users or keys, and keep a timeline.

**Incident record (blameless):** “A deploy credential stored in a local `.env` file was committed. Contributing factors: a long-lived key existed at all; push protection was not enabled for the repository. Actions: replace the CI user with an OIDC role (owner: platform, due in 2 weeks); enable push protection organisation-wide (owner: security, due this week).”

## What changes if…

**Follow-up:** “The leaked secret was a database password inside a config file that also contains customer hostnames, and the repo is private. Does your plan change?”

<details>
<summary>Worked answer</summary>

The order stays the same: rotate the password first, and check database logs for logins from unexpected addresses. Being private lowers the exposure but doesn't remove it: everyone with read access, every fork, and every CI cache has it. Partner alerts don't run for private repositories, so nobody else will warn you. Because the file contains other sensitive data (customer hostnames) that rotation can't fix, a history rewrite may now be justified. Follow GitHub's procedure with `git filter-repo`, coordinate with every collaborator, and contact GitHub Support to remove cached views and pull request references if needed. Finally, move the password into a secrets manager and read it at runtime.

**Common mistake:** rewriting history first and rotating later, or never. The rewrite takes hours of coordination while the credential still works, and it doesn't reach existing clones and forks anyway.

</details>

## Practice and references

**Exercise:** In a local scratch repository, commit a file containing the fake key `AKIAIOSFODNN7EXAMPLE`, then commit its deletion. Show that the key is still recoverable from history with one Git command, and list the three things you would do before considering a rewrite.

<details>
<summary>Answer key</summary>

`git log -p --all -S AKIAIOSFODNN7EXAMPLE` (or `git grep AKIAIOSFODNN7EXAMPLE $(git rev-list --all)`) finds the commit and shows the line. Before a rewrite: (1) revoke or rotate the credential, (2) investigate whether it was used, (3) decide whether anything else sensitive remains that rotation can't fix. Only that third case justifies a rewrite. Never use a real key for this exercise; the example key comes from AWS documentation and doesn't work.

</details>

**References**

- Official: [Removing sensitive data from a repository](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) — Reading goal: learn why you revoke first and the side effects of rewriting history.
- Official: [Secret scanning for partners](https://docs.github.com/en/code-security/concepts/secret-security/secret-scanning-for-partners) — Reading goal: understand who is alerted when a secret appears in a public repository.
- Official: [Push protection](https://docs.github.com/en/code-security/concepts/secret-security/push-protection) — Reading goal: see how pushes containing secrets are blocked before they land.
- Official: [AWSCompromisedKeyQuarantineV3](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AWSCompromisedKeyQuarantineV3.html) — Reading goal: read which actions the quarantine policy denies, and and what AWS says to do instead of removing it.
- Official: [update-access-key (AWS CLI)](https://docs.aws.amazon.com/cli/latest/reference/iam/update-access-key.html) — Reading goal: confirm how to set a key to Inactive.
- Study: [Secret scanning](https://docs.github.com/en/code-security/concepts/secret-security/secret-scanning) — Reading goal: learn which repositories are scanned and how alerts reach you.

**Related:** [F-006 instance role instead of access keys](../01-foundations/F-006-instance-role-instead-of-access-keys.md) · [P-010 recover after a bad force-push](../02-practitioner/P-010-recover-after-a-bad-force-push.md) · [S-003 multi-account landing zone](S-003-multi-account-landing-zone.md)
