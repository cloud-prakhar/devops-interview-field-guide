# F-025 · Jenkins builds stuck “waiting for next available executor”

> “Developers say their Jenkins builds have been sitting in the queue for 20 minutes and nothing runs. What do you look at, and what are the likely causes?”

**ID:** F-025 · **Band:** Foundations · **Technology:** Jenkins · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You read the **queue reason** first: Jenkins tells you why each item waits.
- You know the main causes and the message for each:
  - **all executors busy**: “Waiting for next available executor on …”;
  - **no node with that label**: “There are no nodes with the label …”;
  - **the matching nodes are offline**: “All nodes of label … are offline”;
  - **a deliberate block**, such as `disableConcurrentBuilds()`.
- You check **nodes and executors**: which agents are online, how many executors they have, and what's using them.
- You think about **capacity** (load statistics, cloud agent provisioning) and not only the single stuck build.
- You don't “fix” it by adding executors to the **built-in node**, which Jenkins discourages.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd read the reason. Hovering over the item in the build queue, or opening the pipeline log, shows why it's waiting. In a pipeline, the console says ‘Still waiting to schedule task’ followed by the reason.

The reason points to the cause:
- ‘Waiting for next available executor on linux’ means the label is right but every executor with that label is busy. It's a capacity question: which builds hold the executors, are any stuck, and do we need more agents?
- ‘There are no nodes with the label docker’ means no node has that label. Usually it's a typo in the `Jenkinsfile`, or a label that was renamed or removed.
- ‘All nodes of label linux are offline’ means the agents exist but are disconnected: the agent machine is down, the agent process died, or a disk-space or other node monitor took it offline.

Then I'd check the Nodes page for online status and busy executors, and look for builds that have been running much longer than usual, holding executors. If the agents come from a cloud plugin, I'd check whether provisioning is failing, for example because of quota, a bad image or expired credentials, in the controller's system log.

The quick fix depends on the cause: abort hung builds, reconnect or replace offline agents, fix the label, or add agents. The lasting fixes are build timeouts, autoscaling cloud agents and an alert on queue wait time. I wouldn't add executors to the built-in node on the controller, because running builds there is discouraged for security and stability.”

</details>

## How it works and why

**The queue and executors.** A build first goes into the **queue**. Jenkins can start it only when it finds an **executor** (a slot that runs one task) on a **node** that matches the job's label expression and is online. If none is free, the item stays in the queue with a reason. In a pipeline, each `agent` or `node` block requests its own executor, so a pipeline can be running yet have one stage waiting.

**Queue reasons.** These are the messages in Jenkins core:

| Reason shown | Meaning | Typical fix |
| --- | --- | --- |
| Waiting for next available executor on ‘linux’ | Matching nodes exist, all executors are busy | Free stuck executors, add agents, set timeouts |
| There are no nodes with the label ‘docker’ | Nothing has that label | Fix the label in the `Jenkinsfile` or on the node |
| All nodes of label ‘linux’ are offline | Matching nodes exist but are disconnected | Reconnect, repair or replace the agents |
| ‘agent-7’ is offline | A job tied to one node that is offline | Bring it back, or stop pinning jobs to one node |

Other reasons for a wait are deliberate:
- `disableConcurrentBuilds()` queues a new build while one is running;
- a lock or throttle plugin can hold builds;
- a quiet period delays the start.

**Why agents go offline.** An agent is a separate process that connects to the controller. Jenkins describes agents as “assumed to be unreliable”. They disconnect when the machine stops, the network breaks, or the agent process crashes. Jenkins also runs **node monitors**, which can mark a node offline when, for example, its free disk space drops below a threshold.

**Capacity and the built-in node.** Each node's page has load statistics graphs: online, busy, idle and available executors, and the queue length. A queue that grows every day at the same time is a capacity problem, not an incident. The Jenkins documentation says running tasks on the built-in node “is discouraged for security, performance, and scalability reasons”, and recommends setting its executors to 0 and using agents or clouds.

**Cloud agents.** With a cloud plugin (Kubernetes, EC2 (Elastic Compute Cloud) and others), Jenkins provisions an agent when work waits for its label. If provisioning fails (quota, image, network or credentials), the queue shows a waiting reason while the real error is in the controller's system log or the cloud's own events.

The diagram shows how to read a stuck queue item. Blue is the check, red the cause, green the fix.

