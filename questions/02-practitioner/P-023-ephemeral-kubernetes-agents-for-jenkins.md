# P-023 · Design ephemeral Kubernetes agents for Jenkins

> “Our Jenkins has twelve long-lived VM agents. They drift, fill their disks, leak state between builds, and sit idle at night. Design a move to ephemeral agents on Kubernetes: how builds get Pods, how images get built, and how you keep it secure and affordable.”

**ID:** P-023 · **Band:** Practitioner · **Technology:** Jenkins · **Style:** Architecture · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security, Cost · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know the **Kubernetes plugin** model: the controller creates **one Pod per build** (or stage) from a **pod template**. The Pod has the agent container (named `jnlp` by default) plus tool containers, shares a workspace volume, and is deleted afterwards.
- You run agents in a **dedicated namespace** with a controller service account limited by **RBAC** (role-based access control) to managing Pods there.
- You set **resource requests and limits** so the scheduler and the cluster autoscaler can size the node pool, which scales down when idle.
- You build images **without mounting the host's Docker socket or running privileged**, for example with rootless BuildKit, and you apply **Pod Security** and network policies.
- You plan for what's lost with ephemeral agents: **caches**, so you add dependency caches or a registry cache, and **debuggability**, so you retain failed Pods briefly.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd use the Jenkins Kubernetes plugin. The controller is configured with a Kubernetes cloud. When a build needs an agent, the plugin creates a Pod from a pod template: the agent container, named `jnlp` by default, connects back to the controller, and tool containers such as `maven` or `buildkit` share the workspace volume. Steps run in those containers with `container('maven') { … }`, or `defaultContainer`. When the build ends, the Pod is deleted, so every build starts clean.

Layout: agents run in their own namespace, `jenkins-agents`. The controller's service account has a Role allowing only Pod create, get, list, watch, delete and Pod exec and logs in that namespace, nothing cluster-wide. Agent Pods get no service account token unless they need one. Each pod template sets CPU and memory requests and limits. They run on a dedicated node pool with the cluster autoscaler, so nodes appear when builds queue and go away at night.

Image builds are the security hotspot. Mounting `/var/run/docker.sock` or running privileged gives a build root on the node, and the Baseline Pod Security Standard forbids both. I'd use rootless BuildKit in its own container and push to the registry using short-lived credentials.

What we lose is warm caches, so I'd add a shared dependency proxy (Maven or npm mirror) and BuildKit registry cache. For debugging, `podRetention: onFailure()` keeps failed Pods for a short time. I'd roll out team by team, starting with simple builds, and keep a couple of VM agents for anything that can't run in a container yet.”

</details>

## How it works and why

**How the plugin works.** The Kubernetes plugin's documentation says it “creates a Kubernetes Pod for each agent started, and stops it after each build”. Agents are inbound: the agent container connects to the controller over its agent port or WebSocket. A **pod template** defines:
- containers;
- volumes and the workspace volume (default an `emptyDir`);
- service account and node selector;
- `podRetention`: `never()`, `onFailure()`, `always()` and others;
- `idleMinutes`, which keeps a Pod for reuse.

Templates can be defined centrally in the cloud configuration or inline in a `Jenkinsfile`, and can inherit from each other with `inheritFrom`.

**Why ephemeral helps.**
- **No drift**: the agent is whatever the image says, versioned like code.
- **No leaked state** between builds: workspaces, credentials files and Docker layers disappear with the Pod.
- **Scale with demand**: capacity follows the queue; idle nodes are removed by the cluster autoscaler or a node provisioner.

**Isolation and security.**
- **Namespace and RBAC.** The controller needs to manage Pods only in the agent namespace. Grant a Role, not a ClusterRole.
- **Pod Security.** Enforce at least the **Baseline** Pod Security Standard on the agent namespace. It says “HostPath volumes must be forbidden” and privileged Pods “must be disallowed”, which rules out Docker socket mounts. Use **Restricted** where tools allow.
- **Image builds without root on the node.** Use rootless BuildKit or a remote builder. The original kaniko repository is archived, so don't start new designs on it without checking for a maintained fork.
- **Network policy.** Agents need the controller, the registry, the package mirrors and the deploy targets; deny everything else, including the cloud metadata endpoint if your platform exposes it to Pods.
- **Credentials.** Inject per build through Jenkins credentials or workload identity, not baked into images.

**Cost and capacity.** Requests decide how many Pods fit on a node and therefore how many nodes run. Set them from measured usage. Put agents on their own node pool so a build burst can't starve production services. Spot or preemptible nodes suit agents, because a lost build can be retried.

The diagram shows the parts. Blue is Jenkins, purple the Kubernetes control plane, green the agent namespace, orange the supporting services.

```mermaid
flowchart LR
  C["Jenkins controller<br/>Kubernetes cloud config"] -->|"create Pod from template<br/>(Role: pods in jenkins-agents)"| K["Kubernetes API"]
  K -->|"schedule on agent node pool<br/>autoscaler adds nodes"| P["Agent Pod<br/>jnlp + maven + buildkit<br/>shared emptyDir workspace"]
  P -->|"inbound agent connects back<br/>(WebSocket or agent port)"| C
  P -->|"dependencies"| M["Maven/npm mirror"]
  P -->|"push image and cache"| R["Container registry"]
  P -->|"build ends: Pod deleted<br/>(kept briefly on failure)"| K
  classDef j fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef k fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef a fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef s fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  class C j
  class K k
  class P a
  class M,R s
```

