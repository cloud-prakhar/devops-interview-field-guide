# S-039 · Designing a secure multi-tenant Kubernetes cluster

> “Five product teams will share one Kubernetes cluster. Each wants its own space to deploy, and security wants assurance that one team can't affect or read another's workloads. Design the guardrails.”

**ID:** S-039 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Security, Architecture · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **A namespace per team is the boundary**, and on its own it isolates nothing. The guardrails are layered on it.
- **RBAC (role-based access control):** namespaced Roles and RoleBindings, no cluster-wide rights for tenants, and awareness that the built-in `edit` role can read Secrets and run Pods as any ServiceAccount in the namespace.
- **Pod Security Admission** at `restricted` (or at least `baseline`) to stop privileged Pods that could escape to the node.
- **ResourceQuota and LimitRange**, so one team can't starve the others, plus default requests and limits.
- **NetworkPolicy default deny**, so tenants can't reach each other's Pods.
- **Knowing the limits:** shared nodes, kernel and control plane mean "soft" isolation. Hostile tenants need separate node pools, sandboxed runtimes or separate clusters.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd give each team at least one namespace, created by the platform through code, never by the teams themselves, and then stack five guardrails on each.

One, RBAC. Each team's group gets a RoleBinding in its own namespace only. I'd be careful with the built-in `edit` ClusterRole: the docs point out it allows reading Secrets and running Pods as any ServiceAccount in the namespace, so it's effectively that namespace's highest privilege. That's acceptable inside a team's own namespace, but no tenant gets ClusterRoles bound cluster-wide, and nobody but the platform can change RoleBindings or namespace labels.

Two, Pod Security Admission, enforcing the `restricted` profile through the namespace label. That blocks privileged containers, host namespaces and host paths, running as root, and privilege escalation, which are the routes from a Pod to the node, and from there to every other tenant.

Three, ResourceQuota per namespace, for CPU, memory and Pod count, plus a LimitRange with default requests and limits, so a Pod without them still counts sensibly against the quota.

Four, NetworkPolicies: default-deny ingress in every namespace, with explicit allows, including from the Ingress controller.

Five, operations: admission policies for anything PSA doesn't cover, such as allowed registries and required labels; separate node pools if a team runs sensitive or untrusted code; and audit logging.

I'd be honest that this is soft multi-tenancy. Teams share the kernel, the nodes and the API server. For mutually untrusted tenants, I'd use separate clusters, or at least dedicated nodes and a sandboxed runtime.”

</details>

## How it works and why

**The layers.**

| Layer | Mechanism | Stops |
| --- | --- | --- |
| Identity and API access | Namespaced RoleBindings; no tenant ClusterRoleBindings | Reading or changing other teams' objects |
| Node escape | Pod Security Admission `restricted` | Privileged containers, host access, root, privilege escalation |
| Noisy neighbours | ResourceQuota, LimitRange | One team using up the cluster's CPU, memory or Pod slots |
| Network | NetworkPolicy default deny | Pod-to-Pod traffic across teams |
| Everything else | Admission policies, node pools, audit logs | Unapproved registries, sensitive workloads on shared nodes |

**RBAC detail.** The built-in `edit` role gives read and write access to most objects in a namespace, but not to Roles or RoleBindings. The docs warn that it allows accessing Secrets and running Pods as any ServiceAccount in the namespace, so whoever has it can gain the API access of any ServiceAccount there. Keep powerful ServiceAccounts out of tenant namespaces.

**Pod Security Admission (PSA).** It applies one of three Pod Security Standards (`privileged`, `baseline`, `restricted`) per namespace, through labels, in three modes: `enforce` rejects violating Pods, `audit` records them, and `warn` shows a warning to the user. The docs note a subtlety: `enforce` applies only to Pod objects, not to workload resources such as Deployments, while `warn` and `audit` are applied to workload resources too, to catch problems early.

**Quotas and defaults.** A ResourceQuota caps the total requests, limits and object counts in a namespace. Once a quota covers CPU or memory, every new Pod must specify those values, so a LimitRange supplies defaults.

**Isolation is a spectrum.** The Kubernetes multi-tenancy docs describe soft and hard multi-tenancy as a spectrum, from shared clusters with namespace isolation, through a virtual control plane per tenant, to dedicated clusters on dedicated hardware when VMs aren't considered a strong enough boundary.

The diagram shows the guardrails around one tenant namespace.

```mermaid
flowchart LR
  T["Team A pipeline<br/>ServiceAccount deployer"] -->|"RoleBinding: edit<br/>team-a only"| NS["Namespace team-a"]
  NS -->|"PSA enforce restricted"| P["Pods: non-root,<br/>no privilege escalation"]
  NS -->|"ResourceQuota + LimitRange"| Q["Max 10 Pods, 2 CPU requested"]
  NS -->|"NetworkPolicy default deny"| N["No traffic from<br/>other namespaces"]
  T -.->|"denied"| X["Namespace default,<br/>RoleBindings, cluster scope"]
  classDef who fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef guard fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class T,NS who
  class P,Q,N guard
  class X bad
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. Namespace `team-a` is labelled `pod-security.kubernetes.io/enforce=restricted`. It has a ResourceQuota (`requests.cpu: 2`, `requests.memory: 4Gi`, `limits.memory: 8Gi`, `pods: 10`), a LimitRange with default requests of 100m CPU and 128Mi memory and default limits of 500m and 512Mi, and a ServiceAccount `deployer` bound to the `edit` ClusterRole in `team-a` only.

**Pod Security rejects risky Pods:**

```text
$ kubectl -n team-a run bad --image=nginx:1.29-alpine --privileged
Error from server (Forbidden): pods "bad" is forbidden: violates PodSecurity "restricted:latest": privileged
(container "bad" must not set securityContext.privileged=true), allowPrivilegeEscalation != false ...,
unrestricted capabilities ..., runAsNonRoot != true ...
$ kubectl -n team-a create deployment web --image=nginx:1.29-alpine
Warning: would violate PodSecurity "restricted:latest": allowPrivilegeEscalation != false ...
deployment.apps/web created
$ kubectl -n team-a get deploy web
web   0/1   0     0
$ kubectl -n team-a get events --field-selector reason=FailedCreate
Error creating: pods "web-587bcb4dcb-srrlk" is forbidden: violates PodSecurity "restricted:latest": ...
```

Even a plain `nginx` Pod with no security settings was rejected. The Deployment itself was accepted with only a warning, and then its ReplicaSet couldn't create any Pods: this is the "enforce applies to Pods, not workloads" behaviour.

**A compliant Deployment:** `nginxinc/nginx-unprivileged:1.29-alpine`, with `runAsNonRoot: true`, `runAsUser: 101`, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false` and `capabilities.drop: ["ALL"]`, rolled out successfully. Its Pods received the LimitRange defaults:

