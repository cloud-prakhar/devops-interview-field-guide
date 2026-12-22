# S-013 · Design self-hosted runner isolation for many teams

> “Forty teams share a pool of long-lived self-hosted GitHub Actions runners on EC2. Some repositories are open source, some deploy to production. Security found a job that read another team's cloud credentials from the runner disk. Design the runner platform you'd replace it with.”

**ID:** S-013 · **Band:** Senior · **Technology:** GitHub Actions · **Style:** Architecture · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security, Architecture · **Also:** AWS, Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You know why shared, persistent self-hosted runners are dangerous: any workflow that runs on a runner can leave something behind or read what earlier jobs left.
- You make runners **ephemeral**: one job per runner, through **just-in-time (JIT)** runners or **Actions Runner Controller (ARC)** runner scale sets.
- You separate runners by **trust level** using **runner groups**, and keep public repositories off self-hosted runners.
- You remove standing secrets from the machine: **OpenID Connect (OIDC)** for cloud access, no instance role worth stealing, and the **Instance Metadata Service (IMDS)** blocked.
- You control the network: egress limits, and production network access only from the deploy tier.
- You can explain the residual risk honestly. Ephemeral runners stop persistence between jobs; they don't stop a malicious job from abusing what *its own* job can reach.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The incident tells me two things: runners persist state between jobs, and the machine itself holds credentials. I'd fix both, then separate by trust.

First, one job per runner. I'd run ARC runner scale sets on a Kubernetes cluster, or JIT runners on short-lived VMs. Each runner registers for one job and is then destroyed, so nothing a job writes survives into the next one.

Second, tiers by trust, each in its own runner group and its own node pool or account. A general CI tier for build and test, with no cloud access at all. A deploy tier only for named repositories, only for workflows that use a protected environment. Public repositories don't get self-hosted runners; they use GitHub-hosted runners. GitHub's own guidance is that self-hosted runners should almost never be used for public repositories, because anyone who can open a pull request can run code on them.

Third, no standing secrets on the machine. Cloud access comes from OIDC per job, scoped to the repository and environment. The node's own instance role is minimal, and pods can't reach the instance metadata service: IMDSv2 only with a hop limit of 1, plus a network policy that blocks the metadata address.

Fourth, network. CI pods get egress only to the package mirrors and GitHub; only the deploy tier can reach production networks.

I'd be honest about what's left: an ephemeral runner doesn't stop a job abusing its own token during the job, so I'd keep `GITHUB_TOKEN` permissions minimal and require reviews on workflow changes.”

</details>

## How it works and why

**Why persistent runners leak.** A self-hosted runner executes whatever the workflow tells it to, with the runner user's permissions. GitHub's security guidance warns that self-hosted runners can be persistently compromised by untrusted code in a workflow: a job can plant a modified tool, read a cached credential, or start a background process that watches later jobs. If the machine also has an instance role or a credentials file, every workflow that runs there can use it.

**Ephemeral runners.** Two ways to get one job per runner:

- **JIT runners** are created through the REST API. GitHub's docs say a JIT runner performs at most one job and is then removed automatically. They also warn that reusing the same hardware can expose information, so your automation must give each runner a clean environment (a new VM or container, not a reused directory).
- **ARC runner scale sets** run each runner as a pod on Kubernetes and scale with the queue. GitHub describes them as ephemeral and container-based, so instances scale up and down cleanly.

**Residual risk.** GitHub also notes that destroying a runner after each job “might not be as effective as intended”, because jobs can still see each other's secrets while they run on the same host, for example through the process list. So isolation also needs separate hosts or node pools for different trust levels, not just new runners.

**Runner groups.** A runner group decides which repositories can send jobs to its runners. By default only private repositories can use a group, and you can list selected repositories or workflows. I'd map groups to tiers:

| Tier | Who can use it | Cloud access | Network |
| --- | --- | --- | --- |
| Public | Open-source repositories | None (GitHub-hosted only) | GitHub's |
| CI | All private repositories | None | Package mirror, GitHub |
| Deploy | Named repositories, protected environments only | OIDC role per environment | Production endpoints |

**Credentials.** OIDC gives each job a short-lived token that the cloud provider exchanges for a role, scoped by claims such as repository and environment (see [P-013](../02-practitioner/P-013-github-actions-oidc-to-aws.md)). The node's own instance role should allow only what the node needs, such as pulling images. IMDSv2 with a response hop limit of 1 stops the token response from reaching most containers. AWS lists this as an issue for container workloads; for runner pods it's the goal. A Kubernetes NetworkPolicy blocking `169.254.169.254/32` is a second layer.

**Containers inside jobs.** If jobs need Docker, ARC's Docker-in-Docker mode needs a privileged container, which weakens the pod boundary. Prefer Kubernetes container mode, rootless builders, or a separate node pool for privileged builds.

The diagram shows the three tiers. Blue is GitHub, green is low-trust compute, red is the production path.

```mermaid
flowchart LR
  GH["GitHub organization"] -->|"public repos"| H["GitHub-hosted runners"]
  GH -->|"runner group: ci<br/>all private repos"| CI["ARC scale set: ci<br/>one job per pod"]
  GH -->|"runner group: deploy<br/>selected repos + environments"| DP["ARC scale set: deploy<br/>separate node pool"]
  CI -->|"egress: mirror + GitHub only"| M["Package mirror"]
  CI -.->|"blocked by NetworkPolicy<br/>and IMDS hop limit 1"| IMDS["Instance metadata"]
  DP -->|"OIDC token per job"| STS["Cloud STS"]
  STS -->|"short-lived role,<br/>env-scoped"| PROD["Production account"]
  classDef gh fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef low fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef prod fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef blocked fill:#f3f4f6,stroke:#6b7280,color:#111827
  class GH,H gh
  class CI,M low
  class DP,STS,PROD prod
  class IMDS blocked
  linkStyle 4 stroke:#6b7280,stroke-dasharray:4
```

