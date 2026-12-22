# L-025 · Design the infrastructure-as-code operating model for 60 teams

> “We have 60 teams using Terraform in 60 different ways: some apply from laptops, some share one admin key in CI, and modules are copy-pasted. You're asked to design how infrastructure as code works here from now on: repositories, pipelines, credentials, state, policy and ownership. Walk me through the target and how a change flows through it.”

**ID:** L-025 · **Band:** Lead · **Technology:** Terraform · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Security, Reliability · **Also:** GitHub Actions, AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **A paved road, not a rulebook:**
  - a template repository;
  - a versioned module catalogue;
  - one reusable pipeline;
  - so the compliant path is the easiest one.
- **The change flow:**
  1. a pull request triggers a plan;
  2. policy and destroy guards run on the plan JSON;
  3. a human reviews;
  4. after merge, the apply runs **from CI only**, with environment approval.
  - No laptop applies to production.
- **Identity per state.** OpenID Connect (OpenID Connect) federation to a plan role (read-only) and an apply role (scoped), per state and environment. No long-lived keys.
- **State design with owners.** States split by layer, team and environment, with remote backends, locking and versioning.
- **Operations:**
  - drift detection;
  - provider and module upgrade cadence;
  - break-glass with audit;
  - metrics such as lead time, failed applies and drift count.
- **Clear ownership:** the platform team owns the road; product teams own their stacks.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd build a paved road with five parts.

1. **Repositories.** Each team keeps infrastructure next to its service, or in a team infra repository, created from a template. The template brings a backend config, provider pins, a CODEOWNERS file and the pipeline. Shared modules live in a catalogue with semantic versions and examples.

2. **One reusable pipeline.**
   - On a pull request: plan each affected state, convert it to JSON, then run the OPA policies for tags, encryption and network exposure, plus a guard that blocks deletes of protected resources. The plan summary is posted to the pull request.
   - On merge: the apply job runs against a GitHub environment with required reviewers, and concurrency per state, so two applies never overlap or cancel each other.
   - Nobody applies production from a laptop.

3. **Identity.** Each state has two cloud roles, assumed through GitHub's OpenID Connect: a read-only plan role usable from pull requests, and an apply role trusted only for the main branch and the production environment. No stored keys.

4. **State.** Remote backend with versioning and locking. States split by layer, team and environment, a few dozen resources to a few hundred each. Values shared across states are published as parameters, not read through remote state.

5. **Operations.**
   - A nightly drift plan per state, with alerts.
   - A monthly provider and module upgrade window.
   - Break-glass: a role for console fixes during incidents, logged, with a rule that the change is codified within a day.
   - Metrics: plan-to-apply lead time, failed applies, drift findings, policy exceptions.

The platform team owns the template, modules, pipeline and policies, with an SLA. Product teams own their stacks and their plans.”

</details>

## How it works and why

**Why a paved road.** Teams copy whatever exists. If the template, modules and pipeline already do the right thing, compliance becomes the default rather than a review finding. Rules without tooling produce exceptions and resentment.

**The change flow.**

```mermaid
flowchart LR
  D["Developer PR<br/>(stack code)"] -->|"pull_request"| P["Plan job<br/>OIDC → plan role (read-only)"]
  P -->|"plan.json"| G{"OPA policy +<br/>destroy guard"}
  G -->|"deny"| X["PR blocked<br/>with messages"]
  G -->|"pass"| R["Review: CODEOWNERS<br/>reads plan summary"]
  R -->|"merge to main"| A["Apply job<br/>environment: production<br/>(required reviewers)"]
  A -->|"OIDC → apply role<br/>(main + environment only)"| C[("Cloud + remote state<br/>locking, versioning")]
  C -->|"nightly"| DR["Drift plan → alert"]
  classDef dev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class D,P,R dev
  class G gate
  class X bad
  class A,C,DR ok
```

The diagram follows one change. Blue steps are routine, purple is the automated gate, red is a blocked pull request, and green steps change real infrastructure with scoped credentials, then keep it honest with nightly drift checks.

