# P-024 · Jenkins agents go offline for low disk, and builds corrupt each other's files

> “Two problems on the same pool of VM agents. Every few days an agent is marked offline for low disk space. And some builds fail randomly with corrupted artifacts or ‘file not found’, but pass when re-run. Find the causes and fix both.”

**ID:** P-024 · **Band:** Practitioner · **Technology:** Jenkins · **Style:** Incident · **Roles:** DevOps, SRE · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know Jenkins **node monitors** take an agent offline when disk or temp space drops below a threshold. That's a symptom; you find **what fills the disk**:
  - old workspaces, including `@2` and `@tmp` directories;
  - Docker images and build cache;
  - tool caches;
  - logs.
- You know Jenkins **locks a workspace per build** and gives concurrent builds a suffixed directory such as `JOB@2`. **Collisions come from paths outside Jenkins' control**: fixed `customWorkspace` or `ws()` paths, `/tmp/…` paths, shared tool caches written concurrently.
- You fix with **workspace hygiene** (`cleanWs()`, `deleteDir()`), **scheduled Docker pruning**, **per-build unique paths**, and limits on concurrency where a shared resource really is shared.
- You add **monitoring and capacity**: disk alerts before Jenkins' threshold, and right-sized disks or ephemeral agents.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“For the disk: Jenkins monitors each node's free disk and temp space and takes it offline below the configured threshold. That protects builds but doesn't fix anything. On the agent I'd run `df -h` and `du -xh --max-depth=2` on the agent root and `/var/lib/docker` to see what's big. The usual suspects are:
- workspaces of jobs and branches that no longer exist, plus `@2` and `@tmp` copies;
- Docker images and build cache that nobody prunes, which `docker system df` shows;
- caches such as `~/.m2` or `~/.npm` that grow forever.

Fixes: `cleanWs()` in a `post { cleanup { … } }` block, or `deleteDir()`, so each build leaves nothing behind; a scheduled `docker image prune -a --filter until=72h` and `docker builder prune --keep-storage` on each agent; and a disk alert at 80%, well before Jenkins' own threshold.

For the random corruption: by default Jenkins doesn't let two builds share a workspace. If a second build of the same job runs on the same agent, it gets `job@2`. So collisions come from things outside that lock. I'd look for `customWorkspace` or `ws('/data/build')` with a fixed path, scripts writing to fixed paths like `/tmp/app-build`, or two builds writing the same local Maven repository at the same time. Fix by deriving paths from `WORKSPACE` or `BUILD_TAG`, using `mktemp -d`, and giving concurrent builds separate caches or a read-only mirror. If something truly must be exclusive, like a shared test database, use `disableConcurrentBuilds()` or the Lockable Resources plugin. Longer term, ephemeral agents remove both problems by design.”

</details>

## How it works and why

**Node monitors.** The Jenkins documentation says Jenkins monitors each attached node for disk space, free temp space, free swap, clock and response time, and “a node is taken offline if any of these values go outside the configured threshold”. Queued builds for that label then wait (see [F-025](../01-foundations/F-025-build-stuck-waiting-for-an-executor.md)). Thresholds are configured in the node monitoring settings, reached from Manage Jenkins → Nodes.

**What fills an agent's disk.**

| Source | Why it grows | Fix |
| --- | --- | --- |
| Workspaces | Each job and branch keeps its last checkout and build output; deleted branches leave orphans | `cleanWs()` / `deleteDir()` after builds; periodic cleanup of old workspaces |
| `@2`, `@3` workspaces | Created for concurrent builds of the same job | Same as above |
| `@tmp` directories | Pipeline's temporary files, such as secret files and scripts | Removed by `cleanWs()`; avoid writing large files there |
| Docker images and build cache | Every build pulls or creates layers | Scheduled `docker image prune` and `docker builder prune --keep-storage` |
| Tool caches (`~/.m2`, `~/.npm`, `~/.gradle`) | Grow without limit | Size caps, periodic cleanup, or a remote mirror |

**How Jenkins avoids workspace collisions.** The `ws` step documentation explains that a workspace is locked by the build using it. “If concurrent builds ask for the same workspace, a directory with a suffix such as `@2` may be locked instead.” So two builds of a job on the same agent never share `WORKSPACE`. The documentation also warns there's no option to wait for the exact directory. Pipelines that assume a fixed path get a different one, or, with a fixed path outside the workspace, both builds write to the same place.

**Where collisions really come from.**
- **Fixed paths outside the workspace**: `/tmp/build`, `/opt/app/dist`, a hard-coded `customWorkspace '/data/build'`.
- **Shared mutable caches**: two Maven builds writing the same local repository, or two `npm install` runs on one cache, can corrupt files.
- **Shared external resources**: one test database, one fixed Docker container name, one port.

**Fixes for collisions.**
- Derive paths from `WORKSPACE`, `BUILD_TAG` or `mktemp -d`.
- Give each build a unique container name and port (for example using `BUILD_TAG`).
- For caches, use a remote mirror, or per-executor caches.
- For real exclusivity, `options { disableConcurrentBuilds() }` per job, or a lock on a named resource across jobs.

The diagram shows both problems and where each fix applies. Blue is the agent, red the causes, green the fixes.

```mermaid
flowchart TD
  A["VM agent"] -->|"workspaces, @2/@tmp, Docker layers, caches"| D["Disk fills"]
  D -->|"below node monitor threshold"| O["Agent marked offline<br/>builds queue"]
  A -->|"two builds, fixed path /tmp/build"| C["Same files written twice<br/>random corruption"]
  O -->|"cleanWs, docker prune, alert at 80%"| F1["Disk stays healthy"]
  C -->|"paths from WORKSPACE or BUILD_TAG,<br/>locks for shared resources"| F2["Builds isolated"]
  F1 -->|"long term"| E["Ephemeral agents"]
  F2 -->|"long term"| E
  classDef a fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class A a
  class D,O,C bad
  class F1,F2,E ok
```