## Worked example

A trimmed values file for an ARC runner scale set for the CI tier (illustrative; check the chart's current values before using it):

```yaml
# values-ci.yaml for the gha-runner-scale-set Helm chart
githubConfigUrl: https://github.com/<your-org>
githubConfigSecret: arc-github-app        # GitHub App credentials, in a Kubernetes Secret
runnerGroup: ci
minRunners: 0
maxRunners: 50
containerMode:
  type: kubernetes                          # job containers run as separate pods, no privileged dind
  # Kubernetes mode also needs a work volume (kubernetesModeWorkVolumeClaim); see the ARC docs
template:
  spec:
    nodeSelector:
      pool: ci-runners                      # node pool whose instance role has no deploy permissions
```

In Kubernetes mode, ARC uses runner container hooks to start a separate pod for container jobs and services, so the runner itself doesn't need a privileged Docker daemon.

A NetworkPolicy for the runner namespace that allows DNS, the mirror and HTTPS out, but not the metadata address:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: ci-runner-egress
  namespace: arc-runners-ci
spec:
  podSelector: {}
  policyTypes: [Egress]
  egress:
    - to:
        - namespaceSelector: {}
          podSelector:
            matchLabels:
              k8s-app: kube-dns
      ports:
        - { protocol: UDP, port: 53 }
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except: [169.254.169.254/32]
      ports:
        - { protocol: TCP, port: 443 }
```

A real design would narrow `0.0.0.0/0` to GitHub's published ranges and the mirror, or send traffic through an egress proxy with an allow-list. On the nodes, require IMDSv2 with a hop limit of 1 (the `--http-tokens required --http-put-response-hop-limit 1` options of `aws ec2 modify-instance-metadata-options`).

Rollout: move one team at a time by changing `runs-on` to the new scale set name, then remove the old runners and **rotate every credential** that ever sat on them, because you must assume they were read.

## What changes if…

**Follow-up:** “An open-source project insists it needs GPUs, so it wants self-hosted runners. What do you do?”

<details>
<summary>Answer</summary>

First check whether GitHub-hosted larger runners with GPUs meet the need, because they remove the problem. If it must be self-hosted:

- a separate runner group used by only that repository;
- separate hardware or cluster, with no route to internal networks and no cloud credentials;
- ephemeral JIT runners on freshly imaged machines;
- require approval for workflow runs from outside contributors, so a maintainer reviews fork pull requests before they run.

Treat everything on that tier as public.

**Common mistake:** relying on “ephemeral” alone and putting the public tier on the same nodes or network as private CI. A malicious pull request still runs during its job, and that's enough to scan the network or read a mounted credential.

</details>

## Practice and references

**Exercise:** Write a one-page threat model for your current runners. For each of these, say whether a job on the runner can reach it today and how you'd remove that access: (1) files left by earlier jobs, (2) cloud credentials from instance metadata, (3) other teams' secrets, (4) production networks.

<details>
<summary>Answer key</summary>

1. Files left by earlier jobs: reachable on persistent runners. Fix with one job per runner (JIT or ARC) and fresh disks.
2. Cloud credentials from instance metadata: reachable if IMDS is open to pods or processes. Fix with IMDSv2, hop limit 1, a NetworkPolicy and a minimal node role.
3. Other teams' secrets: reachable if teams share hosts at the same time or share a persistent runner. Fix with separate runner groups and node pools per trust tier, and OIDC instead of stored keys.
4. Production networks: reachable if CI and deploy runners share a network. Fix by giving only the deploy tier a route, used only by protected environments.

A good answer also names what stays: a job can always misuse its own token while it runs, so least-privilege `permissions:` and workflow review still matter.

</details>

**References**

- Official: [Secure use reference: hardening for self-hosted runners](https://docs.github.com/en/actions/reference/security/secure-use) — Reading goal: learn why self-hosted runners can be persistently compromised and what JIT runners do and don't fix.
- Official: [Managing access to self-hosted runners using groups](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/manage-access) — Reading goal: restrict which repositories and workflows can use a runner group.
- Official: [Actions Runner Controller](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller) — Reading goal: understand runner scale sets and how they scale ephemeral runners.
- Official: [Deploying runner scale sets with ARC](https://docs.github.com/en/actions/how-tos/manage-runners/use-actions-runner-controller/deploy-runner-scale-sets) — Reading goal: compare Docker-in-Docker and Kubernetes container modes and their privileges.
- Official: [REST API: self-hosted runners (JIT configuration)](https://docs.github.com/en/rest/actions/self-hosted-runners) — Reading goal: see how JIT runner configurations are created.
- Official: [Configure the Instance Metadata Service options](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html) — Reading goal: set IMDSv2 and the response hop limit.
- Study: [Kubernetes Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/) — Reading goal: write egress rules for runner namespaces.

**Related:** [P-013 GitHub Actions OIDC to AWS](../02-practitioner/P-013-github-actions-oidc-to-aws.md) · [P-023 ephemeral Kubernetes agents for Jenkins](../02-practitioner/P-023-ephemeral-kubernetes-agents-for-jenkins.md)