```text
{"limits":{"cpu":"500m","memory":"512Mi"},"requests":{"cpu":"100m","memory":"128Mi"}}
```

**The quota caps the namespace:** scaling to 25 replicas stopped at `10/25`, with `exceeded quota: team-a, requested: pods=1, used: pods=10, limited: pods=10`.

**What the tenant's ServiceAccount can do:**

```text
$ kubectl auth can-i create deployments  -n team-a  --as=system:serviceaccount:team-a:deployer   → yes
$ kubectl auth can-i get secrets         -n team-a  --as=...                                    → yes
$ kubectl auth can-i create pods/exec    -n team-a  --as=...                                    → yes
$ kubectl auth can-i create deployments  -n default --as=...                                    → no
$ kubectl auth can-i create rolebindings -n team-a  --as=...                                    → no
```

It's contained to its namespace and can't grant itself more, but within `team-a` it can read every Secret and exec into Pods.

## What changes if…

**Follow-up:** “One of the five teams will run customer-supplied code: plugins uploaded by external users. Is the design above enough?”

<details>
<summary>Answer</summary>

No. The guardrails above assume tenants are colleagues who make mistakes, not attackers. Customer-supplied code is untrusted, and a container escape through a kernel vulnerability would land on a node shared with the other teams' Pods and credentials.

What I'd add, strongest first:
1. **A separate cluster**, or at least a separate account or project, for untrusted workloads. That's the cleanest boundary, and it also separates the API server.
2. **If it must share the cluster:** a dedicated node pool, using taints and tolerations plus node affinity, so untrusted Pods never share a node with other teams' Pods.
3. **A sandboxed container runtime** for those Pods, selected with a RuntimeClass, which adds a kernel or VM boundary around each Pod.
4. **Strict egress control:** default-deny egress, with only the endpoints the plugins need, and no access to cloud metadata endpoints or the Kubernetes API.
5. **No service account token** mounted, `automountServiceAccountToken: false`, and the strictest PSA profile.

**Common mistake:** treating namespaces as a security boundary for hostile code. They separate API objects; they don't separate kernels.

</details>

## Practice and references

**Exercise:** In a namespace that enforces `restricted`, you deploy `nginx:1.29-alpine` with only `runAsNonRoot: true` added. Predict the remaining PSA errors. Then list what you'd change to get a working web server, and why the stock `nginx` image is a poor fit.

<details>
<summary>Answer key</summary>

`runAsNonRoot` alone isn't enough. In the real run, `restricted` also demanded `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, and `seccompProfile.type: RuntimeDefault` (or `Localhost`). Add those at Pod or container level.

But the stock `nginx` image starts as root and listens on port 80, which needs root or a capability. With all four settings and `runAsNonRoot: true` but no numeric user, PSA admitted the Pod, and then the kubelet refused to start it: `CreateContainerConfigError` with `container has runAsNonRoot and image will run as root`. So use an image built to run unprivileged, such as `nginxinc/nginx-unprivileged`, which listens on 8080 as user 101: `id` in the running container showed `uid=101(nginx)` and its config `listen 8080;`. In the k3s v1.37.4 run, that image plus the four settings rolled out 2 of 2 Pods in a `restricted` namespace. The general lesson: pick or build images that run as non-root, so the restricted profile is easy to meet. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/) — Reading goal: understand the isolation spectrum, from namespaces to dedicated clusters.
- Official: [Pod Security Admission](https://kubernetes.io/docs/concepts/security/pod-security-admission/) — Reading goal: learn the modes, namespace labels and how workloads are treated.
- Official: [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/) — Reading goal: see exactly what `baseline` and `restricted` forbid.
- Official: [Using RBAC authorization](https://kubernetes.io/docs/reference/access-authn-authz/rbac/) — Reading goal: understand the built-in roles, especially what `edit` allows.
- Official: [Resource quotas](https://kubernetes.io/docs/concepts/policy/resource-quotas/) — Reading goal: cap a namespace's resources and object counts.
- Official: [Limit ranges](https://kubernetes.io/docs/concepts/policy/limit-range/) — Reading goal: set default requests and limits per namespace.
- Study: [Runtime class](https://kubernetes.io/docs/concepts/containers/runtime-class/) — Reading goal: see how sandboxed runtimes are selected per Pod.

**Related:** [P-037 NetworkPolicy design](../02-practitioner/P-037-kubernetes-networkpolicy-design.md) · [F-037 ConfigMap versus Secret](../01-foundations/F-037-kubernetes-configmap-versus-secret.md)
