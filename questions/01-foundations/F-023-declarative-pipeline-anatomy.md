# F-023 · The anatomy of a declarative Jenkins pipeline

> “Here's a `Jenkinsfile` from a repository. Explain what each block does, where the steps run, and what happens after a failure.”

**ID:** F-023 · **Band:** Foundations · **Technology:** Jenkins · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You know a **`Jenkinsfile`** is the pipeline definition, stored and reviewed with the code (pipeline as code).
- You can name the main parts of **declarative** syntax:
  - `pipeline`, `agent`, `stages`, `stage`, `steps`;
  - directives such as `environment`, `options`, `parameters`, `when`;
  - the `post` section.
- You know **where code runs**: `agent` decides which node and executor run the steps, and `agent none` at the top means each stage picks its own.
- You understand **`post` conditions** such as `always`, `success`, `failure` and `cleanup`, and when each runs.
- You can tell **declarative** from **scripted** pipelines and say why declarative is the usual starting point.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A `Jenkinsfile` is a text file in the repository that defines the pipeline, so changes to the build are reviewed like code. Declarative syntax must be wrapped in a `pipeline` block.

Inside it, `agent` says where to run. `agent any` takes any available executor, `agent { label 'linux' }` asks for a node with that label, and `agent none` at the top means each stage declares its own. `stages` contains one or more `stage` blocks, and each stage has `steps`, the actual commands, such as `sh 'make test'`.

Directives shape the run:
- `environment` sets variables and can load credentials with the `credentials()` helper;
- `options` sets things like `timeout`, `buildDiscarder` and `disableConcurrentBuilds`;
- `parameters` asks for inputs;
- `when` decides whether a stage runs, for example only on the `main` branch in a multibranch pipeline.

After the stages, `post` runs steps depending on the result. `always` runs every time, `failure` only on failure, `success` only on success, `fixed` when a failing build becomes green, and `cleanup` last of all. When a step fails, the stage and the build fail, later stages are skipped, and the matching `post` blocks still run. That's where I'd publish test reports and notify.

Declarative is a structured, validated syntax. Scripted is Groovy-based and more flexible, and I'd only reach for a `script` block or scripted pipeline when declarative can't express something.”

</details>

## How it works and why

**Pipeline as code.** The Jenkins documentation recommends checking a `Jenkinsfile` into source control. You get code review of pipeline changes, an audit trail, and one source of truth. A multibranch pipeline job finds the `Jenkinsfile` in each branch and runs it.

**Two syntaxes.**
- **Declarative**: a fixed structure that Jenkins checks before running, so a typo fails fast with a clear message.
- **Scripted**: written in a limited form of Groovy, with full control flow.

Declarative can include a `script { }` block for small pieces of logic.

**Sections and directives** (from the Pipeline Syntax reference):

| Block | Purpose |
| --- | --- |
| `agent` | Where the pipeline or stage runs: `any`, `none`, `label '…'`, `docker`, `kubernetes` and others |
| `stages` / `stage` / `steps` | The ordered work; each stage shows as a column in the UI |
| `environment` | Variables for all steps or one stage; `credentials('id')` binds a secret |
| `options` | Run settings, for example `timeout(time: 1, unit: 'HOURS')`, `buildDiscarder(logRotator(numToKeepStr: '20'))` |
| `parameters` | Inputs a user or trigger supplies |
| `when` | Conditions for a stage, such as `branch 'main'` (multibranch only) |
| `post` | Steps that run after the pipeline or a stage, chosen by result |

**`post` conditions.** The documented order is `always`, `changed`, `fixed`, `regression`, `aborted`, `failure`, `success`, `unstable`, `unsuccessful`, then `cleanup`. **Unstable** usually means tests failed but the build steps worked, for example when a test report step marks the build unstable.

**Where it runs.** The controller schedules work and stores results. Steps run on an **executor**, a slot on a node. Jenkins discourages running builds on the controller's built-in node for security and performance reasons, so steps should run on agents. With `agent none` at the top and an agent per stage, a stage that waits for human approval doesn't hold an executor.

**Timeouts and agents.** If `timeout` is in the top-level `options` with a top-level agent, the timer starts *after* the agent is allocated. With a stage-level agent and stage-level `timeout`, it includes the wait for the agent.

The diagram shows how a run flows through the blocks. Blue is structure, green is the normal path, red is the failure path, and purple shows `post`.

