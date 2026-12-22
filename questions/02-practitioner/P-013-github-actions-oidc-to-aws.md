# P-013 · Replace stored AWS keys in GitHub Actions with OIDC

> “A deploy workflow uses an IAM user's access keys stored as repository secrets. Replace them with short-lived credentials using OpenID Connect. Show me the AWS side, the workflow, and how you'd debug ‘Not authorized to perform sts:AssumeRoleWithWebIdentity’.”

**ID:** P-013 · **Band:** Practitioner · **Technology:** GitHub Actions · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Security · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know the flow: the job gets a **signed token** from GitHub, and AWS STS (Security Token Service) exchanges it for **temporary credentials** for an IAM role.
- You add the **IAM OIDC identity provider** for `token.actions.githubusercontent.com` with audience `sts.amazonaws.com`.
- You write a **trust policy** that checks both **`aud`** and **`sub`**, scoped to a repository and a branch or environment, never just the organization or `*`.
- You give the workflow **`permissions: id-token: write`** (and only what else it needs) and use **`aws-actions/configure-aws-credentials`** with `role-to-assume`.
- You can debug a failed assume-role by **comparing the token's `sub` claim with the policy**, including the newer **immutable subject format**.
- You **delete the old access keys** afterwards.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“With OIDC, GitHub issues a short-lived JSON Web Token to each job that asks for it. The token says which repository, branch or environment and workflow it came from. AWS trusts GitHub's identity provider and, if the token matches the role's trust policy, STS returns temporary credentials. No long-lived key is stored anywhere.

On AWS, I'd add an IAM OIDC identity provider with the URL `https://token.actions.githubusercontent.com` and audience `sts.amazonaws.com`. Then a role whose trust policy allows `sts:AssumeRoleWithWebIdentity` from that provider, with conditions: `aud` equals `sts.amazonaws.com`, and `sub` matches exactly what this workflow may use, for example the `production` environment of this one repository. The role's permissions policy grants only what the deploy needs.

In the workflow, the job needs `permissions: id-token: write` so it can request the token, plus `contents: read`. Then `aws-actions/configure-aws-credentials` with `role-to-assume` and `aws-region`. After that the AWS CLI works as usual.

If it fails with ‘Not authorized to perform sts:AssumeRoleWithWebIdentity’, the token didn't match the trust policy. Almost always the `sub` is different from what the policy expects: a job with an environment gets `…:environment:production`, not `…:ref:refs/heads/main`. Also, newer repositories use an immutable subject that includes numeric owner and repository IDs, so a name-only pattern won't match. I'd print the token's claims, fix the condition, then delete the old IAM user keys.”

</details>

## How it works and why

**The exchange.**
1. A job with `id-token: write` asks GitHub's OIDC provider for a token. The audience is `sts.amazonaws.com` when you use the official AWS action.
2. The action calls STS `AssumeRoleWithWebIdentity` with the token and the role ARN (Amazon Resource Name).
3. STS checks that the token was signed by the registered provider, then evaluates the role's **trust policy** conditions against the token's claims.
4. If they match, STS returns temporary credentials, valid for 1 hour by default in the action (settable from 15 minutes to 12 hours with `role-duration-seconds`). The action exports them as environment variables for later steps.

`id-token: write` only lets the job *request* a token. GitHub's documentation notes it doesn't grant write access to any resources.

**The subject claim (`sub`).** This is what you scope on. Its format depends on the trigger:

| Situation | `sub` (legacy format) |
| --- | --- |
| Job with an environment | `repo:ORG/REPO:environment:ENVIRONMENT` |
| Pull request event, no environment | `repo:ORG/REPO:pull_request` |
| Branch push, no environment | `repo:ORG/REPO:ref:refs/heads/BRANCH` |

GitHub's OIDC reference says repositories created after 15 July 2026 use an **immutable** format that adds the owner and repository IDs, for example `repo:octo-org@123456/octo-repo@456789:ref:refs/heads/main`. Older repositories keep the old format unless they opt in, but renames and transfers after that date also switch. This stops someone who later takes over a deleted organization or repository name from matching your trust policy.

**Why scope tightly.** AWS documentation recommends limiting `token.actions.githubusercontent.com:sub` to specific repositories or branches. The action's README warns that without a condition, any GitHub repository could potentially assume the role. Use `StringEquals` where possible, and `StringLike` with a narrow wildcard only when needed. Avoid `ForAllValues:` operators in `Allow` statements, which match when the claim is missing.

**Thumbprints.** When you create the provider, the thumbprint list is optional. IAM retrieves it itself, and AWS secures the connection using its trusted root certificate authorities.

The sequence shows the exchange and where the trust policy is evaluated. The green box is GitHub, the blue box is AWS.