```mermaid
flowchart TD
  Q["Build waiting in queue"] -->|"read the reason"| R{"Which message?"}
  R -->|"Waiting for next available executor"| B["All matching executors busy"]
  R -->|"There are no nodes with the label"| L["Label typo or removed"]
  R -->|"All nodes of label ... are offline"| O["Agents disconnected"]
  B -->|"abort hung builds, add agents, add timeouts"| F["Builds start"]
  L -->|"fix the label in Jenkinsfile or node"| F
  O -->|"check agent host, disk monitor, cloud provisioning log"| F
  classDef chk fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class Q,R chk
  class B,L,O bad
  class F ok
```

## Worked example

Illustrative pipeline console output while waiting. The two message formats come from Jenkins and its pipeline plugin; the job and label names are examples.

```text
[Pipeline] Start of Pipeline
[Pipeline] node
Still waiting to schedule task
There are no nodes with the label ‘docekr’
```

The label is misspelled. The `Jenkinsfile` says `agent { label 'docekr' }`. Fixing it to `docker` and pushing the change lets the next build start.

A second, illustrative case: the queue reason says `Waiting for next available executor on ‘linux’`. The Nodes page shows three online `linux` agents with two executors each, all busy. Two of the builds are integration tests that normally take 8 minutes but have been running for 3 hours, stuck on a network call with no timeout. Steps taken:

1. Abort the two hung builds. Their executors free up and queued builds start within a minute.
2. Add a timeout to that pipeline so it can't hold an executor forever:

   ```groovy
   options { timeout(time: 30, unit: 'MINUTES') }
   ```
3. Add an alert on queue wait time, and review the load statistics for the `linux` label to see whether three agents are enough at peak.

## What changes if…

**Follow-up:** “The agents are Kubernetes Pods created on demand by the Kubernetes plugin. Builds wait with ‘All nodes of label k8s are offline’ or keep waiting for an executor, and no Pods appear to run. Where do you look?”

<details>
<summary>Answer</summary>

The controller is asking for agents, but they never connect. Look at both sides. In Kubernetes:
- `kubectl get pods -n <jenkins-agents-namespace>` and `kubectl describe pod` on the newest agent Pod show whether Pods are created and why they fail: image pull errors, `Pending` from lack of capacity or quota, or a crash in the agent container.
- If no Pods appear at all, the controller may be failing to talk to the Kubernetes API, for example because of expired credentials or missing permissions for its service account.

In Jenkins, the system log shows provisioning errors from the cloud plugin. Also check that the agent can reach the controller's URL and agent port (or WebSocket), because a Pod that starts but can't connect back is deleted and retried.

**Common mistake:** raising the number of executors on the built-in node to get builds moving. It hides the broken agent provisioning, puts untrusted build code on the controller, and can overload the controller that every team depends on.

</details>

## Practice and references

**Exercise:** For each queue message, name the most likely cause and the first thing you'd check: (a) “There are no nodes with the label ‘arm64’”, (b) “All nodes of label ‘windows’ are offline”, (c) “Waiting for next available executor on ‘linux’” every weekday from 10:00 to 11:00.

<details>
<summary>Answer key</summary>

(a) No node has that label: check the label in the `Jenkinsfile` for typos and whether an `arm64` agent or cloud template exists at all. (b) The Windows agents exist but are disconnected: open each node's page to see why (agent service stopped, host down, or a node monitor such as low disk space took it offline). (c) A predictable peak: it's capacity, not a fault. Check the load statistics for the `linux` label, look for slow or hung builds at that time, add timeouts, and add agents or autoscaling for that window. No cloud resources or Jenkins changes are needed to answer.

</details>

**References**

- Official: [Managing Nodes](https://www.jenkins.io/doc/book/managing/nodes/) — Reading goal: understand nodes, agents, executors, node monitors and why builds shouldn't run on the built-in node.
- Official: [Controller Isolation](https://www.jenkins.io/doc/book/security/controller-isolation/) — Reading goal: learn how and why to set the built-in node's executors to 0.
- Official: [Pipeline Syntax: options](https://www.jenkins.io/doc/book/pipeline/syntax/) — Reading goal: use `timeout` and `disableConcurrentBuilds`.
- Official: [Kubernetes plugin](https://plugins.jenkins.io/kubernetes/) — Reading goal: see how agents are provisioned as Pods and how to troubleshoot them.
- Study: [Jenkins core queue messages (source)](https://github.com/jenkinsci/jenkins/blob/master/core/src/main/resources/hudson/model/Messages.properties) — Reading goal: find the exact wording of each `Queue.` reason.

**Related:** [F-023 declarative pipeline anatomy](F-023-declarative-pipeline-anatomy.md) · [F-024 credentials binding and masking](F-024-credentials-binding-and-masking.md)
