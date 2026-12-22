# L-009 · Design release governance on GitHub that proves separation of duties

> “Our auditors say no single engineer should be able to write a change, approve it and deploy it to production alone. Today anyone with write access can merge to main and trigger the deploy workflow. Design the controls on GitHub, and the evidence you'd give the auditors, without slowing teams to a crawl.”

**ID:** L-009 · **Band:** Lead · **Technology:** Git and GitHub · **Style:** Architecture · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Architecture · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You translate the audit requirement into **specific control points**: who can change `main`, who approves, who can deploy, and what credentials the deploy uses.
- You use GitHub's native controls:
  - **organization rulesets** requiring pull requests, approvals and **approval of the most recent push by someone else**;
  - **CODEOWNERS** review;
  - **required status checks**;
  - **protected environments** with required reviewers and **prevent self-review**;
  - **deployment branch restrictions**.
- You close the side doors: **bypass lists** kept minimal, cloud credentials bound to the production **environment** through OpenID Connect (OIDC), and release tags protected.
- You provide **evidence from the system**, such as pull request reviews, deployment approvals and audit log events, not screenshots. You also show how small, routine changes stay fast.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd map the requirement to three gates: change, approval and deployment.

For change and approval, an organization ruleset on every production repository's default branch requires a pull request and at least one approval. It also requires approval of the most recent reviewable push, so someone other than the last person who pushed must approve, and an author can't slip in an unreviewed change after approval. Code owners must review changes to sensitive paths, and required status checks must pass. The bypass list is empty except a break-glass team, whose use alerts security.

For deployment, production deploys run only through a GitHub Actions job that references a protected `production` environment. That environment requires a reviewer, has ‘prevent self-review’ on so the person who triggered the deploy can't approve it, and only allows the `main` branch or release tags to deploy. The cloud side matters too: the AWS role for production trusts only OIDC tokens whose subject is this repository's production environment. A workflow on another branch, or one that skips the environment, can't get production credentials at all.

Evidence for auditors: for any production change, the pull request shows the author and an independent approver, and the deployment record shows who triggered it and who approved it. All of it comes from the API and the audit log, so we can produce it for any sample they pick.

To keep teams fast, the approvals are lightweight and well-scoped, and low-risk changes like documentation are excluded by path, not by bypass.”

</details>

## How it works and why