```mermaid
flowchart LR
  P["pipeline"] -->|"agent label 'linux'"| A["Executor on a linux agent"]
  A -->|"stage Build: steps"| B["Build"]
  B -->|"success"| T["stage Test"]
  T -->|"when branch 'main'"| D["stage Deploy"]
  B -.->|"step fails"| F["Later stages skipped"]
  T -.->|"step fails"| F
  D -->|"result known"| PO["post: always, failure,<br/>success, cleanup"]
  F -->|"result FAILURE"| PO
  classDef s fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef post fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class P,A s
  class B,T,D ok
  class F bad
  class PO post
```

## Worked example

An example `Jenkinsfile` using only documented declarative syntax. It assumes a multibranch pipeline, an agent with the label `linux`, the JUnit plugin, and a deploy script in the repository; it wasn't run for this article.

```groovy
pipeline {
    agent { label 'linux' }

    options {
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
        disableConcurrentBuilds()
    }

    environment {
        APP_ENV = 'staging'
    }

    stages {
        stage('Build') {
            steps {
                sh 'make build'
            }
        }
        stage('Test') {
            steps {
                sh 'make test'
            }
        }
        stage('Deploy') {
            when { branch 'main' }
            steps {
                sh './scripts/deploy.sh "$APP_ENV"'
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'reports/**/*.xml'
        }
        failure {
            echo "Build ${env.BUILD_NUMBER} failed on ${env.BRANCH_NAME}"
        }
        cleanup {
            cleanWs()
        }
    }
}
```

Reading it:
- Every stage runs on one executor of a `linux` agent.
- The whole run is aborted after 30 minutes, only the last 20 builds are kept, and a new build waits if one is already running.
- `Deploy` runs only for `main`.
- Test reports are published whatever the result.
- The workspace is cleaned at the very end (`cleanWs` comes from the Workspace Cleanup plugin).

Note the single quotes around the `sh` commands. The shell expands `$APP_ENV`, not Groovy. That matters for secrets, covered in [F-024](F-024-credentials-binding-and-masking.md).

## What changes if…

**Follow-up:** “The Deploy stage needs a manual approval. If you add an `input` step, the build holds an agent for hours while it waits. How do you fix that?”

<details>
<summary>Answer</summary>

Don't hold an executor while waiting. Use `agent none` at the top level and give each working stage its own `agent`. Put the approval in the Deploy stage's `input` directive, which Jenkins evaluates before allocating that stage's agent, and wrap it with a timeout so a forgotten approval ends the build. Only after approval does the deploy stage claim an executor.

**Common mistake:** putting the `input` step inside `steps` on a stage that already has an agent. The executor (and often a cloud VM or Pod behind it) stays busy and blocks other builds for the whole wait.

</details>

## Practice and references

**Exercise:** Take the `Jenkinsfile` above and change it so that (1) Build and Test run on `linux`, (2) Deploy runs on an agent labelled `deploy` after an approval, without holding an executor during the wait, and (3) a message is printed only when a previously failing build is fixed.

<details>
<summary>Answer key</summary>

Use `agent none` at the top. Give `Build` and `Test` each `agent { label 'linux' }` (or wrap them in a parent stage with that agent). Give `Deploy` `agent { label 'deploy' }`, `when { beforeInput true; branch 'main' }`, and an `input { message 'Deploy to staging?' }` directive, plus `options { timeout(time: 1, unit: 'HOURS') }` on that stage. The documentation says the stage pauses for `input` “before entering the agent block for that stage”, and stage `options` apply before that, so the timeout covers the wait. `beforeInput true` makes non-`main` branches skip the stage without asking for approval. Add `fixed { echo 'Back to green' }` in `post`. Because the top level has `agent none`, steps in the top-level `post` that need a workspace (such as `junit` or `cleanWs`) must move into stage-level `post` blocks.

</details>

**References**

- Official: [Pipeline Syntax](https://www.jenkins.io/doc/book/pipeline/syntax/) — Reading goal: learn every section and directive, the `post` conditions, and how `input` and `timeout` interact with agents.
- Official: [Using a Jenkinsfile](https://www.jenkins.io/doc/book/pipeline/jenkinsfile/) — Reading goal: see why the `Jenkinsfile` belongs in source control and how string interpolation works.
- Official: [Getting started with Pipeline](https://www.jenkins.io/doc/book/pipeline/getting-started/) — Reading goal: compare declarative and scripted pipelines.
- Official: [Managing Nodes](https://www.jenkins.io/doc/book/managing/nodes/) — Reading goal: understand controller, nodes, agents and executors.
- Study: [Pipeline Best Practices](https://www.jenkins.io/doc/book/pipeline/pipeline-best-practices/) — Reading goal: keep logic in scripts on the agent rather than in Groovy on the controller.

**Related:** [F-014 read a GitHub Actions workflow](F-014-read-a-github-actions-workflow.md)
