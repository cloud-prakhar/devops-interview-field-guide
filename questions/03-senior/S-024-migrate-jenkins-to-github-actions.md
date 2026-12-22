# S-024 · Should we migrate from Jenkins to GitHub Actions?

> “Our code is on GitHub. We run three Jenkins controllers with 300 pipelines, about 60 plugins, and builds that need access to on-premises test databases. Leadership asks: should we move everything to GitHub Actions, and what's the plan? Give me a recommendation, not a feature list.”

**ID:** S-024 · **Band:** Senior · **Technology:** Jenkins · **Style:** Decision · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Cost, Architecture · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You start from **measured facts**: how many pipelines of each kind, which plugins they really use, how many build minutes, what network access builds need.
- You weigh real costs on both sides:
  - Jenkins: controller operations, plugin upgrades and security work;
  - GitHub Actions: runner minutes or self-hosted runner fleets, migration effort, retraining.
- You know what doesn't convert automatically:
  - scripted pipelines;
  - shared libraries;
  - unknown plugins;
  - credentials;
  - agents with special network access.
- You propose a **phased** plan with an exit criterion, not a big bang:
  1. audit;
  2. pilot;
  3. migrate the standard pipelines;
  4. keep or retire the hard cases.
- You keep security and reliability at least as good: OIDC instead of stored keys, ephemeral runners, environments for deploys.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“My recommendation is probably yes for most pipelines, but phased and measured, with Jenkins kept for the hard cases until each has a clear replacement.

Why move: the code is already on GitHub, so Actions removes a separate system with its own controllers, plugins, authentication and upgrades. We get pull-request-native checks, environments with approvals, OIDC to the cloud, and reusable workflows for shared logic. Running three controllers and 60 plugins is real, recurring work.

Why be careful: some things don't move cleanly. GitHub's Actions Importer lists what must be migrated by hand: scripted pipelines, secrets, self-hosted runners, unknown plugins and mandatory build tools. Shared libraries become reusable workflows or composite actions, and that's a rewrite. Builds that reach on-premises databases need self-hosted runners in that network, which we must run and secure ourselves.

The plan:
1. **Audit.** `gh actions-importer audit jenkins` gives the conversion picture across all pipelines, and `forecast` estimates runner usage from past runs.
2. **Pilot.** Migrate ten typical pipelines with `dry-run`, review them, measure build time and cost.
3. **Migrate standard pipelines in waves**, using reusable workflows owned by the platform team.
4. **Hard cases.** Self-hosted runners in the data centre with ARC, or keep a small Jenkins until they're replaced.

The success criterion is fewer systems with equal or better build time, cost and security. I'd set a target date to switch off two of the three controllers.”

</details>

## How it works and why

**What maps easily.** GitHub's importer documentation shows which Jenkins constructs it converts:

| Jenkins | GitHub Actions | Importer status |
| --- | --- | --- |
| `docker` agent | `jobs.<job_id>.container` | Supported |
| `stage` | `jobs.<job_id>` | Supported |
| `agent` | runners | Partially supported |
| `environment` | `env` | Partially supported |
| `stages` | `jobs` | Partially supported |

**What needs manual work.** The importer docs list these as manual: mandatory build tools, scripted pipelines, secrets, self-hosted runners and unknown plugins. In practice, also plan for:
- shared libraries (rewritten as reusable workflows or composite actions; see [P-014](../02-practitioner/P-014-reusable-workflows-versus-composite-actions.md));
- `input` approvals (become environment protection rules);
- credentials (become secrets, or better, OIDC);
- `lock`-style resources (become `concurrency` groups).

**The importer workflow.** `gh actions-importer` is a GitHub CLI extension that runs in Docker:
- `audit`: analyses the CI footprint and reports which pipelines and build steps convert fully, partially, or not at all.
- `forecast`: estimates GitHub Actions usage from completed Jenkins runs. On Jenkins it needs the paginated-builds plugin.
- `dry-run`: writes the converted workflow to disk.
- `migrate`: opens a pull request with it.

Custom transformers can teach it your in-house steps.

**Costs on each side.**
- **Jenkins:** compute for controllers and agents, storage, and the people who patch Jenkins and its plugins, handle security advisories, and debug plugin conflicts.
- **GitHub-hosted runners:** per-minute rates, with each job rounded up to the whole minute. For example, Linux 2-core x64 costs USD 0.006 a minute and Linux 8-core USD 0.022.
- **Self-hosted runners:** your own infrastructure. GitHub's Actions billing page currently lists self-hosted runner usage, like standard hosted runners in public repositories, as free; check it again when you plan, because pricing changes.

**Network access.** GitHub-hosted runners can't reach a private data centre by default. Options are self-hosted runners inside the network (ephemeral, with ARC; see [S-013](S-013-self-hosted-runner-isolation-design.md)), private networking for hosted runners where your plan supports it, or test databases moved to the cloud.

The diagram shows the phased path. Blue is analysis, green is migration, purple is the decision point.

```mermaid
flowchart LR
  A["Audit:<br/>gh actions-importer audit<br/>+ forecast"] -->|"conversion rate,<br/>usage estimate"| P["Pilot: 10 pipelines<br/>dry-run, review, measure"]
  P -->|"build time and cost<br/>vs Jenkins"| D{"Meets targets?"}
  D -->|"yes"| W["Waves: standard pipelines<br/>on reusable workflows"]
  D -->|"no"| F["Fix gaps or<br/>stop and keep Jenkins"]
  W -->|"hard cases"| H["Self-hosted ARC runners<br/>or small Jenkins kept"]
  H -->|"retire controllers"| E["End state:<br/>one system, OIDC, environments"]
  classDef an fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef mig fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef dec fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class A,P an
  class W,H,E mig
  class D,F dec
```