## Worked example

Investigation on one agent (illustrative output):

```text
$ df -h /var/lib/jenkins /var/lib/docker
Filesystem      Size  Used Avail Use% Mounted on
/dev/nvme1n1    200G  191G  9.0G  96% /var/lib/jenkins
/dev/nvme0n1    100G   94G  6.0G  94% /

$ sudo du -xh --max-depth=1 /var/lib/jenkins/workspace | sort -h | tail -4
 11G	/var/lib/jenkins/workspace/payments_feature-old-retry@2
 14G	/var/lib/jenkins/workspace/payments_main
 19G	/var/lib/jenkins/workspace/payments_feature-old-retry
 162G	/var/lib/jenkins/workspace

$ docker system df
TYPE            TOTAL     ACTIVE    SIZE      RECLAIMABLE
Images          412       6         71.3GB    68.9GB (96%)
Build Cache     2210      0         14.2GB    14.2GB
```

Workspaces from long-deleted branches, plus Docker images nobody prunes.

The collision: the `integration` stage of the `payments` pipeline ran:

```groovy
sh 'rm -rf /tmp/payments-build && mkdir -p /tmp/payments-build && ./build.sh --out /tmp/payments-build'
```

Two branches building at once on the same agent deleted each other's output, which explains the random “file not found”.

Fixes in the pipeline:

```groovy
pipeline {
    agent { label 'linux' }
    options { buildDiscarder(logRotator(numToKeepStr: '20')) }
    stages {
        stage('Integration') {
            steps {
                sh '''
                    OUT="$WORKSPACE/out"          # inside the build's own locked workspace
                    mkdir -p "$OUT"
                    ./build.sh --out "$OUT"
                    docker run --rm --name "itest-$BUILD_TAG" app-test:latest
                '''
            }
        }
    }
    post {
        cleanup { cleanWs() }
    }
}
```

A daily job on each agent label (or a cron entry on the hosts) for Docker:

```bash
docker image prune -a --force --filter "until=72h"
docker builder prune --force --keep-storage 20GB
```

Plus an alert on the agents' filesystem at 80% used, which fires days before Jenkins would mark the node offline.

## What changes if…

**Follow-up:** “After adding `cleanWs()`, a team complains their builds are slow because every build clones a 6 GB repository from scratch. What now?”

<details>
<summary>Answer</summary>

Separate what must be clean from what can be reused. Options:
- keep the workspace but clean only build outputs (for example `git clean -fdx` before the build) instead of deleting everything;
- use a reference repository or Git mirror on the agent so clones copy objects locally;
- use shallow or partial clones (`--depth`, `--filter=blob:none`) if the build doesn't need full history;
- move large binary assets out of Git.

Measure: if the clone is most of the build time, a local mirror or a partial clone usually removes most of it.

**Common mistake:** removing `cleanWs()` again and going back to unbounded disk growth. The goal is a controlled cache, not no cleanup.

</details>

## Practice and references

**Exercise:** For each symptom, give the likely cause and fix: (a) `WORKSPACE` sometimes ends in `@2` and a script that hard-codes `/var/lib/jenkins/workspace/myjob` fails; (b) Maven builds on the same agent occasionally fail with corrupted JARs in `~/.m2`; (c) an agent goes offline every Monday morning.

<details>
<summary>Answer key</summary>

(a) Concurrent builds of the same job: Jenkins gave the second one `myjob@2`. Use the `WORKSPACE` variable instead of a hard-coded path. (b) Concurrent builds writing the same local Maven repository: use a per-build or per-executor local repository (`-Dmaven.repo.local=$WORKSPACE/.m2`) together with a nearby repository mirror, so the extra downloads are fast. (c) Disk fills over the week from workspaces, Docker images or caches and crosses the node monitor threshold after the weekend's scheduled builds: add cleanup and Docker pruning, alert earlier, and check what grows with `du` and `docker system df`. No cloud resources are needed to answer.

</details>

**References**

- Official: [Managing Nodes](https://www.jenkins.io/doc/book/managing/nodes/) — Reading goal: see which node monitors exist and how they take nodes offline.
- Official: [Pipeline: Nodes and Processes (ws step)](https://www.jenkins.io/doc/pipeline/steps/workflow-durable-task-step/) — Reading goal: understand workspace locking and the `@2` suffix.
- Official: [Workspace Cleanup plugin](https://plugins.jenkins.io/ws-cleanup/) — Reading goal: use `cleanWs()` with patterns.
- Official: [docker image prune](https://docs.docker.com/reference/cli/docker/image/prune/) — Reading goal: prune unused images with an age filter.
- Official: [docker builder prune](https://docs.docker.com/reference/cli/docker/builder/prune/) — Reading goal: cap build cache with `--keep-storage`.
- Study: [Lockable Resources plugin](https://plugins.jenkins.io/lockable-resources/) — Reading goal: lock shared resources across jobs.

**Related:** [F-020 disk full, but du can't find the files](../01-foundations/F-020-disk-full-but-du-disagrees.md) · [F-025 build stuck waiting for an executor](../01-foundations/F-025-build-stuck-waiting-for-an-executor.md) · [P-023 ephemeral Kubernetes agents for Jenkins](P-023-ephemeral-kubernetes-agents-for-jenkins.md)
