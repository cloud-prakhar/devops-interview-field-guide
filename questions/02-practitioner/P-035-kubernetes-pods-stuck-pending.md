# P-035 · Pods stuck in Pending

> “After a release, three new Pods have been `Pending` for twenty minutes. Nothing's crashing; they just never start. How do you find out why, and what are the usual causes?”

**ID:** P-035 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Pending means not scheduled yet** (or, less often, scheduled but waiting for its images). There are no container logs to read, so the answer is in the Pod's events.
- **You read the `FailedScheduling` message**, which says why each node was rejected.
- **You know the common causes:** not enough requested CPU or memory, a node selector or affinity that matches no node, taints with no toleration, and a PersistentVolumeClaim (PVC) that can't bind.
- **You fix the cause, not the symptom:** right-size requests, correct the selector, add a toleration on purpose, fix the StorageClass, or add capacity.
- **You know where the node autoscaler fits:** it adds nodes for unschedulable Pods, but only when a new node would actually fit them.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Pending almost always means the scheduler couldn't find a node. There's nothing in the container logs, because no container has started. So I'd go straight to `kubectl describe pod` and look for the `FailedScheduling` event. It counts the nodes and gives a reason for each group, such as `Insufficient cpu`, `didn't match Pod's node affinity/selector`, `had untolerated taint(s)` or `unbound immediate PersistentVolumeClaims`.

Then it depends on the reason. For insufficient resources, I compare the Pod's requests with the free allocatable capacity on the nodes. Often someone requested far too much, like 64 CPUs instead of 64 millicores. If the requests are right, we need capacity, and I'd check why the cluster autoscaler didn't add a node. For a selector or affinity mismatch, I compare the Pod's selector with the node labels. For taints, I check whether the Pod should run on those nodes at all before adding a toleration. And for a PVC, I look at the claim's own events: a misspelled StorageClass is a common one.

If it's widespread, I'd also check whether the scheduler itself is healthy, but a clear `FailedScheduling` message usually gives the answer.”

</details>

## How it works and why

**How scheduling works.** The scheduler filters nodes down to the feasible ones that meet the Pod's requirements, scores them, and binds the Pod to the best one. If no node is feasible, the Pod stays unscheduled until something changes, and the scheduler records why in an event.

**Common `FailedScheduling` reasons.**

| Message fragment | Cause | Fix |
| --- | --- | --- |
| `Insufficient cpu` / `Insufficient memory` | Requests exceed free allocatable capacity on every node | Correct the requests, or add capacity |
| `didn't match Pod's node affinity/selector` | `nodeSelector` or affinity names labels no node has | Fix the selector, or label the intended nodes |
| `had untolerated taint(s)` | Nodes are tainted, for example reserved for GPUs, and the Pod has no matching toleration | Run elsewhere, or add a deliberate toleration |
| `unbound immediate PersistentVolumeClaims` | The PVC can't be bound or provisioned | Read the PVC's events, for example a missing StorageClass |
| `Preemption is not helpful for scheduling` | Evicting lower-priority Pods wouldn't help either | Fix the cause above |

**Requests, not usage.** The scheduler counts requests against each node's allocatable capacity. A node can be nearly idle and still be "full" if the Pods on it request a lot. This is why right-sizing requests matters (see F-038).

**Taints and tolerations.** `kubectl taint nodes node1 key1=value1:NoSchedule` means no Pod can schedule onto that node unless it has a matching toleration. Taints keep Pods off special nodes; a toleration permits a Pod there but doesn't force it there.

**Storage.** With the `WaitForFirstConsumer` binding mode, a PVC stays Pending on purpose until a Pod uses it. Then it's provisioned in the right place for that Pod. A PVC that's Pending because its StorageClass doesn't exist is a real error.

**The node autoscaler** provisions new nodes for unschedulable Pods. It won't help if no node type it can create would fit the Pod, for example a 64-CPU request in a node group of 16-CPU machines, or if the Pod's selector excludes every node group.

The diagram is the triage path from the event message to the fix.

```mermaid
flowchart TD
  P["Pod Pending"] -->|"kubectl describe pod"| E["FailedScheduling event"]
  E -->|"Insufficient cpu/memory"| R["Compare requests with<br/>allocatable; right-size or add nodes"]
  E -->|"affinity/selector"| S["Compare nodeSelector<br/>with node labels"]
  E -->|"untolerated taint"| T["Is this node meant for it?<br/>toleration or move"]
  E -->|"unbound PVC"| V["kubectl describe pvc<br/>StorageClass, binding mode"]
  classDef start fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef fix fill:#dcfce7,stroke:#15803d,color:#14532d
  class P start
  class E step
  class R,S,T,V fix
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. The node has 16 allocatable CPUs.

**Three broken Pods:** one requests 64 CPUs, one has `nodeSelector: {disktype: ssd}`, and one uses a PVC with `storageClassName: fast-ssd`, which doesn't exist.

```text
$ kubectl get pods big picky withpvc
NAME      READY   STATUS    RESTARTS
big       0/1     Pending   0
picky     0/1     Pending   0
withpvc   0/1     Pending   0
$ kubectl describe pod big | grep FailedScheduling
  Warning  FailedScheduling  default-scheduler  0/1 nodes are available: 1 Insufficient cpu. preemption: 0/1 nodes are available: 1 Preemption is not helpful for scheduling.
