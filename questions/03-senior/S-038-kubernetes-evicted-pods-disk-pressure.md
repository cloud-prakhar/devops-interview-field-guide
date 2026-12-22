# S-038 · Hundreds of evicted Pods and a node under DiskPressure

> “Overnight, one node pool reported `DiskPressure`, and this morning there are hundreds of failed Pods with reason `Evicted` across several namespaces. Services mostly recovered on their own. What happened, how do you clean up, and how do you stop it happening again?”

**ID:** S-038 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **There are two kinds of eviction.** The kubelet evicts Pods itself under node pressure, ignoring PDBs and grace periods. The Eviction API is the polite kind used by drains.
- **You know the triggers:** default hard thresholds such as `nodefs.available<10%`, and per-Pod ephemeral-storage limits or `emptyDir` `sizeLimit` being exceeded.
- **Evicted Pods aren't restarted.** They stay `Failed` while their controller creates replacements, which is why hundreds accumulate.
- **You find the cause, not just the symptoms:** which workload filled the disk (logs, `/tmp`, `emptyDir`, images), and which Pods were evicted first and why.
- **Prevention:** ephemeral-storage requests and limits, `sizeLimit`, log rotation, image garbage collection, and alerts before the threshold.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Two things could produce this. Under node pressure, the kubelet protects the node: when free disk on the node filesystem drops below a threshold, 10% by default, it first tries to reclaim space by deleting unused images and dead containers, and then evicts Pods. Separately, a Pod whose ephemeral-storage use goes over its own limit, or whose `emptyDir` goes over its `sizeLimit`, is evicted even if the node is fine. In both cases the kubelet sets the Pod's phase to `Failed` with reason `Evicted`. It doesn't respect PDBs or the termination grace period here.

Evicted Pods aren't restarted. The Deployment notices it has one fewer running Pod and creates a new one, possibly on the same node, and the failed one stays as a record. If the cause keeps happening, you get hundreds of failed Pods, which is what we're seeing. That's why services 'recovered on their own'.

For the investigation, I'd group the evicted Pods by the message in `status.message`: 'ephemeral local storage usage exceeds the total limit' points at one workload, while a message naming the node's low resource points at node-level pressure. I'd check which workload writes most to local disk, usually verbose logs to stdout, files in `/tmp`, or an `emptyDir` used as a cache. Then clean up the failed Pods with a field selector once I've captured what I need.

For prevention: set ephemeral-storage requests and limits, so the scheduler accounts for disk and a noisy Pod is evicted alone before the node suffers; put `sizeLimit` on `emptyDir`; make sure container log rotation and image garbage collection are configured; and alert on node disk usage well before 90%.”

</details>

## How it works and why

**Node-pressure eviction.** The kubelet watches eviction signals. The default hard thresholds on Linux are:

| Signal | Default hard threshold |
| --- | --- |
| `memory.available` | `<100Mi` |
| `nodefs.available` | `<10%` |
| `imagefs.available` | `<15%` |
| `nodefs.inodesFree`, `imagefs.inodesFree` | `<5%` |

When a disk signal fires, the node reports `DiskPressure`, and the kubelet first reclaims node-level resources, such as unused images and dead containers. If that isn't enough, it evicts Pods. The docs state that during node-pressure eviction the kubelet sets the Pod's phase to `Failed`, and that it does **not** respect PodDisruptionBudgets or `terminationGracePeriodSeconds`, unlike API-initiated eviction.

**Who goes first.** The kubelet ranks Pods by whether their usage exceeds their requests, then by Pod priority, then by how far usage exceeds requests. BestEffort and Burstable Pods using more than they requested go first. Guaranteed Pods, and Burstable Pods within their requests, go last. A Pod with no ephemeral-storage request is always "over its request" for disk.

**Per-Pod limits.** If a container's writable layer and logs exceed its ephemeral-storage limit, or the sum across the Pod, including `emptyDir` volumes, exceeds the Pod's total, the kubelet marks the Pod for eviction. An `emptyDir` with a `sizeLimit` is enforced the same way. This contains one noisy workload before it creates node-wide pressure.

**Cleanup.** Failed Pods stay until someone deletes them, or until the Pod garbage collector in the control plane removes terminated Pods once their number exceeds `terminated-pod-gc-threshold`, set on the kube-controller-manager.

The diagram shows the two routes to `Evicted`, and why failed Pods pile up.

```mermaid
flowchart LR
  W["Workload writes<br/>logs, /tmp, emptyDir"] -->|"over its own limit"| PL["Pod-level eviction<br/>exceeds limit / sizeLimit"]
  W -->|"node disk < 10% free"| NP["DiskPressure:<br/>reclaim images, then evict<br/>by usage vs request, priority"]
  PL -->|"phase Failed, reason Evicted"| F["Failed Pod stays"]
  NP -->|"no PDB, no grace period"| F
  F -->|"controller sees one fewer"| R["Replacement Pod<br/>may repeat the cycle"]
  R -->|"same writes"| W
  classDef src fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  class W src
  class PL,NP,F bad
  class R ctrl
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. Per-Pod limits were used, so the host's disk was never filled.

**A container writing 10 MiB every 0.2 seconds to `/tmp`, with an ephemeral-storage limit of 100Mi:**

```text
$ kubectl get pod logspam -o jsonpath='{.status.phase} {.status.reason}: {.status.message}'
Failed Evicted: Pod ephemeral local storage usage exceeds the total limit of containers 100Mi.
$ kubectl describe pod logspam
  Warning  Evicted  kubelet  Pod ephemeral local storage usage exceeds the total limit of containers 100Mi.
  Normal   Killing  kubelet  spec.containers{app}: Stopping container app
