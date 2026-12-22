# L-016 · An audit finds the production OIDC trust policy is far too broad

> “An internal audit found that our production AWS deploy role trusts GitHub OIDC tokens with `sub` matching `repo:exampleco*`. It has admin rights in the production account. It's been like that for 14 months. Nobody knows whether it was abused. You're the incident lead. What do you do?”

**ID:** L-016 · **Band:** Lead · **Technology:** GitHub Actions · **Style:** Incident · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Security, Architecture · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You see the full exposure.
  - `repo:exampleco*` matches every repository, branch, pull request workflow and environment in the organization.
  - It also matches **any other GitHub organization whose name starts with `exampleco`**, which anyone can create.
- You **contain without breaking production**: tighten the trust policy in a controlled change, coordinated with the teams that deploy.
- You answer “was it abused?” with **evidence**:
  - CloudTrail `AssumeRoleWithWebIdentity` events and their `subjectFromWebIdentityToken`;
  - then what those sessions did.
- You know the limits of the evidence: CloudTrail event history covers 90 days, so 14 months needs a trail or lake that was already recording.
- You fix the system, not just this role:
  - narrow `sub` patterns;
  - claim-specific conditions (`job_workflow_ref`, `repository_owner_id`);
  - least-privilege roles;
  - policy checks before deploy;
  - an inventory of every OIDC role.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, I'd size it. IAM's `StringLike` treats `*` as any characters, so `repo:exampleco*` matches every repository and branch in our organization, pull request workflows included. It also matches an organization called `exampleco-anything`, which a stranger can register today. So until proven otherwise, anyone on GitHub may have had admin in production.

Containment within the hour, as a planned change:
- Find who legitimately uses the role. CloudTrail `AssumeRoleWithWebIdentity` events record the token subject.
- Replace the condition with exact subjects for those repositories' production environments.
- Add `token.actions.githubusercontent.com:repository_owner_id` equal to our organization's numeric ID, so name tricks can't match. Org IDs don't change when names do.
- Tell the deploying teams, and watch for failed deploys.

Then, evidence of abuse. I'd query CloudTrail for every `AssumeRoleWithWebIdentity` on that role and group by `subjectFromWebIdentityToken`. Any subject outside our organization, or from a branch or pull request workflow, is a red flag. For each suspicious session, I'd follow its activity by the assumed-role session. Event history only covers 90 days. For 14 months we need an organization trail or a CloudTrail Lake data store, if one was recording. If not, I'd say clearly that we can't rule out earlier abuse. Then I'd treat the account as potentially compromised: review IAM users, roles, keys and trust policies created in that period.

Finally, the system fix:
- Inventory every role trusting GitHub's OIDC provider across all accounts.
- Lint trust policies in CI with IAM Access Analyzer policy checks or a custom rule rejecting wildcards before the repository name.
- Scope production roles to environments and the central deploy workflow, with only the permissions deploy needs.”

</details>

## How it works and why

**How broad is broad.** IAM `StringLike` is case-sensitive and supports `*` (any run of characters) and `?` (one character) anywhere in the string. GitHub's default subject for a job with an environment is `repo:ORG/REPO:environment:NAME`; for a branch push it's `repo:ORG/REPO:ref:refs/heads/BRANCH`; for a pull request, `repo:ORG/REPO:pull_request`. A pattern ending in `*` right after the organization name doesn't even require the `/`. AWS's own documentation warns that if `sub` isn't limited to a specific organization or repository, GitHub Actions from organizations or repositories outside your control can assume the role.

**What IAM already blocks.** IAM now requires a `token.actions.githubusercontent.com:sub` condition on roles that trust GitHub's provider, and rejects a value that is only a wildcard or null when the policy is created or updated. That check doesn't stop `repo:exampleco*`, which is not *only* a wildcard.

**Stronger conditions.** AWS STS exposes more GitHub claims as their own condition keys, including `repository`, `repository_id`, `repository_owner_id`, `environment`, `ref`, `job_workflow_ref` and `enterprise_id`. Numeric IDs survive renames and can't be claimed by someone registering a look-alike name. Repositories using GitHub's newer immutable subject format also carry IDs inside `sub`.

**Evidence.**
- CloudTrail logs `AssumeRoleWithWebIdentity`, including for non-authenticated requests. The response elements include `subjectFromWebIdentityToken`, the identity provider's subject for that token, which here is the GitHub `sub`.
- CloudTrail **event history** keeps 90 days of management events. Older evidence exists only if a trail delivered logs to S3, or an event data store in CloudTrail Lake was recording.
- Sessions from the role show up as `AssumedRole` identities in later events, by role session name. That's how you follow what a suspicious session did.

**Why “admin” matters.** Even a perfect trust policy should guard a role that only needs to deploy. Least privilege limits the damage of the next mistake.

The diagram shows who could assume the role before and after. Red is what the old pattern allowed, green is the fixed policy.

```mermaid
flowchart LR
  A["exampleco/payments<br/>environment: production"] -->|"old: allowed / new: allowed"| R["Prod deploy role"]
  B["exampleco/payments<br/>feature branch or PR"] -->|"old: allowed / new: denied"| R
  C["exampleco/sandbox-intern<br/>any branch"] -->|"old: allowed / new: denied"| R
  D["exampleco-evil/anything<br/>(stranger's org)"] -->|"old: allowed / new: denied<br/>(owner ID mismatch)"| R
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef role fill:#dbeafe,stroke:#2563eb,color:#172554
  class A ok
  class B,C,D bad
  class R role
```

## Worked example

**Which subjects match?** A local simulation of IAM `StringLike` (`*` = any characters, `?` = one character, case-sensitive), run against five example subjects. Real output:

```text
pattern 'repo:exampleco*'
   ALLOW  repo:exampleco/payments:environment:production
   ALLOW  repo:exampleco/payments:ref:refs/heads/feature-x
   ALLOW  repo:exampleco/payments:pull_request
   ALLOW  repo:exampleco/sandbox-intern:ref:refs/heads/main
   ALLOW  repo:exampleco-evil/payments:environment:production
pattern 'repo:exampleco/*'
   ALLOW  repo:exampleco/payments:environment:production
   ALLOW  repo:exampleco/payments:ref:refs/heads/feature-x
   ALLOW  repo:exampleco/payments:pull_request
   ALLOW  repo:exampleco/sandbox-intern:ref:refs/heads/main
   deny   repo:exampleco-evil/payments:environment:production
pattern 'repo:exampleco/payments:environment:production'
   ALLOW  repo:exampleco/payments:environment:production
   deny   repo:exampleco/payments:ref:refs/heads/feature-x
   deny   repo:exampleco/payments:pull_request
   deny   repo:exampleco/sandbox-intern:ref:refs/heads/main
   deny   repo:exampleco-evil/payments:environment:production
```

Even `repo:exampleco/*` lets any branch and pull request workflow in any repository assume a production admin role.

**The fixed trust policy** (account ID and organization ID are placeholders; list every legitimate repository explicitly):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:repository_owner_id": "<your-org-numeric-id>",
        "token.actions.githubusercontent.com:sub": [
          "repo:exampleco/payments:environment:production",
          "repo:exampleco/orders:environment:production"
        ]
      }
    }
  }]
}
```

**Finding who used the role** (CloudTrail Lake SQL against an event data store; the data store ID and role are placeholders):

```sql
SELECT eventTime,
       element_at(responseElements, 'subjectFromWebIdentityToken') AS subject,
       sourceIPAddress
FROM <event-data-store-id>
WHERE eventName = 'AssumeRoleWithWebIdentity'
  AND element_at(requestParameters, 'roleArn') = 'arn:aws:iam::123456789012:role/prod-deploy'
  AND eventTime > '2025-10-01 00:00:00'
ORDER BY eventTime
```

Group the result by `subject`. Expected: a handful of `...:environment:production` subjects from known repositories. Anything else needs a session-by-session review. Check the field names against a real event before relying on the query.

## What changes if…

**Follow-up:** “The query shows 40 assumptions from `repo:exampleco/payments:pull_request` over the last year: a CI job ran `terraform plan` with the production role on every pull request. No external subjects. Is this incident over?”

<details>
<summary>Answer</summary>

Not yet. Pull request workflows run code from the pull request branch, so anyone who could open a pull request in that repository could have used production admin rights. That might include contractors, bots or compromised accounts. Review those 40 sessions' activity for anything other than read-only `plan` calls.

Then give `plan` its own read-only role, scoped to the pull request subject, and keep the admin, or better, the least-privilege deploy role, for the protected environment. Pull requests from forks typically can't be granted `id-token: write`, but pull requests from branches in the same repository can.

**Common mistake:** fixing the wildcard but keeping one all-powerful role for every workflow. The next broad pattern, or a malicious pull request on an allowed branch, gets the same admin access. Split roles by purpose and environment.

</details>

## Practice and references

**Exercise:** List every IAM role in one AWS account that trusts `token.actions.githubusercontent.com`, and print each role's `sub` conditions. Flag any pattern that has a wildcard before the repository name, or that allows `pull_request` or branch subjects into a production role.

<details>
<summary>Answer key</summary>

A read-only approach with the AWS CLI:

```text
aws iam list-roles --query "Roles[?contains(to_string(AssumeRolePolicyDocument), 'token.actions.githubusercontent.com')].[RoleName]" --output text
```

Then, for each role, `aws iam get-role --role-name NAME --query Role.AssumeRolePolicyDocument`, and read the `sub` values.

Flag patterns such as:
- `repo:ORG*` or `repo:*`: matches other organizations;
- `repo:ORG/*`: any repository, branch or pull request;
- `...:ref:refs/heads/*`: any branch.

Good patterns name repositories and environments exactly, ideally with `repository_owner_id` too. The commands only read IAM, so they cost nothing.

</details>

**References**

- Official: [Create a role for OpenID Connect federation: GitHub](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html) — Reading goal: read AWS's warning and the `sub` validation rule.
- Official: [IAM and AWS STS condition context keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html) — Reading goal: use `repository_owner_id`, `environment` and `job_workflow_ref` conditions.
- Official: [IAM condition operators](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html) — Reading goal: understand `StringLike` wildcards.
- Official: [Logging IAM and AWS STS calls with CloudTrail](https://docs.aws.amazon.com/IAM/latest/UserGuide/cloudtrail-integration.html) — Reading goal: find `AssumeRoleWithWebIdentity` events and `subjectFromWebIdentityToken`.
- Official: [CloudTrail event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) — Reading goal: know the 90-day limit and when you need a trail or Lake.
- Official: [GitHub OpenID Connect reference](https://docs.github.com/en/actions/reference/security/oidc) — Reading goal: learn the `sub` formats for environments, branches and pull requests.
- Study: [IAM Access Analyzer policy validation](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-policy-validation.html) — Reading goal: add automated policy checks to CI.

**Related:** [P-013 GitHub Actions OIDC to AWS](../02-practitioner/P-013-github-actions-oidc-to-aws.md) · [S-016 central reusable deploy workflow](../03-senior/S-016-central-reusable-deploy-workflow-with-oidc.md) · [L-009 release governance](L-009-release-governance-separation-of-duties.md)