```mermaid
sequenceDiagram
  autonumber
  box rgb(220, 252, 231) GitHub
    participant J as Deploy job
    participant G as GitHub OIDC provider
  end
  box rgb(219, 234, 254) AWS
    participant S as AWS STS
    participant R as IAM role trust policy
  end
  J->>G: Request token (needs id-token: write)
  G-->>J: Signed JWT: aud, sub, repository, ref
  J->>S: AssumeRoleWithWebIdentity(role ARN, JWT)
  S->>R: Check issuer, aud and sub conditions
  R-->>S: Match, or AccessDenied
  S-->>J: Temporary credentials (default 1 hour)
```

## Worked example

The trust policy for a role used only by the `production` environment of one repository. The account ID and names are placeholders; a second `sub` value covers the immutable format with made-up IDs, so the policy keeps working if the repository moves to it.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": [
            "repo:<your-org>/web-app:environment:production",
            "repo:<your-org>@1111111/web-app@2222222:environment:production"
          ]
        }
      }
    }
  ]
}
```

Creating the provider and role with the AWS CLI (run once by an administrator; IAM has no charge):

```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
aws iam create-role --role-name gha-web-app-deploy \
  --assume-role-policy-document file://trust.json
aws iam attach-role-policy --role-name gha-web-app-deploy \
  --policy-arn arn:aws:iam::123456789012:policy/web-app-deploy   # least-privilege policy you wrote
```

The workflow job:

```yaml
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: production
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/checkout@v7
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/gha-web-app-deploy
          aws-region: eu-west-1
      - run: aws sts get-caller-identity
      - run: ./scripts/deploy.sh
```

Illustrative output of the identity check. The session name defaults to `GitHubActions`:

```text
{
    "UserId": "AROAEXAMPLEID:GitHubActions",
    "Account": "123456789012",
    "Arn": "arn:aws:sts::123456789012:assumed-role/gha-web-app-deploy/GitHubActions"
}
```

Finally, delete the old secrets from the repository, then deactivate and delete the IAM user's access keys after checking CloudTrail shows no further use.

## What changes if…

**Follow-up:** “The same role works from the `deploy` job but fails with ‘Not authorized to perform sts:AssumeRoleWithWebIdentity’ from a `plan` job that runs on pull requests. Why, and what's the right fix?”

<details>
<summary>Answer</summary>

The `plan` job has no environment and runs on a pull request, so its `sub` is `repo:<your-org>/web-app:pull_request`, which the production trust policy doesn't allow. That's the policy working as intended. The right fix is a **separate read-only role** for plans, trusted for the `pull_request` subject, with permissions only to read state and describe resources. Pull request code isn't reviewed yet, so it must never get production write access.

**Common mistake:** widening the production role's condition to `repo:<your-org>/web-app:*` to make the error go away. That lets any branch, pull request or new workflow in the repository deploy to production.

</details>

## Practice and references

**Exercise:** For each workflow situation, write the `sub` value GitHub sends (legacy format) and say whether the trust policy above allows it: (a) a push to `main` with no environment, (b) a job with `environment: production`, (c) a pull request from a fork with no environment, (d) the same as (b) after the repository is renamed (assume this happens after 15 July 2026).

<details>
<summary>Answer key</summary>

(a) `repo:<your-org>/web-app:ref:refs/heads/main`: denied. (b) `repo:<your-org>/web-app:environment:production`: allowed. (c) `repo:<your-org>/web-app:pull_request`: denied. For fork pull requests GitHub typically can't grant write permissions such as `id-token: write`, so the job can't even request a token. (d) After a rename the repository moves to the immutable format with the **new** name, for example `repo:<your-org>@1111111/new-name@2222222:environment:production`, which doesn't match either value in the policy. Update the policy to the new name. Reading the real claims (for example with GitHub's OIDC debugger action in a private repository) avoids guessing. No AWS resources are needed to answer.

</details>

**References**

- Official: [Configuring OpenID Connect in Amazon Web Services](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) — Reading goal: follow the provider, trust policy and workflow steps.
- Official: [OpenID Connect reference](https://docs.github.com/en/actions/reference/security/oidc) — Reading goal: learn the claims, `sub` formats and the immutable subject change.
- Official: [Create a role for OpenID Connect federation](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html) — Reading goal: see AWS's guidance on scoping `token.actions.githubusercontent.com:sub`.
- Official: [create-open-id-connect-provider](https://docs.aws.amazon.com/cli/latest/reference/iam/create-open-id-connect-provider.html) — Reading goal: confirm the thumbprint list is optional.
- Official: [configure-aws-credentials README](https://github.com/aws-actions/configure-aws-credentials) — Reading goal: read the inputs, the claims-scoping warnings and the troubleshooting notes.
- Study: [GitHub actions-oidc-debugger](https://github.com/github/actions-oidc-debugger) — Reading goal: print the real claims your workflow sends.

**Related:** [F-006 instance role instead of access keys](../01-foundations/F-006-instance-role-instead-of-access-keys.md) · [F-015 secrets and the GITHUB_TOKEN](../01-foundations/F-015-secrets-and-github-token.md) · [L-009 release governance and separation of duties](../04-lead/L-009-release-governance-separation-of-duties.md)
