# P-016 · Deployment environments, protection rules and concurrency

> “Two merges to `main` a minute apart both deployed to production at the same time and the second one half-overwrote the first. Separately, auditors ask who approved last week's production deploy. How do GitHub environments and concurrency solve both?”

**ID:** P-016 · **Band:** Practitioner · **Technology:** GitHub Actions · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know an **environment** is a named deployment target (such as `staging` or `production`) that a job references, with its own **protection rules**, **secrets** and **variables**.
- You can name the protection rules:
  - required reviewers (up to six; one approval is enough);
  - prevent self-review;
  - a wait timer;
  - deployment branch and tag restrictions;
  - custom protection rules from GitHub Apps.
- You know **environment secrets are released only after the rules pass**, which is what makes the gate meaningful.
- You use **`concurrency`** to make deploys to one environment run one at a time. You know `cancel-in-progress` is wrong for production deploys, and how the pending queue behaves.
- You know the **deployment history** records who approved what, and plan limits for private repositories.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Both are fixed by modelling production as a GitHub environment and putting the deploy job into a concurrency group.

The environment holds the rules:
- required reviewers, for example the release team, where any one of up to six listed people or teams can approve;
- prevent self-review, so the person who triggered the run can't approve it;
- deployment branch rules, so only `main` can deploy there.

Production credentials go in environment secrets, or the cloud role trusts only the environment's OIDC subject. The job can't read them until a reviewer approves. Each approval and deployment is recorded in the repository's deployment history, which answers the auditors.

For the overlap, I'd add `concurrency: group: production-deploy` with `cancel-in-progress: false` on the deploy job. GitHub then runs at most one job in that group at a time. By default it keeps only one pending run and replaces it with the newest, which is usually what you want for deploys: the latest commit wins and you skip the stale one in between. If every commit must deploy in order, `queue: max` keeps up to 100 pending. I wouldn't use `cancel-in-progress: true` for production, because cancelling a deploy halfway is exactly the half-applied state we're trying to avoid.

On Free, Pro or Team plans, required reviewers and wait timers only work on public repositories; private repositories need Enterprise Cloud for those rules.”

</details>

## How it works and why

**Environments.** A job opts in with `environment: production` (optionally with a `url`). Settings live under the repository's Settings → Environments.

**Deployment protection rules.**

| Rule | What it does |
| --- | --- |
| Required reviewers | Up to six users or teams; **one** approval lets the job continue. Reviewers need at least read access. |
| Prevent self-review | The person who triggered the deployment can't approve it. |
| Wait timer | Delay of 1 to 43,200 minutes (30 days) after the job is triggered; waiting isn't billed. |
| Deployment branches and tags | No restriction; protected branches only; or selected name patterns matched against `GITHUB_REF`. |
| Custom protection rules | A GitHub App (for example a monitoring or change-management service) approves or rejects. |

**Why secrets belong to the environment.** GitHub's documentation says environment secrets are available only to jobs that reference the environment, and “a job cannot access environment secrets until one of the required reviewers approves it”. If production credentials were repository secrets instead, any workflow could read them and the approval would be decoration. With OIDC, the same idea applies: trust only the environment's subject claim (see [P-013](P-013-github-actions-oidc-to-aws.md)).

**Concurrency.** A `concurrency` group allows at most one running job or workflow run in that group. Waiting runs are processed first in, first out by the time they started waiting, though GitHub notes the order isn't guaranteed. Group names aren't case-sensitive.
- **Default queue (`single`):** at most one run can be **pending**. A newer run replaces and cancels the pending one, but the running one continues.
- **`queue: max`:** up to 100 pending runs wait in order. It can't be combined with `cancel-in-progress: true`.
- **`cancel-in-progress: true`:** cancels the running job when a new one arrives. That's good for CI on a pull request branch ([P-015](P-015-speed-up-a-slow-ci-pipeline.md)), and dangerous for a deploy that changes infrastructure or data.

**Plans.** On GitHub Free, Pro and Team, required reviewers, wait timers and custom protection rules work only on public repositories. Private repositories need GitHub Enterprise Cloud for them.

The sequence shows two quick merges with an environment and a concurrency group. Blue is GitHub's control, green is the deploy. It draws the approval inside the running job. The documentation doesn't say whether a job waiting for approval already holds the concurrency group, so confirm the behaviour in a test repository before relying on it.