**Components and their articles.**

| Component | Design choice | See |
| --- | --- | --- |
| Modules | Versioned catalogue, secure defaults, examples, semver | [P-026](../02-practitioner/P-026-terraform-module-design-and-versioning.md) |
| State | Split by layer, team and environment; versioned remote backend with locking | [S-025](../03-senior/S-025-terraform-state-boundaries-split.md), [F-026](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md) |
| Policy | OPA on plan JSON plus cloud-side guardrails | [S-028](../03-senior/S-028-terraform-policy-as-code-tags-and-encryption.md) |
| Destroy guard | Block protected deletes; required inputs fail fast | [S-026](../03-senior/S-026-ci-plan-wants-to-destroy-prod-database.md) |
| Identity | OIDC roles per state; apply role bound to `main` and environment | [L-016](L-016-oidc-trust-policy-too-broad.md) |
| Drift | Nightly plan, codify-or-revert rule | [P-025](../02-practitioner/P-025-terraform-drift-from-console-change.md) |
| Upgrades | Monthly window, one major at a time | [S-027](../03-senior/S-027-terraform-provider-major-upgrade.md) |
| Cross-stack | Published values, expand-migrate-contract | [S-029](../03-senior/S-029-terraform-cross-stack-dependencies.md) |

**Pipeline details that matter.**
- **Concurrency per state, never cancelling an apply mid-run.** A killed apply leaves a stuck lock and possibly orphaned resources ([P-029](../02-practitioner/P-029-terraform-stuck-state-lock.md)).
- **Environment protection.** Required reviewers on the production environment gate the apply job. Secrets and the apply role become available only after approval.
- **Saved plan or re-plan at apply.** Applying the exact reviewed plan file is the strictest option, but it goes stale if anything merges in between. Re-planning at apply time, with reviewers approving the environment after seeing that plan, is simpler. Choose one and document it.

**Operating metrics.**
- Lead time from pull request to applied.
- Failed applies per week.
- Open drift findings per state.
- Active policy exceptions and their age.
- Share of states on the current provider major.

These show whether the road is working and where teams need help.

## Worked example

**The reusable workflow at the heart of the road** (GitHub Actions). It was checked with actionlint 1.7.12, which reported no findings. Action majors are current as of the verification date. The role ARNs and stack names are placeholders. The policy and guard steps refer to the tools from S-028 and S-026.

```yaml
name: terraform
on:
  pull_request:
    paths: ["stacks/**"]
  push:
    branches: [main]
    paths: ["stacks/**"]

permissions:
  contents: read

jobs:
  plan:
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write          # OIDC to the cloud: no stored keys
      pull-requests: write     # post the plan summary
    strategy:
      matrix:
        stack: [network-prod, svc-orders-prod]
    concurrency:
      group: tf-${{ matrix.stack }}
      cancel-in-progress: false
    steps:
      - uses: actions/checkout@v7
      - uses: hashicorp/setup-terraform@v4
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/tf-plan-${{ matrix.stack }}
          aws-region: eu-west-1
      - name: Plan
        working-directory: stacks/${{ matrix.stack }}
        run: |
          terraform init -input=false
          terraform plan -input=false -out=tfplan
          terraform show -json tfplan > plan.json
      - name: Policy and destroy guard
        working-directory: stacks/${{ matrix.stack }}
        run: |
          opa eval --fail-defined -d ../../policy -i plan.json "data.terraform.guardrails.deny[_]"
          python3 ../../tools/plan_guard.py < plan.json

  apply:
    if: github.event_name == 'push'
    runs-on: ubuntu-latest
    environment: production    # required reviewers on the environment
    permissions:
      contents: read
      id-token: write
    strategy:
      max-parallel: 1
      matrix:
        stack: [network-prod, svc-orders-prod]
    concurrency:
      group: tf-${{ matrix.stack }}
      cancel-in-progress: false
    steps:
      - uses: actions/checkout@v7
      - uses: hashicorp/setup-terraform@v4
      - uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::123456789012:role/tf-apply-${{ matrix.stack }}
          aws-region: eu-west-1
      - name: Apply
        working-directory: stacks/${{ matrix.stack }}
        run: |
          terraform init -input=false
          terraform plan -input=false -out=tfplan
          terraform apply -input=false tfplan
```