$ kubectl describe pod picky | grep FailedScheduling
  Warning  FailedScheduling  default-scheduler  0/1 nodes are available: 1 node(s) didn't match Pod's node affinity/selector. ...
$ kubectl describe pod withpvc | grep FailedScheduling
  Warning  FailedScheduling  default-scheduler  0/1 nodes are available: pod has unbound immediate PersistentVolumeClaims. not found
$ kubectl describe pvc data | grep ProvisioningFailed
  Warning  ProvisioningFailed  persistentvolume-controller  storageclass.storage.k8s.io "fast-ssd" not found
```

The Pod's event only says the claim is unbound; the claim's own event names the missing StorageClass.

**A taint with no toleration:**

```text
$ kubectl taint node <node> dedicated=gpu:NoSchedule
$ kubectl run tainted --image=busybox:1.37 -- sleep 3600
$ kubectl describe pod tainted | grep FailedScheduling
  Warning  FailedScheduling  default-scheduler  0/1 nodes are available: 1 node(s) had untolerated taint(s). ...
$ kubectl taint node <node> dedicated=gpu:NoSchedule-
$ kubectl get pod tainted
tainted   1/1   Running   0
```

Once the taint was removed, the scheduler placed the Pod within seconds, with no other action.

## What changes if…

**Follow-up:** “The message is `Insufficient memory`, the cluster autoscaler is enabled, and still no node is added. What do you check?”

<details>
<summary>Answer</summary>

The autoscaler only adds a node if a node it is allowed to create would fit the Pod. Check:

1. **Would the Pod fit any node type?** A request larger than the allocatable memory of the biggest node in any group can never be satisfied. Allocatable is less than the machine's size, because the system and kubelet reserve some.
2. **Selectors, affinity and taints.** If the Pod needs a label, zone or toleration that no node group provides, a new node wouldn't help, so the autoscaler won't create one.
3. **Group limits.** The node group may already be at its maximum size, or the cloud account may be at a quota or out of capacity for that instance type in that zone.
4. **The autoscaler's own view.** Its logs and status, and events on the Pod, usually say why it decided not to scale up.
5. **Storage zones.** A Pod bound to a volume in one zone can only run in that zone.

**Common mistake:** raising the node group's maximum size without reading why the autoscaler refused. If the Pod can't fit any node shape, more nodes of that shape change nothing.

</details>

## Practice and references

**Exercise:** The PVC `data` is Pending with `storageclass.storage.k8s.io "fast-ssd" not found`. The cluster's only StorageClass is `local-path (default)`, with `VOLUMEBINDINGMODE WaitForFirstConsumer`. Fix it. Why can't you just patch the claim, and what status should the new claim show before and after its Pod starts?

<details>
<summary>Answer key</summary>

A PVC's spec is immutable after creation, apart from a few fields. In a real run on k3s v1.37.4, patching `storageClassName` failed with:

```text
The PersistentVolumeClaim "data" is invalid: spec: Forbidden: spec is immutable after creation except resources.requests and volumeAttributesClassName for bound claims
```

So delete the Pod and the claim, and recreate the claim with `storageClassName: local-path`, or leave the field out to get the default. The new claim stays **Pending** with the event `waiting for first consumer to be created before binding`. That's expected with `WaitForFirstConsumer`, not an error. Once the Pod is created, the claim becomes **Bound** and the Pod starts: in the test, the claim was Bound and the Pod Ready within about 16 seconds. Deleting a claim can delete its data, depending on the reclaim policy, so only do this for a claim that never bound. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Kubernetes scheduler](https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/) — Reading goal: understand filtering, scoring and why a Pod stays unscheduled.
- Official: [Taints and tolerations](https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/) — Reading goal: learn how taints keep Pods off nodes.
- Official: [Assigning Pods to nodes](https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/) — Reading goal: see how node selectors and affinity constrain placement.
- Official: [Storage classes](https://kubernetes.io/docs/concepts/storage/storage-classes/) — Reading goal: understand volume binding modes and default classes.
- Official: [Node autoscaling](https://kubernetes.io/docs/concepts/cluster-administration/node-autoscaling/) — Reading goal: see when a node autoscaler adds capacity for unschedulable Pods.
- Study: [Debug Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) — Reading goal: practise the Pending branch of Pod debugging.

**Related:** [F-038 requests, limits and OOMKilled](../01-foundations/F-038-kubernetes-requests-limits-oomkilled.md) · [P-034 rollout stuck on ImagePullBackOff](P-034-kubernetes-rollout-stuck-imagepullbackoff.md)
