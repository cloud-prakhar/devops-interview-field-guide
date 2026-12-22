# S-016 · Build a central reusable deploy workflow that only it can use to reach production

> “We have 60 service repositories, each with its own copy-pasted deploy job and its own AWS role. Build a single reusable deploy workflow owned by the platform team, and make AWS accept production credentials only when that workflow is the one deploying, from a protected environment.”

**ID:** S-016 · **Band:** Senior · **Technology:** GitHub Actions · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Architecture · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You can write a `workflow_call` workflow with typed inputs, and call it from service repositories pinned to a ref.
- You know where things must live:
  - the **environment** is set on the job *inside* the reusable workflow, because the caller job can't use `environment`;
  - the caller must grant `id-token: write`, because a called workflow can only reduce `GITHUB_TOKEN` permissions.
- You know that in an OIDC token from a reusable workflow, `job_workflow_ref` names the **called** workflow, while `repository` and `workflow` describe the caller.
- You make the cloud trust policy require that exact workflow and ref: either with a claim-specific condition key where the provider offers one (AWS STS has `token.actions.githubusercontent.com:job_workflow_ref`), or by customising the **subject (`sub`) claim** to include `job_workflow_ref`.
- You check a real token's claims before writing the policy, and roll out without breaking existing trust policies.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd put the deploy workflow in a platform repository, `deploy-workflows`, triggered by `workflow_call`, with inputs for service name, image digest and environment. Its job sets `environment: ${{ inputs.environment }}`. The environment must be set inside the reusable workflow, because the caller's job can't use the environment keyword. Each service repository's environment then supplies its protection rules, such as required reviewers.

Service repositories call it with `uses: <your-org>/deploy-workflows/.github/workflows/deploy.yml@v2`, or by SHA, and grant `id-token: write` and `contents: read`. Permissions only go down from caller to called workflow, so the caller must grant them.

For AWS, the OIDC token from a reusable workflow has a `job_workflow_ref` claim naming the called workflow and its ref. By default it's not part of `sub`. AWS STS now exposes it as its own condition key, `token.actions.githubusercontent.com:job_workflow_ref`, so the trust policy can check it directly alongside `sub`. For providers without that, or to keep one portable pattern, I'd set a subject template through the REST API that includes `repo`, `context` and `job_workflow_ref`. Then `sub` looks like `repo:org/service:environment:production:job_workflow_ref:org/deploy-workflows/.github/workflows/deploy.yml@refs/tags/v2`. The production role's trust policy matches that pattern for any repository in the org. A copy-pasted deploy job in a service repository gets a different `sub` and is refused.

Before switching, I'd print a token's claims from a test run, because the template changes `sub` for every workflow in scope and existing trust policies will stop matching. So I'd apply it per repository as each one moves over.”

</details>

## How it works and why

**Reusable workflows.** A workflow with `on: workflow_call` can be called as a whole job with `jobs.<id>.uses`. Inputs are typed (`string`, `boolean`, `number`), and secrets are passed by name or with `secrets: inherit`. The caller can use workflows from the same repository, public repositories (if the organization allows them), or private repositories whose settings allow access.

**Environments.** To use an environment's protection rules and secrets in a reusable workflow, set `environment` on the job in the reusable workflow. The job that calls the reusable workflow can't use the `environment` keyword. The environment of that name is looked up in the caller's repository, so each service repository keeps its own reviewers and branch rules.

**Permissions.** If the calling job doesn't specify `permissions`, the called workflow gets the default `GITHUB_TOKEN` permissions. The called workflow can only reduce them, never raise them. Nested reusable workflows can only keep or reduce them too. So the caller must grant `id-token: write` to the calling job.

**Which identity does the token carry?** GitHub's OIDC docs show a token from a called workflow: `repository`, `workflow` and `ref` describe the caller, while `job_workflow_ref` (and `job_workflow_sha`) describe the reusable workflow. The default `sub` for a job with an environment is `repo:ORG/REPO:environment:NAME`, which says nothing about which workflow ran. Repositories under the immutable subject format also include numeric owner and repository IDs in the repo segment.