## Worked example

**Audit, forecast and dry run** (commands from GitHub's importer docs; the output paths and URLs are placeholders):

```text
$ gh extension install github/gh-actions-importer
$ gh actions-importer configure                 # Jenkins URL, user, API token, GitHub token
$ gh actions-importer audit jenkins --output-dir tmp/audit
$ gh actions-importer forecast jenkins --output-dir tmp/forecast
$ gh actions-importer dry-run jenkins --source-url https://jenkins.example.internal/job/payments --output-dir tmp/dry-run
```

The audit summary groups pipelines as successful, partially successful, unsupported or failed, and lists known, unknown and unsupported build steps. That's the basis for estimating effort.

**A hypothetical cost comparison** (all volumes and the Jenkins figures are invented for the exercise; runner rates are GitHub's published per-minute prices):

| Item | Jenkins today | GitHub Actions |
| --- | --- | --- |
| Build minutes a month | 900,000 | 900,000 |
| Compute | Agents on VMs: USD 4,000 | 720,000 min on Linux 2-core × 0.006 = USD 4,320; 180,000 min on Linux 8-core × 0.022 = USD 3,960 |
| Self-hosted for on-premises tests | Included above | Runner hosts: USD 600 (hypothetical) |
| Controllers | 3 × USD 300 = USD 900 | None |
| Operations effort | 0.5 engineer on Jenkins upkeep | 0.2 engineer on runners and workflows |
| **Monthly compute total** | **USD 4,900** | **USD 8,880** |

On compute alone, Actions costs more here: about USD 4,000 a month more, USD 48,000 a year. The decision turns on whether the 0.3 engineer saved, the reduced security exposure and the faster developer workflow are worth that. A cheaper Actions option is to put heavy builds on self-hosted ARC runners on your own capacity. That moves cost back to infrastructure you already run, and you'd measure it in the pilot.

## What changes if…

**Follow-up:** “The audit shows 70% of pipelines convert fully or partially, but 40 use a huge scripted shared library that does deployments, notifications and compliance checks. What do you do with those?”

<details>
<summary>Answer</summary>

Don't port the library line by line. Map what it *does*:
- **Deployments** become a reusable deploy workflow with environments and OIDC ([S-016](S-016-central-reusable-deploy-workflow-with-oidc.md)).
- **Notifications** become a small composite action or an existing, pinned marketplace action.
- **Compliance checks** become a central reusable workflow whose job is a required status check in an organization ruleset.

Migrate the 40 last, after the reusable pieces exist and the standard pipelines prove them. Until then, keep one Jenkins controller for those pipelines, with a retirement date.

**Common mistake:** a big-bang migration with a hard cut-over date for all 300 pipelines. The hard 10% take most of the effort. Teams end up with half-working workflows and Jenkins still running, paying for both systems longer than a phased plan would.

</details>

## Practice and references

**Exercise:** Take one declarative Jenkinsfile you know (or a sample from the Jenkins docs). Write the equivalent GitHub Actions workflow by hand. Mark each line as direct mapping, changed concept, or needs a new action or script.

<details>
<summary>Answer key</summary>

Typical results:

| Jenkins | GitHub Actions | Kind |
| --- | --- | --- |
| `agent { docker { image '...' } }` | `container:` | Direct |
| `stages`/`stage` | jobs (or steps in one job, if they share a workspace) | Changed concept: jobs don't share files, so you need artifacts or one job |
| `environment {}` | `env:` | Direct |
| `withCredentials` | `secrets` or OIDC | Changed concept |
| `post { always { junit ... } }` | a step with `if: always()` plus a test-report action | Needs an action |
| `input` | environment with required reviewers | Changed concept |
| `when { branch 'main' }` | `if: github.ref == 'refs/heads/main'` | Direct |

The “changed concept” rows are where migration effort and bugs come from. No cost: it's a paper exercise unless you run the workflow, and public repositories run on standard GitHub-hosted runners for free.

</details>

**References**

- Official: [Migrating from Jenkins with GitHub Actions Importer](https://docs.github.com/en/actions/tutorials/migrate-to-github-actions/automated-migrations/jenkins-migration) — Reading goal: learn the audit, forecast, dry-run and migrate commands and their limitations.
- Official: [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) — Reading goal: see which usage is free and how included minutes work.
- Official: [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) — Reading goal: price hosted runner minutes for your forecast.
- Official: [Reusing workflow configurations](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations) — Reading goal: plan replacements for shared libraries.
- Official: [Jenkins Pipeline syntax](https://www.jenkins.io/doc/book/pipeline/syntax/) — Reading goal: list the declarative constructs your pipelines use.
- Study: [GitHub Actions Importer repository](https://github.com/github/gh-actions-importer) — Reading goal: check supported Jenkins plugins and custom transformers.

**Related:** [S-013 self-hosted runner isolation](S-013-self-hosted-runner-isolation-design.md) · [S-022 Jenkins controller recovery](S-022-jenkins-controller-recovery-with-jcasc.md) · [P-015 speed up a slow CI pipeline](../02-practitioner/P-015-speed-up-a-slow-ci-pipeline.md)
