# P-014 · Reusable workflows or composite actions?

> “Twenty repositories copy the same 80 lines of build, test and deploy YAML. You want one shared version. When would you use a reusable workflow, and when a composite action?”

**ID:** P-014 · **Band:** Practitioner · **Technology:** GitHub Actions · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know the **level** each works at:
  - a **reusable workflow** replaces whole **jobs** (called with `uses:` on a job);
  - a **composite action** replaces a sequence of **steps** inside a job.
- You can say what each can contain: reusable workflows can set runners, environments, secrets, permissions and several jobs; composite actions are steps that run on the caller's runner.
- You know the main **limits and rules**:
  - nesting depth;
  - environment variables not passed through;
  - permissions can only be reduced;
  - secrets passed explicitly or with `inherit`.
- You **pin versions** (tags or commit SHAs) and think about **who can change** the shared code, because every caller runs it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“It depends on what you're sharing.

A reusable workflow is a whole workflow with `on: workflow_call`. A caller uses it in place of a job: `jobs.deploy.uses: org/ci/.github/workflows/deploy.yml@v3`. It can contain several jobs, choose their runners, use environments with approvals, and receive inputs and secrets. That makes it right for a standard pipeline: ‘this is how every service builds, scans and deploys’. The platform team owns the process and teams just pass parameters.

A composite action is an `action.yml` with `runs: using: composite` and a list of steps. It runs inside the caller's job, on the caller's runner, as if those steps were pasted in. That's right for a reusable building block: ‘set up our toolchain and cache’, ‘log in to our registry’. Teams still own their pipeline shape.

Some rules matter in practice. Environment variables set at workflow level in the caller don't reach a reusable workflow, so you pass inputs. The called workflow can only reduce the `GITHUB_TOKEN` permissions the caller gives it. Secrets must be passed explicitly or with `secrets: inherit`. Nesting is limited to ten levels, and one workflow file can call at most 50 unique reusable workflows.

Often you use both: a reusable workflow for the standard pipeline, built from composite actions for the common step sequences. Either way, callers pin a version tag or SHA, and the shared repository is protected, because a change there runs in every repository that uses it.”

</details>

## How it works and why

