# S-035 · In-place or blue/green: how should we upgrade Kubernetes clusters?

> “We run about a dozen Kubernetes clusters and we're two minor versions behind. One camp wants to upgrade each cluster in place; the other wants to build new clusters and move workloads across. How would you decide, and what would you check before either?”

**ID:** S-035 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Decision · **Roles:** Cloud Platform, SRE · **Domains:** Reliability, Architecture, Cost · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **The version rules shape the plan:** minor versions can't be skipped, the control plane goes first, and kubelets may lag the API server by up to three minor versions.
- **Two versions behind means two sequential in-place upgrades**, or one migration to a new cluster at the target version.
- **Deprecated and removed APIs are the main risk** either way. You find them before the upgrade, with the API server's deprecation metric, warnings and the migration guide.
- **A trade-off with criteria:** blast radius and rollback, state and data, traffic switching, cost, and how much of the cluster is defined in code.
- **A recommendation**, usually in-place by default and blue/green for high-risk jumps or stateless, well-automated estates, rather than "it depends".

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with the rules. Kubernetes doesn't support skipping minor versions on upgrade, and the control plane goes first, then the nodes. Kubelets can be up to three minor versions older than the API server, which gives node upgrades some slack, but the control plane has to step through each version. So two versions behind means two in-place upgrades, or one jump to a new cluster.

Before either, I'd find deprecated and removed APIs. The API server sets a metric, `apiserver_requested_deprecated_apis`, for every deprecated API that's actually called, and kubectl prints warnings. I'd scan manifests and Helm charts against the deprecated API migration guide, and update add-ons first.

Then the choice. In place is cheaper and simpler: no traffic moves, and the persistent volumes, IPs and integrations stay where they are. But a control plane upgrade often has no supported way back, so the only safety is testing on a staging cluster first and draining nodes carefully. Blue/green means building a new cluster at the target version, deploying everything there, and shifting traffic gradually. You can roll back by shifting traffic back, and you can jump versions in one go, but you pay for two clusters for a while, and stateful workloads, DNS, firewall allow-lists and secrets all have to move.

My default would be in-place for routine one-version upgrades, on a regular cadence so we never fall two behind again, with a staging cluster upgraded a week earlier. I'd pick blue/green when the cluster is mostly stateless and fully defined in code, when we're far behind, or when we're also changing something big, like the network plugin.”

</details>

## How it works and why

**Rules from the Kubernetes docs.**
- **No skipping:** for kubeadm clusters, skipping minor versions when upgrading is unsupported. Managed services document their own upgrade rules, so check your provider's.
- **Version skew:** in a highly available control plane, API servers must be within one minor version of each other. The controller manager and scheduler may be one minor version older than the API server. The kubelet must not be newer than the API server, and may be up to three minor versions older.
- **Support window:** the project maintains the three most recent minor releases, and each gets about a year of patch support, roughly 14 months including the upgrade period. A cluster two versions behind is close to running unsupported.

**Finding deprecated API use.** When a deprecated API is called, the API server adds a warning header, which kubectl prints, marks the audit event, and sets the `apiserver_requested_deprecated_apis` gauge for that group, version and resource. Joining it with `apiserver_request_total` shows how much traffic uses it.

**The options compared.**

| Criterion | In place | Blue/green (new cluster) |
| --- | --- | --- |
| Version jumps | One minor version per step | Any; build at the target version |
| Rollback | Control plane: often no supported downgrade, so check your platform; nodes: replace with the old image | Shift traffic back to the old cluster |
| Stateful workloads | Volumes stay attached to the same cluster | Data must be migrated or replicated |
| Traffic and integrations | Unchanged | DNS, load balancers, IP allow-lists, identity bindings all move |
| Cost | Little extra: surge nodes during the rollout | Two clusters for the migration period |
| Prerequisite | Tested on a staging cluster | Cluster and workloads fully in code; a GitOps or pipeline redeploy |

The diagram shows the decision path for one cluster.

```mermaid
flowchart TD
  S["Cluster due for upgrade"] -->|"first, always"| A["Find deprecated APIs<br/>metric, warnings, guide"]
  A -->|"1 minor behind,<br/>stateful or hard to move"| IP["In place:<br/>staging first, control plane,<br/>then node pools"]
  A -->|"2+ behind, stateless,<br/>fully in code"| BG["Blue/green:<br/>new cluster, shift traffic<br/>in steps"]
  IP -->|"then"| C["Regular cadence<br/>so you never fall behind"]
  BG -->|"then"| C
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef opt fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class S,A step
  class IP,BG opt
  class C good
```

## Worked example

**Finding deprecated API use on a running cluster.** Real output from a local single-node k3s cluster at Kubernetes v1.37.4:

```text
$ kubectl get --raw /metrics | grep '^apiserver_requested_deprecated_apis'
apiserver_requested_deprecated_apis{group="",removed_release="",resource="endpoints",subresource="",version="v1"} 1
$ kubectl get --raw /metrics | grep '^apiserver_request_total' | grep 'resource="endpoints"' | grep 'version="v1"'
apiserver_request_total{code="200",...,resource="endpoints",...,verb="GET",version="v1"} 30
apiserver_request_total{code="200",...,resource="endpoints",...,verb="PUT",version="v1"} 9
$ kubectl get endpoints kubernetes
Warning: v1 Endpoints is deprecated in v1.33+; use discovery.k8s.io/v1 EndpointSlice
```

The core `v1` Endpoints API has been deprecated since v1.33, in favour of EndpointSlice. `removed_release` is empty, meaning no removal is scheduled yet, so this is a "plan to migrate" finding, not a blocker. A non-empty `removed_release` at or below your target version is a blocker: whatever makes those calls breaks after the upgrade. In production, collect this metric from every API server over a full business cycle, because a monthly job may be the only caller.

**A two-version plan, in place, for a hypothetical cluster at 1.36 going to 1.38:**
1. Scan manifests and charts against the migration guide for 1.37 and 1.38; upgrade add-ons such as the Ingress controller, the CNI (Container Network Interface) plugin and CSI drivers to versions that support both.
2. Upgrade the staging cluster's control plane to 1.37 and run the test suite.
3. Production control plane to 1.37. The nodes at 1.36 are still within skew.
4. Control plane to 1.38. The nodes are now two versions behind, still within the three-version skew.
5. Replace node pools at 1.38 with surge capacity, draining with PDBs respected (see S-034).

## What changes if…

**Follow-up:** “The new-cluster camp wins for one cluster that runs a PostgreSQL StatefulSet and is called by partners who allow-list our egress IPs. What has to be planned that wouldn't be for a stateless app?”

<details>
<summary>Answer</summary>

Three things a redeploy doesn't move:
1. **The data.** Volumes belong to the old cluster. Either replicate the database to the new cluster, using the database's own replication, then cut over with a short write freeze and promote the new primary, or restore from a backup and accept the data-loss window. Rehearse it and measure the freeze.
2. **Network identity.** Partners allow-list our egress IPs. The new cluster's NAT gateway or egress IPs must be added to their allow-lists before cut-over, which may take their change process weeks, or the new cluster must reuse the same egress addresses.
3. **Rollback.** After writes go to the new primary, rolling back means replicating back the other way, which must be set up before cut-over, or rollback is only possible before the first write.

Plus the usual: DNS TTLs (time to live) lowered in advance, secrets and workload identity bindings recreated, monitoring and alerting pointed at the new cluster, and the old cluster kept, read-only, until the agreed rollback window ends.

**Common mistake:** planning blue/green as "redeploy from Git and switch DNS" for a cluster with state. Git restores the configuration, not the data or the external trust relationships.

</details>

## Practice and references

**Exercise:** A cluster's control plane is at 1.35 and its nodes at 1.33. You must reach 1.38. Using the version skew policy, list the steps in order. At which step would the nodes fall outside the allowed skew if you didn't touch them?

<details>
<summary>Answer key</summary>

The kubelet may be up to three minor versions older than the API server.
1. Control plane 1.35 → 1.36. Nodes at 1.33 are three behind: still allowed.
2. **Before** the control plane goes to 1.37, the nodes must be at least 1.34, because 1.33 would be four behind. Upgrade the nodes first, ideally straight to 1.36, matching the control plane, since kubelets must not be newer than the API server.
3. Control plane 1.36 → 1.37 → 1.38, one minor version at a time, checking deprecated APIs before each.
4. Nodes to 1.38.

So the nodes fall outside the skew at the move to 1.37. The safest pattern is to bring nodes up to the control plane's version after each control plane step, which keeps you far from the limit. This is a planning exercise with no commands and no cost.

</details>

**References**

- Official: [Version skew policy](https://kubernetes.io/releases/version-skew-policy/) — Reading goal: learn the allowed skew between components and the upgrade order.
- Official: [Upgrading kubeadm clusters](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/) — Reading goal: see the step-by-step in-place upgrade and the no-skipping rule.
- Official: [Deprecated API migration guide](https://kubernetes.io/docs/reference/using-api/deprecation-guide/) — Reading goal: check which APIs are removed in each release.
- Official: [Kubernetes deprecation policy](https://kubernetes.io/docs/reference/using-api/deprecation-policy/) — Reading goal: understand deprecation warnings and the `apiserver_requested_deprecated_apis` metric.
- Official: [Patch releases](https://kubernetes.io/releases/patch-releases/) — Reading goal: see how long each minor release is supported.
- Study: [Kubernetes releases](https://kubernetes.io/releases/) — Reading goal: check which minor versions are currently maintained.

**Related:** [S-034 PDB blocks node drain](S-034-kubernetes-pdb-blocks-node-drain.md) · [P-039 StatefulSet versus Deployment](../02-practitioner/P-039-kubernetes-statefulset-versus-deployment.md)