**Gate 1: nobody changes `main` without a reviewed pull request.** Rulesets are named sets of rules applied to branches or tags. Organization rulesets (available on paid organization plans; check GitHub's docs for which rules your plan includes) target many repositories at once, selected by name or by **custom properties** such as `tier=production`. Relevant rules:
- **Require a pull request before merging**, with a required number of approvals.
- **Require approval of the most recent reviewable push.** GitHub describes this as requiring an approval from someone other than the last person to push, so at least one other authorised reviewer has approved any changes. It prevents an approved pull request from being “hijacked” with new, unreviewed content.
- **Dismiss stale approvals** when new commits change the diff (stricter, but more re-reviews).
- **Require review from code owners** for paths in `CODEOWNERS`.
- **Require status checks to pass**, such as tests and security scans.
- **Block force pushes** to the branch.

Rulesets **layer**: when several target the same branch, the rules are aggregated and the most restrictive version applies, so a repository admin can add rules but can't weaken the organization's.

**Gate 2: nobody deploys alone.** A job that references an environment waits for that environment's protection rules:
- **Required reviewers** (up to six users or teams; one approval is enough).
- **Prevent self-review**, so the user who initiated the deployment can't approve it, even if they are a required reviewer.
- **Deployment branches and tags**, restricting which refs can deploy to the environment.

**Gate 3: credentials only for the governed path.** With OIDC, the cloud provider trusts a token whose subject claim GitHub sets. For a job with an environment, the subject is `repo:ORG/REPO:environment:ENVIRONMENT`. (Repositories created after 15 July 2026, renamed or transferred since then, or opted in, use an immutable form that adds numeric IDs, such as `repo:ORG@ORG-ID/REPO@REPO-ID:environment:ENVIRONMENT`, so the trust policy must match that form.) A trust policy that only accepts the production environment subject means production credentials exist only inside the approved job. That's what stops someone writing a new workflow that deploys directly.

**Bypass and break-glass.** Every ruleset can have a bypass list (roles, teams, apps). Keep it to a small break-glass group, require a ticket reference, and alert on bypass events from the audit log. On GitHub Enterprise Cloud the audit log can be streamed to your security tooling.

The diagram shows the three gates. Blue is the change path, amber is the approvals, green is the governed deployment, red marks the side doors that are closed.

```mermaid
flowchart LR
  DEV["Author pushes branch"] -->|"Open pull request"| PR["Pull request to main"]
  PR -->|"Status checks, CODEOWNERS"| AP["Approval by someone other<br/>than the last pusher"]
  AP -->|"Merge"| MAIN["main"]
  MAIN -->|"Workflow job uses environment: production"| ENV["Environment gate<br/>required reviewer, prevent self-review,<br/>main and release tags only"]
  ENV -->|"OIDC token sub = repo:org/app:environment:production"| AWS["AWS production role"]
  X1["Direct push to main"] -.->|"Blocked by ruleset"| MAIN
  X2["Workflow on feature branch"] -.->|"No production token: trust policy denies"| AWS
  classDef chg fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef appr fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef dep fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class DEV,PR,MAIN chg
  class AP,ENV appr
  class AWS dep
  class X1,X2 bad
```

## Worked example

**Production deploy job:**

```yaml
name: deploy
on:
  push:
    branches: [main]
permissions:
  contents: read
  id-token: write
jobs:
  production:
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v7
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/app-prod-deploy
          aws-region: eu-west-1
      - run: ./scripts/deploy.sh
```

**Trust policy condition** on the AWS role, accepting only the production environment of this repository:

```json
"Condition": {
  "StringEquals": {
    "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
    "token.actions.githubusercontent.com:sub": "repo:<your-org>/app:environment:production"
  }
}
```

**Control matrix for the auditors** (illustrative):

| Risk | Control | Where configured | Evidence |
| --- | --- | --- | --- |
| Unreviewed code reaches production | PR required; 1 approval; approval of most recent push by another person | Organization ruleset targeting `tier=production` | PR review records via API |
| Sensitive paths changed without the owning team | Code owner review | `CODEOWNERS` + ruleset | PR reviews by code owner |
| Author deploys own change alone | Environment reviewer; prevent self-review | `production` environment | Deployment approval records |
| Deploy from unreviewed branch | Deployment branches `main` and `v*` tags; OIDC subject bound to environment | Environment, IAM trust policy | Environment settings; IAM policy in version control |
| Rules bypassed | Bypass list = break-glass team only; alert on bypass | Ruleset, audit log | Audit log events, alert history |

**Sample evidence query** for one change (read-only, GitHub CLI):

```bash
gh pr view 1423 --repo <your-org>/app --json author,reviews,mergedBy,mergeCommit
gh api repos/<your-org>/app/deployments --jq '.[] | select(.sha=="<merge-sha>") | {id, environment, creator: .creator.login}'
```

## What changes if…

**Follow-up:** “A team has only two engineers. On weekends one is on call alone. How do they ship an urgent fix without breaking separation of duties?”

<details>
<summary>Worked answer</summary>

Separation of duties doesn't require two people from the *same* team. Make the reviewer pool for the production environment and for code review include a cross-team on-call rota, for example the platform on-call engineer, so a second person is always reachable. For genuine emergencies, define a break-glass path: a small group can bypass the ruleset, every use requires an incident ticket, the bypass event alerts security, and a retrospective review of the change within one business day is mandatory. Auditors usually accept a documented, monitored emergency process; what they don't accept is an undocumented one that's used routinely.

**Common mistake:** adding the whole engineering org to the bypass list “for emergencies”. The control then exists only on paper, and the audit log shows routine bypasses.

</details>

## Practice and references

**Exercise:** In a personal test repository, create an environment called `production` with yourself as the required reviewer and “prevent self-review” enabled. Write a workflow job that uses the environment, trigger it, and try to approve your own deployment. Record what you see, then remove yourself and add a second account or a teammate.

<details>
<summary>Answer key</summary>

With prevent self-review on, the person who triggered the run can't approve the deployment even though they're listed as a reviewer, so the job waits. This demonstrates the control. Some protection rules depend on your plan and repository visibility, so check the deployments and environments reference for your plan. Nothing touches a cloud account in this exercise, so there's no cost; delete the test environment afterwards.

</details>

**References**

- Official: [Available rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) — Reading goal: learn the pull request rules, including approval of the most recent reviewable push.
- Official: [About rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) — Reading goal: understand layering, bypass and limits.
- Official: [Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) — Reading goal: configure required reviewers, prevent self-review and deployment branches.
- Official: [OpenID Connect reference](https://docs.github.com/en/actions/reference/security/oidc) — Reading goal: learn the subject claim format for environments and how to filter on it.
- Official: [Creating rulesets for repositories in your organization](https://docs.github.com/en/organizations/managing-organization-settings/creating-rulesets-for-repositories-in-your-organization) — Reading goal: target repositories by custom properties and set bypass permissions.
- Study: [Reviewing the audit log for your organization](https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/reviewing-the-audit-log-for-your-organization) — Reading goal: find bypass and environment approval events for evidence.

**Related:** [S-009 monorepo versus polyrepo](../03-senior/S-009-monorepo-versus-polyrepo.md) · [S-010 secret pushed to a public repository](../03-senior/S-010-secret-pushed-to-public-repository.md) · [F-001 merge versus squash on GitHub](../01-foundations/F-001-merge-vs-squash-on-github.md)