```

It was evicted within about 20 seconds.

**An `emptyDir` with `sizeLimit: 64Mi`, written the same way:**

```text
Failed Evicted: Usage of EmptyDir volume "s" exceeds the limit "64Mi".
```

**The same writer under a Deployment, after 2 minutes:**

```text
$ kubectl get pods -l app=spam
NAME                    READY   STATUS                   RESTARTS   AGE
spam-6487cb8564-4rlp4   0/1     Error                    0          32s
spam-6487cb8564-8ps9k   1/1     Running                  0          6s
spam-6487cb8564-hmh66   0/1     Error                    0          55s
spam-6487cb8564-wllnv   0/1     ContainerStatusUnknown   1          19s
...   (9 Pods in total: 1 Running, 8 failed)
$ kubectl get deploy spam
spam   1/1   1     1
```

The Deployment reported `1/1` the whole time, so a dashboard showing only Deployment health would look fine while failed Pods piled up. Note the `STATUS` column: this kubectl showed `Error` or `ContainerStatusUnknown`, not `Evicted`, so check `status.reason` and the events rather than relying on that column.

**Cleanup:**

```text
$ kubectl delete pods --field-selector=status.phase=Failed -l app=spam
```

## What changes if…

**Follow-up:** “It was node-level `DiskPressure`, not a per-Pod limit, and the biggest consumer was container images. Nodes have 30 GB root disks and run many different large images. What do you change?”

<details>
<summary>Answer</summary>

Images live on the image filesystem, `imagefs`, which is often the same disk as `nodefs` on small nodes. The kubelet's image garbage collection deletes unused images once disk use passes a high threshold, but if many large images are actually in use, there's nothing to delete, and Pods get evicted.

Options, combined:
1. **Bigger or separate disks** for the node pool, or a dedicated image filesystem. This is usually the cheapest fix: 30 GB is small for nodes running many large images.
2. **Smaller images:** multi-stage builds, slim or distroless bases, and fewer distinct base images across teams, so layers are shared.
3. **Tune image garbage collection** in the kubelet configuration, so it starts earlier, and make sure it runs well before the eviction threshold.
4. **Isolate workloads:** if a few services use huge images, put them on a node pool sized for that.
5. **Alert at 75–80% disk**, per filesystem, so people act before the kubelet does.

**Common mistake:** lowering the eviction thresholds to "stop the evictions". That only lets the disk get fuller before the kubelet acts, and a completely full node disk can break the kubelet and container runtime, which is a much worse outage.

</details>

## Practice and references

**Exercise:** A node reaches `DiskPressure`. It runs three Pods: (A) Burstable, ephemeral-storage request 1Gi, using 3Gi; (B) Burstable, no ephemeral-storage request, using 500Mi, priority higher than A; (C) Guaranteed, using 200Mi within its request. Which does the kubelet evict first? Then: how would you find every Pod in the cluster evicted for node pressure, as opposed to its own limit, in the last day?

<details>
<summary>Answer key</summary>

The ranking is: is usage over the request, then priority, then how far over.
- **A** is over its request by 2Gi.
- **B** has no ephemeral-storage request, so any usage is over it: 500Mi over.
- **C** is within its request, so it's in the last group.

A and B are both over their requests, so priority decides next, and B has higher priority. **A is evicted first**, then B if pressure continues, and C last.

To separate the causes, group by `status.message`: limit evictions say things like `exceeds the total limit of containers` or `Usage of EmptyDir volume ... exceeds the limit`, as in the k3s run above, while node-pressure evictions name the node's low resource. For example:

```text
kubectl get pods -A --field-selector=status.phase=Failed \
  -o custom-columns=NS:.metadata.namespace,POD:.metadata.name,REASON:.status.reason,MSG:.status.message \
  | grep Evicted
```

For "the last day", rely on events shipped to your logging system, because the Pod garbage collector and manual cleanups remove Pods. Events in the API are also kept only for a short time, typically an hour by default. This is a paper exercise built on a local run, with no cost.

</details>

**References**

- Official: [Node-pressure eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/) — Reading goal: learn the signals, default thresholds, reclaim order and eviction ranking.
- Official: [Local ephemeral storage](https://kubernetes.io/docs/concepts/storage/ephemeral-storage/) — Reading goal: see how ephemeral-storage limits and `emptyDir` usage trigger eviction.
- Official: [Resource management for Pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: set ephemeral-storage requests and limits.
- Official: [Termination of Pods](https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/) — Reading goal: understand how failed Pods are garbage collected.
- Official: [Garbage collection](https://kubernetes.io/docs/concepts/architecture/garbage-collection/) — Reading goal: see how the kubelet removes unused images and containers.
- Study: [Debug running Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/) — Reading goal: practise reading Pod status and events during an incident.

**Related:** [F-038 requests, limits and OOMKilled](../01-foundations/F-038-kubernetes-requests-limits-oomkilled.md) · [S-034 PDB blocks node drain](S-034-kubernetes-pdb-blocks-node-drain.md)