## Worked example

An inline pod template in a `Jenkinsfile`. Image tags, registry and resource numbers are examples; it wasn't run for this article.

```groovy
pipeline {
    agent {
        kubernetes {
            defaultContainer 'maven'
            podRetention onFailure()
            yaml '''
apiVersion: v1
kind: Pod
spec:
  automountServiceAccountToken: false
  nodeSelector:
    workload: ci-agents
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
  containers:
  - name: maven
    image: maven:3.9-eclipse-temurin-21
    command: ["sleep"]
    args: ["infinity"]
    resources:
      requests: { cpu: "1", memory: 2Gi }
      limits:   { memory: 3Gi }
  - name: buildkit
    image: moby/buildkit:rootless
    command: ["sleep"]
    args: ["infinity"]
    env:
    - name: BUILDKITD_FLAGS          # read by buildctl-daemonless.sh
      value: --oci-worker-no-process-sandbox
    securityContext:
      seccompProfile: { type: Unconfined }
      appArmorProfile: { type: Unconfined }
    resources:
      requests: { cpu: "1", memory: 1Gi }
      limits:   { memory: 2Gi }
'''
        }
    }
    stages {
        stage('Test') {
            steps { sh 'mvn -B -s settings-mirror.xml verify' }
        }
        stage('Image') {
            steps {
                container('buildkit') {
                    sh 'buildctl-daemonless.sh build --frontend dockerfile.v0 --local context=. --local dockerfile=. --output type=image,name=registry.example.com/team-a/api:${GIT_COMMIT},push=true'
                }
            }
        }
    }
}
```

Rootless BuildKit in Kubernetes needs relaxed seccomp and AppArmor profiles and the `--oci-worker-no-process-sandbox` flag, as in BuildKit's own Kubernetes examples; its documentation lists the caveats of that flag. `buildctl-daemonless.sh` starts a temporary BuildKit daemon for each build command. That's still far less than a privileged Pod or a host Docker socket, but it means the namespace can't enforce the Restricted profile for that container. Many teams move image builds to a dedicated build namespace or a remote builder for that reason. Registry login would come from a Jenkins credential or workload identity, omitted here.

**Capacity sketch** (hypothetical): peak of 40 concurrent builds, each requesting about 2 vCPU and 3 GiB. That's about 80 vCPU, so ten 8-vCPU nodes at peak. Overnight, with no builds, the autoscaler removes all agent nodes, where the old VM fleet ran twelve machines 24 hours a day.

## What changes if…

**Follow-up:** “After the move, builds are slower: Maven downloads half the internet every time, and Docker layers are never cached. How do you fix that without bringing back long-lived agents?”

<details>
<summary>Answer</summary>

Put the caches *outside* the Pod:
- a repository manager or proxy (Maven, npm, PyPI mirror) close to the cluster, configured in the build settings, so dependencies come over the local network;
- BuildKit **registry cache** (`--export-cache type=registry,...` and `--import-cache`), so layers are reused across Pods;
- for very hot cases, a read-only cache volume pre-populated on the node pool, or `idleMinutes` to reuse a Pod for a short burst of builds. Accept that reuse brings back some shared state.

Measure the before and after build times per stage to confirm.

**Common mistake:** mounting a shared read-write `hostPath` or `PersistentVolume` cache into every agent. It reintroduces cross-build state (and cache poisoning between teams), `hostPath` breaks the Baseline Pod Security Standard, and concurrent writers corrupt caches.

</details>

## Practice and references

**Exercise:** Write the Role (not ClusterRole) that the Jenkins controller's service account needs in the `jenkins-agents` namespace, and list three things your design forbids agent Pods from doing.

<details>
<summary>Answer key</summary>

A Role in `jenkins-agents` with rules for `pods`: `create`, `delete`, `get`, `list`, `watch`; for `pods/exec`: `create`, `get`; for `pods/log`: `get`, `list`, `watch`; and for `events`: `get`, `list`, `watch` (useful for showing scheduling errors), bound with a RoleBinding to the controller's service account. Check the plugin's documentation for the exact current list. Forbidden for agent Pods, for example: mounting `hostPath` volumes such as the Docker socket; running privileged containers; mounting a Kubernetes service account token by default (`automountServiceAccountToken: false`); and, with a NetworkPolicy, reaching anything except the controller, registry, mirrors and approved deploy endpoints. Nothing needs to be created to answer.

</details>

**References**

- Official: [Kubernetes plugin for Jenkins](https://plugins.jenkins.io/kubernetes/) — Reading goal: learn pod templates, the `jnlp` container, `podRetention`, `idleMinutes`, workspace volumes and WebSocket.
- Official: [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/) — Reading goal: see what Baseline and Restricted forbid, including `hostPath` and privileged Pods.
- Official: [Using RBAC Authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) — Reading goal: write a namespaced Role and RoleBinding.
- Official: [Managing Nodes (Jenkins)](https://www.jenkins.io/doc/book/managing/nodes/) — Reading goal: compare agents, executors and the built-in node.
- Study: [BuildKit: rootless mode](https://github.com/moby/buildkit/blob/master/docs/rootless.md) — Reading goal: build images without root and see the Kubernetes requirements.

**Related:** [F-025 build stuck waiting for an executor](../01-foundations/F-025-build-stuck-waiting-for-an-executor.md) · [P-022 Jenkins shared libraries](P-022-jenkins-shared-libraries.md)