**Reusable workflows.**
- Live in `.github/workflows/` of a repository (subdirectories aren't supported), with `workflow_call` in `on`.
- Declare `inputs`, `secrets` and `outputs` under `on.workflow_call`.
- A caller job uses `uses: OWNER/REPO/.github/workflows/FILE.yml@REF`. That job may only use a few keywords: `name`, `uses`, `with`, `secrets`, `strategy`, `needs`, `if`, `concurrency`, `permissions` and `cache-mode`. It has no `runs-on` or `steps` of its own.
- Each job inside appears as its own job in the run, with its own logs.

**Composite actions.**
- An `action.yml` with `runs.using: composite` and `runs.steps`. Each `run` step must set `shell`.
- Steps can also `uses:` other actions.
- They run inside the caller's job and share its runner, workspace and environment.
- They declare `inputs` and `outputs`. An action gets values only through its inputs and the environment, so a secret is passed in as an input.

**Side by side.**

| Question | Reusable workflow | Composite action |
| --- | --- | --- |
| Replaces | One or more jobs | Steps inside a job |
| Chooses the runner | Yes, per job | No, uses the caller's |
| Environments and approval gates | Yes | No |
| Secrets | Passed by name or `secrets: inherit` | Passed as inputs |
| `GITHUB_TOKEN` permissions | Set by caller; called workflow can only reduce | Whatever the caller's job has |
| Caller's workflow-level `env` | Not passed through | Visible (same job) |
| Logs | Separate jobs | Steps in the caller's job |
| Limits | 10 nesting levels; 50 unique reusable workflows per workflow file | Composite actions can call other actions |

**When to use which.**
- **Standardise the process** (stages, gates, environments, who approves): use a reusable workflow. Central control is the point.
- **Share a building block** (toolchain setup, login, notification): use a composite action. Teams keep control of their pipeline.

**Versions and trust.** Callers reference a ref. A moving branch like `@main` gives instant updates and instant breakage; a tag like `@v3` lets you release on purpose; a full commit SHA is the most fixed. Re-running failed jobs uses the reusable workflow from the same commit as the first attempt. Protect the shared repository with rulesets and code owners, because its code runs with each caller's permissions and secrets.

The diagram shows a caller using both. Blue is the caller, purple the reusable workflow, green the composite action.

```mermaid
flowchart LR
  C["Service repo<br/>ci.yml"] -->|"jobs.build.uses @v3"| RW["Reusable workflow<br/>build-and-deploy.yml"]
  RW -->|"job build on ubuntu-latest"| B["build job"]
  RW -->|"job deploy, environment: production"| D["deploy job"]
  B -->|"uses: org/actions/setup-toolchain@v2"| CA["Composite action<br/>setup-toolchain"]
  D -->|"uses: org/actions/setup-toolchain@v2"| CA
  classDef caller fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef rw fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ca fill:#dcfce7,stroke:#15803d,color:#14532d
  class C caller
  class RW,B,D rw
  class CA ca
```

## Worked example

A composite action in `<your-org>/actions`, at `setup-toolchain/action.yml`:

```yaml
name: setup-toolchain
description: Install Python and our CLI, with dependency caching
inputs:
  python-version:
    description: Python version
    default: "3.12"
runs:
  using: composite
  steps:
    - uses: actions/setup-python@v7
      with:
        python-version: ${{ inputs.python-version }}
        cache: pip
    - run: pip install -r requirements.txt
      shell: bash
```

A reusable workflow in `<your-org>/ci`, at `.github/workflows/build-and-deploy.yml`:

```yaml
on:
  workflow_call:
    inputs:
      environment:
        type: string
        required: true
    secrets:
      DEPLOY_TOKEN:
        required: true
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: <your-org>/actions/setup-toolchain@v2
      - run: make test
  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment }}
    steps:
      - uses: actions/checkout@v7
      - uses: <your-org>/actions/setup-toolchain@v2
      - run: ./deploy.sh
        env:
          DEPLOY_TOKEN: ${{ secrets.DEPLOY_TOKEN }}
```

A service repository's whole CI file:

```yaml
on:
  push:
    branches: [main]
jobs:
  pipeline:
    uses: <your-org>/ci/.github/workflows/build-and-deploy.yml@v3
    permissions:
      contents: read
    with:
      environment: production
    secrets:
      DEPLOY_TOKEN: ${{ secrets.DEPLOY_TOKEN }}
```

Eighty copied lines become twelve, and a fix to the pipeline is released once as `v3.1` (with the `v3` tag moved) instead of twenty pull requests.

## What changes if…

**Follow-up:** “A team sets `env: REGION: eu-west-1` at the top of their caller workflow, but the reusable workflow sees an empty `REGION`. Another team says their deploy job fails because it needs `packages: write`. Explain both.”

<details>
<summary>Answer</summary>

First: environment variables set in the caller's workflow-level `env` aren't passed to a called workflow. Add a `region` input to the reusable workflow and pass it with `with:`, or use configuration variables (`vars`) set at organization, repository or environment level.

Second: the called workflow gets at most the `GITHUB_TOKEN` permissions the caller grants; it can reduce them but not raise them. The caller's job must grant `packages: write` in its `permissions`, and the reusable workflow should request it only on the job that publishes.

**Common mistake:** working around both with `secrets: inherit` and broad `permissions: write-all` in every caller. It hides what the shared workflow really needs and gives every job far more access than necessary.

</details>

## Practice and references

**Exercise:** Classify each item as a reusable workflow, a composite action, or neither, and explain: (a) the company's standard “build, scan, deploy to staging, approve, deploy to production” pipeline; (b) installing a pinned version of an internal CLI and logging in to the artifact registry; (c) a single `run: make lint` step.

<details>
<summary>Answer key</summary>

(a) A reusable workflow: several jobs, environments with approval gates, and a process the platform team should control. (b) A composite action: a few steps that many different pipelines need inside their own jobs. Pass any registry token in as an input. (c) Neither: a one-line step is clearer written inline, and wrapping it adds a dependency and a version to manage for no gain. Nothing needs to be created to answer.

</details>

**References**

- Official: [Reuse workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows) — Reading goal: learn `workflow_call`, inputs, secrets, `secrets: inherit` and outputs.
- Official: [Reusing workflow configurations (reference)](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations) — Reading goal: read the limits, the allowed caller keywords, and the permission and `env` rules.
- Official: [Create a composite action](https://docs.github.com/en/actions/tutorials/create-actions/create-a-composite-action) — Reading goal: build an `action.yml` with composite steps.
- Official: [Metadata syntax for GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax) — Reading goal: see the `runs` section for composite actions and why `shell` is required.
- Study: [GitHub Skills](https://github.com/skills) — Reading goal: practise writing and reusing workflows in guided exercises.

**Related:** [F-014 read a GitHub Actions workflow](../01-foundations/F-014-read-a-github-actions-workflow.md) · [P-013 GitHub Actions OIDC to AWS](P-013-github-actions-oidc-to-aws.md) · [S-009 monorepo versus polyrepo](../03-senior/S-009-monorepo-versus-polyrepo.md)