**Customising `sub`.** Admins set a template through the REST API (organization or repository level) with `include_claim_keys`. GitHub's example `["repo", "context", "job_workflow_ref"]` produces `repo:ORG/REPO:environment:prod:job_workflow_ref:ORG/AUTOMATION/.github/workflows/oidc.yml@refs/heads/main`. The cloud provider then matches on that string. A template changes `sub` for every workflow it covers, so trust policies written for the old format stop matching.

**Claim-specific condition keys in AWS.** AWS STS maps several GitHub claims to their own condition keys: `actor`, `actor_id`, `job_workflow_ref`, `repository`, `repository_id`, `repository_owner_id`, `workflow`, `ref`, `environment` and `enterprise_id`, all prefixed `token.actions.githubusercontent.com:`. IAM still requires a `sub` condition that isn't only a wildcard. So an AWS-only design can keep the default `sub` (for example `repo:<your-org>/*:environment:production`) and add a `StringLike` condition on `token.actions.githubusercontent.com:job_workflow_ref`, with no subject template to roll out.

The diagram shows the flow. Blue is GitHub, green is the platform-owned piece, red is the cloud check.

```mermaid
sequenceDiagram
  box rgb(219,234,254) GitHub
  participant S as Service repo workflow
  participant R as deploy.yml (platform repo)
  participant E as Environment "production"
  participant O as GitHub OIDC provider
  end
  box rgb(254,226,226) AWS
  participant STS as AWS STS
  end
  S->>R: uses deploy.yml@v2 (grants id-token: write)
  R->>E: job sets environment: production
  E-->>R: reviewers approve
  R->>O: request token
  O-->>R: sub = repo:org/svc:environment:production:job_workflow_ref:org/deploy-workflows/...@refs/tags/v2
  R->>STS: AssumeRoleWithWebIdentity
  rect rgb(220,252,231)
  STS-->>R: credentials only if sub matches the trust policy
  end
```

## Worked example

The reusable workflow in `<your-org>/deploy-workflows`:

```yaml
# .github/workflows/deploy.yml
on:
  workflow_call:
    inputs:
      service:     { type: string, required: true }
      image:       { type: string, required: true }   # must be a digest reference
      environment: { type: string, required: true }
permissions:
  contents: read
  id-token: write
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment }}
    concurrency: deploy-${{ inputs.service }}-${{ inputs.environment }}
    steps:
      - name: Validate inputs
        env:
          IMAGE: ${{ inputs.image }}
          SERVICE: ${{ inputs.service }}
        run: |
          [[ "$IMAGE" =~ @sha256:[0-9a-f]{64}$ ]] || { echo "image must be pinned by digest"; exit 1; }
          [[ "$SERVICE" =~ ^[a-z0-9-]+$ ]] || { echo "bad service name"; exit 1; }
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/deploy-${{ inputs.environment }}
          aws-region: eu-west-1
      - env:
          IMAGE: ${{ inputs.image }}
          SERVICE: ${{ inputs.service }}
        run: ./deploy.sh "$SERVICE" "$IMAGE"   # placeholder for your deploy command
```

The `deploy.sh` step is a placeholder. A real reusable workflow would check out the platform repository's own scripts, or call your deploy tool directly.

The caller in a service repository:

```yaml
on:
  push:
    branches: [main]
jobs:
  build:
    # ... builds and pushes, sets outputs.image to registry/app@sha256:...
  deploy-prod:
    needs: build
    permissions:
      contents: read
      id-token: write
    uses: <your-org>/deploy-workflows/.github/workflows/deploy.yml@v2
    with:
      service: payments
      image: ${{ needs.build.outputs.image }}
      environment: production
```

Set the subject template on the service repository (shown with the GitHub CLI; repository admin rights needed):

```text
$ gh api -X PUT repos/<your-org>/payments/actions/oidc/customization/sub \
    --input - <<'EOF'
{"use_default": false, "include_claim_keys": ["repo", "context", "job_workflow_ref"]}
EOF
```

