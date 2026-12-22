# F-014 · Read a GitHub Actions workflow out loud

> “Here's a workflow file from our repository. Talk me through it: when does it run, what runs where, and in what order? What would you change if the deploy job sometimes started before the tests finished?”

**ID:** F-014 · **Band:** Foundations · **Technology:** GitHub Actions · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You can name the parts of a workflow: the **trigger** (`on`), **jobs**, **steps**, the **runner** (`runs-on`), and whether a step **uses** an action or **runs** a shell command.
- You know that **jobs run in parallel by default**, and that `needs` makes one job wait for another.
- You know that **steps in one job share a runner**, so files persist between steps, while **separate jobs get separate runners**, so files don't carry over unless you pass them on (for example as artifacts).
- You read carefully and spot the bug: a deploy job without `needs: test` can start, and finish, before the tests do.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The file lives in `.github/workflows`, so GitHub picks it up automatically. The `on` block says it runs on pushes to `main` and on pull requests, and `workflow_dispatch` means someone can also start it by hand.

There are two jobs, `test` and `deploy`. Each job has `runs-on: ubuntu-latest`, so each gets its own fresh GitHub-hosted Linux virtual machine. Inside `test`, steps run in order: check out the code with the checkout action, set up Python, install dependencies, run the tests. Because those steps are on the same runner, the installed packages are still there for the test step.

The problem is that jobs run in parallel unless you say otherwise. `deploy` has no `needs`, so it starts at the same time as `test` and can deploy code that later fails its tests. I'd add `needs: test` to `deploy`, so it only starts if `test` succeeds. I'd also add an `if` so deploy only runs on pushes to `main`, not on pull requests.”

</details>

## How it works and why

**Where workflows live.** Workflow files are YAML files with a `.yml` or `.yaml` extension, stored in the `.github/workflows` directory. GitHub reads every file there.

**The pieces.**
- **Event (`on`).** What starts a run: a `push`, a `pull_request`, a schedule, a manual `workflow_dispatch`, and many others. Filters such as `branches` and `paths` narrow it down.
- **Job.** A set of steps executed on the same runner. A workflow run has one or more jobs, which **run in parallel by default**. To run jobs in sequence, a job lists the jobs it depends on in `needs`. If a job it needs fails, the dependent job is skipped unless you change that with a condition.
- **Runner (`runs-on`).** The machine that runs the job. GitHub-hosted runners are labelled, for example `ubuntu-latest`, `windows-latest` or a specific version such as `ubuntu-24.04`. GitHub's documentation says each workflow run executes in a **fresh, newly provisioned virtual machine**, so nothing is left over from earlier runs.
- **Step.** Either `uses:` an action, a reusable unit such as `actions/checkout`, or `run:` a shell command. Steps in a job run in order, and since they share the runner, a later step can use files an earlier step created.

**Why it matters.** Two common beginner bugs both come from this model:
1. A deploy job that doesn't `need` the test job runs alongside it.
2. A second job expects files built in the first job, but it's on a different machine, so the files aren't there. Use artifacts (`actions/upload-artifact` and `actions/download-artifact`) or rebuild in that job.

The diagram shows the corrected workflow. Blue is the trigger, green is the test job, amber is the deploy job that now waits.

```mermaid
flowchart LR
  EV["Event: push to main<br/>or pull request"] -->|"Starts a workflow run"| T["Job: test<br/>runner 1, ubuntu-latest"]
  T -->|"Steps share runner 1"| TS["checkout, setup Python,<br/>install, run tests"]
  T -->|"needs: test, only if tests pass"| D["Job: deploy<br/>runner 2, fresh VM"]
  D -->|"if: push to main"| DS["checkout, deploy"]
  classDef ev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef test fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef dep fill:#fef3c7,stroke:#d97706,color:#78350f
  class EV ev
  class T,TS test
  class D,DS dep
```

## Worked example

The workflow as handed over, with the problem marked:

```yaml
name: ci
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: pytest -q

  deploy:            # problem: no "needs", so this starts at the same time as test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: ./scripts/deploy.sh
```

The fix:

```yaml
  deploy:
    needs: test
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: ./scripts/deploy.sh
```

**How you'd see the difference** in the run's graph on the Actions tab: before the fix, `test` and `deploy` appear side by side; after it, `deploy` is drawn after `test`, and on a pull request it shows as skipped.

**What can go wrong:** a beginner adds `needs: test`, then moves `pip install` into the deploy job's steps “to save time”, forgetting that deploy runs on a different machine. Anything deploy needs must be installed or downloaded in its own steps.

## What changes if…

**Follow-up:** “The deploy job needs the built `dist/` folder from the test job. How do you get it there?”

<details>
<summary>Worked answer</summary>

Upload it as an artifact at the end of `test` and download it at the start of `deploy`. That works because `deploy` has `needs: test`, so the artifact exists by the time it starts.

```yaml
# in test, after building
- uses: actions/upload-artifact@v7
  with:
    name: dist
    path: dist/
# in deploy, before deploying
- uses: actions/download-artifact@v8
  with:
    name: dist
    path: dist/
```

Building once and deploying exactly what was tested is better than rebuilding in the deploy job, which could produce something slightly different.

**Common mistake:** assuming the second job can see the first job's workspace. Each job gets its own runner, so the folder simply isn't there.

</details>

## Practice and references

**Exercise:** In a personal test repository, create a workflow with three jobs: `lint`, `test` (needs `lint`) and `report` (needs both, and runs even if `test` fails, using `if: always()`). Push it, look at the run graph, then make `lint` fail on purpose and note which jobs run.

<details>
<summary>Answer key</summary>

With everything passing, the graph shows `lint` → `test` → `report`. When `lint` fails, `test` is skipped because a job it needs failed, but `report` still runs because `always()` overrides the default “only if all needed jobs succeeded” rule. This is how you build summary or notification jobs. Public repositories get free minutes on standard GitHub-hosted runners; private repositories use your plan's included minutes, so keep the test small and delete the repository afterwards if you don't need it.

</details>

**References**

- Official: [Understanding GitHub Actions](https://docs.github.com/en/actions/get-started/understand-github-actions) — Reading goal: learn the event, job, step and runner vocabulary.
- Official: [Workflow syntax for GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: read the `on`, `jobs.<job_id>.needs` and `runs-on` sections.
- Official: [Events that trigger workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) — Reading goal: see which events exist and how `push` and `pull_request` differ.
- Study: [Store and share data with workflow artifacts](https://docs.github.com/en/actions/tutorials/store-and-share-data) — Reading goal: pass files from one job to another.

**Related:** [F-001 merge versus squash on GitHub](F-001-merge-vs-squash-on-github.md) · [F-003 Terraform from clone to proof](F-003-terraform-from-clone-to-proof.md)
