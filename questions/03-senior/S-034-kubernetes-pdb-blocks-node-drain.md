# S-034 · A PodDisruptionBudget blocks a node drain during an upgrade

> “We're halfway through a node-pool upgrade and it has stalled: `kubectl drain` keeps saying ‘Cannot evict pod as it would violate the pod's disruption budget’. The maintenance window ends in an hour. What's happening, and how do you get unstuck without causing an outage?”

**ID:** S-034 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **A PodDisruptionBudget (PDB) limits voluntary disruptions** through the Eviction API, which `kubectl drain` and managed upgrades use. It's working as designed: it's protecting someone's availability.
- **You read `ALLOWED DISRUPTIONS`** and work out why it's 0: a budget that can never be met (`minAvailable` equal to replicas), no room for replacements, or Pods that aren't Ready.
- **You know `unhealthyPodEvictionPolicy`.** With the default, Pods that never become Ready can block a drain; `AlwaysAllow` lets them be evicted.
- **You get unstuck safely:** scale up, fix the budget with the owning team, or fix the broken Pods. Deleting Pods or forcing past the PDB is a last resort, done knowingly.
- **Prevention:** a policy check that rejects budgets which allow zero disruptions, and spare capacity during upgrades.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“`kubectl drain` cordons the node and then asks the Eviction API to remove each Pod. The API refuses, with a 429, if evicting that Pod would take the workload below its PodDisruptionBudget, and drain retries every few seconds. So the upgrade isn't broken; a budget is blocking it.

First I'd find which PDB, with `kubectl get pdb -A`, and look at `ALLOWED DISRUPTIONS`. Zero has three common causes. One: the budget can never be satisfied, like `minAvailable: 2` on a Deployment with 2 replicas, or `maxUnavailable: 0`. Two: there's nowhere for the replacement to go: the replacement Pod is Pending because the other nodes are full, or are also cordoned, so the healthy count never recovers. Three: the Pods aren't Ready anyway, for example crash-looping, and with the default unhealthy-Pod policy they can't be evicted while the budget is already unmet.

The fix depends on the cause. If it's capacity, add a node or surge the pool so replacements can start. If the budget can't be met, I'd contact the owning team and either scale the Deployment up by one or change the PDB to `maxUnavailable: 1`. If the Pods are broken anyway, setting `unhealthyPodEvictionPolicy: AlwaysAllow` on that PDB lets the drain evict them, because they aren't serving traffic.

What I wouldn't do is delete the Pods by hand to get round it. Deleting bypasses the PDB, so if those Pods were actually serving, that's the outage the budget was there to prevent. Afterwards I'd add an admission policy that rejects budgets allowing zero disruptions.”

</details>

## How it works and why

**What a PDB protects against.** The Kubernetes docs separate voluntary disruptions, such as draining a node for an upgrade, from involuntary ones, such as hardware failure. A PDB limits how many Pods of an application can be down at once from voluntary disruptions. Tools are expected to respect it by calling the Eviction API instead of deleting Pods. Two limits from the docs:
- Involuntary disruptions can't be prevented by a PDB, but they count against the budget.
- Not every voluntary disruption is constrained: deleting Pods or Deployments directly bypasses the budget.

**Eviction API answers.** `200 OK` means the eviction is allowed and the Pod is deleted. `429 Too Many Requests` means it isn't allowed right now because of a PDB, and the caller may retry later. The docs warn that a broken application, for example a ReplicaSet whose new Pods never become Ready, can leave evictions stuck on 429 or 500 until someone intervenes.

**Why `ALLOWED DISRUPTIONS` is 0.**

| Cause | Example | Fix |
| --- | --- | --- |
| Budget can never be met | `minAvailable: 2` with 2 replicas; `maxUnavailable: 0` | Scale up, or change to `maxUnavailable: 1`, with the owner |
| Replacement can't schedule | Other nodes full or cordoned; the evicted Pod's replacement is Pending | Add capacity or surge the node pool |
| Pods already unhealthy | Crash-looping or never Ready, default policy | Fix the app, or set `unhealthyPodEvictionPolicy: AlwaysAllow` |

**`unhealthyPodEvictionPolicy`.** With the default, `IfHealthyBudget`, running Pods that aren't healthy can only be evicted if the application isn't already disrupted. `AlwaysAllow` lets running-but-not-healthy Pods be evicted regardless of the budget. The docs describe it as the way for cluster managers to evict misbehaving applications, such as Pods in CrashLoopBackOff, with one trade-off: Pods of a disrupted application that are still starting might not get the chance to become healthy. Pods that are Pending, Succeeded or Failed can always be evicted.

The diagram shows the drain loop and the three ways it gets stuck.