```mermaid
sequenceDiagram
  autonumber
  participant A as Run A (merge 1)
  participant B as Run B (merge 2)
  box rgb(219, 234, 254) GitHub
    participant Q as Concurrency group production-deploy
    participant E as Environment production
  end
  box rgb(220, 252, 231) Target
    participant P as Production
  end
  A->>Q: Deploy job requests the group
  Q->>E: A runs: wait for a reviewer
  E-->>A: Approved by release team, secrets released
  B->>Q: Deploy job requests the group
  Q-->>B: Pending until A finishes
  A->>P: Deploy commit 1
  P-->>Q: A done
  Q->>E: B starts: wait for a reviewer
  E-->>B: Approved, secrets released
  B->>P: Deploy commit 2
```

## Worked example

A deploy job that combines both features (the region, role and script are placeholders):

```yaml
on:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  deploy:
    runs-on: ubuntu-latest
    environment:
      name: production
      url: https://app.example.com
    concurrency:
      group: production-deploy
      cancel-in-progress: false
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/checkout@v7
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/gha-web-app-deploy
          aws-region: eu-west-1
      - run: ./scripts/deploy.sh
```

Environment settings for `production`:
- Required reviewers: `@<your-org>/release-managers`.
- Prevent self-review: on.
- Deployment branches and tags: selected, pattern `main`.
- No environment secrets needed, because the AWS role's trust policy only accepts `repo:<your-org>/web-app:environment:production` (or the repository's immutable form).

What happens with three merges at 10:00, 10:01 and 10:02, if run 1 is still deploying when the others arrive:
- Run 1 is approved and deploys.
- Run 2 is pending.
- When run 3 arrives, it replaces run 2 (default queue), so run 2 is cancelled before it starts.
- After run 1 finishes, run 3 waits for approval and deploys the newest code.

The deployment history shows runs 1 and 3, their commits, and who approved each.

## What changes if…

**Follow-up:** “The release team approves deploys at 18:00 on Friday without looking. How would you make the gate more than a rubber stamp?”

<details>
<summary>Answer</summary>

Give reviewers something to decide on and automate what a human can't judge well:
- link the approval to evidence, such as the change list and test results in the job summary;
- add a **custom deployment protection rule** that checks monitoring for active incidents or error-budget burn before allowing the deploy;
- use deployment branch rules so only reviewed code on `main` can reach the environment.

Consider a change freeze window enforced by the custom rule, rather than a policy people may forget. And measure: if approvals take seconds and failed changes still reach production, the human gate isn't adding safety. Strong automated checks, with humans approving only high-risk changes, can be both safer and faster.

**Common mistake:** adding more required reviewers. GitHub needs only **one** of the listed reviewers to approve, so a longer list doesn't add scrutiny. It only adds people who can click approve.

</details>

## Practice and references

**Exercise:** Predict the outcome in each case for the workflow above: (a) a push to a branch `hotfix/login` that has the same workflow, (b) four merges in quick succession while the first is still deploying, (c) the same workflow but with `cancel-in-progress: true`, while the first run is applying a database migration.

<details>
<summary>Answer key</summary>

(a) The workflow only triggers on `main`. Even if it ran, the environment's branch rule rejects `hotfix/login`, so the job fails before it gets credentials. (b) Run 1 keeps deploying. Runs 2 and 3 are each replaced while pending (default queue), and run 4 starts after run 1 finishes, then waits for its own approval. (c) The arrival of run 2 cancels run 1 mid-migration, which can leave the database half-migrated. That's why production deploys use `cancel-in-progress: false`. No cloud resources are needed to answer.

</details>

**References**

- Official: [Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) — Reading goal: learn every protection rule, its limits, and how environment secrets are released.
- Official: [Control workflow concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) — Reading goal: understand `cancel-in-progress` and the `queue` values.
- Official: [Reviewing deployments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments) — Reading goal: see how a reviewer approves or rejects a waiting job.
- Official: [Creating custom deployment protection rules](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/create-custom-protection-rules) — Reading goal: see how a GitHub App can gate deployments.
- Study: [Google SRE Book: Release Engineering](https://sre.google/sre-book/release-engineering/) — Reading goal: compare GitHub's gates with release-engineering principles.

**Related:** [P-012 rulesets, CODEOWNERS and required checks](P-012-rulesets-codeowners-and-required-checks.md) · [P-013 GitHub Actions OIDC to AWS](P-013-github-actions-oidc-to-aws.md) · [L-009 release governance and separation of duties](../04-lead/L-009-release-governance-separation-of-duties.md)