The production role's trust policy (the account ID is a placeholder):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
      "StringLike": {
        "token.actions.githubusercontent.com:sub":
          "repo:<your-org>/*:environment:production:job_workflow_ref:<your-org>/deploy-workflows/.github/workflows/deploy.yml@refs/tags/v2*"
      }
    }
  }]
}
```

Before applying it, run one test deploy to a non-production environment and decode the token to see the real `sub`. If the repository uses the immutable subject format, the repo segment includes numeric IDs, and the pattern must match that form. Note too that the wildcard after `v2` accepts any tag starting `v2`. Protect those tags in the platform repository with a ruleset, so only the platform team can create them.

## What changes if…

**Follow-up:** “A service team copies `deploy.yml` into their own repository, edits it to skip the image check, and calls it. What happens?”

<details>
<summary>Answer</summary>

Their copy runs as `<their-repo>/.github/workflows/deploy.yml`, so `job_workflow_ref` names their repository, not `<your-org>/deploy-workflows`. The `sub` doesn't match the trust policy, and AWS STS refuses the role. They can still deploy to anything their own credentials allow, which is why production roles must only trust the central workflow, and why no long-lived production keys may exist in repository secrets.

They could also try calling a branch of the platform repository with their changes. The `@refs/tags/v2` part of the pattern blocks that, as long as only the platform team can create `v2` tags.

**Common mistake:** writing the trust policy on `workflow_ref` or the repository name alone. `workflow_ref` describes the caller's workflow, which the service team controls, so it proves nothing about which deploy logic ran.

</details>

## Practice and references

**Exercise:** In a test organization or personal repository, create a reusable workflow and a caller. In the reusable workflow, request an OIDC token and print its claims, without the signature, using `actions/github-script` with `core.getIDToken()`. Note which claims describe the caller and which describe the called workflow.

<details>
<summary>Answer key</summary>

A step like this prints the claims:

```yaml
- uses: actions/github-script@v9
  with:
    script: |
      const t = await core.getIDToken('sts.amazonaws.com');
      const claims = JSON.parse(Buffer.from(t.split('.')[1], 'base64url').toString());
      core.info(JSON.stringify(claims, null, 2));
```

The `repository`, `workflow`, `workflow_ref` and `ref` claims describe the caller. The `job_workflow_ref` and `job_workflow_sha` claims describe the reusable workflow. With the default template, `sub` has only `repo:...` and `environment:...` or `ref:...`. The token is valid only for a short time, but don't print tokens in shared or public repositories; printing only the decoded claims of the payload, as here, doesn't reveal the signature. The job needs `id-token: write`. Nothing here costs money.

</details>

**References**

- Official: [Reuse workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows) — Reading goal: call a reusable workflow and use environments and secrets inside it.
- Official: [Reusing workflow configurations reference](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations) — Reading goal: learn the permission, nesting and access rules.
- Official: [OpenID Connect reference](https://docs.github.com/en/actions/reference/security/oidc) — Reading goal: read the claims and the `sub` customization templates.
- Official: [OIDC with reusable workflows](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-with-reusable-workflows) — Reading goal: see which claims describe the caller and which the called workflow.
- Official: [REST API endpoints for GitHub Actions OIDC](https://docs.github.com/en/rest/actions/oidc) — Reading goal: set the subject template for a repository or organization.
- Official: [IAM OIDC identity providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html) — Reading goal: connect GitHub's OIDC provider to an IAM role.
- Official: [IAM and AWS STS condition context keys](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_iam-condition-keys.html) — Reading goal: see which GitHub claims AWS exposes as condition keys.
- Study: [actions-oidc-debugger](https://github.com/github/actions-oidc-debugger) — Reading goal: print a job's OIDC claims while designing trust policies.

**Related:** [P-013 GitHub Actions OIDC to AWS](../02-practitioner/P-013-github-actions-oidc-to-aws.md) · [P-014 reusable workflows versus composite actions](../02-practitioner/P-014-reusable-workflows-versus-composite-actions.md) · [S-015 supply-chain policy](S-015-actions-supply-chain-pinning-and-attestations.md)