```mermaid
flowchart LR
  D["kubectl drain<br/>or managed upgrade"] -->|"cordon, then evict"| API["Eviction API"]
  API -->|"PDB allows: 200"| E["Pod deleted;<br/>replacement scheduled elsewhere"]
  API -->|"PDB refuses: 429"| R["retry every 5 s"]
  R -->|"loops until"| X1["Budget can never be met"]
  R -->|"loops until"| X2["Replacement Pending:<br/>no capacity"]
  R -->|"loops until"| X3["Pods never Ready<br/>IfHealthyBudget"]
  classDef act fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class D,API,R act
  class E ok
  class X1,X2,X3 bad
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. `--pod-selector` limits each drain to the test app, because a plain drain of the only node would also evict the cluster's DNS and Ingress Pods.

**Case 1: a budget that can never be met.** Deployment `pay` has 2 replicas and a PDB with `minAvailable: 2`.

```text
$ kubectl get pdb pay
NAME   MIN AVAILABLE   MAX UNAVAILABLE   ALLOWED DISRUPTIONS
pay    2               N/A               0
$ kubectl drain <node> --pod-selector=app=pay --timeout=20s
node/<node> cordoned
evicting pod default/pay-7769d98c44-kgbd2
evicting pod default/pay-7769d98c44-85jh8
error when evicting pods/"pay-7769d98c44-kgbd2" -n "default" (will retry after 5s): Cannot evict pod as it would violate the pod's disruption budget.
error when evicting pods/"pay-7769d98c44-85jh8" -n "default" (will retry after 5s): Cannot evict pod as it would violate the pod's disruption budget.
...
```

**Case 2: a sensible budget, but nowhere to go.** Scaled to 3 replicas, with `maxUnavailable: 1`. `ALLOWED DISRUPTIONS` started at 1.

```text
$ kubectl drain <node> --pod-selector=app=pay --timeout=30s
...  (each of the 2 remaining Pods: 7 eviction attempts, 6 refusals)
There are pending pods in node "<node>" when an error occurred: [... global timeout reached: 30s ...]
$ kubectl get pods -l app=pay
pay-7769d98c44-2hwd4   0/1   Pending   0
pay-7769d98c44-kgbd2   1/1   Running   0
pay-7769d98c44-m2rpn   1/1   Running   0
$ kubectl get pdb pay
pay   N/A   1     0
```

One Pod was evicted. Its replacement was Pending, because the only node was cordoned, so the budget stayed used up and the drain stalled. On a real cluster that's the "other nodes are full" case. After `kubectl uncordon`, the Pending Pod started within 10 seconds.

## What changes if…

**Follow-up:** “It's a managed Kubernetes service, and the provider's upgrade is the one that's stuck. Its docs say it will force-evict after a timeout. Should you just wait?”

<details>
<summary>Answer</summary>

Waiting is a decision with consequences, so make it deliberately. Managed upgrades generally respect PDBs for a while and then, depending on the provider and your settings, either fail the upgrade or proceed anyway. If they proceed, the protection is gone at a moment you didn't choose. Check your provider's documented behaviour for your cluster version; don't assume.

What I'd do:
1. **Find the blocking PDBs now:** `kubectl get pdb -A` and look for `ALLOWED DISRUPTIONS 0`, so nothing surprises you when the timeout fires.
2. **Fix the real cause before the deadline:** add surge capacity, scale the affected workload up, or agree a temporary budget change with its owner.
3. **If a workload truly can't lose a Pod**, a single replica with no redundancy for example, accept a planned blip with the owner in the room rather than an unplanned one.
4. **Afterwards**, add policy and tests: reject PDBs that allow zero disruptions, require at least 2 replicas for anything with a PDB, and do a drain rehearsal in staging before each upgrade.

**Common mistake:** treating the PDB as the problem and deleting it. Its job was to stop exactly this kind of operation taking an app below safe capacity; the fix is to give the app room to move.

</details>

## Practice and references

**Exercise:** A Deployment has 2 replicas that never become Ready, because the readiness probe checks a path that returns 404. It has a PDB with `minAvailable: 1`. Predict what `kubectl drain` does with the default policy, then with `unhealthyPodEvictionPolicy: AlwaysAllow`. Why is `AlwaysAllow` reasonable here?

<details>
<summary>Answer key</summary>

With the default `IfHealthyBudget`, the PDB needs 1 healthy Pod and has 0, so the application is already disrupted. Unhealthy Pods can't be evicted while that's true, and the drain loops. In a real run on k3s v1.37.4, `ALLOWED DISRUPTIONS` was `0` and each Pod got 3 refusals in 15 seconds before the drain timed out.

After `kubectl patch pdb broken --type=merge -p '{"spec":{"unhealthyPodEvictionPolicy":"AlwaysAllow"}}'`, the same drain printed `pod/... evicted` for both Pods and `node/<node> drained`.

It's reasonable because Pods that aren't Ready receive no Service traffic, so evicting them can't reduce availability, and a broken app shouldn't hold a whole node upgrade hostage. The docs present `AlwaysAllow` for exactly this case. The trade-off is that a slow-starting Pod could be evicted before it becomes healthy, so use it where startup is quick, and tell the owner their app is broken. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Disruptions](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/) — Reading goal: understand voluntary and involuntary disruptions and what PDBs do and don't protect.
- Official: [Specifying a disruption budget for your application](https://kubernetes.io/docs/tasks/run-application/configure-pdb/) — Reading goal: choose `minAvailable` or `maxUnavailable` and learn `unhealthyPodEvictionPolicy`.
- Official: [API-initiated eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/api-eviction/) — Reading goal: learn the Eviction API responses and how to troubleshoot stuck evictions.
- Official: [Safely drain a node](https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/) — Reading goal: see how `kubectl drain` respects PDBs.
- Study: [Upgrade a cluster](https://kubernetes.io/docs/tasks/administer-cluster/cluster-upgrade/) — Reading goal: see where draining fits in an upgrade.

**Related:** [P-035 Pods stuck in Pending](../02-practitioner/P-035-kubernetes-pods-stuck-pending.md) · [F-035 failing readiness probe](../01-foundations/F-035-kubernetes-failing-readiness-probe.md)