The apply role's trust policy should accept only `repo:<your-org>/<repo>:environment:production`, pinned with the repository and owner ID conditions ([L-016](L-016-oidc-trust-policy-too-broad.md)). The plan role should accept pull-request runs and have read-only permissions.

**Rollout plan** (illustrative):

| Quarter | Milestone | Measure |
| --- | --- | --- |
| 1 | Template, pipeline and 10 core modules; 5 pilot teams | Pilot lead time and feedback |
| 2 | Policy in warn mode; OIDC for all CI; laptop prod applies removed | Shared keys revoked; violations per team |
| 3 | Policy enforcing; nightly drift; 40 teams migrated | Drift findings trend; exceptions count |
| 4 | Remaining teams; upgrade cadence running | Share of states on current provider major |

## What changes if…

**Follow-up:** “A senior engineer says the pipeline slows them down and they'll keep applying from their laptop ‘for urgent fixes’. How do you respond?”

<details>
<summary>Answer</summary>

Take the speed complaint seriously, and keep the control.

1. **Measure the pipeline.** If plan to apply takes 40 minutes, fix that:
   - cache providers;
   - split oversized states;
   - run plans in parallel;
   - make approvals quicker with on-call reviewers.
2. **Offer a real fast path for urgent changes.** An expedited approval through the same pipeline, or the break-glass role for console changes during incidents, with a codify-within-a-day rule.
3. **Close the laptop path technically.** The apply roles trust only CI's OIDC identity, so laptop credentials can't apply to production at all.

Explain why: laptop applies have no review, no policy check, no lock discipline, and no audit trail tied to a commit.

**Common mistake:** making the paved road mandatory before making it fast. People route around slow controls. Fix the speed first, then remove the alternatives.

</details>

## Practice and references

**Exercise:** Take the workflow above and run actionlint on it locally. Then change `cancel-in-progress` to `true` for the apply job and explain what could go wrong in production.

<details>
<summary>Answer key</summary>

actionlint reports no findings for the workflow as written; it checks syntax, expressions and action inputs, not your design. Running it in a container: `docker run --rm -v "$PWD":/repo -w /repo rhysd/actionlint:latest`.

With `cancel-in-progress: true` on apply, a second merge to the same stack cancels the running apply. That's the stuck-lock scenario ([P-029](../02-practitioner/P-029-terraform-stuck-state-lock.md)): the lock object stays, resources may be created but not recorded, and the next run fails or creates duplicates. Applies should queue (`false`), never cancel.

Runs locally with no cost; remove the actionlint image afterwards.

</details>

**References**

- Official: [Reusing workflow configurations](https://docs.github.com/en/actions/concepts/workflows-and-actions/reusing-workflow-configurations) — Reading goal: package the pipeline once for all teams.
- Official: [Managing environments for deployment](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) — Reading goal: gate applies with required reviewers.
- Official: [Configuring OpenID Connect in Amazon Web Services](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) — Reading goal: trust only the branch and environment you intend.
- Official: [HCP Terraform workspace best practices](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/best-practices) — Reading goal: align state boundaries with ownership and volatility.
- Official: [OPA: Terraform](https://www.openpolicyagent.org/docs/terraform) — Reading goal: plug policy checks into the plan stage.
- Study: [actionlint](https://github.com/rhysd/actionlint) — Reading goal: lint workflows in CI before they run.

**Related:** [S-028 policy as code](../03-senior/S-028-terraform-policy-as-code-tags-and-encryption.md) · [S-025 state boundaries](../03-senior/S-025-terraform-state-boundaries-split.md) · [L-013 GitHub Actions governance for 300 repositories](L-013-github-actions-governance-for-300-repositories.md)
